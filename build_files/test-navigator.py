#!/usr/bin/env python3
"""Tests for the navigator helper.

    python3 -B build_files/test-navigator.py [LIBEXEC_DIR]

The default LIBEXEC_DIR is system_files/usr/libexec/case-os relative to the repository. A small
MangoWC stand-in answers on a socket in a temporary XDG_RUNTIME_DIR, so the real mango-ipc is used
and the session's compositor never is. Standard library only.
"""

import contextlib
import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
LIB_DIR = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
    else REPO / "system_files/usr/libexec/case-os"
)
NAVIGATOR = LIB_DIR / "navigator"
SHIPPED_LIST = LIB_DIR.parents[1] / "share/case-os/navigator.conf"
SHIPPED_STYLE = LIB_DIR.parents[2] / "etc/xdg/wlr-which-key/config.yaml"
UUID = "11111111-1111-4111-8111-111111111111"
WEB_APPID = f"app.zen_browser.zen.webapp-{UUID}"


def load_navigator():
    loader = importlib.machinery.SourceFileLoader("navigator", str(NAVIGATOR))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("navigator", loader))
    loader.exec_module(module)
    return module


class FakeMango:
    """Enough of MangoWC 0.19.8's IPC: two monitors, tags, minimize, focus order."""

    def __init__(self, runtime, name="mango-1.sock"):
        self.path = Path(runtime) / name
        self.clients = []
        self.focus_order = []
        self.view = {"M1": 1, "M2": 1}
        self.monitor = "M1"
        self.next_id = 1
        self.commands = []
        self.before = {}  # command -> function run once, before the command
        self.silent = False
        self.held = None
        self.refuse_minimize = False
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.path))
        self.server.listen(16)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def open(self, appid, tag=1, monitor="M1", focus=True, minimized=False, **extra):
        client = {
            "id": self.next_id, "appid": appid, "title": "SECRET TITLE", "monitor": monitor,
            "tags": [] if minimized else [tag], "is_minimized": minimized, "is_swallowedby": False,
        } | extra
        self.next_id += 1
        self.clients.insert(0, client)
        if focus and not minimized:
            self.focus(client)
        else:
            self.focus_order.append(client["id"])
        return client["id"]

    def close(self, ident):
        self.clients = [c for c in self.clients if c["id"] != ident]
        self.focus_order = [i for i in self.focus_order if i != ident]

    def get(self, ident):
        return next((c for c in self.clients if c["id"] == ident), None)

    def visible(self, client):
        return not client["is_minimized"] and self.view[client["monitor"]] in client["tags"]

    def focus(self, client):
        self.monitor = client["monitor"]
        self.view[self.monitor] = client["tags"][0]
        if client["id"] in self.focus_order:
            self.focus_order.remove(client["id"])
        self.focus_order.insert(0, client["id"])

    @property
    def focused(self):
        for ident in self.focus_order:
            client = self.get(ident)
            if client and self.visible(client) and client["monitor"] == self.monitor:
                return ident
        return None

    def show(self, client):
        if client["is_minimized"]:
            client.update(is_minimized=False, tags=[self.view[client["monitor"]]])
        self.focus(client)

    def answer(self, command):
        if command == "get all-clients":
            return {"clients": [
                c | {"is_visible": self.visible(c), "is_focused": c["id"] == self.focused}
                for c in self.clients
            ]}
        if command == "get all-monitors":
            return {"monitors": [{"name": m, "active": m == self.monitor} for m in self.view]}
        if command == "dispatch focuslast":
            now = self.focused
            for ident in self.focus_order:
                client = self.get(ident)
                if ident != now and not client["is_minimized"]:
                    self.focus(client)
                    break
            return {"success": True}
        verb, _, ident = command.removeprefix("dispatch ").partition(",client,")
        client = self.get(int(ident)) if ident.isdigit() else None
        if client is None:
            return {"error": "no client found"}
        if verb == "focusid":
            self.show(client)
        elif verb == "minimized" and not self.refuse_minimize:
            client.update(is_minimized=True, tags=[])
        return {"success": True}

    def serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn, contextlib.suppress(OSError):
                command = conn.makefile().readline().strip()
                self.commands.append(command)
                hook = self.before.pop(command, None)
                if hook:
                    hook()
                if self.silent:
                    self.held = conn.dup()
                    continue
                conn.sendall((json.dumps(self.answer(command)) + "\n").encode())

    def stop(self):
        with contextlib.suppress(OSError):
            self.server.shutdown(socket.SHUT_RDWR)
        self.server.close()
        if self.held:
            self.held.close()
        self.thread.join(5)
        self.path.unlink(missing_ok=True)

    @property
    def dispatched(self):
        return [c.removeprefix("dispatch ") for c in self.commands if c.startswith("dispatch ")]


class NavigatorTest(unittest.TestCase):
    def setUp(self):
        # A Unix socket path has to stay under 108 bytes, so not under a long TMPDIR.
        self.tmp = Path(tempfile.mkdtemp(prefix="nav-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        for name in ("run", "home", "bin", "data/applications"):
            (self.tmp / name).mkdir(parents=True)
        env = {
            "HOME": str(self.tmp / "home"),
            "XDG_RUNTIME_DIR": str(self.tmp / "run"),
            "XDG_CONFIG_HOME": str(self.tmp / "config"),
            "XDG_STATE_HOME": str(self.tmp / "state"),
            "XDG_DATA_HOME": str(self.tmp / "data"),
            "XDG_DATA_DIRS": str(self.tmp / "data2"),
            "PATH": f"{self.tmp / 'bin'}:/usr/bin:/bin",
            "OUT": str(self.tmp),
        }
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.conf = self.tmp / "config/case-os/navigator.conf"
        self.log = self.tmp / "state/case-os/navigator.log"

        self.script("notify-send", 'for a; do :; done; printf "%s\\n" "$a" >> "$OUT/notes"')
        self.script("app", 'echo "$*" >> "$OUT/started"; sleep 0.2')
        self.script("webapp", f"""case "$1" in
            list) printf 'TickTick\\tticktick.com\\t{UUID}\\tok\\t-\\n' ;;
            start) echo "webapp start $2" >> "$OUT/started"
                   [ "$2" = TickTick ] || {{ echo "webapp: no web app matches '$2'" >&2; exit 1; }} ;;
            esac""")
        self.nav = load_navigator()
        self.nav.DEFAULT_LIST = str(SHIPPED_LIST)
        self.nav.WHICH_KEY_CONFIG = str(SHIPPED_STYLE)
        self.nav.WEBAPP = str(self.tmp / "bin/webapp")
        self.nav.LAUNCH_CHECK = 0.1
        # /var/lib/flatpak's applications must not decide a test.
        dirs = [str(self.tmp / "data/applications"), str(self.tmp / "data2/applications")]
        self.nav.desktop_dirs = lambda: dirs
        self.mango = FakeMango(self.tmp / "run")
        self.addCleanup(lambda: self.mango.stop())

    def script(self, name, body):
        path = self.tmp / "bin" / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
        return path

    def slots(self, *lines):
        self.conf.parent.mkdir(parents=True, exist_ok=True)
        self.conf.write_text("".join(line + "\n" for line in lines))

    def desktop(self, ident, exec_line="app", folder="data", **keys):
        path = self.tmp / folder / "applications" / f"{ident}.desktop"
        path.parent.mkdir(parents=True, exist_ok=True)
        keys = {"Name": ident, "Exec": exec_line} | keys
        path.write_text("[Desktop Entry]\n" + "".join(f"{k}={v}\n" for k, v in keys.items()))

    def run_nav(self, *args):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()) as out:
            self.code = self.nav.main(["navigator", *map(str, args)])
        return out.getvalue()

    def jump(self, *args):
        self.run_nav("jump", *args)
        return self.log.read_text().splitlines()[-1].split("\t")[2]

    def read(self, name):
        path = self.tmp / name
        return path.read_text().splitlines() if path.exists() else []

    @property
    def notes(self):
        return self.read("notes")

    @property
    def started(self):
        return self.read("started")


class Jump(NavigatorTest):
    def setUp(self):
        super().setUp()
        self.slots("A | app.a | app a", "B | app.b | app b", "C | app.c")

    def test_visible_and_back(self):
        a, b = self.mango.open("app.a"), self.mango.open("app.b")
        self.assertEqual(self.jump(1), "visible")
        self.assertEqual(self.mango.focused, a)
        self.assertEqual(self.jump(1), "back")
        self.assertEqual(self.mango.focused, b)

    def test_other_tag_and_back(self):
        a, b = self.mango.open("app.a", tag=1), self.mango.open("app.b", tag=3)
        self.assertEqual(self.jump(1), "other-tag")
        self.assertEqual((self.mango.focused, self.mango.view["M1"]), (a, 1))
        self.assertEqual(self.jump(1), "back")
        self.assertEqual((self.mango.focused, self.mango.view["M1"]), (b, 3))

    def test_hidden_is_shown_then_hidden_again(self):
        a = self.mango.open("app.a", minimized=True)
        b = self.mango.open("app.b")
        self.assertEqual(self.jump(1), "shown")
        self.assertEqual(self.mango.focused, a)
        self.assertEqual(self.jump(1), "back")
        self.assertTrue(self.mango.get(a)["is_minimized"])
        self.assertEqual(self.mango.focused, b)

    def test_window_shown_by_navigator_hides_after_a_detour(self):
        a = self.mango.open("app.a", minimized=True)
        self.mango.open("app.b")
        self.assertEqual([self.jump(1), self.jump(2), self.jump(1)], ["shown", "visible", "visible"])
        self.assertEqual(self.jump(1), "back")
        self.assertTrue(self.mango.get(a)["is_minimized"])

    def test_hiding_returns_to_the_other_monitor(self):
        self.mango.open("app.a", monitor="M2", minimized=True)
        self.mango.open("app.c", monitor="M2")
        b = self.mango.open("app.b", monitor="M1")
        self.assertEqual(self.jump(1), "shown")
        self.assertEqual(self.mango.monitor, "M2")
        self.assertEqual(self.jump(1), "back")
        self.assertEqual(self.mango.focused, b)

    def test_hide_that_does_nothing_is_reported(self):
        self.mango.open("app.a", minimized=True)
        self.jump(1)
        self.mango.refuse_minimize = True
        self.assertEqual(self.jump(1), "failed")
        self.assertIn("did not hide", self.notes[-1])
        self.mango.refuse_minimize = False
        self.assertEqual(self.jump(1), "back")

    def test_window_never_hidden_by_navigator_is_not_hidden(self):
        a = self.mango.open("app.a")
        self.mango.open("app.b")
        self.jump(1)
        self.jump(1)
        self.assertFalse(self.mango.get(a)["is_minimized"])
        self.assertNotIn(f"minimized,client,{a}", self.mango.dispatched)

    def test_back_without_a_usable_origin_uses_focuslast(self):
        for change in ("closed", "hidden", "none"):
            with self.subTest(change):
                self.mango.clients, self.mango.focus_order = [], []
                a, c, b = (self.mango.open(x) for x in ("app.a", "app.c", "app.b"))
                if change != "none":
                    self.jump(1)
                    self.mango.close(b) if change == "closed" else self.mango.get(b).update(
                        is_minimized=True, tags=[])
                else:
                    self.mango.focus(self.mango.get(a))
                self.assertEqual(self.jump(1), "back")
                self.assertEqual(self.mango.dispatched[-1], "focuslast")
                self.assertEqual(self.mango.focused, b if change == "none" else c)

    def test_panel_origin_wins_over_compositor_focus(self):
        # The pointer may move the compositor's focus while the panel is open.
        a, b, c = (self.mango.open(x) for x in ("app.a", "app.b", "app.c"))
        self.assertEqual(self.jump(1, "--from", b), "visible")
        self.jump(1)
        self.assertEqual(self.mango.focused, b)
        self.mango.focus(self.mango.get(c))
        self.jump(1, "--from", 999)  # gone: the compositor's focus counts
        self.jump(1)
        self.assertEqual(self.mango.focused, c)

    def test_focus_flag_of_a_hidden_window_is_ignored(self):
        clients = [{"id": 1, "is_focused": True, "is_minimized": True}]
        self.assertIsNone(self.nav.focused_client(clients))
        self.assertIsNone(self.nav.focused_client(clients, 1))

    def test_prefers_current_tag_then_visible_then_open_then_hidden(self):
        order = [
            self.mango.open("app.a", tag=1, focus=False),
            self.mango.open("app.a", tag=1, monitor="M2", focus=False),
            self.mango.open("app.a", tag=5, focus=False),
            self.mango.open("app.a", minimized=True),
        ]
        self.mango.clients.reverse()
        b = self.mango.open("app.b", tag=1)
        for ident in order:
            shutil.rmtree(self.tmp / "run/case-os-navigator", ignore_errors=True)
            self.jump(1, "--from", b)
            self.assertEqual(self.mango.focus_order[0], ident)
            self.mango.close(ident)
            self.mango.focus(self.mango.get(b))

    def test_remembers_the_window(self):
        first = self.mango.open("app.a", tag=4)
        self.jump(1)
        self.mango.open("app.a", tag=1)
        self.mango.open("app.b", tag=1)
        self.assertEqual(self.jump(1), "other-tag")
        self.assertEqual(self.mango.focused, first)

    def test_remembered_window_is_checked_against_the_app_id(self):
        a = self.mango.open("app.a")
        self.jump(1)
        self.mango.get(a)["appid"] = "app.other"
        other = self.mango.open("app.a", tag=2)
        self.mango.open("app.b")
        self.jump(1)
        self.assertEqual(self.mango.focused, other)

    def test_swallowed_window_is_not_a_target(self):
        self.mango.open("app.a", is_swallowedby=True)
        self.assertEqual(self.jump(1), "launched")

    def test_two_slots_of_one_app(self):
        self.slots("One | app.a | app 1", "Two | app.a | app 2")
        x = self.mango.open("app.a")
        self.assertEqual(self.jump(1), "back")
        self.assertEqual(self.jump(2), "back")  # its only window
        y = self.mango.open("app.a", focus=False)
        self.assertEqual(self.jump(2), "visible")
        self.assertEqual(self.mango.focused, y)
        self.jump(1)
        self.assertEqual(self.mango.focused, x)

    def test_launch_then_back_to_the_origin(self):
        b = self.mango.open("app.b")
        self.mango.open("app.c", focus=False)
        self.assertEqual(self.jump(1), "launched")
        self.assertEqual(self.started, ["a"])
        self.mango.open("app.a")
        self.assertEqual(self.jump(1), "back")
        self.assertEqual(self.mango.focused, b)

    def test_second_press_does_not_launch_twice(self):
        self.assertEqual([self.jump(1), self.jump(1)], ["launched", "launched"])
        self.assertEqual(self.started, ["a"])
        self.assertIn("still starting", self.notes[-1])
        self.nav.LAUNCH_GRACE = 0
        self.jump(1)
        self.assertEqual(self.started, ["a", "a"])

    def test_simultaneous_presses_launch_once(self):
        processes = [
            subprocess.Popen([NAVIGATOR, "jump", "1"], stderr=subprocess.DEVNULL) for _ in range(4)
        ]
        self.assertEqual([p.wait(20) for p in processes], [0] * 4)
        self.assertEqual(self.started, ["a"])
        self.assertEqual(len(self.log.read_text().splitlines()), 4)

    def test_failed_launch_is_reported_and_can_be_retried(self):
        self.slots("Gone | app.gone | no-such-program-here")
        self.assertEqual([self.jump(1), self.jump(1)], ["failed", "failed"])
        self.assertEqual(self.notes, ["Gone did not start: its command was not found."] * 2)

    def test_no_command(self):
        self.assertEqual(self.jump(3), "failed")
        self.assertIn("no command", self.notes[-1])

    def test_empty_slot(self):
        self.assertEqual(self.jump(7), "failed")
        self.assertEqual(self.notes, ["Slot 7 is empty."])

    def test_launched_app_does_not_hold_the_lock(self):
        self.slots("Long | app.long | sleep 3")
        self.jump(1)
        with self.nav.lock(0) as held:
            self.assertTrue(held)

    def test_window_closes_between_lookup_and_focus(self):
        a = self.mango.open("app.a")
        spare = self.mango.open("app.a", tag=2, focus=False)
        self.mango.open("app.b")
        self.mango.before[f"dispatch focusid,client,{a}"] = lambda: self.mango.close(a)
        self.assertEqual(self.jump(1), "other-tag")
        self.assertEqual(self.mango.focused, spare)
        self.mango.before[f"dispatch focusid,client,{spare}"] = lambda: self.mango.close(spare)
        self.mango.focus(self.mango.clients[0])
        self.assertEqual(self.jump(1), "launched")

    def test_origin_closes_while_going_back(self):
        self.mango.open("app.c")
        b, _ = self.mango.open("app.b"), self.mango.open("app.a", focus=False)
        self.jump(1)
        self.mango.before[f"dispatch focusid,client,{b}"] = lambda: self.mango.close(b)
        self.assertEqual(self.jump(1), "back")
        self.assertEqual(self.mango.dispatched[-1], "focuslast")

    def test_ids_do_not_survive_a_compositor_restart(self):
        self.slots("One | app.a | app 1")
        self.mango.open("app.b")
        self.assertEqual(self.mango.open("app.a"), 2)
        self.jump(1)
        self.mango.stop()
        self.mango = FakeMango(self.tmp / "run", "mango-2.sock")
        wanted = self.mango.open("app.a", tag=1)
        self.assertEqual(self.mango.open("app.a", tag=6, focus=False), 2)
        self.mango.open("app.b", tag=1)
        self.jump(1)
        self.assertEqual(self.mango.focused, wanted)

    def test_no_compositor(self):
        self.mango.stop()
        self.assertEqual(self.jump(1), "failed")
        self.assertIn("does not answer", self.notes[-1])
        self.assertEqual(self.started, [])

    def test_compositor_that_does_not_answer(self):
        self.mango.silent = True
        started = time.monotonic()
        self.assertEqual(self.jump(1), "failed")
        self.assertLess(time.monotonic() - started, 6)
        self.assertEqual(self.started, [])

    def test_busy_lock_gives_up(self):
        self.nav.LOCK_WAIT = 0.05
        self.mango.open("app.a")
        self.nav.make_runtime_dir()
        with open(self.nav.runtime_path("lock"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertEqual(self.jump(1), "failed")
        self.assertEqual(self.mango.dispatched, [])

    def test_damaged_state_is_ignored(self):
        a = self.mango.open("app.a")
        self.mango.open("app.b")
        self.jump(1)
        path = Path(self.nav.runtime_path("state.json"))
        good = json.loads(path.read_text())
        for text in ("{", "[]", "null", json.dumps(good | {"slots": 3}),
                     json.dumps(good | {"slots": {k: {"id": "x"} for k in good["slots"]}})):
            with self.subTest(text):
                path.write_text(text)
                self.jump(1, "--from", 2)
                self.assertEqual(self.mango.focus_order[0], a)

    def test_log_has_no_names_and_stays_small(self):
        self.mango.open("app.a")
        self.jump(1)
        text = self.log.read_text()
        self.assertRegex(text, r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}\t1\tback\n\Z")
        self.log.write_text("old\n" * 30000)
        self.jump(1)
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), self.nav.LOG_KEEP)
        self.assertTrue(lines[-1].endswith("\t1\tback"))

    def test_unwritable_log_does_not_stop_a_jump(self):
        (self.tmp / "state").write_text("a file")
        a = self.mango.open("app.a", focus=False)
        self.run_nav("jump", 1)
        self.assertEqual((self.code, self.mango.focused), (0, a))


class WebApps(NavigatorTest):
    def setUp(self):
        super().setUp()
        self.slots("Tasks | webapp:ticktick", "Nope | webapp:Nope")

    def test_window_is_found_by_the_web_apps_name(self):
        web = self.mango.open(WEB_APPID, minimized=True)
        self.mango.open("app.b")
        self.assertEqual(self.jump(1), "shown")
        self.assertEqual(self.mango.focused, web)
        self.assertEqual(self.jump(1), "back")
        self.assertTrue(self.mango.get(web)["is_minimized"])

    def test_not_running_starts_it_through_webapp(self):
        self.slots("Tasks | webapp:TickTick")
        self.assertEqual(self.jump(1), "launched")
        self.assertEqual(self.started, ["webapp start TickTick"])

    def test_unknown_web_app(self):
        self.assertEqual(self.jump(2), "failed")
        self.assertEqual(self.notes, ["Nope did not start: no web app matches &#39;Nope&#39;."])

    def test_shared_name_is_not_guessed(self):
        self.nav.webapp_rows = lambda: [("Mail", "a", "ok"), ("Mail", "b", "ok")]
        state = self.nav.State("x")
        state.look_up_webapps()
        self.assertEqual(state.webapps["mail"], "")
        self.assertEqual(state.webapps["b"], "app.zen_browser.zen.webapp-b")

    def test_lookup_is_kept_while_the_window_is_open(self):
        self.mango.open(WEB_APPID)
        self.jump(1)
        self.script("webapp", 'echo list >> "$OUT/started"')
        self.jump(1)
        self.assertEqual(self.started, [])


class Lists(NavigatorTest):
    def test_shipped_list(self):
        slots, problems = self.nav.parse_list(SHIPPED_LIST.read_bytes())
        self.assertEqual(problems, [])
        self.assertEqual([(s.name, s.target) for s in slots], [
            ("Terminal (Ghostty)", "com.mitchellh.ghostty"),
            ("Browser (Zen)", "app.zen_browser.zen"),
            ("Editor (Zed)", "dev.zed.Zed"),
            ("TickTick", "webapp:TickTick"),
        ])
        self.assertNotRegex(SHIPPED_LIST.read_text(), r"[0-9a-f]{8}-[0-9a-f]{4}-")

    def test_bad_lines_keep_their_number(self):
        data = (
            b"\xef\xbb\xbf# comment\r\n\r\nA | app.a | x | y || z\r\nnonsense\n | app.n | x\nN | | x\n"
            b"\xff | app.x\nW | webapp: \nZ\x01 | app.z\nLast | app.last"
        )
        slots, problems = self.nav.parse_list(data)
        self.assertEqual((slots[0].name, slots[0].target, slots[0].command), ("A", "app.a", "x | y || z"))
        self.assertEqual([s.number for s in slots if s.error], [2, 3, 4, 5, 6, 7])
        self.assertEqual((slots[7].number, slots[7].name, slots[7].command), (8, "Last", ""))
        self.assertEqual([p.split(":")[0] for p in problems], [f"line {n}" for n in range(4, 10)])

    def test_only_nine(self):
        slots, problems = self.nav.parse_list(b"A | a\n" * 11)
        self.assertEqual(len(slots), 9)
        self.assertEqual([p.split(":")[0] for p in problems], ["line 10", "line 11"])

    def test_bad_line_does_not_break_its_neighbours(self):
        self.slots("A | app.a | app a", "nonsense", "B | app.b | app b")
        b = self.mango.open("app.b", focus=False)
        self.mango.open("app.a")
        self.assertEqual(self.jump(2), "failed")
        self.assertIn("line 2", self.notes[-1])
        self.assertEqual(self.jump(3), "visible")
        self.assertEqual(self.mango.focused, b)

    def test_list_command(self):
        self.slots("A | app.a", "B | app.b", "C | app.c", "bad")
        self.mango.open("app.a", tag=3)
        self.mango.open("app.b", minimized=True)
        rows = ["1\tA\tapp.a\ttag 3", "2\tB\tapp.b\thidden", "3\tC\tapp.c\tnot running"]
        self.assertEqual(self.run_nav("list").splitlines(), rows)
        self.mango.stop()
        self.assertEqual(self.run_nav("list").splitlines()[0], "1\tA\tapp.a\tunknown")

    def test_unreadable_list_is_reported(self):
        self.conf.mkdir(parents=True)
        self.assertEqual(self.jump(1), "failed")
        self.assertIn("Cannot read", self.notes[-1])

    def test_usage(self):
        for args in (["jump"], ["jump", "0"], ["jump", "10"], ["jump", "1", "--from"], ["what"],
                     ["jump", "1", "--from", "x"], ["add", "3"], ["edit", "x"]):
            with self.subTest(args):
                self.run_nav(*args)
                self.assertEqual(self.code, 2)
        self.assertEqual(self.mango.commands, [])


class Add(NavigatorTest):
    def test_first_add_copies_the_defaults(self):
        self.desktop("org.test.App", "app --new %U", Name="Test App")
        window = self.mango.open("org.test.App")
        self.run_nav("add", "--client", window)
        self.assertEqual(self.notes, ["Pinned Test App as slot 5."])
        self.assertEqual(
            self.conf.read_text(), SHIPPED_LIST.read_text() + "Test App | org.test.App | app --new\n"
        )
        self.assertEqual(os.listdir(self.conf.parent), ["navigator.conf"])
        self.run_nav("add")
        self.assertEqual(self.notes[-1], "Already pinned: slot 5, Test App.")
        self.assertEqual(len(self.nav.parse_list(self.conf.read_bytes())[0]), 5)

    def test_second_window_gets_its_own_slot(self):
        self.slots("A | app.a | app")
        self.desktop("app.a", Name="A")
        first, second = self.mango.open("app.a"), self.mango.open("app.a", tag=2)
        self.run_nav("add", "--client", first)
        self.assertEqual(self.notes[-1], "Slot 1, A, is now this window.")
        self.run_nav("add", "--client", second)
        self.assertEqual(self.notes[-1], "Pinned A 2 as slot 2.")
        self.mango.open("app.b")
        self.jump(1)
        self.assertEqual(self.mango.focused, first)
        self.jump(2)
        self.assertEqual(self.mango.focused, second)

    def test_simultaneous_adds_make_one_slot(self):
        self.slots("A | app.a | app")
        self.desktop("org.test.App", Name="App")
        self.mango.open("org.test.App")
        processes = [subprocess.Popen([NAVIGATOR, "add"], stderr=subprocess.DEVNULL) for _ in range(4)]
        self.assertEqual([p.wait(20) for p in processes], [0] * 4)
        self.assertEqual(self.conf.read_text(), "A | app.a | app\nApp | org.test.App | app\n")

    def test_web_app(self):
        self.slots("A | app.a")
        web = self.mango.open(WEB_APPID)
        self.run_nav("add")
        self.assertEqual(self.conf.read_text(), "A | app.a\nTickTick | webapp:TickTick\n")
        self.run_nav("add", "--client", web)
        self.assertIn("Already pinned", self.notes[-1])

    def test_web_app_without_a_launcher(self):
        self.script("webapp", f"printf 'TickTick\\tx\\t{UUID}\\tno launcher\\t-\\n'")
        self.slots("A | app.a")
        self.mango.open(WEB_APPID)
        self.run_nav("add")
        self.assertIn("no launcher", self.notes[-1])
        self.assertEqual(self.conf.read_text(), "A | app.a\n")

    def test_web_app_name_that_needs_the_id(self):
        self.nav.webapp_rows = lambda: [("a|b", UUID, "ok")]
        self.assertEqual(self.nav.derive_slot({"appid": WEB_APPID}), ("a|b", f"webapp:{UUID}", ""))
        self.assertEqual(self.nav.slot_name("a|b", []), "a/b")

    def test_refusals_leave_the_list_alone(self):
        full = [f"S{n} | app.{n}" for n in range(9)]
        self.desktop("org.test.App")
        for lines, appid, text in (
            (full, "org.test.App", "All 9 slots"),
            (["A | app.a"], "org.unknown", "No command that starts org.unknown"),
            (["A | app.a"], "broken", "no app id"),
        ):
            with self.subTest(text):
                self.slots(*lines)
                before = self.conf.read_bytes()
                self.run_nav("add", "--client", self.mango.open(appid))
                self.assertEqual(self.code, 1)
                self.assertIn(text, self.notes[-1])
                self.assertEqual(self.conf.read_bytes(), before)

    def test_closed_window_and_no_window(self):
        self.run_nav("add", "--client", 44)
        self.assertIn("closed", self.notes[-1])
        self.run_nav("add")
        self.assertIn("No window", self.notes[-1])
        self.assertFalse(self.conf.exists())

    def test_keeps_unusual_bytes_the_symlink_and_the_mode(self):
        real = self.tmp / "dotfiles.conf"
        real.write_bytes(b"\xff bad\nA | app.a")
        real.chmod(0o600)
        self.conf.parent.mkdir(parents=True)
        self.conf.symlink_to(real)
        self.desktop("org.test.App", Name="App")
        self.mango.open("org.test.App")
        self.run_nav("add")
        self.assertEqual(real.read_bytes(), b"\xff bad\nA | app.a\nApp | org.test.App | app\n")
        self.assertTrue(self.conf.is_symlink())
        self.assertEqual(real.stat().st_mode & 0o777, 0o600)

    def test_failed_write_keeps_the_old_list(self):
        self.slots("A | app.a")
        self.desktop("org.test.App")
        self.mango.open("org.test.App")
        with mock.patch.object(self.nav.os, "replace", side_effect=OSError(28, "No space left")):
            self.run_nav("add")
        self.assertIn("Cannot write", self.notes[-1])
        self.assertEqual(self.conf.read_text(), "A | app.a\n")
        self.assertEqual(os.listdir(self.conf.parent), ["navigator.conf"])


class DesktopFiles(NavigatorTest):
    def command(self, exec_line, **keys):
        return self.nav.desktop_command({"Exec": exec_line} | keys, "The Name")

    def test_exec(self):
        for raw, wanted in (
            ("app %U", "app"),
            ("app --x=%f --c %c 100%%", "app --x= --c 'The Name' 100%"),
            ('app "two words" "a\\\\$b"', "app 'two words' 'a$b'"),
            ('app "a;b"', "app 'a;b'"),
            ("app run --command=x --file-forwarding org.a @@u %u @@",
             "app run --command=x --file-forwarding org.a"),
            ('app "open', None), ("", None), ("no-such-program-here", None), ('app "a\\nb"', None),
        ):
            with self.subTest(raw):
                self.assertEqual(self.command(raw), wanted)
        self.assertIsNone(self.command("app", Terminal="true"))
        self.assertIsNone(self.command("app", TryExec="no-such-program-here"))

    def test_flatpak_forwarding_is_dropped(self):
        self.script("flatpak", "")
        line = "flatpak run --command=x --file-forwarding org.a @@u %u @@"
        self.assertEqual(self.command(line), "flatpak run --command=x org.a")

    def test_matching(self):
        self.desktop("zz", "app exact-class", StartupWMClass="Foo")
        self.desktop("foo", "app folded-id")
        self.assertEqual(self.nav.find_desktop("Foo")[1], "app exact-class")
        self.assertEqual(self.nav.find_desktop("FOO")[1], "app folded-id")
        self.desktop("Foo", "app exact-id")
        self.assertEqual(self.nav.find_desktop("Foo")[1], "app exact-id")
        self.assertIsNone(self.nav.find_desktop("bar"))

    def test_earlier_directory_wins(self):
        self.desktop("one", "app user")
        self.desktop("one", "app system", folder="data2")
        self.assertEqual(self.nav.find_desktop("one")[1], "app user")
        self.desktop("one", Hidden="true")
        self.assertIsNone(self.nav.find_desktop("one"))

    def test_only_the_main_group_counts(self):
        path = self.tmp / "data/applications/one.desktop"
        path.write_text(
            "# c\n[Desktop Entry]\nName[de]=Eins\nName=One\nExec=app\n[Desktop Action x]\nName=X\nExec=y\n"
        )
        self.assertEqual(self.nav.find_desktop("one"), ("One", "app"))


class Edit(NavigatorTest):
    def setUp(self):
        super().setUp()
        for name in ("ghostty", "zed", "myedit"):
            self.script(name, f'echo "{name} $*" >> "$OUT/started"')

    def test_graphical_editor_gets_the_users_list(self):
        os.environ["EDITOR"] = f"{self.tmp}/bin/zed --wait"
        self.run_nav("edit")
        self.assertEqual(self.started, [f"zed --wait {self.conf}"])
        self.assertEqual(self.conf.read_bytes(), SHIPPED_LIST.read_bytes())

    def test_terminal_editor_gets_a_terminal(self):
        os.environ["EDITOR"] = "myedit -n"
        self.run_nav("edit")
        self.assertEqual(
            self.started,
            [f"ghostty --class=org.case_os.popup --title=Navigator -e myedit -n {self.conf}"],
        )

    def test_fallback(self):
        for value in (None, "", "no-such-editor", "zed 'unclosed"):
            with self.subTest(value):
                (self.tmp / "started").unlink(missing_ok=True)
                os.environ.pop("EDITOR", None)
                if value is not None:
                    os.environ["EDITOR"] = value
                self.run_nav("edit")
                self.assertEqual(self.started, [f"zed --wait {self.conf}"])

    def test_no_editor_at_all(self):
        with mock.patch.object(self.nav, "runnable", return_value=False):
            self.run_nav("edit")
        self.assertEqual(self.code, 1)
        self.assertIn(str(self.conf), self.notes[-1])

    def test_bad_lines_are_named_after_editing(self):
        os.environ["EDITOR"] = "zed"
        self.script("zed", 'printf "A | app.a\\nnonsense\\n" > "$1"')
        self.run_nav("edit")
        self.assertEqual(self.code, 0)
        self.assertIn("line 2: needs name", self.notes[-1])

    def test_lock_is_free_while_editing(self):
        os.environ["EDITOR"] = "zed"
        self.script("zed", 'flock -n "$XDG_RUNTIME_DIR/case-os-navigator/lock" echo free >> "$OUT/started"')
        if not shutil.which("flock"):
            self.skipTest("no flock")
        self.run_nav("edit")
        self.assertEqual(self.started, ["free"])


class Panel(NavigatorTest):
    def setUp(self):
        super().setUp()
        # Stays open until it is killed, with the configuration's path on its command line.
        self.script("wlr-which-key", "").write_text(
            f"#!{sys.executable} -B\nimport os, shutil, sys, time\n"
            "shutil.copy(sys.argv[1], os.environ['OUT'] + '/shown')\n"
            "open(os.environ['OUT'] + '/panels', 'a').write(f'{os.getpid()}\\n')\n"
            "time.sleep(20)\n"
        )

    def rows(self, text):
        rows, row = [], {}
        for line in text.partition("\nmenu:\n")[2].splitlines():
            key, value = line.strip().removeprefix("- ").split(": ", 1)
            row[key] = json.loads(value)
            if key == "cmd":
                rows.append(row)
                row = {}
        return rows

    def config(self, slots=(), states=None, focused=None):
        return self.nav.panel_config(slots, states or {}, focused)

    def wait_for(self, check, what):
        deadline = time.monotonic() + 10
        while not check():
            self.assertLess(time.monotonic(), deadline, what)
            time.sleep(0.01)

    def start_panel(self):
        count = len(self.read("panels"))
        process = subprocess.Popen([NAVIGATOR], stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.wait_for(lambda: len(self.read("panels")) > count, "no panel")
        pid = int(self.read("panels")[-1])
        self.addCleanup(self.kill, pid)
        record = Path(self.nav.runtime_path("panel.lock"))
        self.wait_for(lambda: record.read_text().startswith(f"{pid} "), "no record")
        return process, pid

    @staticmethod
    def kill(pid):
        with contextlib.suppress(OSError):
            if b"panel.yaml" in Path(f"/proc/{pid}/cmdline").read_bytes():
                os.kill(pid, signal.SIGKILL)

    def alive(self, pid):
        try:
            return b"panel.yaml" in Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return False

    def test_rows(self):
        self.slots("A | app.a", "bad", "C | app.c")
        a = self.mango.open("app.a", tag=3)
        process, pid = self.start_panel()
        text = (self.tmp / "shown").read_text()
        rows = self.rows(text)
        self.assertEqual([r["key"] for r in rows], ["1", "2", "3", "a", "e", "w", "/", "space"])
        me = str(NAVIGATOR)
        self.assertEqual(shlex.split(rows[0]["cmd"]), [me, "jump", "1", "--from", str(a)])
        self.assertEqual(shlex.split(rows[1]["cmd"]), [me, "edit"])
        self.assertEqual(shlex.split(rows[3]["cmd"]), [me, "add", "--client", str(a)])
        self.assertEqual(rows[5]["cmd"], f"{LIB_DIR}/launcher windows")
        self.assertEqual(rows[6]["cmd"], f"{LIB_DIR}/keys-picker")
        self.assertEqual(rows[7]["cmd"], f"{LIB_DIR}/launcher")
        plain = ["".join(ET.fromstring(f"<x>{r['desc']}</x>").itertext()) for r in rows]
        self.assertEqual(plain[0], "A · tag 3")
        self.assertIn("Line 2 · needs name", plain[1])
        self.assertEqual(plain[2], "C · not running")
        self.assertTrue(self.alive(pid))

    def test_style_comes_from_the_leader_menu(self):
        style = self.tmp / "style.yaml"
        style.write_text(
            "# note\nfont: \"F 1\"\nseparator: \"<span foreground='#111111'>x</span>\"\n"
            "rows_per_column: 10\nmenu:\n  - key: \"a\"\n    desc: \"<span foreground='#222222'"
            " weight='bold'>G</span>\"\n    submenu:\n      - desc: \"<span foreground='#333333'>T</span>\"\n"
        )
        self.nav.WHICH_KEY_CONFIG = str(style)
        slots, _ = self.nav.parse_list(b"A | a\n")
        text = self.config(slots, {1: "hidden"})
        self.assertTrue(text.startswith('font: "F 1"\n'))
        self.assertIn("foreground='#333333'>A</span> <span foreground='#111111'>· hidden<", text)
        self.assertIn("rows_per_column: 10\n", text)
        slots, _ = self.nav.parse_list(b"A | a\n" * 7)
        self.assertEqual(self.config(slots).count("rows_per_column: 7\n"), 1)
        self.assertNotIn("rows_per_column: 10", self.config(slots))
        self.nav.WHICH_KEY_CONFIG = str(self.tmp / "missing")
        self.assertTrue(self.config(slots).startswith("menu:\n"))

    def test_names_are_escaped_for_markup_and_yaml(self):
        name = "<b>&amp; \"q\" 'x' \\ # : é 🙂 \U000f0000 \u202e\u2028\x7f\x85\ufeff %s $(x) `y` {z}"
        slot = self.nav.Slot(1, 1, name, "app.a")
        text = self.config([slot], {1: "tag 1"})
        for ch in text.replace("\n", ""):
            # What YAML allows unescaped in a double-quoted scalar, less the byte order mark.
            ok = " " <= ch <= "~" or "\xa0" <= ch <= "\ud7ff" or "\ue000" <= ch <= "\ufefe" or ch > "\uffff"
            self.assertTrue(ok, hex(ord(ch)))
        shown = "".join(ET.fromstring(f"<x>{self.rows(text)[0]['desc']}</x>").itertext())
        self.assertEqual(shown, "<b>&amp; \"q\" 'x' \\ # : é 🙂 \U000f0000 %s $(x) `y` {z} · tag 1")
        self.assertNotIn("$(x)", self.rows(text)[0]["cmd"])

    @unittest.skipUnless(os.access("/usr/bin/wlr-which-key", os.X_OK), "wlr-which-key is not installed")
    def test_wlr_which_key_reads_the_configuration(self):
        name = "<b>&\"'\\ # : é 🙂 \U000f0000 \u202e\x85 {z}"
        slots = [self.nav.Slot(n, n, name, "app.a") for n in range(1, 10)]
        path = self.tmp / "real.yaml"
        path.write_text(self.config(slots, {1: "tag 1"}, 3))
        # An unknown first key ends it after the file is read and before it looks for a display.
        result = subprocess.run(
            ["/usr/bin/wlr-which-key", "-k", "z", path], capture_output=True, text=True, timeout=20
        )
        self.assertIn("Key 'z' not found in current menu", result.stderr)
        self.assertNotIn("arkup", result.stderr)

    def test_double_press_opens_one_panel(self):
        first, pid = self.start_panel()
        second = subprocess.run([NAVIGATOR], timeout=10)
        self.assertEqual(second.returncode, 0)
        self.assertEqual(len(self.read("panels")), 1)
        self.assertTrue(self.alive(pid))

    def test_simultaneous_presses_open_one_panel(self):
        processes = [subprocess.Popen([NAVIGATOR]) for _ in range(4)]
        for process in processes:
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
        self.wait_for(lambda: sum(p.poll() is None for p in processes) == 1, "not one left")
        self.wait_for(lambda: self.read("panels"), "no panel")
        self.addCleanup(self.kill, int(self.read("panels")[0]))
        self.assertEqual(len(self.read("panels")), 1)

    def test_later_press_closes_a_panel_that_stayed(self):
        process, pid = self.start_panel()
        self.nav.PANEL_TOGGLE_AGE = 0
        self.run_nav()
        self.assertEqual(process.wait(10), 0)
        self.assertFalse(self.alive(pid))
        self.assertEqual(self.notes, [])
        self.start_panel()  # and the next press opens it again

    def test_panel_left_by_a_killed_navigator_is_replaced(self):
        process, pid = self.start_panel()
        process.kill()
        process.wait()
        self.assertTrue(self.alive(pid))
        _, new = self.start_panel()
        self.assertFalse(self.alive(pid))
        self.assertTrue(self.alive(new))

    def test_stale_record_never_kills_another_process(self):
        other = subprocess.Popen(["sleep", "20"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.nav.close_panel(f"{other.pid} 0.0")
        self.assertIsNone(other.poll())

    def test_opens_without_the_compositors_answer(self):
        self.slots("A | app.a")
        self.mango.stop()
        self.start_panel()
        rows = self.rows((self.tmp / "shown").read_text())
        self.assertEqual(rows[0]["desc"].count("span"), 2)
        self.assertNotIn("--from", rows[0]["cmd"])

    def test_failures_are_reported(self):
        self.script("wlr-which-key", 'echo "Error: broken" >&2; exit 1')
        self.run_nav()
        self.assertEqual(self.code, 1)
        self.assertEqual(self.notes, ["The panel failed: Error: broken"])
        self.nav.WHICH_KEY = "no-such-program-here"
        self.run_nav()
        self.assertIn("Cannot open the panel", self.notes[-1])

    def test_panel_program_does_not_inherit_the_locks(self):
        _, pid = self.start_panel()
        held = [os.readlink(f"/proc/{pid}/fd/{fd}") for fd in os.listdir(f"/proc/{pid}/fd")]
        self.assertEqual([path for path in held if "case-os-navigator" in path], [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
