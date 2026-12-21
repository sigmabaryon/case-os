#!/bin/bash
# Build-time self-test for /usr/libexec/case-os/wallpaper. Not shipped in the image.
# Uses fake wlr-randr and swaybg on PATH and a temp background directory.
set -euo pipefail

helper=${1:-$(cd "$(dirname "$0")/.." && pwd)/system_files/usr/libexec/case-os/wallpaper}
[[ -f $helper ]] || { echo "test-wallpaper: wallpaper not found: $helper" >&2; exit 1; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fail() {
    echo "test-wallpaper: $*" >&2
    exit 1
}

stubs=$tmp/stubs
mkdir -p "$stubs"
cat > "$stubs/wlr-randr" <<'EOF'
#!/bin/sh
cat "$CASE_OS_TEST_WLR"
EOF
cat > "$stubs/swaybg" <<'EOF'
#!/bin/sh
exec python3 - "$@" <<'PY'
import json, pathlib, sys
path = pathlib.Path(__import__("os").environ["CASE_OS_TEST_LOG"])
with path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
PY
EOF
chmod +x "$stubs/wlr-randr" "$stubs/swaybg"

bg=$tmp/backgrounds
mkdir -p "$bg"
for name in case-os-3840x2160.png case-os-2560x1440.png case-os-1920x1200.png; do
    : > "$bg/$name"
done

run_case() { # name expected-image [output-override]
    local name=$1 expected=$2 output=${3:-}
    local dir=$tmp/$name
    mkdir -p "$dir"
    local log=$dir/swaybg.log
    CASE_OS_BACKGROUNDS=$bg CASE_OS_TEST_WLR=$dir/wlr CASE_OS_TEST_LOG=$log \
        PATH="$stubs:$PATH" "$helper"
    [[ -f $log ]] || fail "$name: swaybg did not run"
    python3 - "$log" "$bg/$expected" "$output" <<'PY'
import json, sys
log, expected, output = sys.argv[1], sys.argv[2], sys.argv[3]
args = json.loads(open(log, encoding="utf-8").readline())
if args[:2] != ["-o", "*"] or args[2] != "-i" or args[4] != "-m" or args[5] != "fill":
    raise SystemExit(f"unexpected base args: {args}")
if not args[3].endswith("case-os-3840x2160.png"):
    raise SystemExit(f"unexpected default image: {args[3]}")
if output:
    want = ["-o", output, "-i", expected, "-m", "fill"]
    if args[6:] != want:
        raise SystemExit(f"expected output override {want}, got {args[6:]}")
else:
    if len(args) != 6:
        raise SystemExit(f"expected only the default, got {args}")
PY
}

write_wlr() { # file description-line...
    local file=$1
    shift
    : > "$file"
    printf '%s\n' "$@" > "$file"
}

# 1920x1080 -> 3840x2160 fill (same as before).
dir=$tmp/m1920
mkdir -p "$dir"
write_wlr "$dir/wlr" \
    'DP-1 "out"' \
    '  1920x1080 px, 60.000000 Hz (preferred, current)'
run_case m1920 case-os-3840x2160.png

# 2560x1440 -> 2560x1440 fill (same as before).
dir=$tmp/m2560
mkdir -p "$dir"
write_wlr "$dir/wlr" \
    'DP-1 "out"' \
    '  2560x1440 px, 60.000000 Hz (preferred, current)'
run_case m2560 case-os-2560x1440.png DP-1

# 3840x2160 -> 3840x2160 fill (same as before).
dir=$tmp/m3840
mkdir -p "$dir"
write_wlr "$dir/wlr" \
    'DP-1 "out"' \
    '  3840x2160 px, 60.000000 Hz (preferred, current)'
run_case m3840 case-os-3840x2160.png

# 1920x1200 -> 1920x1200 fill.
dir=$tmp/m1920x1200
mkdir -p "$dir"
write_wlr "$dir/wlr" \
    'eDP-1 "panel"' \
    '  1920x1200 px, 60.000000 Hz (preferred, current)'
run_case m1920x1200 case-os-1920x1200.png eDP-1

# 3840x2400 -> 1920x1200 fill at x2.
dir=$tmp/m3840x2400
mkdir -p "$dir"
write_wlr "$dir/wlr" \
    'DP-1 "out"' \
    '  3840x2400 px, 60.000000 Hz (preferred, current)'
run_case m3840x2400 case-os-1920x1200.png DP-1

# Two outputs: each gets its own image.
dir=$tmp/two
mkdir -p "$dir"
write_wlr "$dir/wlr" \
    'eDP-1 "panel"' \
    '  1920x1200 px, 60.000000 Hz (preferred, current)' \
    'DP-2 "external"' \
    '  3840x2160 px, 60.000000 Hz (preferred, current)'
run_case two case-os-1920x1200.png eDP-1
python3 - "$dir/swaybg.log" "$bg" <<'PY'
import json, sys
args = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8") if line.strip()][-1]
bg = sys.argv[2]
expected = ["-o", "*", "-i", f"{bg}/case-os-3840x2160.png", "-m", "fill",
            "-o", "eDP-1", "-i", f"{bg}/case-os-1920x1200.png", "-m", "fill"]
if args != expected:
    raise SystemExit(f"expected {expected}, got {args}")
PY

echo "test-wallpaper: ok"
