#!/usr/bin/env python3
"""Tests for case-os notify-capture and notify-summary.

    python3 -B build_files/test-notify.py [LIBEXEC_DIR]

A private dbus-daemon, synthetic notification server and temp dirs only; never the live
session, network or a model. Uses python3-gobject like the tools themselves.
"""

import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
LIB_DIR = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
    else REPO / "system_files/usr/libexec/case-os"
)
CAPTURE = LIB_DIR / "notify-capture"
SUMMARY = LIB_DIR / "notify-summary"
NOTIFY_BUS = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
NOTIFY_IFACE = "org.freedesktop.Notifications"


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


FAKE_SERVER = r'''
import json, os, signal, sys, time
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

log_path = os.environ["FAKE_SERVER_LOG"]
control_path = os.environ["FAKE_SERVER_CONTROL"]
ready_path = os.environ["FAKE_SERVER_READY"]

XML = """
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="Notify">
      <arg type="s" direction="in"/>
      <arg type="u" direction="in"/>
      <arg type="s" direction="in"/>
      <arg type="s" direction="in"/>
      <arg type="s" direction="in"/>
      <arg type="as" direction="in"/>
      <arg type="a{sv}" direction="in"/>
      <arg type="i" direction="in"/>
      <arg type="u" direction="out"/>
    </method>
    <method name="CloseNotification">
      <arg type="u" direction="in"/>
    </method>
    <method name="GetCapabilities">
      <arg type="as" direction="out"/>
    </method>
    <method name="GetServerInformation">
      <arg type="s" direction="out"/>
      <arg type="s" direction="out"/>
      <arg type="s" direction="out"/>
      <arg type="s" direction="out"/>
    </method>
    <signal name="NotificationClosed">
      <arg type="u"/>
      <arg type="u"/>
    </signal>
    <signal name="ActionInvoked">
      <arg type="u"/>
      <arg type="s"/>
    </signal>
  </interface>
</node>
"""

def plain(value):
    if isinstance(value, GLib.Variant):
        return plain(value.unpack())
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value

def log(entry):
    entry.setdefault("t", time.monotonic())
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())

next_id = 10
connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
node = Gio.DBusNodeInfo.new_for_xml(XML)
iface = node.interfaces[0]

def changed(conn, sender, path, iface_name, method, params, invocation):
    global next_id
    args = plain(params) if params is not None else []
    if method == "Notify":
        app, replaces, icon, summary, body, actions, hints, expiry = args
        if replaces:
            ident = replaces
        else:
            ident = next_id
            next_id += 1
        log({"method": "Notify", "app": app, "replaces_id": replaces,
             "icon": icon, "summary": summary, "body": body,
             "actions": actions, "hints": hints, "expire_timeout": expiry,
             "id": ident})
        invocation.return_value(GLib.Variant("(u)", (ident,)))
    elif method == "CloseNotification":
        ident = int(args[0])
        log({"method": "CloseNotification", "id": ident})
        invocation.return_value(None)
        connection.emit_signal(None, "/org/freedesktop/Notifications",
                               "org.freedesktop.Notifications",
                               "NotificationClosed", GLib.Variant("(uu)", (ident, 3)))
    elif method == "GetCapabilities":
        invocation.return_value(GLib.Variant("(as)", (["body-markup", "actions"],)))
    elif method == "GetServerInformation":
        invocation.return_value(GLib.Variant("(ssss)", ("fake", "test", "1", "1.2")))
    else:
        invocation.return_value(None)

connection.register_object("/org/freedesktop/Notifications", iface, changed, None, None)
connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                     "org.freedesktop.DBus", "RequestName",
                     GLib.Variant("(su)", ("org.freedesktop.Notifications", 0)),
                     GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None)
open(ready_path, "w").close()

def check_control():
    try:
        with open(control_path, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        open(control_path, "w", encoding="utf-8").close()
    except OSError:
        return True
    for line in lines:
        if not line.strip():
            continue
        try:
            cmd = json.loads(line)
        except Exception:
            continue
        sig = cmd.get("signal")
        args = cmd.get("args") or []
        if sig == "ActionInvoked":
            connection.emit_signal(None, "/org/freedesktop/Notifications",
                                   "org.freedesktop.Notifications", sig,
                                   GLib.Variant("(us)", (int(args[1]), str(args[0]))))
        elif sig == "NotificationClosed":
            connection.emit_signal(None, "/org/freedesktop/Notifications",
                                   "org.freedesktop.Notifications", sig,
                                   GLib.Variant("(uu)", (int(args[1]), int(args[0]))))
    return True

GLib.timeout_add(20, check_control)
loop = GLib.MainLoop()
signal.signal(signal.SIGTERM, lambda *a: loop.quit())
loop.run()
'''


class Bus:
    def __init__(self, root: Path):
        self.proc = subprocess.Popen(
            ["dbus-daemon", "--session", "--nofork", "--print-address=1", "--print-pid=1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.address = self.proc.stdout.readline().strip()
        self.pid = self.proc.stdout.readline().strip()
        if not self.address:
            raise RuntimeError("dbus-daemon did not start")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc.stdout:
            self.proc.stdout.close()


class FakeServer:
    def __init__(self, bus: Bus, root: Path, name="srv"):
        self.root = root
        self.log = root / f"{name}.log.jsonl"
        self.control = root / f"{name}.control.jsonl"
        self.ready = root / f"{name}.ready"
        script = root / "fake_server.py"
        script.write_text(FAKE_SERVER, encoding="utf-8")
        self.control.touch()
        env = dict(os.environ)
        env.update({
            "DBUS_SESSION_BUS_ADDRESS": bus.address,
            "FAKE_SERVER_LOG": str(self.log),
            "FAKE_SERVER_CONTROL": str(self.control),
            "FAKE_SERVER_READY": str(self.ready),
        })
        self.proc = subprocess.Popen(
            [sys.executable, str(script)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 5
        while time.time() < deadline:
            if self.ready.exists():
                return
            if self.proc.poll() is not None:
                raise RuntimeError("fake server exited early")
            time.sleep(0.02)
        raise RuntimeError("fake server did not become ready")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def entries(self):
        if not self.log.exists():
            return []
        result = []
        for line in self.log.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    result.append(json.loads(line))
                except Exception:
                    pass
        return result

    def send_signal(self, name, *args):
        with open(self.control, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"signal": name, "args": list(args)}) + "\n")


def connect(address):
    flags = (
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    )
    return Gio.DBusConnection.new_for_address_sync(address, flags, None, None)


def bus_id(conn):
    reply = conn.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "GetId", None, GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, 5000, None,
    )
    return reply.unpack()[0]


def name_owner(conn, name=NOTIFY_BUS):
    try:
        reply = conn.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "GetNameOwner", GLib.Variant("(s)", (name,)), GLib.VariantType.new("(s)"),
            Gio.DBusCallFlags.NONE, 5000, None,
        )
        return reply.unpack()[0]
    except Exception:
        return None


def client_notify(conn, app, summary, body="", *, replaces=0, hints=None,
                  actions=None, expire=-1):
    params = GLib.Variant(
        "(susssasa{sv}i)",
        (
            app, int(replaces), "", summary, body, actions or [],
            hints or {}, int(expire),
        ),
    )
    reply = conn.call_sync(
        NOTIFY_BUS, NOTIFY_PATH, NOTIFY_IFACE, "Notify", params,
        GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None,
    )
    return int(reply.unpack()[0])


def client_close(conn, ident):
    conn.call_sync(
        NOTIFY_BUS, NOTIFY_PATH, NOTIFY_IFACE, "CloseNotification",
        GLib.Variant("(u)", (int(ident),)), None, Gio.DBusCallFlags.NONE, 5000, None,
    )


def wait_for(predicate, timeout=4.0, interval=0.02):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = predicate()
        except Exception as exc:
            last = exc
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for condition (last={last!r})")


def wait_proc_exit(proc, timeout=4.0):
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)
        raise AssertionError("process did not exit")


class NotifyTestsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.state = self.root / "state"
        self.config = self.root / "config"
        self.stubs = self.root / "stubs"
        self.stubs.mkdir()
        self.bus = Bus(self.root)
        self.server = FakeServer(self.bus, self.root, "server")
        self.conn = connect(self.bus.address)
        self.procs = []
        self.extra_env = {}

    def tearDown(self):
        for proc in reversed(self.procs):
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    try:
                        stream.close()
                    except Exception:
                        pass
        try:
            self.server.stop()
        except Exception:
            pass
        try:
            self.bus.stop()
        except Exception:
            pass
        self.tmp.cleanup()

    def env(self, extra=None):
        env = {
            "HOME": str(self.home),
            "XDG_STATE_HOME": str(self.state),
            "XDG_CONFIG_HOME": str(self.config),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_DATA_DIRS": str(self.root / "system-data"),
            "PATH": f"{self.stubs}:/usr/bin:/bin",
            "DBUS_SESSION_BUS_ADDRESS": self.bus.address,
        }
        env.update(self.extra_env)
        if extra:
            env.update(extra)
        return env

    def start_capture(self):
        proc = subprocess.Popen(
            [sys.executable, str(CAPTURE)],
            env=self.env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.procs.append(proc)
        time.sleep(0.35)
        self.assertIsNone(proc.poll())
        return proc

    def write_stub(self, name, body):
        path = self.stubs / name
        path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        path.chmod(0o755)
        return path

    def store_records(self, path=None):
        path = path or (self.state / "case-os" / "notifications.jsonl")
        if not path.exists():
            return []
        result = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                result.append(json.loads(line))
        return result


class CaptureTests(NotifyTestsBase):
    def test_open_closed_replaced_restart_and_modes(self):
        self.start_capture()
        ident1 = client_notify(
            self.conn, "Test App", "Hello <b>world</b>", "password: hunter2, 1234",
            hints={"desktop-entry": GLib.Variant("s", "testapp")},
        )
        self.assertEqual(ident1, 10)
        store = self.state / "case-os" / "notifications.jsonl"
        wait_for(lambda: len(self.store_records()) == 1)
        self.assertEqual(os.stat(self.state / "case-os").st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(store).st_mode & 0o777, 0o600)
        rec = self.store_records()[0]
        self.assertEqual(rec["id"], ident1)
        self.assertIs(rec["open"], True)
        self.assertEqual(rec["desktop_entry"], "testapp")
        self.assertEqual(rec["app"], "Test App")
        self.assertEqual(rec["summary"], "Hello world")
        self.assertIn("[redacted]", rec["body"])
        self.assertEqual(rec["bus"], bus_id(self.conn))
        self.assertEqual(rec["server"], name_owner(self.conn))

        # replaces_id updates the record instead of adding one.
        high = GLib.Variant("y", 2)
        replaced = client_notify(
            self.conn, "Test App", "Replaced", "new body", replaces=ident1,
            hints={"desktop-entry": GLib.Variant("s", "testapp"), "urgency": high},
        )
        self.assertEqual(replaced, ident1)
        wait_for(lambda: len(self.store_records()) == 1
                 and self.store_records()[0]["summary"] == "Replaced")
        self.assertEqual(self.store_records()[0]["urgency"], 2)

        # CloseNotification emits NotificationClosed.
        ident2 = client_notify(self.conn, "Other", "Second", "body")
        wait_for(lambda: len(self.store_records()) == 2)
        client_close(self.conn, ident2)
        wait_for(lambda: any(r["id"] == ident2 and r["open"] is False
                             for r in self.store_records()))

        # Own summaries and 1Password never enter the store.
        client_notify(self.conn, "case-os summary", "own", "ignored")
        client_notify(self.conn, "1Password", "secret", "ignored")
        time.sleep(0.2)
        self.assertEqual(len(self.store_records()), 2)

        # Restarting only notify-capture keeps the open record open.
        ident3 = client_notify(self.conn, "Third", "Still open", "body")
        wait_for(lambda: any(r["id"] == ident3 and r["open"] is True
                             for r in self.store_records()))
        self.procs[-1].terminate()
        self.procs[-1].wait(timeout=2)
        self.start_capture()
        self.assertTrue(any(r["id"] == ident3 and r["open"] is True
                            for r in self.store_records()))

        # A server restart closes everything that was open.
        self.server.stop()
        wait_for(lambda: all(r["open"] is False for r in self.store_records()
                             if r["id"] in (ident1, ident3)))
        self.server = FakeServer(self.bus, self.root, "server2")
        ident4 = client_notify(self.conn, "Third", "New server", "body")
        wait_for(lambda: any(r["id"] == ident4 and r["open"] is True
                             and r["server"] == name_owner(self.conn)
                             for r in self.store_records()))
        old = [r for r in self.store_records() if r["id"] == ident3]
        self.assertTrue(old)
        self.assertTrue(all(r["open"] is False for r in old))

        # Old-bus/old-server records are never counted as open by summary.
        summary_mod = load_script("case_os_notify_summary_unit", SUMMARY)
        recs = self.store_records()
        current_bus = bus_id(self.conn)
        current_server = name_owner(self.conn)
        self.assertTrue(summary_mod.open_entries(recs, current_bus, current_server))
        self.assertEqual(
            summary_mod.open_entries(recs, current_bus, ":1.999"),
            [],
        )
        self.assertEqual(
            summary_mod.open_entries(recs, "other-bus", current_server),
            [],
        )

    def test_redaction(self):
        mod = load_script("case_os_notify_capture_unit", CAPTURE)
        self.assertEqual(
            mod.redact("password: hunter2 otp 123456 token=" + "abcdef" + "12345678"),
            "password: [redacted] otp [redacted] token=[redacted]",
        )
        self.assertEqual(mod.clean_text("<b>hello</b> &amp; bye"), "hello & bye")


class SummaryTests(NotifyTestsBase):
    def setUp(self):
        super().setUp()
        self.model_stdin = self.root / "model.stdin.json"
        self.model_script = self.write_stub("fake-model", f"""
import os, pathlib, sys, time
data = sys.stdin.read()
pathlib.Path({str(self.model_stdin)!r}).write_text(data, encoding="utf-8")
delay = float(os.environ.get("FAKE_MODEL_SLEEP", "0") or "0")
if delay:
    time.sleep(delay)
rc = int(os.environ.get("FAKE_MODEL_EXIT", "0") or "0")
if rc:
    sys.exit(rc)
sys.stdout.write(os.environ.get("FAKE_MODEL_OUT", "A summary"))
""")
        self.config.mkdir(parents=True, exist_ok=True)

    def set_config(self, text):
        (self.config / "case-os").mkdir(parents=True, exist_ok=True)
        (self.config / "case-os" / "summarize.toml").write_text(text, encoding="utf-8")

    def store_records(self, records):
        directory = self.state / "case-os"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "notifications.jsonl"
        if not records:
            path.write_text("", encoding="utf-8")
            return path
        with open(path, "w", encoding="utf-8") as fh:
            for record in records:
                fh.write(json.dumps(record) + "\n")
        return path

    def open_record(self, ident, app, summary, body="", t=1700000000.0, *,
                    urgency=1, desktop_entry="", bus=None, server=None, open_=True):
        return {
            "t": t,
            "app": app,
            "summary": summary,
            "body": body,
            "urgency": urgency,
            "desktop_entry": desktop_entry,
            "id": ident,
            "open": open_,
            "bus": bus if bus is not None else bus_id(self.conn),
            "server": server if server is not None else name_owner(self.conn),
        }

    def notify_entries(self):
        return [e for e in self.server.entries() if e.get("method") == "Notify"]

    def listening(self):
        """The click listener is subscribed (the file exists earlier, for a second run)."""
        path = self.state / "case-os" / "notify-summary.current.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("listening") is True
        except (OSError, ValueError):
            return False

    def run_summary(self, extra=None, *, wait_result=True, args=()):
        before = len(self.notify_entries())
        proc = subprocess.Popen(
            [sys.executable, str(SUMMARY), *args],
            env=self.env(extra),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        self.procs.append(proc)
        if wait_result:
            wait_for(lambda: len(self.notify_entries()) > before
                     and any(not e.get("summary", "").startswith("Summarizing ")
                             for e in self.notify_entries()[before:]))
        return proc

    def test_summary_result_markup_show_and_click(self):
        self.write_stub("ghostty", f"""
import json, os, pathlib, sys
path = pathlib.Path({str(self.root / "ghostty.json")!r})
path.write_text(json.dumps(sys.argv[1:]))
""")
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        self.store_records([
            self.open_record(1, "Test App", "First", "one", t=1700000000.0),
            self.open_record(2, "Other App", "Second & more", "two <three>", t=1700000060.0),
            self.open_record(3, "Closed App", "Closed", "x", t=1700000070.0, open_=False),
        ])
        proc = self.run_summary({"FAKE_MODEL_OUT": "- **bold** & <tag>\n- second"})
        entries = [e for e in self.server.entries() if e.get("method") == "Notify"]
        self.assertEqual(len(entries), 2, entries)
        progress, result = entries
        self.assertEqual(progress["summary"], "Summarizing 2 notifications\u2026")
        self.assertEqual(progress["expire_timeout"], 0)
        self.assertEqual(progress["hints"].get("resident"), True)
        self.assertEqual(result["summary"], "Summary of 2 notifications")
        self.assertEqual(result["replaces_id"], progress["id"])
        self.assertEqual(result["id"], progress["id"])
        self.assertEqual(result["expire_timeout"], 0)
        self.assertEqual(result["hints"].get("resident"), True)
        self.assertTrue(result["body"].startswith("- "))
        self.assertIn("**bold** &amp; &lt;tag&gt;", result["body"])
        self.assertEqual(result["actions"][0], "default")
        self.assertEqual(result["actions"][1], "Show summary")
        self.assertNotIn("Closed App", self.model_stdin.read_text(encoding="utf-8"))

        saved = self.state / "case-os" / "notify-summary.json"
        self.assertTrue(saved.exists())
        self.assertEqual(os.stat(saved).st_mode & 0o777, 0o600)
        data = json.loads(saved.read_text(encoding="utf-8"))
        self.assertEqual(data["summary"], "- **bold** & <tag>\n- second")
        self.assertEqual(len(data["notifications"]), 2)

        shown = subprocess.run(
            [sys.executable, str(SUMMARY), "--show"],
            env=self.env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("- **bold** & <tag>", shown.stdout)
        self.assertIn("Test App", shown.stdout)
        self.assertIn("Other App", shown.stdout)
        self.assertRegex(shown.stdout, r"\d\d:\d\d")

        wait_for(self.listening)
        self.server.send_signal("ActionInvoked", "default", result["id"])
        ghostty_log = self.root / "ghostty.json"
        wait_for(lambda: ghostty_log.exists())
        argv = json.loads(ghostty_log.read_text(encoding="utf-8"))
        self.assertEqual(argv, [
            "--class=org.case_os.popup", "--title=Summary", "-e",
            "/usr/libexec/case-os/hold", "case-os", "notify-summary", "--show",
        ])
        self.assertIsNone(proc.poll())
        self.server.send_signal("NotificationClosed", 3, result["id"])
        self.assertEqual(wait_proc_exit(proc), 0)
        self.assertFalse((self.state / "case-os" / "notify-summary.current.json").exists())

    def test_buttons_rank_resolve_and_click(self):
        data_home = self.root / "data"
        apps = data_home / "applications"
        apps.mkdir(parents=True)
        for name in ("newest", "second", "dropped"):
            (apps / f"{name}.desktop").write_text(
                f"[Desktop Entry]\nType=Application\nName={name}\nExec=/bin/true\n",
                encoding="utf-8",
            )
        self.write_stub("mango-ipc", f"""
import json, pathlib, sys
log = pathlib.Path({str(self.root / "mango.log")!r})
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["get", "all-clients"]:
    sys.stdout.write(json.dumps({{"clients": [{{"id": 7, "appid": "crit"}}]}}))
""")
        self.write_stub("gtk-launch", f"""
import json, pathlib, sys
log = pathlib.Path({str(self.root / "gtk.log")!r})
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
""")
        self.extra_env["CASE_OS_MANGO_IPC"] = str(self.stubs / "mango-ipc")
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        self.store_records([
            self.open_record(1, "Crit", "c", "b", t=100.0, urgency=2, desktop_entry="crit"),
            self.open_record(2, "Unresolved", "u", "b", t=600.0, urgency=2, desktop_entry="nope"),
            self.open_record(3, "Newest", "n", "b", t=500.0, desktop_entry="newest"),
            self.open_record(4, "Second", "s", "b", t=400.0, desktop_entry="second"),
            self.open_record(5, "Dropped", "d", "b", t=50.0, desktop_entry="dropped"),
        ])
        proc = self.run_summary({"FAKE_MODEL_OUT": "summary"})
        result = [e for e in self.server.entries()
                  if e.get("summary", "").startswith("Summary of")][-1]
        actions = result["actions"]
        self.assertEqual(actions[0:2], ["default", "Show summary"])
        labels = actions[3::2]
        self.assertEqual(labels, ["Open Crit", "Open Newest", "Open Second"])
        self.assertNotIn("Dropped", labels)

        # Unresolved app: no button at all.
        self.assertEqual(result["summary"], "Summary of 5 notifications")
        wait_for(self.listening)

        self.server.send_signal("ActionInvoked", actions[2], result["id"])
        wait_for(lambda: (self.root / "mango.log").exists()
                 and "dispatch" in (self.root / "mango.log").read_text(encoding="utf-8"))
        lines = [json.loads(line) for line in
                 (self.root / "mango.log").read_text(encoding="utf-8").splitlines()]
        self.assertIn(["dispatch", "focusid,client,7"], lines)

        self.server.send_signal("ActionInvoked", actions[4], result["id"])
        wait_for(lambda: (self.root / "gtk.log").exists())
        gtk_lines = [json.loads(line) for line in
                     (self.root / "gtk.log").read_text(encoding="utf-8").splitlines()]
        self.assertIn(["newest"], gtk_lines)
        self.server.send_signal("NotificationClosed", 3, result["id"])
        self.assertEqual(wait_proc_exit(proc), 0)

    def test_second_run_closes_a_summary_still_in_progress(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        self.store_records([self.open_record(1, "App", "x", "y")])
        first = self.run_summary({"FAKE_MODEL_SLEEP": "1.5"}, wait_result=False)
        wait_for(lambda: any(e.get("summary", "").startswith("Summarizing")
                             for e in self.server.entries()))
        wait_for(lambda: (self.state / "case-os" / "notify-summary.current.json").exists())
        progress = [e for e in self.server.entries() if e.get("method") == "Notify"][-1]
        second = self.run_summary({"FAKE_MODEL_OUT": "second"}, wait_result=False)
        wait_for(lambda: any(e.get("method") == "CloseNotification" and e["id"] == progress["id"]
                             for e in self.server.entries()))
        self.assertEqual(wait_proc_exit(first), 0)
        wait_for(self.listening)
        shown = [e for e in self.server.entries()
                 if e.get("summary", "").startswith("Summary of")]
        self.assertEqual([e["body"] for e in shown], ["second"])
        self.server.send_signal("NotificationClosed", 3, shown[-1]["id"])
        self.assertEqual(wait_proc_exit(second), 0)

    def test_failures_replace_progress(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        self.store_records([self.open_record(1, "App", "x", "y")])
        proc = self.run_summary({"FAKE_MODEL_EXIT": "3"})
        self.assertEqual(wait_proc_exit(proc), 1)
        entries = [e for e in self.server.entries() if e.get("method") == "Notify"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["summary"], "Notification summary failed")
        self.assertEqual(entries[1]["replaces_id"], entries[0]["id"])
        self.assertIn("status 3", entries[1]["body"])

        # Timeout.
        self.server.log.unlink()
        self.set_config(
            f'command = ["{sys.executable}", "{self.model_script}"]\ntimeout = 0.2\n'
        )
        self.store_records([self.open_record(2, "App", "x", "y")])
        proc = self.run_summary({"FAKE_MODEL_SLEEP": "5"})
        self.assertEqual(wait_proc_exit(proc), 1)
        entries = [e for e in self.server.entries() if e.get("method") == "Notify"]
        self.assertEqual(entries[1]["summary"], "Notification summary failed")
        self.assertIn("timed out", entries[1]["body"])

        # Missing OpenCode credentials.
        self.server.log.unlink()
        (self.config / "case-os" / "summarize.toml").unlink()
        self.write_stub("opencode", """
import sys
if sys.argv[1:] == ["auth", "list"]:
    print("no providers")
    sys.exit(0)
sys.exit(1)
""")
        self.store_records([self.open_record(3, "App", "x", "y")])
        proc = self.run_summary()
        self.assertEqual(wait_proc_exit(proc), 1)
        entries = [e for e in self.server.entries() if e.get("method") == "Notify"]
        self.assertEqual(entries[1]["summary"], "Notification summary needs OpenCode")
        self.assertEqual(entries[1]["replaces_id"], entries[0]["id"])

    def test_nothing_open_and_invalid_config(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        self.store_records([self.open_record(1, "App", "x", "y", open_=False)])
        proc = subprocess.Popen(
            [sys.executable, str(SUMMARY)], env=self.env(),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True,
        )
        self.procs.append(proc)
        self.assertEqual(wait_proc_exit(proc), 0)
        entries = [e for e in self.server.entries() if e.get("method") == "Notify"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["summary"], "No notifications to summarize")

        self.server.log.unlink()
        self.set_config("timeout = -1\n")
        self.store_records([self.open_record(2, "App", "x", "y")])
        proc = subprocess.Popen(
            [sys.executable, str(SUMMARY)], env=self.env(),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True,
        )
        self.procs.append(proc)
        self.assertEqual(wait_proc_exit(proc), 1)
        entries = [e for e in self.server.entries() if e.get("method") == "Notify"]
        self.assertEqual(entries[0]["summary"], "Summarizing 1 notifications\u2026")
        self.assertEqual(entries[1]["summary"], "Notification summary failed")
        self.assertEqual(entries[1]["replaces_id"], entries[0]["id"])
        self.assertIn("timeout", entries[1]["body"])

    def test_from_panel_selects_entries_before_closing_panel(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        swaync_log = self.root / "swaync.jsonl"
        self.write_stub("swaync-client", f"""
import json, os, pathlib, sys, time
log = pathlib.Path({str(swaync_log)!r})
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"argv": sys.argv[1:], "t": time.monotonic()}}) + "\\n")
store = pathlib.Path(os.environ["XDG_STATE_HOME"]) / "case-os" / "notifications.jsonl"
store.write_text("", encoding="utf-8")
""")
        self.store_records([self.open_record(1, "Before App", "Before", "body")])
        proc = self.run_summary(
            {"CASE_OS_SUMMARY_PANEL_DELAY": "0.05", "FAKE_MODEL_OUT": "panel summary"},
            args=["--from-panel"],
        )
        result = self.notify_entries()[-1]
        self.assertEqual(result["summary"], "Summary of 1 notifications")
        self.assertEqual(result["body"], "panel summary")
        model_input = self.model_stdin.read_text(encoding="utf-8")
        self.assertIn("Before App", model_input)
        calls = [
            json.loads(line)
            for line in swaync_log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["argv"], ["-cp"])
        progress = [
            entry for entry in self.notify_entries()
            if entry.get("summary", "").startswith("Summarizing ")
        ]
        self.assertEqual(len(progress), 1)
        self.assertLess(calls[0]["t"], progress[0]["t"])
        wait_for(self.listening)
        self.server.send_signal("NotificationClosed", 3, result["id"])
        self.assertEqual(wait_proc_exit(proc), 0)

    def test_server_restart_while_panel_closes_spares_the_new_servers_notifications(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        closing = self.root / "closing"
        self.write_stub("swaync-client", f"""
import pathlib
pathlib.Path({str(closing)!r}).touch()
""")
        self.store_records([self.open_record(1, "App", "Before crash", "body")])
        # A previous summary, still open on the server that is about to die.
        (self.state / "case-os" / "notify-summary.current.json").write_text(json.dumps(
            {"id": 7, "bus": bus_id(self.conn), "server": name_owner(self.conn)}
        ), encoding="utf-8")
        old_server = self.server
        proc = self.run_summary(
            {"CASE_OS_SUMMARY_PANEL_DELAY": "1.0", "FAKE_MODEL_OUT": "after crash"},
            wait_result=False,
            args=["--from-panel"],
        )
        wait_for(closing.exists)
        old_server.stop()
        self.server = FakeServer(self.bus, self.root, "server_new")
        wait_for(self.listening)
        entries = self.server.entries()
        self.assertEqual(
            [e for e in entries if e.get("method") == "CloseNotification"], [], entries
        )
        result = [e for e in entries if e.get("method") == "Notify"][-1]
        self.assertEqual(result["body"], "after crash")
        self.assertIn("Before crash", self.model_stdin.read_text(encoding="utf-8"))
        self.server.send_signal("NotificationClosed", 3, result["id"])
        self.assertEqual(wait_proc_exit(proc), 0)

    def test_server_restart_during_model_posts_summary_on_new_server(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        old_server = self.server
        self.store_records([self.open_record(1, "Old App", "Before restart", "body")])
        proc = self.run_summary(
            {"FAKE_MODEL_SLEEP": "1.0", "FAKE_MODEL_OUT": "new server summary"},
            wait_result=False,
        )
        wait_for(lambda: any(
            entry.get("summary", "").startswith("Summarizing ")
            for entry in old_server.entries()
        ))
        old_server.stop()
        new_server = FakeServer(self.bus, self.root, "server_new")
        self.server = new_server
        self.store_records([
            self.open_record(1, "Old App", "Before restart", "body"),
            self.open_record(2, "New App", "After restart", "body", t=1700000100.0),
        ])
        wait_for(lambda: any(
            entry.get("method") == "Notify"
            and not entry.get("summary", "").startswith("Summarizing ")
            for entry in new_server.entries()
        ))
        entries = [
            entry for entry in new_server.entries()
            if entry.get("method") == "Notify"
        ]
        self.assertEqual(len(entries), 1, entries)
        result = entries[0]
        self.assertEqual(result["summary"], "Summary of 1 notifications")
        self.assertEqual(result["body"], "new server summary")
        self.assertEqual(result["replaces_id"], 0)
        model_input = self.model_stdin.read_text(encoding="utf-8")
        self.assertIn("Old App", model_input)
        self.assertNotIn("After restart", model_input)
        wait_for(self.listening)
        current = json.loads(
            (self.state / "case-os" / "notify-summary.current.json").read_text(encoding="utf-8")
        )
        self.assertEqual(current["id"], result["id"])
        self.assertEqual(current["server"], name_owner(self.conn))
        self.assertEqual(current["bus"], bus_id(self.conn))
        new_server.send_signal("NotificationClosed", 3, result["id"])
        self.assertEqual(wait_proc_exit(proc), 0)

    def test_server_restart_during_model_posts_failure_on_new_server(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        old_server = self.server
        self.store_records([self.open_record(1, "Old App", "Before restart", "body")])
        proc = self.run_summary(
            {"FAKE_MODEL_SLEEP": "1.0", "FAKE_MODEL_EXIT": "3"},
            wait_result=False,
        )
        wait_for(lambda: any(
            entry.get("summary", "").startswith("Summarizing ")
            for entry in old_server.entries()
        ))
        old_server.stop()
        new_server = FakeServer(self.bus, self.root, "server_new")
        self.server = new_server
        self.assertEqual(wait_proc_exit(proc), 1)
        entries = [
            entry for entry in new_server.entries()
            if entry.get("method") == "Notify"
        ]
        self.assertEqual(len(entries), 1, entries)
        failure = entries[0]
        self.assertEqual(failure["summary"], "Notification summary failed")
        self.assertEqual(failure["replaces_id"], 0)
        self.assertIn("status 3", failure["body"])

    def test_new_run_closes_previous_and_server_loss_ends_listener(self):
        self.set_config(f'command = ["{sys.executable}", "{self.model_script}"]\n')
        self.store_records([self.open_record(1, "App", "x", "y")])
        first = self.run_summary({"FAKE_MODEL_OUT": "first"})
        first_id = self.notify_entries()[-1]["id"]
        wait_for(self.listening)
        second = self.run_summary({"FAKE_MODEL_OUT": "second"})
        wait_for(lambda: any(e.get("method") == "CloseNotification"
                             and e.get("id") == first_id
                             for e in self.server.entries()))
        self.assertEqual(wait_proc_exit(first), 0)
        self.assertIsNone(second.poll())
        second_id = self.notify_entries()[-1]["id"]
        self.assertNotEqual(second_id, first_id)
        wait_for(self.listening)
        self.server.stop()
        self.assertEqual(wait_proc_exit(second), 0)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
