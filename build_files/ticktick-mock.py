#!/usr/bin/env python3
# Test-only mock of the TickTick endpoints used by case-os's ticktick tool.
# It binds to 127.0.0.1 only and never contacts the network.

import argparse
import base64
import hmac
import json
import re
import secrets
import signal
import socket
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.dont_write_bytecode = True

DUE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4}$")


class MockTickTick:
    def __init__(self, client_id="test-client", client_secret="test-secret", port=0):
        self.client_id = client_id
        self.client_secret = client_secret
        self.tasks = []
        self.requests = []
        self.codes = {}
        self.tokens = set()
        self.fail_status = None
        self.fail_remaining = 0
        self.lock = threading.RLock()
        self._requested_port = port
        self._port = port
        self._server = None
        self._thread = None
        self.base_url = None

    def start(self):
        if self._server is not None:
            return self.base_url
        mock = self

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def handle_error(self, request, client_address):
                return

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, fmt, *args):
                return

            def log_error(self, fmt, *args):
                return

            def _send_json(self, status, obj):
                body = json.dumps(obj).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def _read_body(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return b""
                return self.rfile.read(length)

            def _record(self, method, path, query, body):
                with mock.lock:
                    mock.requests.append({
                        "method": method,
                        "path": path,
                        "query": query,
                        "headers": dict(self.headers.items()),
                        "body": body.decode("utf-8", "replace"),
                    })

            def _bearer_token(self):
                header = self.headers.get("Authorization") or ""
                if not header.startswith("Bearer "):
                    return None
                token = header[len("Bearer "):]
                if not token:
                    return None
                with mock.lock:
                    return token if token in mock.tokens else None

            def _check_basic(self):
                header = self.headers.get("Authorization") or ""
                if not header.startswith("Basic "):
                    return False
                try:
                    decoded = base64.b64decode(header[len("Basic "):]).decode("utf-8")
                except Exception:
                    return False
                expected = f"{mock.client_id}:{mock.client_secret}"
                return hmac.compare_digest(decoded, expected)

            def do_GET(self):
                parsed = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                self._record("GET", parsed.path, query, b"")

                if parsed.path == "/oauth/authorize":
                    response_type = query.get("response_type", [None])[0]
                    client_id = query.get("client_id", [None])[0]
                    scope = query.get("scope", [""])[0]
                    state = query.get("state", [None])[0]
                    redirect_uri = query.get("redirect_uri", [None])[0]
                    scope_ok = "tasks:write" in scope.split()
                    if (
                        response_type != "code"
                        or client_id != mock.client_id
                        or not scope_ok
                        or not state
                        or not redirect_uri
                    ):
                        self._send_json(
                            400,
                            {"error": "invalid authorize request"},
                        )
                        return
                    code = secrets.token_urlsafe(24)
                    with mock.lock:
                        mock.codes[code] = redirect_uri
                    separator = "&" if "?" in redirect_uri else "?"
                    location = redirect_uri + separator + urllib.parse.urlencode({
                        "code": code,
                        "state": state,
                    })
                    self.send_response(302)
                    self.send_header("Location", location)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                if parsed.path == "/open/v1/project":
                    if self._bearer_token() is None:
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    self._send_json(
                        200,
                        [{"id": "p1", "name": "Mock", "kind": "TASK"}],
                    )
                    return

                if parsed.path == "/_mock/tasks":
                    with mock.lock:
                        tasks = list(mock.tasks)
                    self._send_json(200, tasks)
                    return

                self._send_json(404, {"error": "not found"})

            def do_POST(self):
                parsed = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                body = self._read_body()
                self._record("POST", parsed.path, query, body)

                if parsed.path == "/oauth/token":
                    if not self._check_basic():
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    form = urllib.parse.parse_qs(
                        body.decode("utf-8", "replace"), keep_blank_values=True
                    )
                    grant_type = form.get("grant_type", [None])[0]
                    code = form.get("code", [None])[0]
                    redirect_uri = form.get("redirect_uri", [None])[0]
                    if grant_type != "authorization_code" or not code:
                        self._send_json(400, {"error": "invalid token request"})
                        return
                    with mock.lock:
                        known = mock.codes.get(code)
                        if known is None or known != redirect_uri:
                            self._send_json(400, {"error": "invalid code"})
                            return
                        del mock.codes[code]
                        token = secrets.token_urlsafe(32)
                        mock.tokens.add(token)
                    self._send_json(
                        200,
                        {
                            "access_token": token,
                            "token_type": "bearer",
                            "expires_in": 15551999,
                            "scope": "tasks:write tasks:read",
                        },
                    )
                    return

                if parsed.path == "/open/v1/task":
                    if self._bearer_token() is None:
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    fail_status = None
                    with mock.lock:
                        if mock.fail_remaining > 0:
                            mock.fail_remaining -= 1
                            fail_status = mock.fail_status
                    if fail_status is not None:
                        if fail_status == 0:
                            self.close_connection = True
                            try:
                                self.connection.shutdown(socket.SHUT_RDWR)
                            except OSError:
                                pass
                            try:
                                self.connection.close()
                            except OSError:
                                pass
                            return
                        self._send_json(int(fail_status), {"error": "injected failure"})
                        return
                    try:
                        data = json.loads(body.decode("utf-8"))
                    except ValueError:
                        self._send_json(400, {"error": "invalid JSON"})
                        return
                    error = _validate_task_body(data)
                    if error:
                        self._send_json(400, {"error": error})
                        return
                    task = dict(data)
                    task["id"] = secrets.token_hex(12)
                    task["status"] = 0
                    with mock.lock:
                        mock.tasks.append(task)
                    self._send_json(200, task)
                    return

                if parsed.path == "/open/v1/task/search":
                    if self._bearer_token() is None:
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    try:
                        data = json.loads(body.decode("utf-8"))
                    except ValueError:
                        self._send_json(400, {"error": "invalid JSON"})
                        return
                    if not isinstance(data, dict):
                        self._send_json(400, {"error": "invalid body"})
                        return
                    keywords = data.get("keywords", "")
                    if not isinstance(keywords, str):
                        self._send_json(400, {"error": "invalid keywords"})
                        return
                    status = data.get("status")
                    if status is not None and not isinstance(status, list):
                        self._send_json(400, {"error": "invalid status"})
                        return
                    if not keywords.strip():
                        self._send_json(200, [])
                        return
                    needle = keywords.lower()
                    with mock.lock:
                        result = [
                            task for task in mock.tasks
                            if isinstance(task, dict)
                            and needle in str(task.get("title", "")).lower()
                            and (status is None or task.get("status") in status)
                        ]
                    self._send_json(200, result)
                    return

                if parsed.path == "/_mock/expire":
                    with mock.lock:
                        mock.tokens.clear()
                    self._send_json(200, {"ok": True})
                    return

                if parsed.path == "/_mock/fail":
                    try:
                        status = int(query.get("status", ["503"])[0])
                        count = int(query.get("count", ["1"])[0])
                    except ValueError:
                        self._send_json(400, {"error": "invalid fail parameters"})
                        return
                    with mock.lock:
                        mock.fail_status = status
                        mock.fail_remaining = count
                    self._send_json(200, {"ok": True, "status": status, "count": count})
                    return

                if parsed.path == "/_mock/reset":
                    with mock.lock:
                        mock.tasks = []
                        mock.requests = []
                        mock.codes = {}
                        mock.tokens = set()
                        mock.fail_status = None
                        mock.fail_remaining = 0
                    self._send_json(200, {"ok": True})
                    return

                self._send_json(404, {"error": "not found"})

        port = self._port if self._port is not None else self._requested_port
        self._server = Server(("127.0.0.1", port), Handler)
        self._port = self._server.server_address[1]
        self._requested_port = self._port
        self.base_url = f"http://127.0.0.1:{self._port}"
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        self._thread.start()
        return self.base_url

    def stop(self):
        server = self._server
        thread = self._thread
        self._server = None
        self._thread = None
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)


def _validate_task_body(data):
    if not isinstance(data, dict):
        return "body must be an object"
    title = data.get("title")
    project = data.get("projectId")
    if not isinstance(title, str) or not title.strip():
        return "title is required"
    if not isinstance(project, str) or not project.strip():
        return "projectId is required"
    for field in ("dueDate", "startDate"):
        if field in data:
            value = data[field]
            if not isinstance(value, str) or not DUE_RE.match(value):
                return f"invalid {field}"
    if "dueDate" in data:
        if "timeZone" not in data or not isinstance(data.get("timeZone"), str) or not data["timeZone"]:
            return "timeZone is required with dueDate"
    if "reminders" in data:
        reminders = data["reminders"]
        if not isinstance(reminders, list) or not all(
            isinstance(item, str) and item.startswith("TRIGGER:")
            for item in reminders
        ):
            return "invalid reminders"
    if "isAllDay" in data and not isinstance(data["isAllDay"], bool):
        return "isAllDay must be a boolean"
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Test-only mock TickTick server")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)
    mock = MockTickTick(port=args.port)
    base = mock.start()
    stop_event = threading.Event()

    def handle_signal(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    print(f"listening on {base}", flush=True)
    try:
        while not stop_event.wait(0.2):
            pass
    finally:
        mock.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
