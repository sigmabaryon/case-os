#!/usr/bin/env python3
"""Build-time self-test for `display mirror`. Not shipped in the image.

usage: test-display-mirror.py [path/to/display]

wl-mirror, wlr-randr, mango-ipc, menu and notify-send are fakes in a temp directory; the helper is
run as a copy with /usr/libexec/case-os/ pointed at them."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HELPER = Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else Path(__file__).resolve().parent.parent / "system_files/usr/libexec/case-os/display"
)

FAKES = {
    "wlr-randr": """#!/bin/sh
cat "$FAKE/outputs.json"
""",
    "mango-ipc": """#!/bin/sh
echo '{"monitors": [{"name": "eDP-1", "active": true}]}'
""",
    "notify-send": """#!/bin/sh
echo "$3" >> "$FAKE/notes"
""",
    "menu": """#!/bin/sh
cat > "$FAKE/menu.rows"
cat "$FAKE/menu.pick" 2>/dev/null
""",
    "wl-mirror": """#!/usr/bin/env python3
import os, sys, time
fake = os.environ["FAKE"]
if os.path.exists(fake + "/broken"):
    sys.exit("fake: no capture backend")
with open(fake + "/started", "a") as f:
    f.write(str(os.getpid()) + " " + " ".join(sys.argv[1:]) + "\\n")
time.sleep(60)
""",
}


def check(ok, what):
    if not ok:
        raise AssertionError(what)


def alive(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] != "Z"
    except OSError:
        return False


def wait_for(cond, what, seconds=5):
    end = time.monotonic() + seconds
    while not cond():
        check(time.monotonic() < end, f"timed out: {what}")
        time.sleep(0.05)


class Case:
    def __init__(self, root, name, outputs=("eDP-1", "DP-2")):
        self.dir = root / name
        for sub in ("bin", "run", "home"):
            (self.dir / sub).mkdir(parents=True)
        for fake, text in FAKES.items():
            path = self.dir / "bin" / fake
            path.write_text(text)
            path.chmod(0o755)
        self.helper = self.dir / "display"
        self.helper.write_text(
            HELPER.read_text().replace("/usr/libexec/case-os/", f"{self.dir}/bin/")
        )
        self.env = {
            "PATH": f"{self.dir}/bin:{os.environ.get('PATH', os.defpath)}",
            "HOME": str(self.dir / "home"),
            "XDG_RUNTIME_DIR": str(self.dir / "run"),
            "FAKE": str(self.dir),
        }
        self.state = self.dir / "run" / "case-os-mirror.json"
        self.plug(*outputs)

    def plug(self, *names):
        data = [{"name": n, "enabled": True} for n in names]
        tmp = self.dir / "outputs.tmp"
        tmp.write_text(json.dumps(data))
        tmp.replace(self.dir / "outputs.json")

    def command(self, *args):
        return [sys.executable, "-B", str(self.helper), *args]

    def run(self, *args, status=0):
        # capture_output also proves the watcher does not keep the caller's pipes open.
        result = subprocess.run(
            self.command(*args), env=self.env, capture_output=True, text=True, timeout=20
        )
        check(result.returncode == status, f"{args}: {result.returncode} {result.stderr}")

    def lines(self, name):
        path = self.dir / name
        return path.read_text().splitlines() if path.exists() else []

    def started(self):
        return [(int(line.split()[0]), line.split()[1:]) for line in self.lines("started")]

    def note(self):
        notes = self.lines("notes")
        return notes[-1] if notes else ""

    def cleanup(self):
        for pid, _ in self.started():
            if alive(pid):
                os.kill(pid, signal.SIGKILL)


def test_on_off_toggle(c):
    conf = c.dir / "home/.config/mango/monitors.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("monitor_rule=name:^DP-2$,x:1920,y:0\n")
    c.run("mirror")
    ((pid, args),) = c.started()
    check(
        args
        == ["--fullscreen-output", "DP-2", "--scaling", "fit", "--title", "case-os", "mirror", "eDP-1"],
        f"wl-mirror arguments: {args}",
    )
    check(alive(pid) and c.note() == "mirroring eDP-1 to DP-2", "did not start")
    c.run("mirror", "on")
    check(len(c.started()) == 1 and c.note().startswith("already mirroring"), "started twice")
    c.run("mirror")
    wait_for(lambda: not alive(pid), "toggle off")
    check(not c.state.exists() and c.note() == "mirroring stopped", "toggle off left state")
    c.run("mirror", "off")
    check(c.note() == "not mirroring", "off while off")
    c.run("mirror", "on", "--output", "DP-2")
    pid, args = c.started()[-1]
    check(args[1] == "eDP-1" and args[-1] == "DP-2", f"--output source: {args}")
    c.run("mirror", "off")
    wait_for(lambda: not alive(pid), "off")
    check(conf.read_text() == "monitor_rule=name:^DP-2$,x:1920,y:0\n", "monitors.conf changed")


def test_one_monitor(c):
    c.run("mirror")
    check(not c.started() and c.note().startswith("nothing to mirror to"), "one monitor")


def test_three_monitors(c):
    c.run("mirror")  # menu dismissed
    check(not c.started(), "dismissed menu started a mirror")
    check(
        c.lines("menu.rows") == ["mirror eDP-1 to DP-2", "mirror eDP-1 to HDMI-A-1"],
        "target menu rows",
    )
    (c.dir / "menu.pick").write_text("1\n")
    c.run("mirror")
    check(c.started()[0][1][1] == "HDMI-A-1", "picked target")
    c.run("mirror", "off")


def test_display_menu(c):
    c.run()
    check("mirror eDP-1 to DP-2" in c.lines("menu.rows"), "no mirror row")
    (c.dir / "menu.pick").write_text(f"{c.lines('menu.rows').index('mirror eDP-1 to DP-2')}\n")
    c.run()
    check(len(c.started()) == 1, "menu row did not start")
    (c.dir / "menu.pick").unlink()
    c.run()
    rows = c.lines("menu.rows")
    check("stop mirroring" in rows and not any(r.startswith("mirror ") for r in rows), "on rows")
    (c.dir / "menu.pick").write_text(f"{rows.index('stop mirroring')}\n")
    c.run()
    wait_for(lambda: not alive(c.started()[0][0]), "menu stop")


def test_stale_and_recycled(c):
    other = subprocess.Popen(["sleep", "60"])
    try:
        start = int(Path(f"/proc/{other.pid}/stat").read_text().rpartition(")")[2].split()[19])
        # A reused pid (other start time), and a matching start time on a process that is not ours.
        for recorded in (start - 1, start):
            state = {"pid": other.pid, "start": recorded, "source": "eDP-1", "target": "DP-2"}
            c.state.write_text(json.dumps(state))
            c.run("mirror", "off")
            check(other.poll() is None, "signalled a process that is not the mirror")
            check(not c.state.exists(), "stale state kept")
        c.state.write_text(json.dumps(state))
        c.run("mirror")
        check(other.poll() is None and len(c.started()) == 1, "stale state blocked toggle on")
        c.run("mirror", "off")
    finally:
        other.kill()
        other.wait()
    c.state.write_text("not json")
    c.run("mirror", "off")
    check(c.note() == "not mirroring", "corrupt state")


def test_start_failure(c):
    (c.dir / "broken").touch()
    c.run("mirror", status=1)
    check(c.note() == "mirroring failed: fake: no capture backend", f"failure note: {c.note()}")
    check(not c.state.exists(), "state after failed start")
    (c.dir / "broken").unlink()
    (c.dir / "bin/wl-mirror").unlink()
    c.env["PATH"] = f"{c.dir}/bin:/nonexistent"
    for name in ("cat", "sh"):
        os.symlink(f"/usr/bin/{name}", c.dir / "bin" / name)
    c.run("mirror", status=1)
    check(c.note().startswith("mirroring failed:"), "missing binary")


def test_double_toggle(c):
    procs = [subprocess.Popen(c.command("mirror"), env=c.env) for _ in range(2)]
    check([p.wait(timeout=20) for p in procs] == [0, 0], "double toggle failed")
    ((pid, _),) = c.started()
    check(alive(pid) and c.state.exists(), "double toggle: not mirroring")
    c.run("mirror")
    wait_for(lambda: not alive(pid), "off after double toggle")


def test_unplug(c):
    for left, gone in ((("eDP-1",), "DP-2"), (("DP-2",), "eDP-1")):
        c.plug("eDP-1", "DP-2")
        c.run("mirror")
        pid = c.started()[-1][0]
        c.plug(*left)
        wait_for(lambda: not alive(pid) and not c.state.exists(), f"unplug {gone}")
        wait_for(lambda: c.note() == f"{gone} disconnected: mirroring stopped", "unplug note")


def test_exit_by_itself(c):
    c.run("mirror")
    os.kill(c.started()[0][0], signal.SIGKILL)
    wait_for(lambda: not c.state.exists() and c.note() == "mirroring stopped", "mirror died")


def main():
    tests = [
        (test_on_off_toggle, {}),
        (test_one_monitor, {"outputs": ("eDP-1",)}),
        (test_three_monitors, {"outputs": ("eDP-1", "DP-2", "HDMI-A-1")}),
        (test_display_menu, {}),
        (test_stale_and_recycled, {}),
        (test_start_failure, {}),
        (test_double_toggle, {}),
        (test_unplug, {}),
        (test_exit_by_itself, {}),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        for test, kwargs in tests:
            case = Case(Path(tmp), test.__name__, **kwargs)
            try:
                test(case)
            finally:
                case.cleanup()
            print(f"ok {test.__name__}")
    print("test-display-mirror: all passed")


if __name__ == "__main__":
    main()
