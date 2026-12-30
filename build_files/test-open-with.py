#!/usr/bin/env python3
"""Tests for the open-with helper.

    python3 -B build_files/test-open-with.py [LIBEXEC_DIR]

The default LIBEXEC_DIR is system_files/usr/libexec/case-os relative to the repository. Every run gets
its own HOME, XDG directories, desktop entries, menu, notify-send, ghostty, flatpak and xdg-open, and no
session bus but a private one, so nothing of the session is read or started. GLib, xdg-mime and the
shared MIME database are the real ones.
"""

import json
import os
import pty
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
LIB_DIR = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
    else REPO / "system_files/usr/libexec/case-os"
)
OPEN_WITH = LIB_DIR / "open-with"
KEYMAP = LIB_DIR.parents[1] / "share/case-os/yazi/keymap.toml"

OTHER = "Other application..."
SET_PNG = "Set the default for image/png..."
ESCAPE = "<escape>"

# Writes its arguments, NUL-terminated, to one new file per run.
RECORD = """#!/bin/sh
for arg in "${0##*/}" "$@"; do printf '%s\\0' "$arg"; done > "$RECORD_DIR/$$.part"
mv "$RECORD_DIR/$$.part" "$RECORD_DIR/$$.run"
"""

MENU = """#!/usr/bin/python3 -I
import json, os, sys
rows = sys.stdin.buffer.read().decode().splitlines()
with open(os.environ["MENU_LOG"], "a") as log:
    print(json.dumps({"prompt": sys.argv[-1], "rows": rows}), file=log)
with open(os.environ["MENU_ANSWERS"]) as file:
    answers = json.load(file)
answer = answers.pop(0)
with open(os.environ["MENU_ANSWERS"], "w") as file:
    json.dump(answers, file)
if answer == "<escape>":
    sys.exit(1)
if answer == "<broken>":
    sys.exit(127)
print(rows.index(answer))
"""

BUS_APP = """
import os, sys
from gi.repository import Gio, GLib
node = Gio.DBusNodeInfo.new_for_xml('''<node><interface name="org.freedesktop.Application">
<method name="Open"><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/></method>
</interface></node>''')
def call(bus, sender, path, interface, method, args, invocation):
    with open(os.path.join(os.environ["RECORD_DIR"], "bus.run"), "w") as file:
        file.write("".join(uri + "\\0" for uri in ["bus", *args.unpack()[0]]))
    invocation.return_value(None)
    GLib.timeout_add(100, loop.quit)
def ready(bus, name):
    bus.register_object("/org/example/Bus", node.interfaces[0], call)
loop = GLib.MainLoop()
Gio.bus_own_name(Gio.BusType.SESSION, "org.example.Bus", 0, ready, None, None)
loop.run()
"""


class OpenWithTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="open-with-test."))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for name in ("home", "config", "data/applications", "etc", "sys/applications", "bin", "record", "files"):
            (self.root / name).mkdir(parents=True)
        (self.root / "run").mkdir(mode=0o700)
        (self.root / "sys/mime").symlink_to("/usr/share/mime")
        self.config = self.root / "config/mimeapps.list"
        self.files = self.root / "files"
        self.cache = {}
        for name in ("rec", "rec2", "hidden", "ghostty", "flatpak", "xdg-open", "notify-send"):
            self.program(name, RECORD)
        self.program("menu", MENU)
        self.env = {
            "PATH": f"{self.root}/bin:/usr/bin:/bin",
            "HOME": f"{self.root}/home",
            "XDG_CONFIG_HOME": f"{self.root}/config",
            "XDG_CONFIG_DIRS": f"{self.root}/etc",
            "XDG_DATA_HOME": f"{self.root}/data",
            "XDG_DATA_DIRS": f"{self.root}/sys",
            "XDG_RUNTIME_DIR": f"{self.root}/run",
            "XDG_CURRENT_DESKTOP": "mango",
            "LC_ALL": "C.UTF-8",
            "RECORD_DIR": f"{self.root}/record",
            "MENU_LOG": f"{self.root}/menu.log",
            "MENU_ANSWERS": f"{self.root}/menu.answers",
            "CASE_OS_MENU": f"{self.root}/bin/menu",
        }
        self.entry("viewer", "rec %F", "image/png;image/jpeg;", Name="Viewer")
        self.entry("folder", "hidden %F", "image/png;", Name="Folder viewer", NoDisplay="true")
        self.entry("text", "rec2 %U", "text/plain;", Name="Text")
        self.entry("painter", "rec2 %f", "", Name="Painter")
        self.entry("nofile", "rec2", "", Name="Takes no file")
        (self.root / "etc/mimeapps.list").write_text("[Default Applications]\nimage/png=folder.desktop\n")
        self.png = self.file("a.png")

    # Fixture helpers

    def program(self, name, text):
        path = self.root / "bin" / name
        path.write_text(text)
        path.chmod(0o755)

    def entry(self, name, command, mimes, where="sys", **keys):
        lines = ["[Desktop Entry]", "Type=Application", f"Exec={command}", f"MimeType={mimes}"]
        lines += [f"{key.replace('_', '-')}={value}" for key, value in ({"Name": name} | keys).items()]
        (self.root / where / "applications" / f"{name}.desktop").write_text("\n".join(lines) + "\n")
        cache = self.cache.setdefault(where, {})
        for mime in filter(None, mimes.split(";")):
            cache.setdefault(mime, []).append(f"{name}.desktop")
        (self.root / where / "applications/mimeinfo.cache").write_text(
            "[MIME Cache]\n" + "".join(f"{mime}={';'.join(ids)};\n" for mime, ids in cache.items())
        )

    def file(self, name, data=b"\x89PNG\r\n\x1a\n"):
        path = os.path.join(os.fsencode(self.files), os.fsencode(name))
        with open(path, "wb") as file:
            file.write(data)
        return os.fsdecode(path)

    # Running

    def run_it(self, *args, answers=(), cwd=None, **env):
        Path(self.env["MENU_ANSWERS"]).write_text(json.dumps(list(answers)))
        Path(self.env["MENU_LOG"]).write_text("")
        environment = {key: value for key, value in (self.env | env).items() if value is not None}
        result = subprocess.run(
            [sys.executable, "-B", str(OPEN_WITH), *args],
            env=environment, cwd=cwd or self.files, stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=False,
        )
        self.stdout = result.stdout.decode("utf-8", "replace")
        self.stderr = result.stderr.decode("utf-8", "replace")
        self.menus = [json.loads(line) for line in Path(self.env["MENU_LOG"]).read_text().splitlines()]
        self.assertNotIn("Traceback", self.stderr)
        self.assertEqual(json.loads(Path(self.env["MENU_ANSWERS"]).read_text()), [], "a menu was not shown")
        return result.returncode

    def listed(self, *args):
        self.assertEqual(self.run_it("--list", *args), 0, self.stderr)
        return [tuple(line.split("\t")) for line in self.stdout.splitlines()]

    def records(self):
        runs = []
        for path in (self.root / "record").glob("*.run"):
            runs.append([os.fsdecode(arg) for arg in path.read_bytes().split(b"\0")[:-1]])
        return sorted(runs)

    def ran(self, count=1):
        """The argv of each program started, once there are `count`, without the notifications."""
        until = time.monotonic() + 10
        while time.monotonic() < until:
            runs = [run for run in self.records() if run[0] != "notify-send"]
            if len(runs) >= count:
                return runs
            time.sleep(0.02)
        self.fail(f"started {runs}, expected {count}")

    def notes(self, count=1):
        until = time.monotonic() + 10
        while time.monotonic() < until:
            notes = [run[-1] for run in self.records() if run[0] == "notify-send"]
            if len(notes) >= count:
                return notes
            time.sleep(0.02)
        self.fail(f"{notes}, expected {count} notifications")

    def assert_nothing_happened(self):
        time.sleep(0.2)
        self.assertEqual(self.records(), [])
        self.assertFalse(self.config.exists())

    def xdg_default(self, mime):
        return subprocess.run(
            ["xdg-mime", "query", "default", mime], env=self.env, capture_output=True, text=True, timeout=10, check=False
        ).stdout.strip()

    # The choices

    def test_default_first_then_registered_then_parents(self):
        self.entry("python", "rec %F", "text/x-python;", Name="Python")
        script = self.file("x.py", b"print(1)\n")
        self.assertEqual(self.listed(self.png), [
            ("folder.desktop", "Folder viewer", "default"), ("viewer.desktop", "Viewer", ""),
        ])
        self.assertEqual(self.listed(script), [
            ("python.desktop", "Python", "default"), ("text.desktop", "Text", ""),
        ])
        self.assertEqual(self.listed(self.png), self.listed(self.png))

    def test_default_is_the_one_xdg_mime_names(self):
        cases = {"image/png": self.png, "image/jpeg": self.file("a.jpg", b"\xff\xd8\xff\xe0"),
                 "text/plain": self.file("a.txt", b"hi\n")}
        for mime, path in cases.items():
            self.assertEqual(self.listed(path)[0][::2], (self.xdg_default(mime), "default"))
        self.config.write_text("[Default Applications]\nimage/png=gone.desktop;viewer.desktop;\n")
        self.assertEqual(self.xdg_default("image/png"), "viewer.desktop")
        self.assertEqual(self.listed(self.png)[0], ("viewer.desktop", "Viewer", "default"))

    def test_hidden_entries(self):
        self.entry("deleted", "rec %F", "image/png;", Hidden="true")
        self.entry("viewer", "rec %F", "image/png;", where="data", Hidden="true")
        self.assertEqual([row[0] for row in self.listed(self.png)], ["folder.desktop"])
        self.run_it(self.png, answers=[OTHER, ESCAPE])
        self.assertEqual(self.menus[1]["rows"], ["Painter", "Text"])

    def test_picker_rows_and_title(self):
        self.entry("viewer2", "rec %F", "image/png;", Name="Viewer")
        self.assertEqual(self.run_it(self.png, answers=[ESCAPE]), 0)
        self.assertEqual(self.menus, [{
            "prompt": "Open a.png (image/png) with",
            "rows": ["Folder viewer (default)", "Viewer · viewer", "Viewer · viewer2", OTHER, SET_PNG],
        }])
        self.assert_nothing_happened()

    def test_labels_are_one_clean_line(self):
        self.entry("viewer", "rec %F", "image/png;", Name="Bad\\n\u202eName\x1b[31m")
        path = self.file(b"new\nline\xff\x1b.png")
        self.run_it(path, answers=[ESCAPE])
        self.assertEqual(self.menus[0]["prompt"], "Open new line\ufffd .png (image/png) with")
        self.assertIn("Bad Name [31m", self.menus[0]["rows"])
        self.assertEqual(len(self.menus[0]["rows"]), 4)

    def test_type_with_no_application(self):
        self.run_it(self.file("x.zip", b"PK\x03\x04"), answers=[ESCAPE])
        self.assertEqual(self.menus[0]["rows"], [OTHER, "Set the default for application/zip..."])

    def test_directory(self):
        self.entry("files", "rec %U", "inode/directory;", Name="Files")
        self.assertEqual(self.run_it(".", answers=["Files (default)"]), 0)
        self.assertEqual(self.menus[0]["prompt"], "Open files (inode/directory) with")
        self.assertEqual(self.ran(), [["rec", str(self.files)]])

    # Launching

    def test_exact_arguments_for_odd_names(self):
        names = [b"a b.png", b"quo'te\".png", b"new\nline.png", b"-dash.png", b"\xff\xfe.png", b"%f %U $HOME `id`.png",
                 b"#hash;&|.png", "\u00e9\u4e2d.png".encode(), b"back\\slash.png", b"a%20b.png", b"http:x.png"]
        paths = [self.file(name) for name in names]
        self.assertEqual(self.run_it("--", *paths, answers=["Viewer"]), 0)
        self.assertEqual(self.ran(), [["rec", *paths]])
        for path in (self.root / "record").iterdir():
            path.unlink()
        self.run_it("--", "-dash.png", "http:x.png", answers=["Viewer"])
        self.assertEqual(self.ran(), [["rec", f"{self.files}/-dash.png", f"{self.files}/http:x.png"]])

    def test_parent_directory_after_a_symlink(self):
        (self.root / "real/deep").mkdir(parents=True)
        (self.root / "real/b.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (self.files / "link").symlink_to(self.root / "real/deep")
        self.run_it("link/../b.png", answers=["Viewer"])
        self.assertEqual(self.ran(), [["rec", f"{self.root}/real/b.png"]])

    def test_one_launch_per_file_only_when_the_app_takes_one(self):
        self.entry("single", "rec2 -f %f", "image/png;", Name="Single")
        other = self.file("b.png")
        self.run_it(self.png, other, answers=["Single"])
        self.assertEqual(self.menus[0]["prompt"], "Open 2 files (image/png) with")
        self.assertEqual(self.ran(2), [["rec2", "-f", self.png], ["rec2", "-f", other]])

    def test_mixed_types(self):
        self.entry("both", "rec %F", "image/png;text/plain;", Name="Both")
        text = self.file("a.txt", b"hi\n")
        self.assertEqual(self.listed(text, self.png), [("both.desktop", "Both", "")])
        self.run_it(self.png, text, answers=["Both"])
        self.assertEqual(self.menus, [{"prompt": "Open 2 files (2 types) with", "rows": ["Both", OTHER]}])
        self.assertEqual(self.ran(), [["rec", self.png, text]])
        self.assertFalse(self.config.exists())

    def test_default_of_only_one_type_is_not_marked(self):
        jpeg = self.file("a.jpg", b"\xff\xd8\xff\xe0")
        self.assertEqual(self.listed(jpeg), [("viewer.desktop", "Viewer", "default")])
        for paths in ((jpeg, self.png), (self.png, jpeg)):
            self.assertEqual(self.listed(*paths), [("viewer.desktop", "Viewer", "")])

    def test_nothing_in_common_goes_to_other(self):
        text = self.file("a.txt", b"hi\n")
        self.assertEqual(self.listed(self.png, text), [])
        self.run_it(self.png, text, answers=["Text"])
        self.assertEqual(self.menus[0]["rows"], ["Painter", "Text", "Viewer"])
        self.assertEqual(self.ran(), [["rec2", self.png, text]])
        # Only the type that did not have it.
        self.assertEqual(self.config.read_text(), "[Added Associations]\nimage/png=text.desktop;\n")

    def test_flatpak_entry(self):
        self.entry("app", "flatpak run --branch=stable --command=app --file-forwarding org.example.App @@u %U @@",
                   "image/png;", Name="App", X_Flatpak="org.example.App")
        path = self.file("a b.png")
        self.run_it(path, answers=["App"])
        self.assertEqual(self.ran(), [["flatpak", "run", "--branch=stable", "--command=app", "--file-forwarding",
                                       "org.example.App", "@@u", path, "@@"]])

    def test_terminal_entry(self):
        self.entry("tui", 'rec "two words" %F', "image/png;", Name="TUI", Terminal="true")
        path = self.file("it's a.png")
        self.run_it(path, answers=["TUI"])
        self.assertEqual(self.ran(), [["ghostty", "--working-directory=inherit", "-e", "rec", "two words", path]])

    def test_terminal_entry_without_ghostty(self):
        self.entry("tui", f"{self.root}/bin/rec %F", "image/png;", Name="TUI", Terminal="true")
        only = self.root / "only"
        only.mkdir()
        (only / "notify-send").symlink_to(self.root / "bin/notify-send")
        for name in ("rec", "rec2", "hidden"):
            (only / name).symlink_to(self.root / "bin" / name)
        for tool in ("mv", "sh"):
            (only / tool).symlink_to(f"/usr/bin/{tool}")
        self.assertEqual(self.run_it(self.png, answers=["TUI"], PATH=str(only)), 1)
        self.assertEqual(self.notes(), ["TUI needs a terminal, and ghostty is not installed"])

    def test_app_outlives_the_terminal_and_is_detached(self):
        self.program("stay", '#!/bin/sh\necho $$ > "$RECORD_DIR/pid"\nexec sleep 60\n')
        self.entry("stay", "stay %F", "image/png;", Name="Stay")
        Path(self.env["MENU_ANSWERS"]).write_text('["Stay"]')
        pid, fd = pty.fork()
        if pid == 0:
            os.execve(sys.executable, [sys.executable, "-B", str(OPEN_WITH), self.png], self.env)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(status, 0)
        os.close(fd)
        until = time.monotonic() + 10
        while not (record := self.root / "record/pid").exists() or not record.read_text().strip():
            self.assertLess(time.monotonic(), until, "the app did not start")
            time.sleep(0.02)
        app = int(record.read_text())
        self.addCleanup(os.kill, app, signal.SIGKILL)
        time.sleep(0.2)
        fields = Path(f"/proc/{app}/stat").read_text().rsplit(")", 1)[1].split()
        self.assertNotIn(int(fields[3]), (pid, os.getsid(0)))
        self.assertEqual(fields[4], "0", "it has a controlling terminal")
        self.assertEqual({os.readlink(f"/proc/{app}/fd/{n}") for n in (0, 1, 2)}, {"/dev/null"})
        ignored = next(line for line in Path(f"/proc/{app}/status").read_text().splitlines() if "SigIgn" in line)
        self.assertFalse(int(ignored.split()[1], 16) >> (signal.SIGPIPE - 1) & 1, "it ignores SIGPIPE")

    def test_does_not_hold_the_callers_pipes(self):
        self.program("stay", "#!/bin/sh\nexec sleep 8\n")
        self.entry("stay", "stay %F", "image/png;", Name="Stay")
        begin = time.monotonic()
        self.run_it(self.png, answers=["Stay"])  # capture_output reads until every writer has closed.
        self.assertLess(time.monotonic() - begin, 4.5)

    def test_app_that_fails_at_once(self):
        self.program("broken", "#!/bin/sh\nexit 3\n")
        self.entry("broken", "broken %F", "image/png;", Name="Broken <b>&")
        self.assertEqual(self.run_it(self.png, answers=["Broken <b>&"]), 0)
        self.assertEqual(self.notes(), ["Broken &lt;b&gt;&amp; closed at once (exit status 3)"])

    def test_app_that_cannot_start(self):
        self.entry("gone", "rec %F", "image/png;", Name="Gone", Path="/nonexistent/directory")
        self.assertEqual(self.run_it(self.png, answers=["Gone"]), 1)
        self.assertIn("Gone did not start: ", self.stderr)
        self.assertIn("Gone did not start: ", self.notes()[0])

    def test_failed_other_choice_is_not_remembered(self):
        self.entry("gone", "rec %F", "", Name="Gone", Path="/nonexistent/directory")
        self.assertEqual(self.run_it(self.png, answers=[OTHER, "Gone"]), 1)
        self.assertFalse(self.config.exists())

    @unittest.skipUnless(shutil.which("dbus-daemon"), "needs dbus-daemon")
    def test_dbus_activation(self):
        script = self.root / "bus-app.py"
        script.write_text(BUS_APP)
        services = self.root / "services"
        services.mkdir()
        (services / "org.example.Bus.service").write_text(
            f"[D-BUS Service]\nName=org.example.Bus\nExec={sys.executable} -B {script}\n"
        )
        config = self.root / "bus.conf"
        config.write_text(
            f"<busconfig><type>session</type><listen>unix:path={self.root}/run/bus</listen>"
            f"<servicedir>{services}</servicedir><policy context='default'><allow send_destination='*' eavesdrop='true'/>"
            "<allow eavesdrop='true'/><allow own='*'/></policy></busconfig>"
        )
        bus = subprocess.Popen(["dbus-daemon", f"--config-file={config}", "--nofork", "--print-address"],
                               env=self.env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(bus.wait)
        self.addCleanup(bus.terminate)
        self.addCleanup(bus.stdout.close)
        address = bus.stdout.readline().decode().strip()
        for name in ("Bus", "Missing"):
            self.entry(f"org.example.{name}", "rec %U", "image/png;", Name=name, DBusActivatable="true")
        path = self.file("a b.png")
        self.assertEqual(self.run_it(path, answers=["Bus"], DBUS_SESSION_BUS_ADDRESS=address), 0)
        self.assertEqual(self.ran(), [["bus", "file://" + path.replace(" ", "%20")]])
        self.run_it(path, answers=["Missing"], DBUS_SESSION_BUS_ADDRESS=address)
        self.assertIn("Missing did not start: ", self.notes()[0])

    def test_urls(self):
        url = "https://example.org/a b?q='x'&y=1#z"
        self.assertEqual(self.run_it(url), 0)
        self.assertEqual(self.ran(), [["xdg-open", url]])
        self.assertEqual(self.menus, [])

    def test_file_named_like_a_url(self):
        self.entry("mail", "rec %u", "x-scheme-handler/mailto;", Name="Mail")
        self.file("mailto:me")
        self.run_it("mailto:me", answers=[ESCAPE])
        self.assertEqual(self.records(), [])
        self.run_it("mailto:you")
        self.assertEqual(self.ran(), [["xdg-open", "mailto:you"]])

    # Errors

    def test_missing_file(self):
        (self.files / "dangling").symlink_to("nowhere")
        for name in ("no such.png", "dangling", "note: x", "note:x"):
            self.assertEqual(self.run_it(self.png, name), 1)
            self.assertEqual(self.stderr, f"open-with: {name}: No such file or directory\n")
            self.assertEqual(self.run_it("--list", name), 1)
            self.assertIn("No such file or directory", self.stderr)
        self.assertEqual(self.menus, [])
        self.assertIn("no such.png: No such file or directory", self.notes(4))

    def test_usage(self):
        for args in ((), ("--",), ("--list",), ("-x", self.png)):
            self.assertEqual(self.run_it(*args), 2)
            self.assertIn("usage: ", self.stderr)
        self.assert_nothing_happened()

    def test_no_menu(self):
        self.program("vicinae", "#!/bin/sh\nexit 1\n")
        self.assertEqual(self.run_it(self.png, CASE_OS_MENU=None), 1)
        self.assertIn("no menu is available", self.stderr)
        self.assertEqual(self.run_it(self.png, CASE_OS_MENU="/nonexistent/menu"), 1)
        self.assertEqual(self.run_it(self.png, answers=["<broken>"]), 1)
        self.assertEqual(len(self.notes(3)), 3)
        self.assertEqual([run[0] for run in self.records()], ["notify-send"] * 3)
        self.assertFalse(self.config.exists())

    def test_escape_anywhere_changes_nothing(self):
        for answers in ([ESCAPE], [OTHER, ESCAPE], [SET_PNG, ESCAPE], [SET_PNG, OTHER, ESCAPE]):
            self.assertEqual(self.run_it(self.png, answers=answers), 0)
        self.assert_nothing_happened()

    # mimeapps.list

    def test_set_default(self):
        self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer"]), 0)
        self.assertEqual(self.menus[1], {
            "prompt": "Default application for image/png", "rows": ["Folder viewer (default)", "Viewer", OTHER],
        })
        self.assertEqual(self.config.read_text(), "[Default Applications]\nimage/png=viewer.desktop;\n")
        self.assertEqual(self.notes(), ["image/png files now open with Viewer"])
        self.assertEqual(self.records()[0][0], "notify-send")
        self.assertEqual(len(self.records()), 1, "setting a default started something")
        self.assertEqual(self.listed(self.png)[0], ("viewer.desktop", "Viewer", "default"))
        self.assertEqual(self.xdg_default("image/png"), "viewer.desktop")

    def test_set_default_from_the_other_list(self):
        self.run_it(self.png, answers=[SET_PNG, OTHER, "Painter"])
        self.assertEqual(self.config.read_text(), "[Default Applications]\nimage/png=painter.desktop;\n")
        self.assertEqual([row[0] for row in self.listed(self.png)],
                         ["painter.desktop", "viewer.desktop", "folder.desktop"])

    def test_setting_the_same_default_again_leaves_the_file(self):
        self.config.write_text("[Default Applications]\nimage/png=viewer.desktop\n")
        before = self.config.stat()
        self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer (default)"]), 0)
        self.assertEqual((self.config.stat().st_ino, self.config.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))

    def test_set_default_that_another_file_overrides(self):
        (self.root / "config/mango-mimeapps.list").write_text("[Default Applications]\nimage/png=folder.desktop\n")
        self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer"]), 1)
        self.assertEqual(self.notes(),
                         ["Viewer is saved for image/png files, but xdg-open still uses folder.desktop"])

    def test_only_the_intended_line_changes(self):
        before = (
            "# mine\n\n[Added Associations]\nimage/png=text.desktop;\n\n[Default Applications]\n"
            "# pictures\ntext/plain = text.desktop\n{line}image/pngx=other.desktop\n\n"
            "[Removed Associations]\nimage/png=x.desktop;\n\n[Own]\nimage/png=keep\n  odd line=1  \n"
        )
        new = "image/png=viewer.desktop;\n"
        for line in ("image/png=folder.desktop\n", " image/png = folder.desktop;text.desktop;\n"):
            self.config.write_text(before.format(line=line))
            self.config.chmod(0o600)
            self.run_it(self.png, answers=[SET_PNG, "Viewer"])
            self.assertEqual(self.config.read_text(), before.format(line=new))
            self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        # A new line goes to the end of the section.
        self.config.write_text(before.format(line=""))
        self.run_it(self.png, answers=[SET_PNG, "Viewer"])
        self.assertEqual(self.config.read_text(), before.format(line="").replace(
            "image/pngx=other.desktop\n", "image/pngx=other.desktop\n" + new))
        # Nor does an added association touch another line.
        self.config.write_text(before.format(line=""))
        self.run_it(self.png, answers=[OTHER, "Painter"])
        self.ran()
        self.assertEqual(self.config.read_text(), before.format(line="").replace(
            "image/png=text.desktop;\n", "image/png=text.desktop;painter.desktop;\n"))

    def test_other_shapes_of_the_file(self):
        new = "image/png=viewer.desktop;"
        for before, after in (
            ("", f"[Default Applications]\n{new}\n"),
            ("[Default Applications]\na/b=c.desktop", f"[Default Applications]\na/b=c.desktop\n{new}\n"),
            ("[X]\na=b\n", f"[X]\na=b\n\n[Default Applications]\n{new}\n"),
            ("[X]\na=b\n\n", f"[X]\na=b\n\n[Default Applications]\n{new}\n"),
            ("[Default Applications]\r\na/b=c.desktop\r\n", f"[Default Applications]\r\na/b=c.desktop\r\n{new}\r\n"),
            ("[Default Applications]\nimage/png=a\nimage/png=b\n", f"[Default Applications]\n{new}\n{new}\n"),
            ("[Default Applications]\n[X]\nb=c\xe9\n", f"[Default Applications]\n{new}\n[X]\nb=c\xe9\n"),
        ):
            self.config.write_bytes(before.encode("latin-1"))
            self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer"]), 0, self.stderr)
            self.assertEqual(self.config.read_bytes(), after.encode("latin-1"))
            self.assertEqual(self.xdg_default("image/png"), "viewer.desktop")

    def test_symlinked_file(self):
        dotfiles = self.root / "dotfiles"
        dotfiles.mkdir()
        self.config.symlink_to("../dotfiles/mimeapps.list")
        for _ in range(2):  # First a dangling link, then a file.
            self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer"]), 0, self.stderr)
            self.assertTrue(self.config.is_symlink())
            self.assertEqual((dotfiles / "mimeapps.list").read_text(),
                             "[Default Applications]\nimage/png=viewer.desktop;\n")
            (dotfiles / "mimeapps.list").write_text("[Default Applications]\n")
        self.assertEqual([path.name for path in dotfiles.iterdir()], ["mimeapps.list"])

    def test_config_directory_is_made(self):
        self.run_it(self.png, answers=[SET_PNG, "Viewer"], XDG_CONFIG_HOME=f"{self.root}/new/config")
        self.assertTrue((self.root / "new/config/mimeapps.list").exists())

    def test_invalid_or_unwritable_file_is_left_alone(self):
        self.config.write_text("not a key file\n")
        self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer"]), 1)
        self.assertEqual(self.config.read_text(), "not a key file\n")
        self.assertIn("is not valid, so it was not changed", self.notes()[0])
        # The one-off opening still works.
        self.assertEqual(self.run_it(self.png, answers=[OTHER, "Painter"]), 0)
        self.assertEqual(self.ran(), [["rec2", self.png]])
        self.assertEqual(self.config.read_text(), "not a key file\n")
        self.config.unlink()
        self.config.mkdir()
        self.assertEqual(self.run_it(self.png, answers=[SET_PNG, "Viewer"]), 1)

    def test_other_application_joins_the_list(self):
        self.assertEqual(self.run_it(self.png, answers=[OTHER, "Painter"]), 0)
        self.assertEqual(self.menus[1]["rows"], ["Painter", "Text", "Viewer"])
        self.assertEqual(self.ran(), [["rec2", self.png]])
        self.assertEqual(self.config.read_text(), "[Added Associations]\nimage/png=painter.desktop;\n")
        self.assertEqual([row[0] for row in self.listed(self.png)],
                         ["folder.desktop", "painter.desktop", "viewer.desktop"])

    def test_added_association_does_not_become_the_default(self):
        """Without a [Default Applications] line the first association is the default."""
        jpeg = self.file("a.jpg", b"\xff\xd8\xff\xe0")  # Its default is only its first application.
        script = self.file("x.py", b"print(1)\n")  # Its default comes from text/plain.
        for path, default in ((jpeg, "viewer.desktop"), (script, "text.desktop")):
            self.assertEqual(self.listed(path)[0][::2], (default, "default"))
            self.run_it(path, answers=[OTHER, "Painter"])
            rows = self.listed(path)
            self.assertEqual(rows[0][::2], (default, "default"))
            self.assertIn("painter.desktop", [row[0] for row in rows])
        self.assertEqual(self.config.read_text(), (
            "[Added Associations]\nimage/jpeg=viewer.desktop;painter.desktop;\n"
            "text/x-python=text.desktop;painter.desktop;\n"
        ))

    def test_removed_association_can_be_added_again(self):
        self.config.write_text("[Removed Associations]\nimage/png=viewer.desktop;\n")
        self.assertNotIn("viewer.desktop", [row[0] for row in self.listed(self.png)])
        self.run_it(self.png, answers=[OTHER, "Viewer"])
        self.assertIn("viewer.desktop", [row[0] for row in self.listed(self.png)])

    def test_known_choices_write_nothing(self):
        self.run_it(self.png, answers=["Viewer"])
        self.run_it(self.png, answers=[OTHER, "Viewer"])
        self.ran(2)
        self.assertFalse(self.config.exists())

    # Wiring

    def test_yazi_key(self):
        keys = tomllib.loads(KEYMAP.read_text())["mgr"]["prepend_keymap"]
        self.assertEqual([key["run"] for key in keys if key["on"] == "O"],
                         ["shell --orphan -- case-os open-with -- %s"])

    def test_not_registered_as_a_handler(self):
        for path in (LIB_DIR.parents[1] / "share/applications").glob("case-os-*.desktop"):
            self.assertNotIn("open-with", path.read_text())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
