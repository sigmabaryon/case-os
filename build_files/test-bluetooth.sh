#!/bin/bash
# Tests system_files/usr/libexec/case-os/bluetooth with a fake adapter: bash test-bluetooth.sh HELPER
set -euo pipefail
helper=$(realpath "${1:?path to the bluetooth helper}")
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir "$T/bin"
export T PATH="$T/bin:$PATH" CASE_OS_BLUETOOTH_TRIES=6
fake() { cat > "$T/bin/$1"; chmod +x "$T/bin/$1"; }
# state: on, blocked, off (unblocked but powered off), hard, none, stuck
fake rfkill <<'X'
#!/bin/sh
state=$(cat "$T/state")
echo "rfkill $*" >> "$T/calls"
case "$1" in
    unblock) [ "$state" != blocked ] || echo on > "$T/state" ;;
    block) echo blocked > "$T/state" ;;
    --noheadings) if [ "$state" = hard ]; then echo "bluetooth   blocked"; else echo "bluetooth unblocked"; fi ;;
esac
X
fake bluetoothctl <<'X'
#!/bin/sh
state=$(cat "$T/state")
case "$1" in
    show) [ "$state" != none ] || { echo "No default controller available"; exit 1; }
          if [ "$state" = on ]; then echo "	Powered: yes"; else echo "	Powered: no"; fi ;;
    power) [ "$state" != off ] || echo on > "$T/state" ;;
    list) [ "$state" = none ] || echo "Controller 00:00:00:00:00:00 test [default]" ;;
esac
X
printf '#!/bin/sh\nfor m; do :; done\necho "$m" >> "$T/notes"\n' | fake notify-send
printf '#!/bin/sh\necho bluetui >> "$T/calls"\n' | fake bluetui
check() { # name, start state, command, exit code, end state, expected text in the output or notes
    echo "$2" > "$T/state"; : > "$T/notes"; : > "$T/calls"
    local rc=0 out
    out=$("$helper" $3 </dev/null 2>&1) || rc=$?
    [[ $rc = "$4" && $(cat "$T/state") = "$5" && "$out$(cat "$T/notes")" == *"$6"* ]] ||
        { echo "FAIL $1: rc=$rc state=$(cat "$T/state") out=$out notes=$(cat "$T/notes")" >&2; exit 1; }
    echo "ok $1"
}
check "toggle turns a blocked adapter on" blocked toggle 0 on "Bluetooth is on"
check "toggle turns it off" on toggle 0 blocked "Bluetooth is off"
check "on also powers an adapter that is only switched off" off on 0 on "Bluetooth is on"
check "open turns it on first" blocked open 0 on ""
grep -qx bluetui "$T/calls" || { echo "FAIL open did not run bluetui" >&2; exit 1; }
check "open leaves a running adapter alone" on open 0 on ""
[[ $(cat "$T/calls") = bluetui ]] || { echo "FAIL open touched rfkill" >&2; exit 1; }
check "open explains a hardware switch" hard open 1 hard "a hardware switch blocks it"
! grep -q bluetui "$T/calls" || { echo "FAIL bluetui ran without Bluetooth" >&2; exit 1; }
check "no adapter" none on 1 none "no Bluetooth adapter was found"
check "an adapter that stays off" stuck on 1 stuck "the adapter did not power on"
check "usage" on "" 2 on "usage:"
