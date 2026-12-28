#!/usr/bin/env python3
"""Tests for case-os's TickTick quick-add tool and its local mock.

    python3 -B build_files/test-ticktick.py [LIBEXEC_DIR]

The default LIBEXEC_DIR is system_files/usr/libexec/case-os relative to the
repository. Standard library only; network only to 127.0.0.1.
"""

import contextlib
import datetime as dt
import importlib.machinery
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
LIB_DIR = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
    else REPO / "system_files/usr/libexec/case-os"
)
MOCK_PATH = HERE / "ticktick-mock.py"
if not MOCK_PATH.exists():
    MOCK_PATH = REPO / "build_files/ticktick-mock.py"
TICKTICK = LIB_DIR / "ticktick"


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


mod = load_script("case_os_ticktick", TICKTICK)
mockmod = load_script("ticktick_mock", MOCK_PATH)
MockTickTick = mockmod.MockTickTick

NY = ZoneInfo("America/New_York")
BERLIN = ZoneInfo("Europe/Berlin")
NOW16 = dt.datetime(2026, 12, 20, 16, 0, tzinfo=NY)
NOW18 = dt.datetime(2026, 12, 20, 18, 0, tzinfo=NY)


class FixedClock(dt.datetime):
    """datetime whose now() is NOW16's wall time in any zone. The command tests name dates, so they
    must not depend on the day the image is built."""

    @classmethod
    def now(cls, tz=None):
        wall = NOW16.replace(tzinfo=None)
        return cls.combine(wall.date(), wall.time(), tzinfo=tz)




def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def captured():
    out = io.StringIO()
    err = io.StringIO()
    return contextlib.ExitStack(), out, err


class ParserTests(unittest.TestCase):
    def assertDue(self, result, expected, all_day=False):
        self.assertIsNone(result.error)
        self.assertEqual(result.all_day, all_day)
        self.assertEqual(result.due, expected)

    def test_r1_relative_forms(self):
        cases = [
            ("call 20m", dt.datetime(2026, 12, 20, 16, 20, tzinfo=NY)),
            ("call 2h", dt.datetime(2026, 12, 20, 18, 0, tzinfo=NY)),
            ("call 90min", dt.datetime(2026, 12, 20, 17, 30, tzinfo=NY)),
            ("call 1h30m", dt.datetime(2026, 12, 20, 17, 30, tzinfo=NY)),
            ("call in 2 hours", dt.datetime(2026, 12, 20, 18, 0, tzinfo=NY)),
            ("call in 20 min", dt.datetime(2026, 12, 20, 16, 20, tzinfo=NY)),
            ("call in 1 hour", dt.datetime(2026, 12, 20, 17, 0, tzinfo=NY)),
            ("call in 20m", dt.datetime(2026, 12, 20, 16, 20, tzinfo=NY)),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                result = mod.parse(text, NOW16)
                self.assertDue(result, expected)
                self.assertEqual(result.title, "call")
                self.assertTrue(result.matched)
        for bad in ("call 0m", "call 10081m", "call in 0 minutes", "call in 10081m"):
            with self.subTest(bad=bad):
                result = mod.parse(bad, NOW16)
                self.assertIsNotNone(result.error)

    def test_r2_times_and_invalid(self):
        cases = [
            ("call 17:30", dt.datetime(2026, 12, 20, 17, 30, tzinfo=NY)),
            ("call 5pm", dt.datetime(2026, 12, 20, 17, 0, tzinfo=NY)),
            ("call 5:30pm", dt.datetime(2026, 12, 20, 17, 30, tzinfo=NY)),
            ("call 5 pm", dt.datetime(2026, 12, 20, 17, 0, tzinfo=NY)),
            ("call 5:30 pm", dt.datetime(2026, 12, 20, 17, 30, tzinfo=NY)),
            ("call at 6pm", dt.datetime(2026, 12, 20, 18, 0, tzinfo=NY)),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                result = mod.parse(text, NOW16)
                self.assertDue(result, expected)
                self.assertEqual(result.title, "call")
        for token, expected in (
            ("25:00", "not a time: 25:00"),
            ("9:75", "not a time: 9:75"),
            ("13pm", "not a time: 13pm"),
            ("0pm", "not a time: 0pm"),
        ):
            with self.subTest(token=token):
                result = mod.parse(f"call {token}", NOW16)
                self.assertEqual(result.error, expected)
        result = mod.parse("call at 6pm", NOW16)
        self.assertIn("at", result.matched)
        self.assertNotIn("at", result.title.split())
        self.assertEqual(mod.parse("call 12am", NOW16).due,
                         dt.datetime(2026, 12, 21, 0, 0, tzinfo=NY))
        self.assertEqual(mod.parse("call 12pm", NOW16).due,
                         dt.datetime(2026, 12, 21, 12, 0, tzinfo=NY))

    def test_past_time_becomes_tomorrow_with_note(self):
        result = mod.parse("call 17:30", NOW18)
        self.assertDue(result, dt.datetime(2026, 12, 21, 17, 30, tzinfo=NY))
        self.assertEqual(result.note, "17:30 has passed today, so tomorrow")
        result = mod.parse("call 17:30", NOW16)
        self.assertIsNone(result.note)
        self.assertEqual(result.due.date(), dt.date(2026, 12, 20))

    def test_r3_day_words_and_tonight(self):
        self.assertDue(mod.parse("call today", NOW16), dt.date(2026, 12, 20), True)
        self.assertDue(mod.parse("call tomorrow", NOW16), dt.date(2026, 12, 21), True)
        self.assertDue(mod.parse("call tonight", NOW16),
                       dt.datetime(2026, 12, 20, 20, 0, tzinfo=NY))
        self.assertDue(mod.parse("call tonight", NOW18),
                       dt.datetime(2026, 12, 20, 20, 0, tzinfo=NY))
        self.assertDue(mod.parse("call tonight 9:30", NOW16),
                       dt.datetime(2026, 12, 20, 21, 30, tzinfo=NY))
        self.assertDue(mod.parse("call tonight 9:30pm", NOW16),
                       dt.datetime(2026, 12, 20, 21, 30, tzinfo=NY))
        self.assertDue(mod.parse("call tonight 20:00", NOW16),
                       dt.datetime(2026, 12, 20, 20, 0, tzinfo=NY))
        self.assertDue(mod.parse("call today 20:00", NOW16),
                       dt.datetime(2026, 12, 20, 20, 0, tzinfo=NY))
        result = mod.parse("call today 09:00", NOW16)
        self.assertEqual(result.error, "today 09:00 has already passed")

    def test_r4_weekdays(self):
        expected = {
            "mon": dt.date(2026, 12, 21),
            "tue": dt.date(2026, 12, 22),
            "wed": dt.date(2026, 12, 23),
            "thu": dt.date(2026, 12, 24),
            "fri": dt.date(2026, 12, 25),
            "sat": dt.date(2026, 12, 26),
            "sun": dt.date(2026, 12, 27),
        }
        forms = {
            "monday": dt.date(2026, 12, 21), "mon": dt.date(2026, 12, 21),
            "tuesday": dt.date(2026, 12, 22), "tue": dt.date(2026, 12, 22),
            "tues": dt.date(2026, 12, 22),
            "wednesday": dt.date(2026, 12, 23), "wed": dt.date(2026, 12, 23),
            "thursday": dt.date(2026, 12, 24), "thu": dt.date(2026, 12, 24),
            "thur": dt.date(2026, 12, 24), "thurs": dt.date(2026, 12, 24),
            "friday": dt.date(2026, 12, 25), "fri": dt.date(2026, 12, 25),
            "saturday": dt.date(2026, 12, 26), "sat": dt.date(2026, 12, 26),
            "sunday": dt.date(2026, 12, 27), "sun": dt.date(2026, 12, 27),
        }
        for name, date_value in forms.items():
            with self.subTest(name=name):
                result = mod.parse(f"call {name}", NOW16)
                self.assertDue(result, date_value, True)
        # Same weekday as today is strictly next week.
        self.assertDue(mod.parse("call sun", NOW16), dt.date(2026, 12, 27), True)
        result = mod.parse("call on fri", NOW16)
        self.assertDue(result, dt.date(2026, 12, 25), True)
        self.assertEqual(result.title, "call")
        self.assertEqual(result.matched, ["on", "fri"])
        result = mod.parse("call friday 17:30", NOW16)
        self.assertDue(result, dt.datetime(2026, 12, 25, 17, 30, tzinfo=NY))
        result = mod.parse("call next fri", NOW16)
        self.assertEqual(
            result.error,
            '"next fri" could mean Fri 25 Dec or Fri 1 Jan; type "fri" or a date',
        )

    def test_r5_dates(self):
        for form in (
            "24 dec", "24th dec", "dec 24", "december 24", "24 december",
            "2026-12-24",
        ):
            with self.subTest(form=form):
                result = mod.parse(f"call {form}", NOW16)
                self.assertDue(result, dt.date(2026, 12, 24), True)
        for form in ("24 dec 2027", "dec 24 2027", "2027-12-24"):
            with self.subTest(form=form):
                result = mod.parse(f"call {form}", NOW16)
                self.assertDue(result, dt.date(2027, 12, 24), True)
        result = mod.parse("call on 24 dec", NOW16)
        self.assertDue(result, dt.date(2026, 12, 24), True)
        self.assertEqual(result.title, "call")
        self.assertEqual(result.matched[0], "on")
        result = mod.parse("call 5 dec", NOW16)
        self.assertDue(result, dt.date(2027, 12, 5), True)
        for bad in ("31 feb", "2026-13-01", "2026-02-30", "0 dec"):
            with self.subTest(bad=bad):
                self.assertIsNotNone(mod.parse(f"call {bad}", NOW16).error)
        result = mod.parse("call 2020-01-01", NOW16)
        self.assertIn("is in the past", result.error)
        result = mod.parse("call 24 dec 2020", NOW16)
        self.assertIn("is in the past", result.error)
        result = mod.parse("call 12/24", NOW16)
        self.assertEqual(
            result.error,
            '"12/24" is ambiguous; write 24 dec or 2026-12-24',
        )
        for token in ("24/12", "24.12", "24.12.2026", "12/24/26"):
            with self.subTest(token=token):
                result = mod.parse(f"call {token}", NOW16)
                self.assertIn("is ambiguous; write", result.error)

    def test_r6_next_week(self):
        monday = dt.datetime(2026, 12, 21, 10, 0, tzinfo=NY)
        self.assertDue(mod.parse("call next week", monday),
                       dt.date(2026, 12, 28), True)
        self.assertDue(mod.parse("call next week", NOW16),
                       dt.date(2026, 12, 21), True)
        self.assertDue(mod.parse("call next week 10am", monday),
                       dt.datetime(2026, 12, 28, 10, 0, tzinfo=NY))

    def test_conflicts_empty_title_and_trimming(self):
        self.assertEqual(
            mod.parse("call tomorrow fri", NOW16).error,
            "two dates: tomorrow, fri",
        )
        self.assertEqual(
            mod.parse("call 5pm 17:30", NOW16).error,
            "two times: 5pm, 17:30",
        )
        self.assertEqual(
            mod.parse("call 20m tomorrow", NOW16).error,
            '"20m" and "tomorrow" both set the time',
        )
        self.assertEqual(
            mod.parse("call tomorrow 20m", NOW16).error,
            '"20m" and "tomorrow" both set the time',
        )
        for text in ("", "20m", "tomorrow", "at 5pm"):
            with self.subTest(text=text):
                self.assertEqual(
                    mod.parse(text, NOW16).error, "nothing left for the title"
                )
        result = mod.parse("  Call Bank on Fri at 5pm  ", NOW16)
        self.assertEqual(result.title, "Call Bank")
        result = mod.parse("- Call bank, - ", NOW16)
        self.assertEqual(result.title, "Call bank")

    def test_dst_gap_and_display_and_summary(self):
        berlin_now = dt.datetime(2027, 3, 27, 16, 0, tzinfo=BERLIN)
        result = mod.parse("call 28 mar 2027 02:30", berlin_now)
        self.assertEqual(
            result.error,
            "02:30 does not exist on Sun 28 Mar 2027 (clock change)",
        )
        result = mod.parse("call 28 mar 2027", berlin_now)
        self.assertIsNone(result.error)
        self.assertEqual(result.due, dt.date(2027, 3, 28))

        result = mod.parse("call bank 22 dec 17:30", NOW16)
        self.assertEqual(
            mod.format_when(result.due, result.all_day, NOW16),
            "Tue 22 Dec 17:30",
        )
        self.assertEqual(
            mod.summary_text(result, NOW16),
            "call bank · Tue 22 Dec 17:30 · reminder at time",
        )
        result = mod.parse("call bank 24 dec 2027 17:30", NOW16)
        self.assertEqual(
            mod.format_when(result.due, result.all_day, NOW16),
            "Fri 24 Dec 2027 17:30",
        )
        result = mod.parse("call bank 24 dec 2027", NOW16)
        self.assertEqual(
            mod.format_when(result.due, result.all_day, NOW16),
            "Fri 24 Dec 2027",
        )
        self.assertEqual(
            mod.summary_text(result, NOW16),
            "call bank · Fri 24 Dec 2027 · all day, no reminder",
        )
        result = mod.parse("call bank", NOW16)
        self.assertEqual(mod.summary_text(result, NOW16), "call bank · no date")

    def test_payload_formats(self):
        parsed = mod.parse("call bank 24 dec 2027 17:30", NOW16)
        payload = mod.build_payload(parsed, "inbox", "America/New_York")
        self.assertEqual(payload, {
            "title": "call bank",
            "projectId": "inbox",
            "startDate": "2027-12-24T17:30:00-0500",
            "dueDate": "2027-12-24T17:30:00-0500",
            "timeZone": "America/New_York",
            "isAllDay": False,
            "reminders": ["TRIGGER:PT0S"],
        })
        parsed = mod.parse("call bank 24 dec 2027", NOW16)
        payload = mod.build_payload(parsed, "inbox", "America/New_York")
        self.assertEqual(payload, {
            "title": "call bank",
            "projectId": "inbox",
            "startDate": "2027-12-24T00:00:00-0500",
            "dueDate": "2027-12-24T00:00:00-0500",
            "timeZone": "America/New_York",
            "isAllDay": True,
        })
        self.assertNotIn("reminders", payload)
        parsed = mod.parse("call bank", NOW16)
        self.assertEqual(
            mod.build_payload(parsed, "inbox", "America/New_York"),
            {"title": "call bank", "projectId": "inbox"},
        )

    def test_rows_and_clipping(self):
        raw = "call bank 22 dec 17:30"
        parsed = mod.parse(raw, NOW16)
        self.assertEqual(mod.build_rows(parsed, raw, NOW16), [
            'Add "call bank" · Tue 22 Dec 17:30 · reminder at time',
            'Add "call bank 22 dec 17:30" without date',
        ])
        raw = "call bank 24 dec"
        parsed = mod.parse(raw, NOW16)
        self.assertEqual(mod.build_rows(parsed, raw, NOW16), [
            'Add "call bank" · Thu 24 Dec · all day, no reminder',
            'Add "call bank 24 dec" without date',
        ])
        raw = "call bank"
        parsed = mod.parse(raw, NOW16)
        self.assertEqual(mod.build_rows(parsed, raw, NOW16), [
            'Add "call bank" · no date',
        ])
        raw = "call bank next fri"
        parsed = mod.parse(raw, NOW16)
        self.assertEqual(mod.build_rows(parsed, raw, NOW16), [
            'Not added: "next fri" could mean Fri 25 Dec or Fri 1 Jan; '
            'type "fri" or a date',
            'Add "call bank next fri" without date',
        ])
        long_title = "x" * 70
        parsed = mod.parse(long_title, NOW16)
        rows = mod.build_rows(parsed, long_title, NOW16)
        self.assertIn("…", rows[0])
        self.assertLess(len(rows[0]), len(long_title) + 10)
        self.assertEqual(parsed.title, long_title)

    def test_local_zone_from_tz_env(self):
        with mock.patch.dict(os.environ, {"TZ": ":Europe/Berlin"}):
            zone, name = mod.local_zone()
        self.assertEqual(name, "Europe/Berlin")
        self.assertEqual(zone, ZoneInfo("Europe/Berlin"))
        with mock.patch.dict(os.environ, {"TZ": "America/New_York"}):
            zone, name = mod.local_zone()
        self.assertEqual(name, "America/New_York")


class FakeTools:
    def __init__(self):
        self.secrets = {}
        self.notifications = []
        self.menu_calls = []
        self.menu_script = []
        self.popens = []
        self.secret_calls = []
        self.secret_unavailable = False
        self.secret_fail_store = False
        self.open_action = None
        self.open_errors = []

    def run(self, argv, **kwargs):
        argv = list(argv)
        name = os.path.basename(str(argv[0]))
        if name == "secret-tool":
            self.secret_calls.append({"argv": argv, "kwargs": kwargs})
            cmd = argv[1] if len(argv) > 1 else ""
            key = (mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)
            if cmd == "search":
                if self.secret_unavailable:
                    return subprocess_completed(argv, 1, "", "secret-tool: could not connect")
                token = self.secrets.get(key)
                if token:
                    out = (
                        "[/org/freedesktop/secrets/collection/login/1]\n"
                        f"label = {mod.SECRET_LABEL}\n"
                        f"secret = {token}\n"
                    )
                else:
                    out = ""
                return subprocess_completed(argv, 0, out, "")
            if cmd == "store":
                if self.secret_unavailable or self.secret_fail_store:
                    return subprocess_completed(argv, 1, "", "secret-tool: failed")
                token = kwargs.get("input", "")
                self.secrets[key] = token
                return subprocess_completed(argv, 0, "", "")
            if cmd == "lookup":
                if self.secret_unavailable:
                    return subprocess_completed(argv, 1, "", "unavailable")
                token = self.secrets.get(key)
                if token:
                    return subprocess_completed(argv, 0, token, "")
                return subprocess_completed(argv, 1, "", "No matching secret found")
            if cmd == "clear":
                if self.secret_unavailable:
                    return subprocess_completed(argv, 1, "", "unavailable")
                self.secrets.pop(key, None)
                return subprocess_completed(argv, 0, "", "")
        if name == "notify-send":
            self.notifications.append(argv)
            return subprocess_completed(argv, 0, "", "")
        if name in ("menu", "fuzzel") or str(argv[0]).endswith("/menu"):
            call = {
                "argv": argv,
                "input": kwargs.get("input"),
                "stdin": kwargs.get("stdin"),
            }
            self.menu_calls.append(call)
            item = self.menu_script.pop(0) if self.menu_script else 1
            if callable(item):
                item = item(call)
            if isinstance(item, int):
                return subprocess_completed(argv, item, "", "")
            if item is None:
                return subprocess_completed(argv, 1, "", "")
            return subprocess_completed(argv, 0, item, "")
        if name == "timedatectl":
            return subprocess_completed(argv, 0, "UTC\n", "")
        return subprocess_completed(argv, 0, "", "")

    def popen(self, argv, **kwargs):
        argv = list(argv)
        self.popens.append({"argv": argv, "kwargs": kwargs})
        name = os.path.basename(str(argv[0]))
        if name == "xdg-open" and self.open_action and len(argv) > 1:
            url = argv[1]

            def worker():
                try:
                    self.open_action(url)
                except Exception as exc:
                    self.open_errors.append(exc)

            threading.Thread(target=worker, daemon=True).start()
        return DummyPopen(argv)

    def summaries(self):
        result = []
        for argv in self.notifications:
            if "--" in argv:
                index = argv.index("--")
                summary = argv[index + 1] if index + 1 < len(argv) else ""
                body = argv[index + 2] if index + 2 < len(argv) else ""
                result.append((summary, body))
        return result


class DummyPopen:
    def __init__(self, argv):
        self.args = argv
        self.pid = 12345

    def poll(self):
        return 0


def subprocess_completed(argv, rc, stdout, stderr):
    return mod.subprocess.CompletedProcess(argv, rc, stdout, stderr)


class ClientBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.state_home = self.root / "state"
        self.config_home = self.root / "config"
        for path in (self.home, self.state_home, self.config_home):
            path.mkdir(parents=True, exist_ok=True)
        env = {
            "HOME": str(self.home),
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "TZ": "America/New_York",
            "XDG_STATE_HOME": str(self.state_home),
            "XDG_CONFIG_HOME": str(self.config_home),
        }
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        mod._announced_bases.clear()
        self.fake = FakeTools()
        clock = mock.patch.object(mod._dt, "datetime", FixedClock)
        clock.start()
        self.addCleanup(clock.stop)
        self.run_patch = mock.patch.object(
            mod.subprocess, "run", side_effect=self.fake.run
        )
        self.run_mock = self.run_patch.start()
        self.addCleanup(self.run_patch.stop)
        popen_patch = mock.patch.object(mod.subprocess, "Popen", side_effect=self.fake.popen)
        popen_patch.start()
        self.addCleanup(popen_patch.stop)
        self.mock = None
        self.base = None
        self.open_final_status = None
        self.open_final_body = None

    def start_mock(self):
        self.mock = MockTickTick()
        self.base = self.mock.start()
        self.addCleanup(self.mock.stop)
        os.environ["CASE_OS_TICKTICK_API_BASE"] = self.base
        return self.base

    def sign_in(self, token="test-access-token"):
        if self.mock is None:
            self.start_mock()
        self.mock.tokens.add(token)
        self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)] = token
        return token

    def mock_post(self, path):
        req = urllib.request.Request(self.base + path, data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read()

    def write_config(self, text, mode=0o600):
        path = mod.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def run_main(self, *args):
        return mod.main(["ticktick"] + list(args))

    def run_capture(self, func, *args, **kwargs):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = func(*args, **kwargs)
        return result, out.getvalue(), err.getvalue()

    def oauth_login_flow(self, open_action=None, redirect_uri=None):
        if self.mock is None:
            self.start_mock()
        os.environ["TICKTICK_CLIENT_ID"] = "test-client"
        os.environ["TICKTICK_CLIENT_SECRET"] = "test-secret"
        if redirect_uri is None:
            redirect_uri = f"http://127.0.0.1:{free_port()}/callback"

        def default_open(url):
            with urllib.request.urlopen(url, timeout=10) as response:
                self.open_final_status = response.status
                self.open_final_body = response.read().decode("utf-8")

        self.fake.open_action = open_action or default_open
        result = mod.oauth_login(redirect_uri=redirect_uri)
        return result, redirect_uri

    def write_queue_raw(self, entries, corrupt=()):
        mod.ensure_state_dir()
        lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
        lines.extend(corrupt)
        path = mod.queue_path()
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        path.chmod(0o600)
        return path

    def make_entry(self, title="call bank", due="2027-12-24T17:30:00-0500",
                   queued_at=None, maybe_sent=False, reason="offline"):
        task = {"title": title, "projectId": "inbox"}
        if due is not None:
            task.update({
                "startDate": due, "dueDate": due,
                "timeZone": "America/New_York", "isAllDay": False,
                "reminders": ["TRIGGER:PT0S"],
            })
        return {
            "v": 1,
            "id": "a" * 32,
            "queued_at": queued_at or mod._entry_iso_now(),
            "text": title,
            "summary": f"{title} · no date" if due is None else title,
            "task": task,
            "reason": reason,
            "maybe_sent": maybe_sent,
            "attempts": 0,
            "last_error": "offline",
        }


class LoginTests(ClientBase):
    def test_oauth_login_end_to_end_and_no_secrets_in_files(self):
        self.start_mock()
        (rc, redirect_uri), out, err = self.run_capture(self.oauth_login_flow)
        self.assertEqual(rc, 0)
        self.assertEqual(self.open_final_status, 200)
        self.assertIn("Signed in to TickTick. You can close this tab.",
                      self.open_final_body)
        token = self.fake.secrets.get((mod.SECRET_SERVICE, mod.SECRET_ACCOUNT))
        self.assertTrue(token)
        self.assertIn(token, self.mock.tokens)
        self.assertIn(("Signed in to TickTick", ""), self.fake.summaries())
        self.assertIn("If no browser opened, open: ", err)
        self.assertIn("Signed in to TickTick", out)
        open_url = next(
            call["argv"][1] for call in self.fake.popens
            if os.path.basename(call["argv"][0]) == "xdg-open"
        )
        parsed_url = urllib.parse.urlsplit(open_url)
        query = urllib.parse.parse_qs(parsed_url.query)
        self.assertEqual(parsed_url.path, "/oauth/authorize")
        self.assertEqual(query["scope"], ["tasks:write tasks:read"])
        self.assertEqual(query["client_id"], ["test-client"])
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["redirect_uri"], [redirect_uri])
        self.assertTrue(query["state"][0])
        self.assertNotIn("test-secret", open_url)
        self.assertNotIn(token, open_url)

        meta = json.loads(mod.metadata_path().read_text(encoding="utf-8"))
        self.assertEqual(meta["kind"], "oauth")
        self.assertIn("signed_in_at", meta)
        self.assertIn("expires_at", meta)
        self.assertEqual(meta["scope"], "tasks:write tasks:read")
        self.assertEqual(mod.metadata_path().stat().st_mode & 0o777, 0o600)
        self.assertEqual(mod.metadata_path().parent.stat().st_mode & 0o777, 0o700)

        store_calls = [call for call in self.fake.secret_calls
                       if len(call["argv"]) > 1 and call["argv"][1] == "store"]
        self.assertEqual(len(store_calls), 1)
        self.assertNotIn(token, " ".join(store_calls[0]["argv"]))
        self.assertEqual(store_calls[0]["kwargs"].get("input"), token)
        self.assertIn("--label=case-os TickTick sign-in", store_calls[0]["argv"])
        self.assertIn("service", store_calls[0]["argv"])
        self.assertIn("case-os-ticktick", store_calls[0]["argv"])

        for path in self.root.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                self.assertNotIn(token.encode(), data, path)
                self.assertNotIn(b"test-secret", data, path)
        for call in self.fake.popens:
            self.assertNotIn(token, " ".join(call["argv"]))
        for argv in self.fake.notifications:
            self.assertNotIn(token, " ".join(argv))

    def test_oauth_state_mismatch_rejected_and_nothing_stored(self):
        self.start_mock()

        def bad_open(url):
            parts = urllib.parse.urlsplit(url)
            query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
            query["state"] = ["wrong-state"]
            new_url = urllib.parse.urlunsplit((
                parts.scheme, parts.netloc, parts.path,
                urllib.parse.urlencode(query, doseq=True), parts.fragment,
            ))
            try:
                urllib.request.urlopen(new_url, timeout=5)
            except urllib.error.HTTPError as exc:
                self.open_final_status = exc.code

        with self.assertRaises(mod.TickTickError) as caught:
            self.oauth_login_flow(open_action=bad_open)
        self.assertIn("state", str(caught.exception).lower())
        deadline = time.time() + 2
        while self.open_final_status is None and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.open_final_status, 400)
        self.assertEqual(self.fake.secrets, {})
        self.assertFalse(mod.metadata_path().exists())
        self.assertEqual(self.mock.tokens, set())

    def test_login_missing_credentials_message(self):
        rc, out, err = self.run_capture(self.run_main, "login")
        self.assertEqual(rc, 1)
        self.assertEqual(
            err,
            "ticktick: missing TickTick client credentials: set "
            "TICKTICK_CLIENT_ID and TICKTICK_CLIENT_SECRET (for example with "
            "`with-secrets case-os ticktick login`) or put client_id and "
            f"client_secret in {mod.config_path()} at mode 0600\n",
        )

    def test_login_token_verified_and_stored(self):
        self.start_mock()
        # Obtain a valid token from the mock's OAuth endpoint.
        with contextlib.redirect_stdout(io.StringIO()):
            rc, _redirect = self.oauth_login_flow()
        self.assertEqual(rc, 0)
        token = self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)]
        rc, _out, _err = self.run_capture(self.run_main, "logout")
        self.assertEqual(rc, 0)
        self.assertNotIn((mod.SECRET_SERVICE, mod.SECRET_ACCOUNT),
                         self.fake.secrets)
        self.assertFalse(mod.metadata_path().exists())
        os.environ["TICKTICK_TOKEN"] = token
        rc, out, err = self.run_capture(self.run_main, "login", "--token")
        self.assertEqual(rc, 0)
        self.assertEqual(
            self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)], token
        )
        meta = json.loads(mod.metadata_path().read_text(encoding="utf-8"))
        self.assertEqual(meta["kind"], "personal")
        self.assertNotIn("expires_at", meta)
        project_calls = [
            r for r in self.mock.requests
            if r["path"] == "/open/v1/project" and r["method"] == "GET"
        ]
        self.assertTrue(project_calls)
        self.assertEqual(project_calls[-1]["headers"].get("Authorization"),
                         f"Bearer {token}")
        self.assertIn(("Signed in to TickTick", ""), self.fake.summaries())

        # A refused token stores nothing.
        os.environ["TICKTICK_TOKEN"] = "wrong-token"
        self.fake.secrets.clear()
        mod.metadata_path().unlink(missing_ok=True)
        rc, out, err = self.run_capture(self.run_main, "login", "--token")
        self.assertEqual(rc, 1)
        self.assertIn("401", err)
        self.assertEqual(self.fake.secrets, {})
        self.assertFalse(mod.metadata_path().exists())

    def test_login_token_from_stdin_and_busy_port(self):
        self.start_mock()
        with contextlib.redirect_stdout(io.StringIO()):
            rc, _redirect = self.oauth_login_flow()
        token = self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)]
        self.fake.secrets.clear()
        mod.metadata_path().unlink(missing_ok=True)
        with mock.patch.object(mod.sys, "stdin", io.StringIO(token + "\n")):
            rc, out, err = self.run_capture(self.run_main, "login", "--token")
        self.assertEqual(rc, 0)
        self.assertEqual(
            self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)], token
        )
        # Busy port is a clear error and stores nothing.
        self.fake.secrets.clear()
        os.environ["TICKTICK_CLIENT_ID"] = "test-client"
        os.environ["TICKTICK_CLIENT_SECRET"] = "test-secret"
        os.environ.pop("CASE_OS_TICKTICK_API_BASE", None)
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]
        self.addCleanup(sock.close)
        redirect_uri = f"http://127.0.0.1:{port}/callback"
        with self.assertRaises(mod.TickTickError) as caught:
            mod.oauth_login(redirect_uri=redirect_uri)
        self.assertIn("cannot listen", str(caught.exception))
        self.assertEqual(self.fake.secrets, {})

    def test_logout_message_and_metadata_removed(self):
        self.start_mock()
        self.sign_in()
        mod.write_metadata("oauth", expires_in=60)
        rc, out, err = self.run_capture(self.run_main, "logout")
        self.assertEqual(rc, 0)
        self.assertIn("Signed out", out)
        self.assertIn("TickTick's own account settings", out)
        self.assertEqual(self.fake.secrets, {})
        self.assertFalse(mod.metadata_path().exists())


class AddTests(ClientBase):
    def test_add_success_payload_and_notification(self):
        self.start_mock()
        self.sign_in()
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        self.assertEqual(rc, 0, err)
        expected = {
            "title": "call bank",
            "projectId": "inbox",
            "startDate": "2027-12-24T17:30:00-0500",
            "dueDate": "2027-12-24T17:30:00-0500",
            "timeZone": "America/New_York",
            "isAllDay": False,
            "reminders": ["TRIGGER:PT0S"],
        }
        self.assertEqual(len(self.mock.tasks), 1)
        self.assertEqual(self.mock.tasks[0]["title"], expected["title"])
        for key, value in expected.items():
            self.assertEqual(self.mock.tasks[0][key], value)
        self.assertRegex(self.mock.tasks[0]["id"], r"^[0-9a-f]{24}$")
        self.assertEqual(self.mock.tasks[0]["status"], 0)
        self.assertIn(
            'Add "call bank" · Fri 24 Dec 2027 17:30 · reminder at time',
            out,
        )
        self.assertIn((
            "Added to TickTick",
            "call bank · Fri 24 Dec 2027 17:30 · reminder at time",
        ), self.fake.summaries())
        create_req = [
            r for r in self.mock.requests
            if r["path"] == "/open/v1/task" and r["method"] == "POST"
        ][-1]
        self.assertEqual(create_req["headers"].get("Content-Type"), "application/json")
        self.assertEqual(create_req["headers"].get("User-Agent"), "case-os-ticktick")

    def test_add_all_day_and_no_date_payloads(self):
        self.start_mock()
        self.sign_in()
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes", "call", "bank", "24", "dec", "2027"
        )
        self.assertEqual(rc, 0, err)
        task = self.mock.tasks[-1]
        self.assertEqual(task["dueDate"], "2027-12-24T00:00:00-0500")
        self.assertEqual(task["startDate"], "2027-12-24T00:00:00-0500")
        self.assertIs(task["isAllDay"], True)
        self.assertNotIn("reminders", task)
        self.assertIn((
            "Added to TickTick",
            "call bank · Fri 24 Dec 2027 · all day, no reminder",
        ), self.fake.summaries())

        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes", "--no-date", "call", "bank", "now"
        )
        self.assertEqual(rc, 0, err)
        task = self.mock.tasks[-1]
        self.assertEqual(task["title"], "call bank now")
        self.assertEqual(task["projectId"], "inbox")
        for key in ("dueDate", "startDate", "timeZone", "isAllDay", "reminders"):
            self.assertNotIn(key, task)
        self.assertIn(("Added to TickTick", "call bank now · no date"),
                      self.fake.summaries())

    def test_add_401_queues_with_auth_and_one_sign_in_notification(self):
        self.start_mock()
        self.sign_in()
        self.mock_post("/_mock/expire")
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes", "call", "bank", "24", "dec", "2027"
        )
        self.assertEqual(rc, 3)
        entries = mod.queue_snapshot()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["reason"], "auth")
        self.assertEqual(entry["v"], 1)
        self.assertEqual(entry["task"]["title"], "call bank")
        self.assertEqual(len(entry["id"]), 32)
        sign_in_notifications = [
            item for item in self.fake.summaries()
            if item[0] == "TickTick: sign in again"
        ]
        self.assertEqual(len(sign_in_notifications), 1)
        self.assertEqual(
            sign_in_notifications[0][1],
            'Kept "call bank"; it is added after case-os ticktick login',
        )
        self.assertEqual(self.mock.tasks, [])
        self.assertEqual(mod.queue_path().stat().st_mode & 0o777, 0o600)

    def test_add_offline_queues_then_replay_after_restart(self):
        self.start_mock()
        self.sign_in()
        self.mock.stop()
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes", "call", "bank", "24", "dec", "2027",
            "17:30", "in", "1", "hour",
        )
        # The text is ambiguous (absolute date and R1), so use a clean task.
        self.assertEqual(rc, 1)
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        self.assertEqual(rc, 3)
        entries = mod.queue_snapshot()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["reason"], "offline")
        self.assertIs(entries[0]["maybe_sent"], False)
        self.assertEqual(
            entries[0]["task"]["dueDate"], "2027-12-24T17:30:00-0500"
        )
        queued_notifications = [
            item for item in self.fake.summaries()
            if item[0] == "TickTick: queued"
        ]
        self.assertTrue(queued_notifications)
        self.assertEqual(
            queued_notifications[-1][1],
            "call bank · Fri 24 Dec 2027 17:30 · reminder at time — "
            "retrying every 5 minutes and on the next add",
        )
        self.mock.start()
        self.assertEqual(self.mock.tasks, [])
        rc, out, err = self.run_capture(self.run_main, "retry")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.mock.tasks), 1)
        self.assertFalse(mod.queue_path().exists())
        self.assertIn("TickTick: 1 queued task(s) added",
                      [item[0] for item in self.fake.summaries()])
        # Retry again does not resend.
        rc, out, err = self.run_capture(self.run_main, "retry", "--quiet")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.mock.tasks), 1)

    def test_replay_search_dedup_and_format_parsing(self):
        self.start_mock()
        token = self.sign_in()
        due = "2027-12-24T17:30:00-0500"
        self.mock.tasks.append({
            "id": "b" * 24,
            "title": "call bank",
            "projectId": "inbox",
            "dueDate": "2027-12-24T17:30:00.000-0500",
            "startDate": "2027-12-24T17:30:00.000-0500",
            "timeZone": "America/New_York",
            "isAllDay": False,
            "status": 0,
        })
        entry = self.make_entry(title="call bank", due=due)
        self.write_queue_raw([entry])
        rc, out, err = self.run_capture(self.run_main, "retry")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.mock.tasks), 1)
        self.assertFalse(mod.queue_path().exists())
        self.assertIn("already in TickTick", out)
        self.assertNotIn("TickTick: 1 queued task(s) added",
                         [item[0] for item in self.fake.summaries()])
        search_requests = [
            r for r in self.mock.requests
            if r["path"] == "/open/v1/task/search"
        ]
        self.assertTrue(search_requests)
        body = json.loads(search_requests[-1]["body"])
        self.assertEqual(body["status"], [0, 2])
        self.assertEqual(body["keywords"], "call bank")
        create_requests = [
            r for r in self.mock.requests
            if r["path"] == "/open/v1/task" and r["method"] == "POST"
        ]
        self.assertEqual(create_requests, [])

    def test_replay_after_connection_dropped_does_not_duplicate(self):
        self.start_mock()
        self.sign_in()
        self.mock_post("/_mock/fail?status=0&count=1")
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        # add queued it (maybe_sent true) and its immediate replay sent it once.
        self.assertEqual(rc, 3)
        self.assertEqual(len(self.mock.tasks), 1)
        rc, out, err = self.run_capture(self.run_main, "retry", "--quiet")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.mock.tasks), 1)

    def test_replay_maybe_sent_search_failure_keeps_entry(self):
        self.start_mock()
        self.sign_in()
        entry = self.make_entry(maybe_sent=True)
        self.write_queue_raw([entry])
        self.mock.stop()
        rc, out, err = self.run_capture(self.run_main, "retry", "--quiet")
        self.assertEqual(rc, 0)
        entries = mod.queue_snapshot()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["attempts"], 0)
        self.assertIs(entries[0]["maybe_sent"], True)

    def test_enqueue_dedup(self):
        self.start_mock()
        self.sign_in()
        self.mock.stop()
        rc1, _out1, _err1 = self.run_capture(
            self.run_main, "add", "--yes",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        rc2, _out2, _err2 = self.run_capture(
            self.run_main, "add", "--yes",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        self.assertEqual(rc1, 3)
        self.assertEqual(rc2, 3)
        self.assertEqual(len(mod.queue_snapshot()), 1)
        self.assertIn("TickTick: already queued",
                      [item[0] for item in self.fake.summaries()])

    def test_add_refused_4xx_not_queued(self):
        self.start_mock()
        self.sign_in()
        self.mock_post("/_mock/fail?status=400&count=1")
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        self.assertEqual(rc, 1)
        self.assertEqual(mod.queue_snapshot(), [])
        refused = [
            item for item in self.fake.summaries()
            if item[0] == "TickTick refused the task (HTTP 400)"
        ]
        self.assertTrue(refused)
        self.assertEqual(refused[-1][1], "call bank 24 dec 2027 17:30")
        self.assertIn("--urgency=critical", self.fake.notifications[-1])

    def test_add_dry_run_and_non_tty_without_yes(self):
        self.start_mock()
        rc, out, err = self.run_capture(
            self.run_main, "add", "--dry-run",
            "call", "bank", "24", "dec", "2027", "17:30",
        )
        self.assertEqual(rc, 0, err)
        lines = out.strip().splitlines()
        self.assertIn('Add "call bank" · Fri 24 Dec 2027 17:30 · reminder at time',
                      lines[0])
        payload = json.loads(lines[-1])
        self.assertEqual(payload["title"], "call bank")
        self.assertEqual(payload["dueDate"], "2027-12-24T17:30:00-0500")
        self.assertEqual(self.mock.tasks, [])

        with mock.patch.object(mod.os, "isatty", return_value=False):
            rc, out, err = self.run_capture(
                self.run_main, "add", "call", "bank"
            )
        self.assertEqual(rc, 2)
        self.assertIn("--yes", err)
        self.assertEqual(self.mock.tasks, [])
        self.assertFalse(mod.queue_path().exists())

    def test_parse_error_cli_exit_and_no_date_override(self):
        self.start_mock()
        self.sign_in()
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes", "call", "bank", "25:00"
        )
        self.assertEqual(rc, 1)
        self.assertIn("not a time: 25:00", err)
        rc, out, err = self.run_capture(
            self.run_main, "add", "--yes", "--no-date", "call", "bank", "25:00"
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.mock.tasks[-1]["title"], "call bank 25:00")
        self.assertNotIn("dueDate", self.mock.tasks[-1])

    def test_corrupt_queue_lines_kept_verbatim(self):
        self.start_mock()
        self.sign_in()
        entry = self.make_entry()
        self.write_queue_raw([entry], corrupt=["not json", '{"v": 1 broken'])
        rc, out, err = self.run_capture(self.run_main, "retry")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.mock.tasks), 1)
        self.assertIn("corrupt queue line", err)
        raw = mod.queue_path().read_text(encoding="utf-8")
        self.assertEqual(raw.splitlines(), ["not json", '{"v": 1 broken'])


class ConfigAndStatusTests(ClientBase):
    def test_config_mode_0600_and_warnings(self):
        path = self.write_config(
            "# comment\nproject = work\nclient_id = file-id\n"
            "client_secret = file-secret\nunknown = value\n",
            mode=0o644,
        )
        text = path.read_text(encoding="utf-8")
        self.assertIn("project = work", text)
        rc, out, err = self.run_capture(mod.load_config)
        self.assertIn(
            f"ticktick: {path} must be mode 0600 (chmod 600 {path}); ignoring it",
            err,
        )
        cfg = mod.load_config()
        self.assertEqual(mod.resolve_project(cfg), "inbox")
        client_id, secret, source = mod.resolve_credentials(cfg)
        self.assertEqual(source, "missing")
        self.assertEqual((client_id, secret), ("", ""))

        path.chmod(0o600)
        rc, out, err = self.run_capture(mod.load_config)
        self.assertIn("unknown key 'unknown'", err)
        cfg = mod.load_config()
        self.assertEqual(mod.resolve_project(cfg), "work")
        self.assertEqual(mod.resolve_credentials(cfg),
                         ("file-id", "file-secret", "config file"))

        os.environ["TICKTICK_CLIENT_ID"] = "env-id"
        os.environ["TICKTICK_CLIENT_SECRET"] = "env-secret"
        self.assertEqual(mod.resolve_credentials(cfg),
                         ("env-id", "env-secret", "env"))
        os.environ.pop("TICKTICK_CLIENT_SECRET")
        self.assertEqual(mod.resolve_credentials(cfg),
                         ("env-id", "file-secret", "env + config file"))

    def test_redirect_uri_validation(self):
        cfg = {"redirect_uri": "https://example.com/callback"}
        with self.assertRaises(mod.TickTickError):
            mod.resolve_redirect_uri(cfg)
        cfg = {"redirect_uri": "http://localhost:1234/cb"}
        self.assertEqual(mod.resolve_redirect_uri(cfg),
                         ("http://localhost:1234/cb", 1234, "/cb"))
        self.assertEqual(
            mod.resolve_redirect_uri({}),
            (mod.DEFAULT_REDIRECT_URI, 38491, "/callback"),
        )

    def test_status_doctor_signed_out_in_and_queue_ages(self):
        rc, out, err = self.run_capture(self.run_main, "status", "--doctor")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip().splitlines(), [
            "INFO\tTickTick: not signed in (case-os ticktick login)",
            "OK\tTickTick: queue empty",
        ])
        self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)] = "tok"
        rc, out, err = self.run_capture(self.run_main, "status", "--doctor")
        self.assertEqual(out.strip().splitlines()[0], "OK\tTickTick: signed in")
        search_calls = [call for call in self.fake.secret_calls
                        if call["argv"][1] == "search"]
        self.assertTrue(search_calls)
        self.assertNotIn("--unlock", search_calls[-1]["argv"])
        self.assertEqual(
            search_calls[-1]["argv"],
            ["secret-tool", "search", "service", "case-os-ticktick",
             "account", "default"],
        )
        self.assertEqual(search_calls[-1]["kwargs"].get("stdin"),
                         mod.subprocess.DEVNULL)

        now = dt.datetime.now().astimezone()
        recent = (now - dt.timedelta(seconds=5 * 60 + 20)).isoformat(timespec="seconds")
        entry = self.make_entry(queued_at=recent)
        self.write_queue_raw([entry])
        rc, out, err = self.run_capture(self.run_main, "status", "--doctor")
        lines = out.strip().splitlines()
        self.assertEqual(lines[1].split("\t")[0], "INFO")
        self.assertIn("TickTick: 1 task(s) queued, oldest 5m", lines[1])
        self.assertNotIn("case-os ticktick retry", lines[1])

        old = (now - dt.timedelta(hours=2, seconds=5 * 60 + 20)).isoformat(
            timespec="seconds"
        )
        entry = self.make_entry(queued_at=old)
        self.write_queue_raw([entry])
        rc, out, err = self.run_capture(self.run_main, "status", "--doctor")
        lines = out.strip().splitlines()
        self.assertEqual(lines[1].split("\t")[0], "WARN")
        self.assertIn("TickTick: 1 task(s) queued, oldest 2h5m", lines[1])
        self.assertTrue(lines[1].endswith(" (case-os ticktick retry)"))

        self.fake.secret_unavailable = True
        rc, out, err = self.run_capture(self.run_main, "status", "--doctor")
        self.assertIn(
            "INFO\tTickTick: sign-in state unknown (Secret Service unavailable)",
            out,
        )

    def test_status_human_never_prints_secrets(self):
        path = self.write_config(
            "client_id = file-id\nclient_secret = file-secret\nproject = work\n"
        )
        self.fake.secrets[(mod.SECRET_SERVICE, mod.SECRET_ACCOUNT)] = "super-secret-token"
        rc, out, err = self.run_capture(self.run_main, "status")
        self.assertEqual(rc, 0)
        self.assertIn("signed in: yes", out)
        self.assertIn("project: work", out)
        self.assertIn("credentials: config file", out)
        self.assertIn("redirect URI: http://127.0.0.1:38491/callback", out)
        combined = out + err
        self.assertNotIn("super-secret-token", combined)
        self.assertNotIn("file-secret", combined)
        self.assertNotIn("file-id", combined)

    def test_test_api_base_validation_and_announce_once(self):
        self.start_mock()
        rc, out, err = self.run_capture(mod.resolve_bases)
        self.assertEqual(rc, (self.base, self.base))
        self.assertEqual(err.count(f"ticktick: using test API base {self.base}"), 1)
        mod.resolve_bases()
        os.environ["CASE_OS_TICKTICK_API_BASE"] = "http://example.com:9999"
        with self.assertRaises(mod.TickTickError):
            mod.resolve_bases()
        rc, out, err = self.run_capture(self.run_main, "status")
        self.assertEqual(rc, 1)
        self.assertIn("CASE_OS_TICKTICK_API_BASE", err)

    def test_status_metadata_and_queue_shape(self):
        self.start_mock()
        self.sign_in()
        mod.write_metadata("personal")
        rc, out, err = self.run_capture(self.run_main, "status")
        self.assertIn("kind: personal", out)
        self.assertIn("signed in at:", out)
        self.assertNotIn("expires at:", out)
        self.assertIn("queue: 0 task(s)", out)


class SecretStateTests(ClientBase):
    def search_result(self, stdout="", stderr="", returncode=0, exc=None):
        calls = []
        out = io.StringIO()
        err = io.StringIO()

        def fake_run(argv, **kwargs):
            calls.append({"argv": list(argv), "kwargs": kwargs})
            if exc is not None:
                raise exc
            return subprocess_completed(argv, returncode, stdout, stderr)

        with mock.patch.object(mod.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            state = mod.secret_state()
        return state, calls, out.getvalue(), err.getvalue()

    def assert_search_call(self, calls):
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0]["argv"],
            ["secret-tool", "search", "service", mod.SECRET_SERVICE,
             "account", mod.SECRET_ACCOUNT],
        )
        self.assertNotIn("--unlock", calls[0]["argv"])
        self.assertEqual(calls[0]["kwargs"].get("stdin"), mod.subprocess.DEVNULL)
        self.assertEqual(calls[0]["kwargs"].get("timeout"), 3)

    def test_no_path_header_with_label_is_signed_in(self):
        state, calls, out, err = self.search_result(
            stdout="[no path]\nlabel = case-os TickTick sign-in\nsecret = tok\n"
        )
        self.assertEqual(state, "signed-in")
        self.assert_search_call(calls)
        self.assertEqual(out, "")
        self.assertEqual(err, "")
        self.assertNotIn("tok", out + err)

    def test_path_header_is_signed_in(self):
        state, calls, out, err = self.search_result(
            stdout="[/org/freedesktop/secrets/collection/login/1]\n"
        )
        self.assertEqual(state, "signed-in")
        self.assert_search_call(calls)
        self.assertEqual(out + err, "")

    def test_each_signed_in_marker_is_enough(self):
        for line in (
            "label = case-os TickTick sign-in",
            "secret = tok",
            "attribute.service = case-os-ticktick",
        ):
            with self.subTest(line=line):
                state, calls, out, err = self.search_result(stdout=line + "\n")
                self.assertEqual(state, "signed-in")
                self.assert_search_call(calls)
                self.assertEqual(out + err, "")

    def test_empty_stdout_rc_zero_is_signed_out(self):
        state, calls, out, err = self.search_result(returncode=0)
        self.assertEqual(state, "signed-out")
        self.assert_search_call(calls)
        self.assertEqual(out + err, "")

    def test_empty_stdout_rc_one_empty_stderr_is_signed_out(self):
        state, calls, out, err = self.search_result(returncode=1, stderr="")
        self.assertEqual(state, "signed-out")
        self.assert_search_call(calls)
        self.assertEqual(out + err, "")

    def test_search_failures_are_unknown(self):
        cases = [
            ("rc1 stderr", {"returncode": 1, "stderr": "Cannot autolaunch D-Bus"}),
            ("missing binary", {"exc": FileNotFoundError("secret-tool")}),
            ("timeout", {"exc": mod.subprocess.TimeoutExpired(["secret-tool"], 3)}),
        ]
        for label, kwargs in cases:
            with self.subTest(label=label):
                state, calls, out, err = self.search_result(**kwargs)
                self.assertEqual(state, "unknown")
                self.assert_search_call(calls)
                self.assertEqual(out + err, "")

    def test_status_doctor_no_path_header_reports_signed_in(self):
        original_run = self.fake.run

        def scripted(argv, **kwargs):
            if (
                os.path.basename(str(argv[0])) == "secret-tool"
                and len(argv) > 1
                and argv[1] == "search"
            ):
                return subprocess_completed(
                    argv, 0,
                    "[no path]\n"
                    "label = case-os TickTick sign-in\n"
                    "secret = super-secret-token\n",
                    "",
                )
            return original_run(argv, **kwargs)

        self.run_mock.side_effect = scripted
        rc, out, err = self.run_capture(self.run_main, "status", "--doctor")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip().splitlines(), [
            "OK\tTickTick: signed in",
            "OK\tTickTick: queue empty",
        ])
        self.assertNotIn("super-secret-token", out + err)


class GuiTests(ClientBase):
    def test_gui_input_rows_and_add(self):
        self.start_mock()
        self.sign_in()
        raw = "call bank 24 dec 2027 17:30"
        expected_rows = [
            'Add "call bank" · Fri 24 Dec 2027 17:30 · reminder at time',
            'Add "call bank 24 dec 2027 17:30" without date',
        ]
        self.fake.menu_script = [raw + "\n", "0\n"]
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.fake.menu_calls), 2)
        first, second = self.fake.menu_calls
        self.assertEqual(
            first["argv"],
            [mod.DEFAULT_MENU, "--width", "60", "--lines", "0",
             "Add to TickTick"],
        )
        self.assertIsNone(first["input"])
        width = max(40, min(100, max(len(row) for row in expected_rows)))
        self.assertEqual(
            second["argv"],
            [mod.DEFAULT_MENU, "--index", "--width", str(width),
             "--lines", "2", "TickTick"],
        )
        self.assertEqual(second["input"], "\n".join(expected_rows) + "\n")
        self.assertEqual(len(self.mock.tasks), 1)
        self.assertEqual(self.mock.tasks[0]["title"], "call bank")
        self.assertIn(("Added to TickTick",
                       "call bank · Fri 24 Dec 2027 17:30 · reminder at time"),
                      self.fake.summaries())

    def test_gui_cancel_and_empty_input_are_silent(self):
        self.start_mock()
        self.sign_in()
        self.fake.menu_script = [1]
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0)
        self.assertFalse(self.fake.notifications)
        self.assertEqual(self.mock.tasks, [])
        self.assertEqual(len(self.fake.menu_calls), 1)

        self.fake.menu_calls.clear()
        self.fake.menu_script = ["\n"]
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.fake.menu_calls), 1)
        self.assertFalse(self.fake.notifications)
        self.assertEqual(self.mock.tasks, [])

        self.fake.menu_calls.clear()
        self.fake.menu_script = [raw + "\n" if False else "call bank\n", 1]
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0)
        self.assertFalse(self.fake.notifications)
        self.assertEqual(self.mock.tasks, [])

    def test_gui_parse_error_offers_without_date(self):
        self.start_mock()
        self.sign_in()
        raw = "call bank next fri"
        expected_rows = [
            'Not added: "next fri" could mean Fri 25 Dec or Fri 1 Jan; '
            'type "fri" or a date',
            'Add "call bank next fri" without date',
        ]
        self.fake.menu_script = [raw + "\n", "0\n"]
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0)
        self.assertEqual(self.mock.tasks, [])
        self.assertFalse(self.fake.notifications)

        self.fake.menu_calls.clear()
        self.fake.menu_script = [raw + "\n", "1\n"]
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.fake.menu_calls[1]["input"],
                         "\n".join(expected_rows) + "\n")
        self.assertEqual(self.mock.tasks[-1]["title"], "call bank next fri")
        self.assertNotIn("dueDate", self.mock.tasks[-1])

    def test_menu_missing_falls_back_to_fuzzel(self):
        self.start_mock()
        self.sign_in()
        fuzzel_calls = []
        original_run = self.fake.run

        def scripted(argv, **kwargs):
            name = os.path.basename(str(argv[0]))
            if name == "menu":
                raise FileNotFoundError("menu")
            if name == "fuzzel":
                fuzzel_calls.append(list(argv))
                if "--index" in argv:
                    return subprocess_completed(argv, 0, "0\n", "")
                return subprocess_completed(argv, 0, "call bank\n", "")
            return original_run(argv, **kwargs)

        self.run_mock.side_effect = scripted
        rc, out, err = self.run_capture(self.run_main, "add")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(fuzzel_calls), 2)
        self.assertEqual(
            fuzzel_calls[0],
            ["fuzzel", "--dmenu", "--prompt=Add to TickTick > ",
             "--width=60", "--lines=0"],
        )
        self.assertEqual(fuzzel_calls[1][:4], [
            "fuzzel", "--dmenu", "--prompt=TickTick > ", "--index",
        ])
        self.assertTrue(any(arg.startswith("--width=") for arg in fuzzel_calls[1]))
        self.assertIn("--lines=1", fuzzel_calls[1])
        self.assertEqual(self.mock.tasks[-1]["title"], "call bank")


class MockTests(unittest.TestCase):
    def setUp(self):
        self.mock = MockTickTick()
        self.base = self.mock.start()
        self.addCleanup(self.mock.stop)

    def request(self, method, path, body=None, headers=None):
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self.base + path, data=data, method=method, headers=headers or {}
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            exc.close()
            return exc.code, body

    def test_mock_oauth_flow_and_single_use_code(self):
        redirect = "http://127.0.0.1:9/callback"
        url = (
            f"{self.base}/oauth/authorize?"
            + urllib.parse.urlencode({
                "response_type": "code",
                "client_id": "test-client",
                "scope": "tasks:write tasks:read",
                "state": "s1",
                "redirect_uri": redirect,
            })
        )
        parsed = urllib.parse.urlsplit(url)
        # Do not follow the 302 off to port 9; read the Location header.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        try:
            opener.open(url, timeout=5)
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 302)
            location = exc.headers["Location"]
            exc.close()
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)
        self.assertEqual(query["state"], ["s1"])
        code = query["code"][0]
        import base64
        basic = base64.b64encode(b"test-client:test-secret").decode()
        form = urllib.parse.urlencode({
            "code": code,
            "grant_type": "authorization_code",
            "scope": "tasks:write tasks:read",
            "redirect_uri": redirect,
        }).encode()
        req = urllib.request.Request(
            self.base + "/oauth/token", data=form, method="POST",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read())
        self.assertIn("access_token", data)
        self.assertEqual(data["scope"], "tasks:write tasks:read")
        # Single use.
        req2 = urllib.request.Request(
            self.base + "/oauth/token", data=form, method="POST",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(req2, timeout=5)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

    def test_mock_task_validation_search_expire_and_fail(self):
        status, body = self.request("GET", "/open/v1/project")
        self.assertEqual(status, 401)
        token = "tok"
        self.mock.tokens.add(token)
        headers = {"Authorization": f"Bearer {token}",
                   "Content-Type": "application/json"}
        status, body = self.request("GET", "/open/v1/project", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)[0]["id"], "p1")
        bad_bodies = [
            {"projectId": "inbox"},
            {"title": "x"},
            {"title": "x", "projectId": "inbox",
             "dueDate": "2026-12-24T17:30:00-05:00", "timeZone": "America/New_York"},
            {"title": "x", "projectId": "inbox",
             "dueDate": "2026-12-24T17:30:00-0500"},
            {"title": "x", "projectId": "inbox",
             "reminders": ["bad"]},
            {"title": "x", "projectId": "inbox", "isAllDay": "yes"},
        ]
        for bad in bad_bodies:
            with self.subTest(bad=bad):
                status, _ = self.request("POST", "/open/v1/task", bad, headers)
                self.assertEqual(status, 400)
        good = {
            "title": "call bank", "projectId": "inbox",
            "startDate": "2026-12-24T17:30:00-0500",
            "dueDate": "2026-12-24T17:30:00-0500",
            "timeZone": "America/New_York", "isAllDay": False,
            "reminders": ["TRIGGER:PT0S"],
        }
        status, body = self.request("POST", "/open/v1/task", good, headers)
        self.assertEqual(status, 200)
        task = json.loads(body)
        self.assertEqual(len(task["id"]), 24)
        self.assertEqual(task["status"], 0)
        status, body = self.request(
            "POST", "/open/v1/task/search",
            {"keywords": "CALL", "status": [0, 2]}, headers,
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)), 1)
        status, body = self.request(
            "POST", "/open/v1/task/search",
            {"keywords": "", "status": [0, 2]}, headers,
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), [])
        self.request("POST", "/_mock/expire")
        status, _ = self.request("GET", "/open/v1/project", headers=headers)
        self.assertEqual(status, 401)
        self.mock.tokens.add(token)
        self.request("POST", "/_mock/fail?status=503&count=1")
        status, _ = self.request("POST", "/open/v1/task", good, headers)
        self.assertEqual(status, 503)
        status, _ = self.request("POST", "/open/v1/task", good, headers)
        self.assertEqual(status, 200)
        self.request("POST", "/_mock/reset")
        self.assertEqual(self.mock.tasks, [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
