#!/bin/bash
# Build-time self-test for /usr/libexec/case-os/greeter. Not shipped in the image.
# Uses fake wlr-randr, cage and gtkgreet on PATH and a fake sysfs tree under CASE_OS_SYSFS.
set -euo pipefail

helper=${1:-$(cd "$(dirname "$0")/.." && pwd)/system_files/usr/libexec/case-os/greeter}
[[ -f $helper ]] || { echo "test-greeter: greeter not found: $helper" >&2; exit 1; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fail() {
    echo "test-greeter: $*" >&2
    exit 1
}

stubs=$tmp/stubs
mkdir -p "$stubs"

cat > "$stubs/cage" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$CASE_OS_TEST_LOG/cage.log"
while [ $# -gt 0 ]; do
    if [ "$1" = -- ]; then
        shift
        break
    fi
    shift
done
exec "$@"
EOF
cat > "$stubs/wlr-randr" <<'EOF'
#!/bin/sh
exec python3 - "$@" <<'PY'
import json, os, pathlib, sys
args = sys.argv[1:]
log = pathlib.Path(os.environ["CASE_OS_TEST_LOG"]) / "wlr.log"
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")
if os.environ.get("CASE_OS_FAKE_OFF_FAIL") == "1" and "--off" in args:
    sys.exit(1)
if args == ["--json"]:
    if os.environ.get("CASE_OS_FAKE_PLAIN") == "1":
        sys.stderr.write("unknown option --json\n")
        sys.exit(2)
    sys.stdout.write(pathlib.Path(os.environ["CASE_OS_TEST_WLR_JSON"]).read_text())
    sys.exit(0)
if not args:
    data = json.loads(pathlib.Path(os.environ["CASE_OS_TEST_WLR_JSON"]).read_text())
    for output in data:
        print(output["name"])
    sys.exit(0)
sys.exit(0)
PY
EOF
cat > "$stubs/gtkgreet" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$CASE_OS_TEST_LOG/gtkgreet.log"
if [ -n "${CASE_OS_GTKGREET_STOP:-}" ]; then
    while [ ! -e "$CASE_OS_GTKGREET_STOP" ]; do
        sleep 0.05
    done
else
    sleep 0.05
fi
EOF
chmod +x "$stubs/cage" "$stubs/wlr-randr" "$stubs/gtkgreet"

make_sysfs() { # dir connector:WxH ...
    local root=$1
    shift
    local conn mode
    for item in "$@"; do
        conn=${item%%:*}
        mode=${item#*:}
        mkdir -p "$root/class/drm/card1-$conn"
        printf 'connected\n' > "$root/class/drm/card1-$conn/status"
        printf '%s\n' "$mode" > "$root/class/drm/card1-$conn/modes"
    done
}

make_json() { # file name:WxH ...
    local file=$1
    shift
    python3 - "$file" "$@" <<'PY'
import json, sys
out = []
for item in sys.argv[2:]:
    name, wh = item.split(":", 1)
    w, h = (int(x) for x in wh.split("x"))
    out.append({
        "name": name,
        "enabled": True,
        "modes": [
            {"width": w, "height": h, "refresh": 60000, "preferred": True},
        ],
    })
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    json.dump(out, fh)
PY
}

run_case() { # name json scale-env
    local name=$1 json=$2 scale_file=${3:-}
    local dir=$tmp/$name
    mkdir -p "$dir"
    logdir=$dir/log
    mkdir -p "$logdir"
    local sys=$dir/sys
    make_sysfs "$sys" eDP-1:1920x1200 DP-2:3840x2160 DP-1:2560x1440
    CASE_OS_TEST_LOG=$logdir CASE_OS_TEST_WLR_JSON=$json CASE_OS_SYSFS=$sys \
        CASE_OS_GREETER_SCALE_FILE=${scale_file:-$dir/no-scale} \
        CASE_OS_GREETER_POLL=0.1 PATH="$stubs:$PATH" \
        "$helper"
    [[ -f $logdir/gtkgreet.log ]] || fail "$name: gtkgreet did not run"
    [[ -f $logdir/wlr.log ]] || fail "$name: wlr-randr was not called"
}

has_call() { # logfile python-expression checking argv
    python3 - "$1" "$2" <<'PY'
import json, sys
path, check = sys.argv[1], sys.argv[2]
calls = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
if not any(eval(check, {"args": args, "calls": calls}) for args in calls):
    print("calls:", calls, file=sys.stderr)
    sys.exit(1)
PY
}

no_call() {
    python3 - "$1" "$2" <<'PY'
import json, sys
path, check = sys.argv[1], sys.argv[2]
calls = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
if any(eval(check, {"args": args, "calls": calls}) for args in calls):
    print("unexpected call:", check, calls, file=sys.stderr)
    sys.exit(1)
PY
}

count_call() { # logfile expression expected
    python3 - "$1" "$2" "$3" <<'PY'
import json, sys
path, check, expected = sys.argv[1], sys.argv[2], int(sys.argv[3])
calls = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
got = sum(1 for args in calls if eval(check, {"args": args, "calls": calls}))
if got != expected:
    print(f"expected {expected} matching calls, got {got}:", calls, file=sys.stderr)
    sys.exit(1)
PY
}

# 1. 4K + 1920x1200: pick the 4K output, scale 2, position 0,0, turn the other off.
json=$tmp/dual.json
make_json "$json" eDP-1:1920x1200 DP-2:3840x2160
run_case dual "$json"
log=$tmp/dual/log/wlr.log
has_call "$log" 'args[:1] == ["--output"] and args[1] == "DP-2" and "--pos" in args and args[args.index("--pos")+1] == "0,0" and "--scale" in args and args[args.index("--scale")+1] == "2"'
has_call "$log" 'args == ["--output", "eDP-1", "--off"]'
no_call "$log" 'args[:2] == ["--output", "eDP-1"] and "--scale" in args and args[args.index("--scale")+1] == "2"'

# 2. 1920x1200 alone: scale 1, position 0,0, nothing turned off.
json=$tmp/laptop.json
make_json "$json" eDP-1:1920x1200
run_case laptop "$json"
log=$tmp/laptop/log/wlr.log
has_call "$log" 'args[:2] == ["--output", "eDP-1"] and "--pos" in args and args[args.index("--pos")+1] == "0,0" and "--scale" in args and args[args.index("--scale")+1] == "1"'
no_call "$log" '"--off" in args'

# 3. 2560x1440 alone: 2560 stays at scale 1.
json=$tmp/qhd.json
make_json "$json" DP-1:2560x1440
run_case qhd "$json"
log=$tmp/qhd/log/wlr.log
has_call "$log" 'args[:2] == ["--output", "DP-1"] and "--scale" in args and args[args.index("--scale")+1] == "1"'
no_call "$log" '"--off" in args'

# 4. Scale override file.
override=$tmp/scale
printf '3\n' > "$override"
json=$tmp/override.json
make_json "$json" eDP-1:1920x1200 DP-2:3840x2160
run_case override "$json" "$override"
log=$tmp/override/log/wlr.log
has_call "$log" 'args[:2] == ["--output", "DP-2"] and "--scale" in args and args[args.index("--scale")+1] == "3"'
has_call "$log" 'args == ["--output", "eDP-1", "--off"]'

# 5. Preferred mode tie broken by height: 2560x1600 beats 2560x1440.
json=$tmp/tie.json
make_json "$json" DP-1:2560x1440 DP-2:2560x1600
run_case tie "$json"
log=$tmp/tie/log/wlr.log
has_call "$log" 'args[:2] == ["--output", "DP-2"] and "--scale" in args and args[args.index("--scale")+1] == "1"'
has_call "$log" 'args == ["--output", "DP-1", "--off"]'

# 6. Failing --off does not stop gtkgreet.
json=$tmp/offfail.json
make_json "$json" eDP-1:1920x1200 DP-2:3840x2160
dir=$tmp/offfail
mkdir -p "$dir/log" "$dir/sys"
make_sysfs "$dir/sys" eDP-1:1920x1200 DP-2:3840x2160
CASE_OS_TEST_LOG=$dir/log CASE_OS_TEST_WLR_JSON=$json CASE_OS_SYSFS=$dir/sys \
    CASE_OS_GREETER_SCALE_FILE=$dir/no-scale CASE_OS_GREETER_POLL=0.1 \
    CASE_OS_FAKE_OFF_FAIL=1 PATH="$stubs:$PATH" "$helper"
[[ -f $dir/log/gtkgreet.log ]] || fail "offfail: gtkgreet did not run"
has_call "$dir/log/wlr.log" 'args[:2] == ["--output", "DP-2"] and "--scale" in args and args[args.index("--scale")+1] == "2"'

# 7. Sysfs fallback when wlr-randr lacks --json.
json=$tmp/sysfs.json
make_json "$json" eDP-1:1920x1200 DP-2:3840x2160
dir=$tmp/sysfs
mkdir -p "$dir/log" "$dir/sys"
make_sysfs "$dir/sys" eDP-1:1920x1200 DP-2:3840x2160
CASE_OS_TEST_LOG=$dir/log CASE_OS_TEST_WLR_JSON=$json CASE_OS_SYSFS=$dir/sys \
    CASE_OS_GREETER_SCALE_FILE=$dir/no-scale CASE_OS_GREETER_POLL=0.1 \
    CASE_OS_FAKE_PLAIN=1 PATH="$stubs:$PATH" "$helper"
has_call "$dir/log/wlr.log" 'args[:2] == ["--output", "DP-2"] and "--scale" in args and args[args.index("--scale")+1] == "2"'
has_call "$dir/log/wlr.log" 'args == ["--output", "eDP-1", "--off"]'

# 8. The chosen output vanishes while gtkgreet is running: turn on and scale a remaining one.
json=$tmp/vanish.json
make_json "$json" eDP-1:1920x1200 DP-2:3840x2160
dir=$tmp/vanish
mkdir -p "$dir/log" "$dir/sys"
make_sysfs "$dir/sys" eDP-1:1920x1200 DP-2:3840x2160
stop=$dir/stop-gtkgreet
CASE_OS_TEST_LOG=$dir/log CASE_OS_TEST_WLR_JSON=$json CASE_OS_SYSFS=$dir/sys \
    CASE_OS_GREETER_SCALE_FILE=$dir/no-scale CASE_OS_GREETER_POLL=0.1 \
    CASE_OS_GTKGREET_STOP=$stop PATH="$stubs:$PATH" "$helper" &
pid=$!
# Wait for the initial configuration (chosen DP-2, eDP-1 off).
for _ in $(seq 1 100); do
    if [ -f "$dir/log/wlr.log" ] && has_call "$dir/log/wlr.log" 'args == ["--output", "eDP-1", "--off"]' 2>/dev/null; then
        break
    fi
    sleep 0.05
done
has_call "$dir/log/wlr.log" 'args[:2] == ["--output", "DP-2"] and "--scale" in args and args[args.index("--scale")+1] == "2"'
# Unplug DP-2: it disappears from wlr-randr; eDP-1 is still there but off.
python3 - "$json" <<'PY'
import json, os, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
data = [o for o in data if o["name"] != "DP-2"]
if not data:
    raise SystemExit("no remaining output")
data[0]["enabled"] = False
tmp = sys.argv[1] + ".tmp"
with open(tmp, "w", encoding="utf-8") as fh:
    json.dump(data, fh)
os.replace(tmp, sys.argv[1])
PY
known=$(wc -l < "$dir/log/wlr.log")
for _ in $(seq 1 100); do
    if python3 - "$dir/log/wlr.log" <<'PY'
import json, sys
calls = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8") if line.strip()]
ok = any(
    args[:2] == ["--output", "eDP-1"] and "--on" in args
    and "--pos" in args and args[args.index("--pos")+1] == "0,0"
    and "--scale" in args and args[args.index("--scale")+1] == "1"
    for args in calls
)
sys.exit(0 if ok else 1)
PY
    then
        break
    fi
    sleep 0.05
done
python3 - "$dir/log/wlr.log" <<'PY' || fail "vanish: watcher did not turn on and scale eDP-1"
import json, sys
calls = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8") if line.strip()]
assert any(
    args[:2] == ["--output", "eDP-1"] and "--on" in args
    and "--pos" in args and args[args.index("--pos")+1] == "0,0"
    and "--scale" in args and args[args.index("--scale")+1] == "1"
    for args in calls
), calls
PY
touch "$stop"
wait "$pid" || fail "vanish: greeter exited non-zero"
# The watcher ends with gtkgreet.
sleep 0.3
after=$(wc -l < "$dir/log/wlr.log")
[[ $after -ge $known ]] || fail "vanish: log shrank"
# Allow the watcher's final sleep to finish, then no more wlr-randr calls should arrive.
sleep 0.3
final=$(wc -l < "$dir/log/wlr.log")
[[ $final -eq $after ]] || fail "vanish: watcher kept polling after gtkgreet exited"

echo "test-greeter: ok"
