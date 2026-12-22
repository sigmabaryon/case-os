#!/usr/bin/env python3
"""Tests for case-os's Zen link chooser, shared Zen library, and web app tool.

    python3 -B build_files/test-zenlinks.py [LIBEXEC_DIR]

The default LIBEXEC_DIR is system_files/usr/libexec/case-os relative to the
repository. Synthetic fixtures only; standard library only.
"""

import fcntl
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
LIB_DIR = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
    else REPO / "system_files/usr/libexec/case-os"
)
sys.path.insert(0, str(LIB_DIR))

import zenlib  # noqa: E402

OPEN_URL = LIB_DIR / "open-url"
WEBAPP = LIB_DIR / "webapp"

UUID_A = "11111111-1111-4111-8111-111111111111"
UUID_B = "22222222-2222-4222-8222-222222222222"
UUID_C = "33333333-3333-4333-8333-333333333333"
UUID_D = "44444444-4444-4444-8444-444444444444"
UUID_E = "55555555-5555-4555-8555-555555555555"


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# Mozilla mozLz4 encoder: header plus one raw LZ4 block with literals only.
def lz4_block_literals(data):
    out = bytearray()
    length = len(data)
    if length < 15:
        out.append(length << 4)
    else:
        out.append(0xF0)
        rest = length - 15
        while rest >= 255:
            out.append(255)
            rest -= 255
        out.append(rest)
    out += data
    return bytes(out)


def mozlz4_encode(obj):
    payload = json.dumps(obj).encode("utf-8")
    return zenlib.MOZLZ4_MAGIC + len(payload).to_bytes(4, "little") + lz4_block_literals(payload)


def write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def write_text(path, text, mode=0o644):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def wait_for(path, timeout=4.0):
    path = Path(path)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            return path.read_text(encoding="utf-8")
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {path}")


class Lz4AndProfileTests(unittest.TestCase):
    def test_lz4_literal_round_trip_and_sizes(self):
        for data in (
            b"",
            b"a",
            b"short",
            b"x" * 14,
            b"y" * 15,
            b"z" * 270,
            bytes(range(256)) * 3,
        ):
            encoded = lz4_block_literals(data)
            self.assertEqual(zenlib.lz4_block(encoded, len(data)), data)
            payload = {"value": data.decode("latin1")}
            path = Path(tempfile.mkdtemp()) / "sample.jsonlz4"
            path.write_bytes(mozlz4_encode(payload))
            self.assertEqual(zenlib.read_mozlz4(path), payload)

    def test_lz4_back_reference_and_overlapping_match(self):
        # "abc" then a 6-byte match at offset 3: token 0x32 (3 literals, 6-4=2).
        backref = b"\x32abc\x03\x00"
        self.assertEqual(zenlib.lz4_block(backref, 9), b"abcabcabc")
        # One literal "a" then a 9-byte match at offset 1 (overlapping copy).
        overlap = b"\x15a\x01\x00"
        self.assertEqual(zenlib.lz4_block(overlap, 10), b"a" * 10)

    def test_lz4_errors(self):
        with self.assertRaises(ValueError):
            zenlib.lz4_block(b"\x10", 1)  # truncated literal run
        with self.assertRaises(ValueError):
            zenlib.lz4_block(b"\x41abc\x05\x00", 3)  # offset outside output
        with self.assertRaises(ValueError):
            zenlib.lz4_block(lz4_block_literals(b"abc"), 4)  # wrong size
        with self.assertRaises(ValueError):
            zenlib.lz4_block(b"\x10", 0)  # literal run past the end
        path = Path(tempfile.mkdtemp()) / "bad.jsonlz4"
        path.write_bytes(b"not mozLz4 at all")
        with self.assertRaises(ValueError):
            zenlib.read_mozlz4(path)

    def test_containers(self):
        data = {
            "identities": [
                {"userContextId": 1, "name": "Personal", "public": True, "color": "blue", "icon": "fingerprint"},
                {"userContextId": 2, "name": "Hidden", "public": False},
                {"userContextId": 3, "l10nId": "user-context-work", "public": True},
                {"userContextId": 4, "l10nId": "user-context-banking", "public": True},
                {"userContextId": 5, "name": "", "public": True, "l10nId": "user-context-shopping"},
                {"userContextId": 0, "name": "Bad id", "public": True},
                {"userContextId": True, "name": "Bad bool", "public": True},
            ]
        }
        result = zenlib.parse_containers(data)
        self.assertEqual(
            [(c["id"], c["name"]) for c in result],
            [(1, "Personal"), (3, "Work"), (4, "Banking"), (5, "Shopping")],
        )
        self.assertEqual(result[0]["color"], "blue")
        tmp = Path(tempfile.mkdtemp())
        self.assertEqual(zenlib.read_containers(tmp), [])
        write_text(tmp / "containers.json", json.dumps(data))
        self.assertEqual(zenlib.read_containers(tmp), result)
        write_text(tmp / "containers.json", "{not json")
        with self.assertRaises(zenlib.ContainersError):
            zenlib.read_containers(tmp, attempts=1)
        with self.assertRaises(zenlib.ContainersError):
            zenlib.parse_containers({"identities": "nope"})

    def test_spaces(self):
        data = {
            "spaces": [
                {"uuid": UUID_A, "name": "Personal", "containerTabId": 1},
                {"uuid": UUID_B, "name": "  Work  ", "containerTabId": 0},
                {"uuid": UUID_C, "name": "", "containerTabId": "bad"},
                {"name": "missing uuid"},
                "not a dict",
            ]
        }
        result = zenlib.parse_spaces(data)
        self.assertEqual(
            result,
            [
                {"uuid": UUID_A, "name": "Personal", "container": 1},
                {"uuid": UUID_B, "name": "Work", "container": 0},
                {"uuid": UUID_C, "name": "Space", "container": 0},
            ],
        )
        tmp = Path(tempfile.mkdtemp())
        self.assertEqual(zenlib.read_spaces(tmp), [])
        write_bytes(tmp / "zen-sessions.jsonlz4", mozlz4_encode(data))
        self.assertEqual(zenlib.read_spaces(tmp), result)
        with self.assertRaises(zenlib.SpacesError):
            zenlib.parse_spaces({"nope": []})

    def test_routing_rules(self):
        url = "https://www.Example.org/Path?Q=1"
        routing = {
            "routes": [
                {"id": "c", "reference": "EXAMPLE.org/path", "matchType": "contains", "openIn": UUID_A},
            ],
            "default": "little-window",
        }
        self.assertEqual(zenlib.route_for(url, routing), UUID_A)
        self.assertEqual(zenlib.route_for("https://example.com/other", routing), "little-window")

        equal = {
            "routes": [
                {"id": "e", "reference": "www.Example.org/path/", "matchType": "equal-to", "openIn": UUID_B},
            ],
            "default": "little-window",
        }
        self.assertEqual(zenlib.route_for("https://example.org/path", equal), UUID_B)
        self.assertEqual(zenlib.route_for("http://www.example.org/path", equal), UUID_B)
        self.assertEqual(zenlib.route_for("https://example.org/path/more", equal), "little-window")

        regex = {
            "routes": [
                {"id": "r", "reference": r"/path\?q=\d+$", "matchType": "regex", "openIn": UUID_C},
            ],
            "default": "little-window",
        }
        self.assertEqual(zenlib.route_for("https://example.net/path?q=42", regex), UUID_C)
        self.assertEqual(zenlib.route_for("https://example.net/path?q=x", regex), "little-window")

        invalid_regex = {
            "routes": [{"reference": "[", "matchType": "regex", "openIn": UUID_A}],
            "default": "little-window",
        }
        self.assertEqual(zenlib.route_for("https://example.org/anything", invalid_regex), "little-window")

        empty_ref = {
            "routes": [
                {"reference": "", "matchType": "contains", "openIn": UUID_A},
                {"reference": "   ", "matchType": "regex", "openIn": UUID_B},
            ],
            "default": "most-recent-space",
        }
        self.assertEqual(zenlib.route_for("https://example.org/", empty_ref), "most-recent-space")

        first_wins = {
            "routes": [
                {"reference": "example", "matchType": "contains", "openIn": UUID_A},
                {"reference": "example.org", "matchType": "contains", "openIn": UUID_B},
            ],
            "default": "little-window",
        }
        self.assertEqual(zenlib.route_for("https://example.org/", first_wins), UUID_A)

        parsed = zenlib.parse_routing({"routes": [{"id": "x", "reference": "a", "matchType": "contains", "openIn": UUID_A}]})
        self.assertEqual(parsed["default"], "little-window")
        self.assertEqual(zenlib.route_for("https://example.org/", {"routes": [], "default": ""}), "little-window")

    def test_routing_read(self):
        tmp = Path(tempfile.mkdtemp())
        self.assertEqual(
            zenlib.read_routing(tmp),
            {"routes": [], "default": "little-window"},
        )
        data = {
            "routes": [
                {"id": "one", "reference": "example.org", "matchType": "contains", "openIn": UUID_A},
                {"id": "two", "reference": "example.com", "matchType": "regex", "openIn": "most-recent-space"},
            ],
            "defaultRouteExternal": "little-window",
        }
        write_bytes(tmp / "zen-space-routing.jsonlz4", mozlz4_encode(data))
        self.assertEqual(zenlib.read_routing(tmp), {
            "routes": data["routes"],
            "default": "little-window",
        })
        write_bytes(tmp / "zen-space-routing.jsonlz4", b"garbage")
        with self.assertRaises(zenlib.RoutingError):
            zenlib.read_routing(tmp, attempts=1)
        with self.assertRaises(zenlib.RoutingError):
            zenlib.parse_routing({"not_routes": []})

    def test_taskbar_tabs_forms(self):
        entries = [
            {
                "id": UUID_A,
                "name": "Personal",
                "startUrl": "https://example.org/app",
                "scopes": [{"hostname": "example.org"}, {"hostname": "www.example.org"}],
                "userContextId": 2,
                "shortcutRelativePath": f"app.zen_browser.zen.webapp-{UUID_A}.desktop",
            },
            {
                "id": UUID_B,
                "name": "Work",
                "startUrl": "https://example.com/work",
                "scopes": [],
            },
            {"id": UUID_C, "name": "Bad", "startUrl": None},
            {"name": "No id", "startUrl": "https://example.net/"},
            "not a dict",
        ]
        expected = [
            {
                "id": UUID_A,
                "name": "Personal",
                "start_url": "https://example.org/app",
                "hosts": ["example.org", "www.example.org"],
                "container": 2,
                "shortcut_relative_path": f"app.zen_browser.zen.webapp-{UUID_A}.desktop",
            },
            {
                "id": UUID_B,
                "name": "Work",
                "start_url": "https://example.com/work",
                "hosts": [],
                "container": 0,
                "shortcut_relative_path": "",
            },
        ]
        self.assertEqual(zenlib.parse_taskbar_tabs(entries), expected)
        self.assertEqual(zenlib.parse_taskbar_tabs({"taskbarTabs": entries}), expected)
        self.assertEqual(zenlib.parse_taskbar_tabs({"anythingElse": entries, "version": 1}), expected)
        tmp = Path(tempfile.mkdtemp())
        self.assertEqual(zenlib.read_taskbar_tabs(tmp), [])
        write_text(tmp / "taskbartabs/taskbartabs.json", json.dumps({"taskbarTabs": entries}))
        self.assertEqual(zenlib.read_taskbar_tabs(tmp), expected)

    def test_container_link_extension_active(self):
        ext = "{f069aec0-43c5-4bbf-b6b4-df95c4326b98}"
        self.assertEqual(zenlib.CONTAINER_LINK_EXTENSION, ext)
        self.assertTrue(zenlib.parse_extension_active({
            "addons": [{"id": ext, "active": True, "userDisabled": False}],
        }))
        self.assertFalse(zenlib.parse_extension_active({
            "addons": [{"id": ext, "active": False}],
        }))
        self.assertFalse(zenlib.parse_extension_active({
            "addons": [{"id": ext, "active": True, "userDisabled": True}],
        }))
        self.assertFalse(zenlib.parse_extension_active({
            "addons": [{"id": "other", "active": True}],
        }))
        self.assertFalse(zenlib.parse_extension_active({"addons": "bad"}))
        self.assertFalse(zenlib.parse_extension_active([]))
        tmp = Path(tempfile.mkdtemp())
        self.assertFalse(zenlib.read_extension_active(tmp))
        write_text(tmp / "extensions.json", json.dumps({
            "addons": [{"id": ext, "active": True}],
        }))
        self.assertTrue(zenlib.read_extension_active(tmp))
        write_text(tmp / "extensions.json", "{not json")
        self.assertFalse(zenlib.read_extension_active(tmp, attempts=1))

    def test_urls_and_header(self):
        self.assertEqual(zenlib.validate_url("  https://example.org/path?x=1  "), "https://example.org/path?x=1")
        self.assertEqual(zenlib.validate_url("http://example.com/"), "http://example.com/")
        path = Path(tempfile.mkdtemp()) / "file.txt"
        path.write_text("x")
        self.assertEqual(zenlib.validate_url(str(path)), path.as_uri())
        self.assertTrue(zenlib.is_local_file(str(path)))
        self.assertTrue(zenlib.is_local_file(path.as_uri()))
        self.assertTrue(zenlib.is_local_file(f"file://localhost{path}"))
        self.assertFalse(zenlib.is_local_file("https://example.org/"))
        self.assertFalse(zenlib.is_local_file("javascript:alert(1)"))
        for bad in (
            "javascript:alert(1)",
            "mailto:someone@example.org",
            "ftp://example.org/file",
            "ext+container:id=1&url=https%3A%2F%2Fexample.org",
            "data:text/plain,hello",
            "https://",
            "https://example.org/\x07",
            "https://example.org/a\nb",
            "https://example.org:99999/",
            "ftp://example.org:bad/",
            "x" * 8193,
            "",
            "relative/path",
        ):
            with self.subTest(bad=bad[:30]):
                with self.assertRaises(zenlib.UrlError):
                    zenlib.validate_url(bad)
        with self.assertRaises(zenlib.UrlError):
            zenlib.validate_url("file://remote.example/tmp/x")
        with self.assertRaises(zenlib.UrlError):
            zenlib.validate_url("file:relative")

        self.assertEqual(zenlib.header("https://example.org/path?secret=1"), "example.org/path")
        self.assertEqual(zenlib.header("https://example.org/"), "example.org")
        self.assertEqual(zenlib.header("https://example.org?secret=1#frag"), "example.org")
        self.assertEqual(
            zenlib.header("https://user:pass@example.org:8443/path?query=1#frag"),
            "example.org/path",
        )
        self.assertEqual(zenlib.header("https://xn--bcher-kva.example/"), "bücher.example")
        self.assertNotIn("secret", zenlib.header("https://example.org/a%20b?secret=1"))
        self.assertEqual(zenlib.header("https://example.org/a%20b?secret=1"), "example.org/a b")
        self.assertEqual(zenlib.header("https://example.org/%0Aline"), "example.org/line")
        long_url = "https://example.org/" + "a" * 120
        clipped = zenlib.header(long_url)
        self.assertEqual(len(clipped), 60)
        self.assertIn("…", clipped)
        self.assertTrue(clipped.startswith("example.org/"))
        self.assertTrue(clipped.endswith("a" * 10))


class RowsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script("case_os_open_url", OPEN_URL)
        cls.url = "https://example.org/page?secret=1"
        cls.spaces = [
            {"uuid": UUID_A, "name": "Personal", "container": 1},
            {"uuid": UUID_B, "name": "Work", "container": 0},
            {"uuid": UUID_C, "name": "Shopping", "container": 0},
        ]
        cls.containers = [
            {"id": 1, "name": "Personal Container", "color": "", "icon": ""},
        ]

    def rows(self, routing, spaces=None, containers=None, container_links=False):
        if spaces is None:
            spaces = self.spaces
        if containers is None:
            containers = self.containers
        with mock.patch.dict(os.environ, {"CASE_OS_FLATPAK": "/test/flatpak"}):
            return self.mod.rows(self.url, {
                "spaces": spaces,
                "routing": routing,
                "containers": containers,
                "container_links": container_links,
            })

    def test_default_labels_and_space_rows(self):
        rows = self.rows(None)
        self.assertEqual(rows[0]["label"], "Little Zen")
        self.assertEqual(rows[0]["argv"], ["/test/flatpak", "run", "app.zen_browser.zen", self.url])
        self.assertEqual(
            [r["label"] for r in rows],
            [
                "Little Zen",
                "Little Zen · Personal · Personal Container",
                "Little Zen · Work",
                "Little Zen · Shopping",
                "Copy link",
            ],
        )
        self.assertEqual(rows[-1]["argv"], ["wl-copy"])
        self.assertEqual(rows[-1]["stdin"], self.url)
        self.assertEqual(
            rows[1]["argv"],
            ["/test/flatpak", "run", "app.zen_browser.zen", "-space", UUID_A, self.url],
        )

        routing = {"routes": [{"reference": "example.org", "matchType": "contains", "openIn": "little-window"}], "default": "little-window"}
        rows = self.rows(routing)
        self.assertEqual(rows[0]["label"], "Little Zen")
        self.assertEqual([r["label"] for r in rows][1], "Little Zen · Personal · Personal Container")

        routing = {"routes": [{"reference": "example.org", "matchType": "contains", "openIn": "most-recent-space"}], "default": "little-window"}
        rows = self.rows(routing)
        self.assertEqual(rows[0]["label"], "Zen (Space in front)")
        self.assertEqual(
            [r["label"] for r in rows if r["kind"] == "space"],
            [
                "Zen · Personal · Personal Container",
                "Zen · Work",
                "Zen · Shopping",
            ],
        )

        routing = {"routes": [{"reference": "example.org", "matchType": "contains", "openIn": UUID_E}], "default": "little-window"}
        rows = self.rows(routing)
        self.assertEqual(rows[0]["label"], "Zen (Space in front)")
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1]["label"], "Zen · Personal · Personal Container")

        routing = {"routes": [], "default": "most-recent-space"}
        rows = self.rows(routing)
        self.assertEqual(rows[0]["label"], "Zen (Space in front)")
        self.assertEqual(rows[1]["label"], "Zen · Personal · Personal Container")

    def test_routed_space_hides_all_space_rows(self):
        routing = {"routes": [{"reference": "example.org", "matchType": "contains", "openIn": UUID_B}], "default": "little-window"}
        rows = self.rows(routing)
        self.assertEqual(rows[0]["label"], "Work (routed by Zen)")
        self.assertEqual(rows[0]["argv"], ["/test/flatpak", "run", "app.zen_browser.zen", self.url])
        self.assertEqual([r["label"] for r in rows], ["Work (routed by Zen)", "Copy link"])
        self.assertEqual(rows[-1]["kind"], "copy")

        routing = {"routes": [], "default": UUID_A}
        rows = self.rows(routing)
        self.assertEqual(rows[0]["label"], "Personal (routed by Zen)")
        self.assertEqual([r["label"] for r in rows], ["Personal (routed by Zen)", "Copy link"])

    def test_space_row_container_suffix_only_when_container_exists(self):
        spaces = [
            {"uuid": UUID_A, "name": "Personal", "container": 1},
            {"uuid": UUID_B, "name": "Work", "container": 2},
            {"uuid": UUID_C, "name": "Shopping", "container": 0},
        ]
        rows = self.rows(
            {"routes": [], "default": "little-window"},
            spaces=spaces,
            containers=[{"id": 1, "name": "Personal Container"}],
        )
        self.assertEqual(
            [r["label"] for r in rows if r["kind"] == "space"],
            [
                "Little Zen · Personal · Personal Container",
                "Little Zen · Work",
                "Little Zen · Shopping",
            ],
        )
        rows = self.rows(
            {"routes": [], "default": "little-window"},
            spaces=spaces,
            containers=[],
        )
        self.assertEqual(
            [r["label"] for r in rows if r["kind"] == "space"],
            ["Little Zen · Personal", "Little Zen · Work", "Little Zen · Shopping"],
        )

    def test_container_rows_with_extension_active(self):
        url = "https://example.org/a b?x=1&y=2#frag%2B+plus"
        containers = [
            {"id": 3, "name": "Work"},
            {"id": 1, "name": "Personal Container"},
        ]
        with mock.patch.dict(os.environ, {"CASE_OS_FLATPAK": "/test/flatpak"}):
            routed = self.mod.rows(url, {
                "spaces": self.spaces,
                "routing": {
                    "routes": [{"reference": "example.org", "matchType": "contains",
                                "openIn": UUID_B}],
                    "default": "little-window",
                },
                "containers": containers,
                "container_links": True,
            })
        self.assertEqual(
            [r["label"] for r in routed],
            ["Work (routed by Zen)", "Work", "Personal Container", "Copy link"],
        )
        self.assertEqual([r["kind"] for r in routed],
                         ["default", "container", "container", "copy"])
        self.assertEqual(
            routed[1]["argv"],
            [
                "/test/flatpak", "run", "app.zen_browser.zen",
                "ext+container:id=firefox-container-3&url=" + quote(url, safe=""),
            ],
        )
        self.assertEqual(len(routed[1]["argv"]), 4)
        self.assertEqual(
            routed[2]["argv"][-1],
            "ext+container:id=firefox-container-1&url=" + quote(url, safe=""),
        )

        # No containers: keep the Space rows even with the extension active.
        rows = self.rows(
            {"routes": [], "default": "little-window"},
            containers=[],
            container_links=True,
        )
        self.assertEqual(
            [r["label"] for r in rows],
            [
                "Little Zen",
                "Little Zen · Personal",
                "Little Zen · Work",
                "Little Zen · Shopping",
                "Copy link",
            ],
        )

    def test_space_rows_order_and_copy_last(self):
        routing = {"routes": [], "default": "little-window"}
        rows = self.rows(routing)
        self.assertEqual(
            [r["label"] for r in rows if r["kind"] == "space"],
            [
                "Little Zen · Personal · Personal Container",
                "Little Zen · Work",
                "Little Zen · Shopping",
            ],
        )
        self.assertEqual(rows[-1]["label"], "Copy link")


class OpenUrlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.stubs = self.root / "stubs"
        self.stubs.mkdir()
        self.record_flatpak = self.root / "flatpak.json"
        self.record_notify = self.root / "notify.json"
        self.record_wlcopy = self.root / "wlcopy.json"
        self.record_menu = self.root / "menu.json"
        self.write_stub("flatpak", f"""
import json, os, sys, pathlib
rec = pathlib.Path({str(self.record_flatpak)!r})
tmp = rec.with_name(rec.name + ".tmp")
tmp.write_text(json.dumps({{"argv": sys.argv[1:], "guard": os.environ.get("CASE_OS_OPEN_URL_GUARD")}}))
os.replace(tmp, rec)
""")
        self.write_stub("notify-send", f"""
import json, os, sys, pathlib
rec = pathlib.Path({str(self.record_notify)!r})
tmp = rec.with_name(rec.name + ".tmp")
tmp.write_text(json.dumps(sys.argv[1:]))
os.replace(tmp, rec)
""")
        self.write_stub("wl-copy", f"""
import json, os, sys, pathlib
rec = pathlib.Path({str(self.record_wlcopy)!r})
tmp = rec.with_name(rec.name + ".tmp")
data = {{"argv": sys.argv[1:], "stdin": sys.stdin.buffer.read().decode("utf-8", "replace")}}
tmp.write_text(json.dumps(data))
os.replace(tmp, rec)
""")
        self.write_stub("menu", f"""
import json, os, sys, pathlib
rec = pathlib.Path({str(self.record_menu)!r})
tmp = rec.with_name(rec.name + ".tmp")
data = {{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}
tmp.write_text(json.dumps(data))
os.replace(tmp, rec)
mode = os.environ.get("MENU_STUB_MODE", "choose")
if mode == "cancel":
    sys.exit(1)
if mode == "fail":
    sys.exit(2)
if mode == "choose":
    print(os.environ.get("MENU_STUB_CHOICE", "0"))
    sys.exit(0)
if mode == "badindex":
    print("not-an-index")
    sys.exit(0)
sys.exit(2)
""")

    def tearDown(self):
        self.tmp.cleanup()

    def write_stub(self, name, body):
        path = self.stubs / name
        path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        path.chmod(0o755)
        return path

    def env(self, *, menu=True, guard=False, extra=None):
        env = {
            "HOME": str(self.home),
            "PATH": str(self.stubs),
            "CASE_OS_FLATPAK": str(self.stubs / "flatpak"),
        }
        if menu:
            env["CASE_OS_MENU"] = str(self.stubs / "menu")
        if guard:
            env["CASE_OS_OPEN_URL_GUARD"] = "1"
        if extra:
            env.update(extra)
        return env

    def run_open_url(self, url, env):
        return subprocess.run(
            [sys.executable, str(OPEN_URL), url],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )

    def flatpak_record(self):
        return json.loads(wait_for(self.record_flatpak))

    def test_enter_runs_default_zen_and_header_has_no_query(self):
        url = "https://example.org/path?secret=1"
        env = self.env(extra={"MENU_STUB_CHOICE": "0"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", url])
        self.assertEqual(record["guard"], "1")
        menu = json.loads(wait_for(self.record_menu))
        self.assertEqual(
            menu["argv"],
            ["--index", "--width", "24", "--lines", "2", "--", "example.org/path"],
        )
        self.assertNotIn("secret", " ".join(menu["argv"]))
        self.assertNotIn("secret", menu["stdin"])
        self.assertEqual(menu["stdin"], "Little Zen\nCopy link\n")

    def test_escape_cancels_and_runs_nothing(self):
        env = self.env(extra={"MENU_STUB_MODE": "cancel"})
        result = self.run_open_url("https://example.org/path?secret=1", env)
        self.assertEqual(result.returncode, 0, result.stderr)
        wait_for(self.record_menu)
        time.sleep(0.2)
        self.assertFalse(self.record_flatpak.exists())
        self.assertFalse(self.record_wlcopy.exists())
        self.assertFalse(self.record_notify.exists())

    def test_copy_link_gets_url_on_stdin(self):
        url = "https://example.org/path?secret=1&more=2#frag"
        env = self.env(extra={"MENU_STUB_CHOICE": "1"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(wait_for(self.record_wlcopy))
        self.assertEqual(record["argv"], [])
        self.assertEqual(record["stdin"], url)
        time.sleep(0.1)
        self.assertFalse(self.record_flatpak.exists())

    def test_guard_variable_skips_menu(self):
        url = "https://example.org/path?secret=1"
        env = self.env(guard=True)
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", url])
        self.assertFalse(self.record_menu.exists())

    def test_bad_url_notifies_and_runs_nothing(self):
        raw = "javascript:alert(1)"
        env = self.env(extra={"MENU_STUB_CHOICE": "0"})
        result = self.run_open_url(raw, env)
        self.assertEqual(result.returncode, 1)
        record = json.loads(wait_for(self.record_notify))
        self.assertIn("--app-name=Links", record)
        self.assertIn("--icon=web-browser", record)
        self.assertIn("--urgency=critical", record)
        self.assertEqual(record[record.index("--") + 1], "Link not opened")
        body = record[record.index("--") + 2]
        self.assertIn(raw, body)
        self.assertIn("not handled", body)
        time.sleep(0.15)
        self.assertFalse(self.record_flatpak.exists())
        self.assertFalse(self.record_menu.exists())
        self.assertFalse(self.record_wlcopy.exists())

    def test_menu_failure_falls_back_to_zen_with_notification(self):
        url = "https://example.org/path?secret=1"
        env = self.env(extra={"MENU_STUB_MODE": "fail"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", url])
        notify = json.loads(wait_for(self.record_notify))
        self.assertEqual(
            notify,
            ["--app-name=Links", "--", "Opened in Zen", "The link chooser is not available."],
        )

    def test_no_chooser_available_falls_back_to_zen(self):
        url = "https://example.org/path?secret=1"
        env = self.env(menu=False)
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", url])
        notify = json.loads(wait_for(self.record_notify))
        self.assertEqual(
            notify,
            ["--app-name=Links", "--", "Opened in Zen", "The link chooser is not available."],
        )
        self.assertFalse(self.record_menu.exists())

    def test_local_files_go_straight_to_zen(self):
        target = self.root / "document.txt"
        target.write_text("hello")
        env = self.env(extra={"MENU_STUB_CHOICE": "0"})
        result = self.run_open_url(str(target), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(
            record["argv"],
            ["run", "--file-forwarding", "app.zen_browser.zen", "@@u", target.as_uri(), "@@"],
        )
        self.assertFalse(self.record_menu.exists())
        self.record_flatpak.unlink()
        result = self.run_open_url(target.as_uri(), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"][0:4], ["run", "--file-forwarding", "app.zen_browser.zen", "@@u"])
        self.assertFalse(self.record_menu.exists())

    def test_files_and_file_urls_go_straight_to_zen(self):
        env = self.env(extra={"MENU_STUB_CHOICE": "0"})
        result = self.run_open_url("file:///tmp/x.pdf", env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(
            record["argv"],
            ["run", "--file-forwarding", "app.zen_browser.zen", "@@u", "file:///tmp/x.pdf", "@@"],
        )
        self.assertFalse(self.record_menu.exists())
        self.record_flatpak.unlink()
        result = self.run_open_url("/tmp/x.pdf", env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(
            record["argv"],
            ["run", "--file-forwarding", "app.zen_browser.zen", "@@u", "file:///tmp/x.pdf", "@@"],
        )
        self.assertFalse(self.record_menu.exists())

    def write_zen_profile(self, spaces, routing, containers=None):
        profile = self.home / ".var/app/app.zen_browser.zen/.zen/test.default"
        profile.mkdir(parents=True, exist_ok=True)
        write_text(
            profile.parent / "profiles.ini",
            "[Install4F96D1932A9F858E]\nDefault=test.default\n\n[Profile0]\nName=default\nIsRelative=1\nPath=test.default\nDefault=1\n",
        )
        write_bytes(
            profile / "zen-sessions.jsonlz4",
            mozlz4_encode({"spaces": spaces}),
        )
        write_bytes(
            profile / "zen-space-routing.jsonlz4",
            mozlz4_encode(routing),
        )
        if containers is not None:
            write_text(profile / "containers.json", json.dumps(containers))
        return profile

    def test_space_row_runs_space_argv_with_container_suffix(self):
        self.write_zen_profile(
            [{"uuid": UUID_A, "name": "Personal", "containerTabId": 1}],
            {"routes": [], "defaultRouteExternal": "little-window"},
            containers={
                "identities": [
                    {"userContextId": 1, "name": "Personal Container", "public": True},
                ]
            },
        )
        url = "https://example.org/path?secret=1"
        env = self.env(extra={"MENU_STUB_CHOICE": "1"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", "-space", UUID_A, url])
        menu = json.loads(wait_for(self.record_menu))
        self.assertEqual(menu["argv"][-2:], ["--", "example.org/path"])
        self.assertEqual(menu["stdin"], "Little Zen\nLittle Zen · Personal · Personal Container\nCopy link\n")

    def test_container_rows_from_active_extension_in_profile(self):
        profile = self.write_zen_profile(
            [{"uuid": UUID_A, "name": "Personal", "containerTabId": 1}],
            {"routes": [], "defaultRouteExternal": "little-window"},
            containers={
                "identities": [
                    {"userContextId": 1, "name": "Personal", "public": True},
                    {"userContextId": 2, "name": "Secret", "public": False},
                    {"userContextId": 3, "l10nId": "user-context-work", "public": True},
                ]
            },
        )
        write_text(profile / "extensions.json", json.dumps({
            "addons": [{
                "id": "{f069aec0-43c5-4bbf-b6b4-df95c4326b98}",
                "active": True,
                "userDisabled": False,
            }],
        }))
        url = "https://example.org/path?a=1&b=2#frag%25+plus space"
        env = self.env(extra={"MENU_STUB_CHOICE": "1"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(
            record["argv"],
            [
                "run", "app.zen_browser.zen",
                "ext+container:id=firefox-container-1&url=" + quote(url, safe=""),
            ],
        )
        menu = json.loads(wait_for(self.record_menu))
        self.assertEqual(menu["stdin"], "Little Zen\nPersonal\nWork\nCopy link\n")

        # Without the extension the Space rows stay.
        (profile / "extensions.json").unlink()
        self.record_menu.unlink()
        self.record_flatpak.unlink()
        env = self.env(extra={"MENU_STUB_CHOICE": "1"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", "-space", UUID_A, url])
        menu = json.loads(wait_for(self.record_menu))
        self.assertEqual(
            menu["stdin"],
            "Little Zen\nLittle Zen · Personal · Personal\nCopy link\n",
        )

    def test_container_read_error_drops_only_suffix(self):
        self.write_zen_profile(
            [{"uuid": UUID_A, "name": "Personal", "containerTabId": 1}],
            {"routes": [], "defaultRouteExternal": "little-window"},
            containers={"identities": "bad"},
        )
        url = "https://example.org/path?secret=1"
        env = self.env(extra={"MENU_STUB_CHOICE": "1"})
        result = self.run_open_url(url, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("containers:", result.stderr)
        record = self.flatpak_record()
        self.assertEqual(record["argv"], ["run", "app.zen_browser.zen", "-space", UUID_A, url])
        menu = json.loads(wait_for(self.record_menu))
        self.assertEqual(menu["stdin"], "Little Zen\nLittle Zen · Personal\nCopy link\n")


class WebappTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.zen = self.home / ".var/app/app.zen_browser.zen/.zen"
        self.profile = self.zen / "test.default"
        self.profile.mkdir(parents=True)
        write_text(
            self.zen / "profiles.ini",
            "[Install4F96D1932A9F858E]\nDefault=test.default\n\n[Profile0]\nName=default\nIsRelative=1\nPath=test.default\nDefault=1\n",
        )
        self.taskbar_dir = self.profile / "taskbartabs"
        self.taskbar_dir.mkdir()
        self.taskbar_json = self.taskbar_dir / "taskbartabs.json"
        self.portal = self.home / ".local/share/xdg-desktop-portal/applications"
        self.portal.mkdir(parents=True)
        self.apps = self.home / ".local/share/applications"
        self.apps.mkdir(parents=True)
        self.icons = self.home / ".local/share/xdg-desktop-portal/icons"
        self.icon128 = self.icons / "128x128"
        self.icon64 = self.icons / "64x64"
        self.icon128.mkdir(parents=True)
        self.icon64.mkdir(parents=True)
        self.stubs = self.root / "stubs"
        self.stubs.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write_stub(self, name, body):
        path = self.stubs / name
        path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        path.chmod(0o755)
        return path

    def write_launcher(self, ident, name, url="https://example.org/app", container=0, broken=False):
        if broken:
            exec_line = (
                "flatpak run --command=/app/zen/zen 'app.zen_browser.zen' "
                f"-taskbar-tab {ident} -new-window '{url}' "
                "-profile '/home/someone/.var/app/app.zen_browser.zen/.zen/test.default' "
                f"-container {container}"
            )
            text = (
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\nExec={exec_line}\n"
            )
        else:
            text = (
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\n"
                f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {ident} "
                f"-new-window {url} -container {container}\n"
                f"StartupWMClass={self.appid(ident)}\n"
            )
        return write_text(self.portal_path(ident), text)

    def write_tabs(self, tabs):
        entries = []
        for tab in tabs:
            ident, name = tab[0], tab[1]
            url = tab[2] if len(tab) > 2 else "https://example.org/app"
            entries.append({
                "id": ident,
                "name": name,
                "startUrl": url,
                "scopes": [{"hostname": "example.org"}],
                "userContextId": 0,
            })
        write_text(self.taskbar_json, json.dumps({"taskbarTabs": entries}))

    def setup_webapp_tools(self, clients=None, after_minimize=None):
        self.clients_file = self.root / "clients.json"
        write_text(self.clients_file, json.dumps(clients or []))
        self.ipc_log = self.root / "ipc.log"
        self.flatpak_log = self.root / "flatpak.log"
        self.after_minimize_counter = self.root / "after-minimize.count"
        self.ipc_stub = self.write_stub("mango-ipc", f"""
import json, pathlib, sys

log = pathlib.Path({str(self.ipc_log)!r})
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
mode = {after_minimize!r}
counter = pathlib.Path({str(self.after_minimize_counter)!r})
clients = pathlib.Path({str(self.clients_file)!r})
if args[:2] == ["get", "all-clients"]:
    if mode and counter.exists() and counter.read_text(encoding="utf-8").strip() == "0":
        if mode == "reshow":
            data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
            for client in data:
                client["is_visible"] = True
            clients.write_text(json.dumps(data), encoding="utf-8")
        elif mode == "vanish":
            clients.write_text("[]", encoding="utf-8")
        counter.write_text("1", encoding="utf-8")
    data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
    sys.stdout.write(json.dumps({{"clients": data}}))
elif args[:1] == ["dispatch"]:
    parts = args[1].split(",") if len(args) > 1 else []
    name = parts[0] if parts else ""
    if name in ("minimized", "focusid"):
        if len(parts) >= 3 and clients.exists():
            data = json.loads(clients.read_text(encoding="utf-8"))
            for client in data:
                if str(client.get("id")) == parts[2]:
                    client["is_visible"] = (name == "focusid")
            clients.write_text(json.dumps(data), encoding="utf-8")
        if mode and name == "minimized" and not counter.exists():
            counter.write_text("0", encoding="utf-8")
        sys.stdout.write(json.dumps({{"success": True}}))
    else:
        sys.stdout.write(json.dumps({{"error": "unknown function"}}))
sys.exit(0)
""")
        self.flatpak_stub = self.write_stub("flatpak", f"""
import json, pathlib, sys

log = pathlib.Path({str(self.flatpak_log)!r})
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if "-taskbar-tab" in args:
    ident = args[args.index("-taskbar-tab") + 1]
    clients = pathlib.Path({str(self.clients_file)!r})
    existing = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
    existing.append({{
        "id": "9001",
        "appid": "app.zen_browser.zen.webapp-" + ident,
        "is_visible": True,
    }})
    clients.write_text(json.dumps(existing), encoding="utf-8")
""")
        return {
            "CASE_OS_MANGO_IPC": str(self.ipc_stub),
            "CASE_OS_FLATPAK": str(self.flatpak_stub),
            "CASE_OS_WEBAPP_WAIT": "5",
            "CASE_OS_WEBAPP_SETTLE": "0.6",
        }

    def setup_remove_tools(self, clients, mode="exit", exit_json=None):
        self.clients_file = self.root / "clients.json"
        write_text(self.clients_file, json.dumps(clients))
        self.zen_running_file = self.root / "zen-running"
        write_text(self.zen_running_file, "1")
        self.ipc_log = self.root / "ipc.log"
        self.flatpak_log = self.root / "flatpak.log"
        self.ipc_stub = self.write_stub("mango-ipc", f"""
import json, pathlib, sys

mode = {mode!r}
exit_json = {exit_json!r}
clients = pathlib.Path({str(self.clients_file)!r})
running = pathlib.Path({str(self.zen_running_file)!r})
log = pathlib.Path({str(self.ipc_log)!r})
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if args[:2] == ["get", "all-clients"]:
    data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
    sys.stdout.write(json.dumps({{"clients": data}}))
elif args[:1] == ["dispatch"]:
    parts = args[1].split(",") if len(args) > 1 else []
    name = parts[0] if parts else ""
    if name == "killclient":
        if mode == "dispatch_fail":
            sys.stdout.write(json.dumps({{"error": "unknown function"}}))
            sys.exit(0)
        data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
        target = parts[2] if len(parts) >= 3 else ""
        data = [c for c in data if str(c.get("id")) != target]
        clients.write_text(json.dumps(data), encoding="utf-8")
        if mode != "never_exit":
            running.write_text("0", encoding="utf-8")
        if exit_json is not None:
            pathlib.Path({str(self.taskbar_json)!r}).write_text(exit_json, encoding="utf-8")
        sys.stdout.write(json.dumps({{"success": True}}))
    elif name in ("minimized", "focusid"):
        data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
        for client in data:
            if len(parts) >= 3 and str(client.get("id")) == parts[2]:
                client["is_visible"] = (name == "focusid")
        clients.write_text(json.dumps(data), encoding="utf-8")
        sys.stdout.write(json.dumps({{"success": True}}))
    else:
        sys.stdout.write(json.dumps({{"error": "unknown function"}}))
sys.exit(0)
""")
        self.flatpak_stub = self.write_stub("flatpak", f"""
import json, pathlib, sys

mode = {mode!r}
clients = pathlib.Path({str(self.clients_file)!r})
running = pathlib.Path({str(self.zen_running_file)!r})
log = pathlib.Path({str(self.flatpak_log)!r})
args = sys.argv[1:]
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\\n")
if args[:1] == ["ps"]:
    if mode == "ps_fail":
        sys.stderr.write("flatpak ps failed\\n")
        sys.exit(1)
    if running.exists() and running.read_text(encoding="utf-8").strip() == "1":
        sys.stdout.write("app.zen_browser.zen\\n")
    sys.exit(0)
if "-taskbar-tab" in args:
    ident = args[args.index("-taskbar-tab") + 1]
    data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
    used = {{str(c.get("id")) for c in data}}
    n = 9001
    while str(n) in used:
        n += 1
    data.append({{
        "id": str(n),
        "appid": "app.zen_browser.zen.webapp-" + ident,
        "is_visible": True,
    }})
    clients.write_text(json.dumps(data), encoding="utf-8")
sys.exit(0)
""")
        return {
            "CASE_OS_MANGO_IPC": str(self.ipc_stub),
            "CASE_OS_FLATPAK": str(self.flatpak_stub),
            "CASE_OS_WEBAPP_WAIT": "5",
            "CASE_OS_WEBAPP_SETTLE": "0",
            "CASE_OS_WEBAPP_QUIT_WAIT": "0.2",
            "CASE_OS_ZEN_RUNNING": None,
        }

    def file_state(self, paths):
        state = {}
        for path in paths:
            if path.is_symlink():
                state[str(path)] = ("link", os.readlink(path))
            elif path.exists():
                state[str(path)] = ("file", path.read_bytes())
            else:
                state[str(path)] = ("missing",)
        return state

    def log_lines(self, path):
        if not path.exists():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def wait_log(self, path, count=1, timeout=4.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            lines = self.log_lines(path)
            if len(lines) >= count:
                return lines
            time.sleep(0.02)
        return self.log_lines(path)

    def run_webapp(self, *args, extra=None):
        env = {"HOME": str(self.home), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        env.setdefault("CASE_OS_ZEN_RUNNING", "0")
        if extra:
            for key, value in extra.items():
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
        return subprocess.run(
            [sys.executable, str(WEBAPP)] + list(args),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )

    def portal_path(self, ident):
        return self.portal / f"app.zen_browser.zen.webapp-{ident}.desktop"

    def appid(self, ident):
        return f"app.zen_browser.zen.webapp-{ident}"

    def test_fix_rewrites_broken_file_only_and_is_idempotent(self):
        broken_id = UUID_A
        fixed_id = UUID_B
        broken_old = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Personal App\n"
            "Exec=flatpak run --command=/app/zen/zen 'app.zen_browser.zen' -taskbar-tab "
            f"{broken_id} -new-window 'https://example.org/app/path?x=1&y=2%20z' "
            "-profile '/home/someone/.var/app/app.zen_browser.zen/.zen/test.default' -container 0\n"
            "StartupWMClass=wrong-class\n"
            "Icon=example\n"
            "Terminal=false\n"
            "\n[Desktop Action NewWindow]\n"
            "Name=New window\n"
            "Exec=flatpak run app.zen_browser.zen --new-window\n"
        )
        broken_path = write_text(self.portal_path(broken_id), broken_old, mode=0o640)
        fixed_text = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Work App\n"
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {fixed_id} "
            '-new-window "https://example.com/work?price=\\$5&tick=\\`x\\`%%20y" -container 0\n'
            f"StartupWMClass={self.appid(fixed_id)}\n"
            "Terminal=false\n"
        )
        fixed_path = write_text(self.portal_path(fixed_id), fixed_text)
        unrelated = write_text(
            self.portal / "another-app.desktop",
            "[Desktop Entry]\nType=Application\nName=Other\nExec=/usr/bin/true\n",
        )
        no_tab = write_text(
            self.portal_path(UUID_C),
            "[Desktop Entry]\nType=Application\nName=No tab\nExec=/usr/bin/true\n",
        )
        unrelated_before = unrelated.read_text(encoding="utf-8")
        no_tab_before = no_tab.read_text(encoding="utf-8")
        fixed_stat_before = fixed_path.stat().st_mtime_ns

        result = self.run_webapp("fix")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        self.assertIn(broken_path.name, result.stdout)

        fixed_by_fix = broken_path.read_text(encoding="utf-8")
        self.assertIn(
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {broken_id} "
            '-new-window "https://example.org/app/path?x=1&y=2%%20z" -container 0\n',
            fixed_by_fix,
        )
        self.assertIn(f"StartupWMClass={self.appid(broken_id)}\n", fixed_by_fix)
        self.assertNotIn("StartupWMClass=wrong-class", fixed_by_fix)
        self.assertIn("Name=Personal App\n", fixed_by_fix)
        self.assertIn("[Desktop Action NewWindow]\nName=New window\n", fixed_by_fix)
        self.assertEqual(stat.S_IMODE(broken_path.stat().st_mode), 0o640)
        self.assertEqual(fixed_path.read_text(encoding="utf-8"), fixed_text)
        self.assertEqual(fixed_path.stat().st_mtime_ns, fixed_stat_before)
        self.assertEqual(unrelated.read_text(encoding="utf-8"), unrelated_before)
        self.assertEqual(no_tab.read_text(encoding="utf-8"), no_tab_before)

        broken_mtime = broken_path.stat().st_mtime_ns
        second = self.run_webapp("fix")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, "")
        self.assertEqual(broken_path.read_text(encoding="utf-8"), fixed_by_fix)
        self.assertEqual(broken_path.stat().st_mtime_ns, broken_mtime)
        self.assertEqual(fixed_path.stat().st_mtime_ns, fixed_stat_before)

    def test_list_reports_states_and_orphans(self):
        broken_id, ok_id, missing_id, orphan_id = UUID_A, UUID_B, UUID_C, UUID_D
        write_text(
            self.taskbar_json,
            json.dumps({
                "taskbarTabs": [
                    {
                        "id": broken_id, "name": "Personal App",
                        "startUrl": "https://example.org/app?secret=1",
                        "scopes": [{"hostname": "example.org"}], "userContextId": 1,
                    },
                    {
                        "id": ok_id, "name": "Work App",
                        "startUrl": "https://example.com/work",
                        "scopes": [{"hostname": "example.com"}], "userContextId": 0,
                    },
                    {
                        "id": missing_id, "name": "Missing App",
                        "startUrl": "https://example.net/missing",
                        "scopes": [{"hostname": "example.net"}], "userContextId": 0,
                    },
                ]
            }),
        )
        write_text(
            self.portal_path(broken_id),
            "[Desktop Entry]\nType=Application\nName=Personal App\n"
            f"Exec=flatpak run --command=/app/zen/zen 'app.zen_browser.zen' -taskbar-tab {broken_id} "
            "-new-window 'https://example.org/app?secret=1' -container 0\n",
        )
        write_text(
            self.portal_path(ok_id),
            "[Desktop Entry]\nType=Application\nName=Work App\n"
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {ok_id} "
            "-new-window https://example.com/work -container 0\n"
            f"StartupWMClass={self.appid(ok_id)}\n",
        )
        write_text(
            self.portal_path(orphan_id),
            "[Desktop Entry]\nType=Application\nName=Orphan App\n"
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {orphan_id} "
            "-new-window https://example.com/orphan -container 0\n"
            f"StartupWMClass={self.appid(orphan_id)}\n",
        )

        result = self.run_webapp("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 4)
        by_id = {}
        for line in lines:
            fields = line.split("\t")
            self.assertEqual(len(fields), 5)
            by_id[fields[2]] = fields
        self.assertEqual(by_id[broken_id], ["Personal App", "example.org", broken_id, "needs fix", "-"])
        self.assertEqual(by_id[ok_id], ["Work App", "example.com", ok_id, "ok", "-"])
        self.assertEqual(by_id[missing_id], ["Missing App", "example.net", missing_id, "no launcher", "-"])
        self.assertEqual(by_id[orphan_id], ["Orphan App", "example.com", orphan_id, "orphan", "-"])
        self.assertNotIn("secret", result.stdout)

        # After fix, the broken entry is ok.
        self.assertEqual(self.run_webapp("fix").returncode, 0)
        result = self.run_webapp("list")
        by_id = {line.split("\t")[2]: line.split("\t") for line in result.stdout.strip().splitlines()}
        self.assertEqual(by_id[broken_id][3], "ok")

    def test_list_and_no_arguments_print_howto_when_empty(self):
        for args in ((), ("list",)):
            result = self.run_webapp(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Add tab to taskbar", result.stdout)
            self.assertIn("URL bar", result.stdout)
            self.assertIn("remove", result.stdout)
            self.assertIn("type a name", result.stdout)

    def test_real_shape_shortcut_desktop_name_and_blank_entry(self):
        app_id, blank_id = UUID_E, UUID_D
        write_text(
            self.taskbar_json,
            json.dumps({
                "version": 1,
                "taskbarTabs": [
                    {
                        "id": app_id,
                        "scopes": [{"hostname": "example.org"}],
                        "userContextId": 0,
                        "startUrl": "https://example.org",
                        "name": "",
                        "shortcutRelativePath": f"{self.appid(app_id)}.desktop",
                    },
                    {
                        "id": blank_id,
                        "scopes": [{"hostname": "example.net"}],
                        "userContextId": 0,
                        "startUrl": "https://example.net",
                        "name": "",
                        "shortcutRelativePath": f"{self.appid(blank_id)}.desktop",
                    },
                ],
            }),
        )
        portal = write_text(
            self.portal_path(app_id),
            "[Desktop Entry]\nType=Application\nName=Example App\n"
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {app_id} "
            "-new-window https://example.org -container 0\n"
            f"StartupWMClass={self.appid(app_id)}\n",
        )
        link = self.apps / f"{self.appid(app_id)}.desktop"
        link.symlink_to(portal)
        icon = write_text(self.icon128 / f"{self.appid(app_id)}.png", "png")

        result = self.run_webapp("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        by_id = {line.split("\t")[2]: line.split("\t") for line in result.stdout.strip().splitlines()}
        self.assertEqual(by_id[app_id], ["Example App", "example.org", app_id, "ok", "-"])
        self.assertEqual(by_id[blank_id], [blank_id, "example.net", blank_id, "no launcher", "-"])

        result = self.run_webapp("remove", "example app", extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.taskbar_json.read_text(encoding="utf-8"))
        self.assertEqual([t["id"] for t in data["taskbarTabs"]], [blank_id])
        self.assertFalse(portal.exists())
        self.assertFalse(link.is_symlink())
        self.assertFalse(icon.exists())

    def test_shortcut_path_must_be_bare_and_falls_back(self):
        write_text(
            self.taskbar_json,
            json.dumps({
                "version": 1,
                "taskbarTabs": [
                    {
                        "id": UUID_A, "name": "", "startUrl": "https://example.org/a",
                        "scopes": [], "shortcutRelativePath": "custom.desktop",
                    },
                    {
                        "id": UUID_B, "name": "", "startUrl": "https://example.com/b",
                        "scopes": [], "shortcutRelativePath": "../escape.desktop",
                    },
                ],
            }),
        )
        write_text(
            self.portal / "custom.desktop",
            "[Desktop Entry]\nType=Application\nName=Custom Name\nExec=/usr/bin/true\n",
        )
        write_text(
            self.home / ".local/share/xdg-desktop-portal/escape.desktop",
            "[Desktop Entry]\nType=Application\nName=Escaped Name\nExec=/usr/bin/true\n",
        )
        write_text(
            self.portal_path(UUID_B),
            "[Desktop Entry]\nType=Application\nName=Default Name\nExec=/usr/bin/true\n",
        )
        result = self.run_webapp("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        by_id = {line.split("\t")[2]: line.split("\t") for line in result.stdout.strip().splitlines()}
        self.assertEqual(by_id[UUID_A][0], "Custom Name")
        self.assertEqual(by_id[UUID_B][0], "Default Name")

    def prepare_remove_fixture(self):
        target_url = "https://example.org/app"
        kept_url = "https://example.com/keep"
        write_text(
            self.taskbar_json,
            '{\n  "version": 7,\n  "taskbarTabs": [\n'
            '    {"id": "' + UUID_A + '", "name": "Shopping App", "startUrl": "' + target_url + '", "scopes": [{"hostname": "example.org"}], "userContextId": 0},\n'
            '    {"id": "' + UUID_B + '", "name": "Keep App", "startUrl": "' + kept_url + '", "scopes": [{"hostname": "example.com"}], "userContextId": 0}\n'
            '  ]\n}\n',
        )
        portal = write_text(
            self.portal_path(UUID_A),
            "[Desktop Entry]\nType=Application\nName=Shopping App\n"
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {UUID_A} "
            "-new-window https://example.org/app -container 0\n"
            f"StartupWMClass={self.appid(UUID_A)}\n",
        )
        kept_portal = write_text(
            self.portal_path(UUID_B),
            "[Desktop Entry]\nType=Application\nName=Keep App\n"
            f"Exec=flatpak run app.zen_browser.zen -taskbar-tab {UUID_B} "
            "-new-window https://example.com/keep -container 0\n"
            f"StartupWMClass={self.appid(UUID_B)}\n",
        )
        link_same_name = self.apps / f"{self.appid(UUID_A)}.desktop"
        link_same_name.symlink_to(portal)
        link_other_name = self.apps / "custom-name.desktop"
        link_other_name.symlink_to(os.path.relpath(portal, self.apps))
        kept_link = self.apps / "unrelated.desktop"
        kept_link.symlink_to(kept_portal)
        regular = write_text(self.apps / "keep-regular.desktop", "[Desktop Entry]\nName=Regular\n")
        icon1 = write_text(self.icon128 / f"{self.appid(UUID_A)}.png", "png")
        icon2 = write_text(self.icon64 / f"{self.appid(UUID_A)}.svg", "svg")
        kept_icon = write_text(self.icon128 / f"{self.appid(UUID_B)}.png", "keep")
        return {
            "portal": portal, "kept_portal": kept_portal,
            "link_same": link_same_name, "link_other": link_other_name,
            "kept_link": kept_link, "regular": regular,
            "icon1": icon1, "icon2": icon2, "kept_icon": kept_icon,
        }

    def test_remove_refuses_while_zen_runs(self):
        paths = self.prepare_remove_fixture()
        result = self.run_webapp(
            "remove",
            "Shopping App",
            extra={
                "CASE_OS_ZEN_RUNNING": "1",
                "CASE_OS_MANGO_IPC": str(self.root / "missing-mango-ipc"),
            },
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("close Zen first", result.stderr)
        self.assertIn("Remove from taskbar", result.stderr)
        for path in (paths["portal"], paths["link_same"], paths["link_other"], paths["icon1"], paths["icon2"]):
            self.assertTrue(path.exists() or path.is_symlink(), path)
        data = json.loads(self.taskbar_json.read_text(encoding="utf-8"))
        self.assertEqual([t["id"] for t in data["taskbarTabs"]], [UUID_A, UUID_B])

    def test_remove_by_name_removes_json_desktop_symlinks_and_icons(self):
        paths = self.prepare_remove_fixture()
        result = self.run_webapp("remove", "shopping app", extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("removed", result.stdout)
        self.assertIn(UUID_A, result.stdout)
        raw = self.taskbar_json.read_text(encoding="utf-8")
        self.assertIn('"version": 7', raw)
        data = json.loads(raw)
        self.assertEqual([t["id"] for t in data["taskbarTabs"]], [UUID_B])
        self.assertIn("Keep App", raw)
        self.assertFalse(paths["portal"].exists())
        self.assertFalse(paths["link_same"].is_symlink())
        self.assertFalse(paths["link_other"].is_symlink())
        self.assertFalse(paths["icon1"].exists())
        self.assertFalse(paths["icon2"].exists())
        self.assertTrue(paths["kept_portal"].exists())
        self.assertTrue(paths["kept_link"].is_symlink())
        self.assertTrue(paths["kept_icon"].exists())
        self.assertTrue(paths["regular"].exists())
        self.assertEqual([p.name for p in self.portal.iterdir()], [paths["kept_portal"].name])
        # No temporary files left beside the rewritten JSON.
        self.assertEqual(sorted(p.name for p in self.taskbar_dir.iterdir()), ["taskbartabs.json"])

        result = self.run_webapp("remove", "Shopping App", extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 1)

    def test_remove_by_id_and_ambiguity(self):
        write_text(
            self.taskbar_json,
            json.dumps({
                "taskbarTabs": [
                    {"id": UUID_A, "name": "Same Name", "startUrl": "https://example.org/a", "scopes": []},
                    {"id": UUID_B, "name": "Same Name", "startUrl": "https://example.com/b", "scopes": []},
                ]
            }),
        )
        result = self.run_webapp("remove", "same name", extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("ambiguous", result.stderr)
        self.assertEqual(len(json.loads(self.taskbar_json.read_text())["taskbarTabs"]), 2)
        result = self.run_webapp("remove", UUID_B, extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.taskbar_json.read_text())
        self.assertEqual([t["id"] for t in data["taskbarTabs"]], [UUID_A])

    def test_remove_with_only_hidden_webapps_reopens_other_hidden(self):
        paths = self.prepare_remove_fixture()
        autostart = write_text(self.autostart_file(UUID_A), "auto\n")
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": False},
        ])
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        killed = [
            line for line in self.log_lines(self.ipc_log)
            if len(line) == 2 and line[0] == "dispatch" and line[1].startswith("killclient,")
        ]
        self.assertEqual(
            killed,
            [
                ["dispatch", "killclient,client,11"],
                ["dispatch", "killclient,client,22"],
            ],
        )
        self.assertFalse(paths["portal"].exists())
        self.assertFalse(autostart.exists())
        self.assertIn(str(autostart), result.stdout)
        self.assertTrue(paths["kept_portal"].exists())
        launches = [line for line in self.log_lines(self.flatpak_log) if "-taskbar-tab" in line]
        self.assertEqual(
            launches,
            [[
                "run", "app.zen_browser.zen", "-taskbar-tab", UUID_B,
                "-new-window", "https://example.com/keep", "-container", "0",
            ]],
        )
        clients = json.loads(self.clients_file.read_text(encoding="utf-8"))
        self.assertEqual(
            [(client["appid"], client["is_visible"]) for client in clients],
            [(self.appid(UUID_B), False)],
        )

    def test_remove_reopens_other_visible_webapp_visibly(self):
        paths = self.prepare_remove_fixture()
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": True},
        ])
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(paths["portal"].exists())
        deadline = time.time() + 4.0
        launches = []
        while time.time() < deadline:
            launches = [
                line for line in self.log_lines(self.flatpak_log)
                if "-taskbar-tab" in line
            ]
            if launches:
                break
            time.sleep(0.02)
        self.assertEqual(
            launches,
            [[
                "run", "app.zen_browser.zen", "-taskbar-tab", UUID_B,
                "-new-window", "https://example.com/keep", "-container", "0",
            ]],
        )
        clients = json.loads(self.clients_file.read_text(encoding="utf-8"))
        self.assertEqual(
            [(client["appid"], client["is_visible"]) for client in clients],
            [(self.appid(UUID_B), True)],
        )
        ipc = self.log_lines(self.ipc_log)
        self.assertFalse(any(
            line[:1] == ["dispatch"] and line[1].startswith("minimized,")
            for line in ipc
        ))

    def test_remove_reopens_webapp_on_another_workspace_visibly(self):
        self.prepare_remove_fixture()
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False, "is_minimized": True},
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": False, "is_minimized": False},
        ])
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.wait_log(self.flatpak_log, 1)
        self.assertFalse(any(
            line[:1] == ["dispatch"] and line[1].startswith("minimized,")
            for line in self.log_lines(self.ipc_log)
        ))

    def test_remove_keeps_what_zen_saves_while_exiting(self):
        self.prepare_remove_fixture()
        data = json.loads(self.taskbar_json.read_text())
        data["savedOnExit"] = True
        data["taskbarTabs"].reverse()
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
        ], exit_json=json.dumps(data))
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.taskbar_json.read_text())
        self.assertIs(data.get("savedOnExit"), True)
        self.assertEqual([t["id"] for t in data["taskbarTabs"]], [UUID_B])

    def test_remove_reopens_webapps_when_json_is_unreadable_after_exit(self):
        paths = self.prepare_remove_fixture()
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": False},
        ], exit_json="{broken")
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(paths["portal"].exists())
        self.assertEqual(self.taskbar_json.read_text(), "{broken")
        clients = json.loads(self.clients_file.read_text(encoding="utf-8"))
        self.assertEqual(
            sorted(client["appid"] for client in clients),
            sorted([self.appid(UUID_A), self.appid(UUID_B)]),
        )

    def test_remove_refuses_with_normal_zen_window_open(self):
        paths = self.prepare_remove_fixture()
        watched = [
            self.taskbar_json, paths["portal"], paths["kept_portal"],
            paths["link_same"], paths["link_other"], paths["icon1"], paths["icon2"],
        ]
        before = self.file_state(watched)
        extra = self.setup_remove_tools([
            {"id": "10", "appid": "app.zen_browser.zen", "is_visible": True},
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
        ])
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 1)
        self.assertIn("normal Zen window is open", result.stderr)
        self.assertIn("close Zen first", result.stderr)
        self.assertFalse(any(
            line and line[0] == "dispatch"
            for line in self.log_lines(self.ipc_log)
        ))
        self.assertFalse(any(
            "-taskbar-tab" in line
            for line in self.log_lines(self.flatpak_log)
        ))
        self.assertEqual(self.file_state(watched), before)

    def test_remove_reopens_and_keeps_files_when_zen_does_not_exit(self):
        paths = self.prepare_remove_fixture()
        autostart = write_text(self.autostart_file(UUID_A), "auto\n")
        watched = [
            self.taskbar_json, paths["portal"], paths["kept_portal"],
            paths["link_same"], paths["link_other"], paths["icon1"], paths["icon2"],
            autostart,
        ]
        before = self.file_state(watched)
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": False},
        ], mode="never_exit")
        started = time.monotonic()
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 1)
        self.assertIn("did not exit", result.stderr)
        self.assertLess(elapsed, 3.0)
        self.assertEqual(self.file_state(watched), before)
        launches = [line for line in self.log_lines(self.flatpak_log) if "-taskbar-tab" in line]
        self.assertEqual(
            [line[line.index("-taskbar-tab") + 1] for line in launches],
            [UUID_A, UUID_B],
        )
        clients = json.loads(self.clients_file.read_text(encoding="utf-8"))
        self.assertEqual(
            sorted((client["appid"], client["is_visible"]) for client in clients),
            sorted([
                (self.appid(UUID_A), False),
                (self.appid(UUID_B), False),
            ]),
        )

    def test_remove_refuses_when_flatpak_ps_fails(self):
        paths = self.prepare_remove_fixture()
        watched = [
            self.taskbar_json, paths["portal"], paths["kept_portal"],
            paths["link_same"], paths["link_other"], paths["icon1"], paths["icon2"],
        ]
        before = self.file_state(watched)
        extra = self.setup_remove_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": False},
        ], mode="ps_fail")
        result = self.run_webapp("remove", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot tell whether Zen is running", result.stderr)
        self.assertEqual(self.file_state(watched), before)
        self.assertFalse(any(
            line and line[0] == "dispatch"
            for line in self.log_lines(self.ipc_log)
        ))
        self.assertFalse(any(
            "-taskbar-tab" in line
            for line in self.log_lines(self.flatpak_log)
        ))

    def test_remove_deletes_autostart_with_and_without_zen_and_orphan(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        autostart = write_text(self.autostart_file(UUID_A), "auto\n")
        result = self.run_webapp("remove", "Shopping App", extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(autostart.exists())
        self.assertIn(str(autostart), result.stdout)

        self.write_tabs([(UUID_B, "Keep App")])
        self.write_launcher(UUID_B, "Keep App")
        autostart = write_text(self.autostart_file(UUID_B), "auto\n")
        extra = self.setup_remove_tools([
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": False},
        ])
        result = self.run_webapp("remove", "Keep App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(autostart.exists())
        self.assertIn(str(autostart), result.stdout)

        self.write_tabs([])
        self.write_launcher(UUID_D, "Orphan App")
        autostart = write_text(self.autostart_file(UUID_D), "auto\n")
        result = self.run_webapp("remove", "Orphan App", extra={"CASE_OS_ZEN_RUNNING": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(autostart.exists())
        self.assertIn(str(autostart), result.stdout)

    def autostart_file(self, ident):
        return self.home / ".config/autostart" / f"case-os-webapp-{ident}.desktop"

    def test_autostart_writes_exact_file_and_is_idempotent(self):
        self.write_tabs([(UUID_A, "Shopping App", "https://example.org/app")])
        self.write_launcher(UUID_A, "Shopping App")
        result = self.run_webapp("autostart", "shopping app")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("webapp: Shopping App starts hidden at login", result.stdout)
        path = self.autostart_file(UUID_A)
        expected = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Shopping App (background)\n"
            "Comment=Starts the Shopping App web app hidden at login (case-os webapp autostart)\n"
            f"Exec=/usr/libexec/case-os/webapp start --hidden {UUID_A}\n"
            "NoDisplay=true\n"
            f"X-case-os-webapp={UUID_A}\n"
        )
        self.assertEqual(path.read_text(encoding="utf-8"), expected)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
        mtime = path.stat().st_mtime_ns
        second = self.run_webapp("autostart", UUID_A)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout.strip(), "webapp: Shopping App starts hidden at login")
        self.assertEqual(path.read_text(encoding="utf-8"), expected)
        self.assertEqual(path.stat().st_mtime_ns, mtime)

    def test_autostart_off_removes_entry_and_stale_entry(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        self.assertEqual(self.run_webapp("autostart", UUID_A).returncode, 0)
        path = self.autostart_file(UUID_A)
        self.assertTrue(path.exists())
        result = self.run_webapp("autostart", "--off", "Shopping App")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("removed", result.stdout)
        self.assertFalse(path.exists())
        again = self.run_webapp("autostart", "--off", "Shopping App")
        self.assertEqual(again.returncode, 1)

        stale = write_text(self.autostart_file(UUID_D), "stale\n")
        result = self.run_webapp("autostart", "--off", UUID_D)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("removed", result.stdout)
        self.assertFalse(stale.exists())

    def test_autostart_refuses_orphan_and_no_launcher(self):
        self.write_tabs([(UUID_C, "Missing App")])
        result = self.run_webapp("autostart", "Missing App")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no launcher", result.stderr)
        self.assertFalse(self.autostart_file(UUID_C).exists())

        self.write_launcher(UUID_D, "Orphan App")
        result = self.run_webapp("autostart", "Orphan App")
        self.assertEqual(result.returncode, 1)
        self.assertIn("orphan", result.stderr)
        self.assertFalse(self.autostart_file(UUID_D).exists())

    def test_list_fifth_column_and_missing_row(self):
        self.write_tabs([(UUID_A, "With Auto"), (UUID_B, "Without Auto")])
        self.write_launcher(UUID_A, "With Auto")
        self.write_launcher(UUID_B, "Without Auto")
        self.write_launcher(UUID_D, "Orphan App")
        write_text(self.autostart_file(UUID_A), "x\n")
        write_text(self.autostart_file(UUID_E), "x\n")
        result = self.run_webapp("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [line.split("\t") for line in result.stdout.strip().splitlines()]
        by_id = {row[2]: row for row in rows}
        self.assertTrue(all(len(row) == 5 for row in rows))
        self.assertEqual(by_id[UUID_A], ["With Auto", "example.org", UUID_A, "ok", "autostart"])
        self.assertEqual(by_id[UUID_B], ["Without Auto", "example.org", UUID_B, "ok", "-"])
        self.assertEqual(by_id[UUID_D], ["Orphan App", "example.org", UUID_D, "orphan", "-"])
        self.assertEqual(by_id[UUID_E], [UUID_E, "", UUID_E, "missing", "autostart"])

    def test_start_hidden_launches_and_minimizes(self):
        url = "https://example.org/app?x=1"
        self.write_tabs([(UUID_A, "Shopping App", url)])
        self.write_launcher(UUID_A, "Shopping App", url=url, container=2, broken=True)
        extra = self.setup_webapp_tools([])
        result = self.run_webapp("start", "--hidden", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        flatpak = self.log_lines(self.flatpak_log)
        self.assertEqual(len(flatpak), 1)
        self.assertEqual(
            flatpak[0],
            ["run", "app.zen_browser.zen", "-taskbar-tab", UUID_A, "-new-window", url, "-container", "2"],
        )
        ipc = self.log_lines(self.ipc_log)
        self.assertIn(["dispatch", "minimized,client,9001"], ipc)
        self.assertGreaterEqual(sum(1 for line in ipc if line == ["get", "all-clients"]), 2)

    def test_start_hidden_existing_client_does_not_launch(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        extra = self.setup_webapp_tools([
            {"id": "77", "appid": self.appid(UUID_A), "is_visible": False},
        ])
        result = self.run_webapp("start", "--hidden", UUID_A, extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.flatpak_log.exists())
        ipc = self.log_lines(self.ipc_log)
        self.assertEqual(ipc, [["get", "all-clients"]])

    def test_start_hidden_rehides_client_that_reappears(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        extra = self.setup_webapp_tools([], after_minimize="reshow")
        settle = 0.6
        extra["CASE_OS_WEBAPP_SETTLE"] = str(settle)
        started = time.monotonic()
        result = self.run_webapp("start", "--hidden", "Shopping App", extra=extra)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 0, result.stderr)
        ipc = self.log_lines(self.ipc_log)
        minimizes = [
            line for line in ipc
            if line == ["dispatch", "minimized,client,9001"]
        ]
        self.assertEqual(len(minimizes), 2)
        self.assertIn("hidden again 1 time(s) after it reappeared", result.stderr)
        self.assertLessEqual(elapsed, settle + 2.0)

    def test_start_hidden_stops_when_client_vanishes_during_settle(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        extra = self.setup_webapp_tools([], after_minimize="vanish")
        extra["CASE_OS_WEBAPP_SETTLE"] = "10"
        started = time.monotonic()
        result = self.run_webapp("start", "--hidden", "Shopping App", extra=extra)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 5.0)

    def test_hidden_starts_serialize_with_start_lock(self):
        self.write_tabs([(UUID_A, "First App"), (UUID_B, "Second App")])
        self.write_launcher(UUID_A, "First App")
        self.write_launcher(UUID_B, "Second App")
        runtime = self.root / "runtime"
        runtime.mkdir(mode=0o700)
        events = self.root / "events.jsonl"
        clients = self.root / "clients.json"
        write_text(clients, "[]")
        flatpak = self.write_stub("flatpak", f"""
import json, os, pathlib, sys, time
events = pathlib.Path({str(events)!r})
clients = pathlib.Path({str(clients)!r})
args = sys.argv[1:]
ident = args[args.index("-taskbar-tab") + 1] if "-taskbar-tab" in args else ""
with events.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"event": "launch", "app": ident, "t": time.monotonic()}}) + "\\n")
time.sleep(0.3)
data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
data.append({{
    "id": "90" + ident[-1],
    "appid": "app.zen_browser.zen.webapp-" + ident,
    "is_visible": True,
}})
tmp = clients.with_name(clients.name + "." + str(os.getpid()))
tmp.write_text(json.dumps(data), encoding="utf-8")
os.replace(tmp, clients)
""")
        ipc = self.write_stub("mango-ipc", f"""
import json, os, pathlib, sys, time
events = pathlib.Path({str(events)!r})
clients = pathlib.Path({str(clients)!r})
args = sys.argv[1:]
if args[:2] == ["get", "all-clients"]:
    data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
    sys.stdout.write(json.dumps({{"clients": data}}))
elif args[:1] == ["dispatch"]:
    parts = args[1].split(",") if len(args) > 1 else []
    if parts and parts[0] in ("minimized", "focusid") and len(parts) >= 3:
        data = json.loads(clients.read_text(encoding="utf-8")) if clients.exists() else []
        for client in data:
            if str(client.get("id")) == parts[2]:
                client["is_visible"] = parts[0] == "focusid"
                if parts[0] == "minimized":
                    ident = client.get("appid", "").split("webapp-", 1)[-1]
                    with events.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps({{
                            "event": "minimized", "app": ident, "t": time.monotonic()
                        }}) + "\\n")
        tmp = clients.with_name(clients.name + "." + str(os.getpid()))
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, clients)
    sys.stdout.write(json.dumps({{"success": True}}))
sys.exit(0)
""")
        env = {
            "HOME": str(self.home),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "CASE_OS_ZEN_RUNNING": "0",
            "CASE_OS_FLATPAK": str(flatpak),
            "CASE_OS_MANGO_IPC": str(ipc),
            "XDG_RUNTIME_DIR": str(runtime),
            "CASE_OS_WEBAPP_WAIT": "5",
            "CASE_OS_WEBAPP_SETTLE": "0",
        }
        procs = [
            subprocess.Popen(
                [sys.executable, str(WEBAPP), "start", "--hidden", name],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for name in ("First App", "Second App")
        ]
        outputs = [proc.communicate(timeout=8) for proc in procs]
        for proc, (_, stderr) in zip(procs, outputs):
            self.assertEqual(proc.returncode, 0, stderr)
        log = self.log_lines(events)
        launches = {e["app"]: e["t"] for e in log if e["event"] == "launch"}
        minimized = {e["app"]: e["t"] for e in log if e["event"] == "minimized"}
        self.assertEqual(set(launches), {UUID_A, UUID_B})
        self.assertEqual(set(minimized), {UUID_A, UUID_B})
        self.assertTrue(
            minimized[UUID_A] <= launches[UUID_B]
            or minimized[UUID_B] <= launches[UUID_A],
            log,
        )
        lock_path = runtime / "case-os-webapp-start.lock"
        self.assertEqual(stat.S_IMODE(lock_path.stat().st_mode), 0o600)

    def test_start_hidden_releases_lock_before_settle(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        runtime = self.root / "runtime"
        runtime.mkdir(mode=0o700)
        extra = self.setup_webapp_tools([])
        extra.update({
            "XDG_RUNTIME_DIR": str(runtime),
            "CASE_OS_WEBAPP_WAIT": "5",
            "CASE_OS_WEBAPP_SETTLE": "1.0",
        })
        env = {"HOME": str(self.home), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        env.setdefault("CASE_OS_ZEN_RUNNING", "0")
        env.update(extra)
        proc = subprocess.Popen(
            [sys.executable, str(WEBAPP), "start", "--hidden", "Shopping App"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.time() + 4
        while time.time() < deadline:
            if any(
                line == ["dispatch", "minimized,client,9001"]
                for line in self.log_lines(self.ipc_log)
            ):
                break
            time.sleep(0.02)
        else:
            proc.kill()
            self.fail("hidden start never minimized the window")
        self.assertIsNone(proc.poll())
        lock_path = runtime / "case-os-webapp-start.lock"
        self.assertTrue(lock_path.exists())
        self.assertEqual(stat.S_IMODE(lock_path.stat().st_mode), 0o600)
        fd = os.open(lock_path, os.O_RDWR)
        try:
            free_deadline = time.monotonic() + 0.4
            acquired = False
            while time.monotonic() < free_deadline:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except BlockingIOError:
                    time.sleep(0.01)
            self.assertTrue(acquired, "start lock was still held in the settle loop")
            self.assertIsNone(proc.poll())
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
        proc.communicate(timeout=4)
        self.assertEqual(proc.returncode, 0)

    def test_start_hidden_gives_up_when_lock_is_held(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        runtime = self.root / "runtime"
        runtime.mkdir(mode=0o700)
        lock_path = runtime / "case-os-webapp-start.lock"
        extra = self.setup_webapp_tools([])
        extra.update({
            "XDG_RUNTIME_DIR": str(runtime),
            "CASE_OS_WEBAPP_WAIT": "0.4",
            "CASE_OS_WEBAPP_SETTLE": "0",
        })
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            started = time.monotonic()
            result = self.run_webapp("start", "--hidden", "Shopping App", extra=extra)
            elapsed = time.monotonic() - started
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreaterEqual(elapsed, 0.3)
        self.assertLess(elapsed, 4.0)
        self.assertEqual(len(self.log_lines(self.flatpak_log)), 1)
        lock_lines = [
            line for line in result.stderr.splitlines() if "lock" in line.lower()
        ]
        self.assertEqual(len(lock_lines), 1, result.stderr)

    def test_toggle_name_for_three_states(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        extra = self.setup_webapp_tools([])
        appid = self.appid(UUID_A)

        result = self.run_webapp("toggle", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        flatpak = self.wait_log(self.flatpak_log, 1)
        self.assertEqual(
            flatpak,
            [["run", "app.zen_browser.zen", "-taskbar-tab", UUID_A,
              "-new-window", "https://example.org/app", "-container", "0"]],
        )

        self.flatpak_log.unlink()
        self.ipc_log.unlink()
        write_text(self.clients_file, json.dumps([
            {"id": "100", "appid": appid, "is_visible": True},
            {"id": "101", "appid": appid, "is_visible": False},
        ]))
        result = self.run_webapp("toggle", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        ipc = self.log_lines(self.ipc_log)
        dispatches = [line for line in ipc if line and line[0] == "dispatch"]
        self.assertEqual(dispatches, [["dispatch", "minimized,client,100"]])
        self.assertFalse(self.flatpak_log.exists())

        self.ipc_log.unlink()
        write_text(self.clients_file, json.dumps([
            {"id": "200", "appid": appid, "is_visible": False},
        ]))
        result = self.run_webapp("toggle", UUID_A, extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        ipc = self.log_lines(self.ipc_log)
        self.assertIn(["dispatch", "focusid,client,200"], ipc)
        self.assertFalse(self.flatpak_log.exists())

    def test_toggle_picker_picks_second_row(self):
        self.write_tabs([(UUID_A, "First App"), (UUID_B, "Second App")])
        self.write_launcher(UUID_A, "First App")
        self.write_launcher(UUID_B, "Second App")
        extra = self.setup_webapp_tools([
            {"id": "11", "appid": self.appid(UUID_A), "is_visible": True},
            {"id": "22", "appid": self.appid(UUID_B), "is_visible": False},
        ])
        record = self.root / "menu.json"
        menu = self.write_stub("menu", f"""
import json, pathlib, sys

rec = pathlib.Path({str(record)!r})
rec.write_text(json.dumps({{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}), encoding="utf-8")
print("1")
""")
        extra["CASE_OS_MENU"] = str(menu)
        result = self.run_webapp("toggle", extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        menu_record = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual(menu_record["argv"], ["--index", "Web apps"])
        self.assertEqual(menu_record["stdin"], "First App — shown\nSecond App — hidden\n")
        ipc = self.log_lines(self.ipc_log)
        self.assertIn(["dispatch", "focusid,client,22"], ipc)
        self.assertFalse(self.flatpak_log.exists())

    def test_toggle_dispatch_error_exits_one(self):
        self.write_tabs([(UUID_A, "Shopping App")])
        self.write_launcher(UUID_A, "Shopping App")
        extra = self.setup_webapp_tools()
        failing = self.write_stub("mango-ipc-fail", f"""
import json, sys
args = sys.argv[1:]
if args[:2] == ["get", "all-clients"]:
    client = {{"id": "300", "appid": {self.appid(UUID_A)!r}, "is_visible": False}}
    sys.stdout.write(json.dumps({{"clients": [client]}}))
elif args[:1] == ["dispatch"]:
    sys.stdout.write(json.dumps({{"error": "unknown function"}}))
sys.exit(0)
""")
        extra["CASE_OS_MANGO_IPC"] = str(failing)
        result = self.run_webapp("toggle", "Shopping App", extra=extra)
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown function", result.stderr)
        self.assertFalse(self.flatpak_log.exists())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
