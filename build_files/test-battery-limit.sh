#!/bin/bash
# Build-time self-test for /usr/libexec/case-os/battery-limit. Not shipped in the image.
# Works as root in the image build and as an ordinary user on the host: CASE_OS_SYSFS makes the
# helper skip its root/pkexec step and use a fake sysfs tree and state directory.
set -euo pipefail

helper=${1:-/usr/libexec/case-os/battery-limit}
[[ -f $helper ]] || { echo "test-battery-limit: helper not found: $helper" >&2; exit 1; }
unset PKEXEC_UID CASE_OS_SYSFS CASE_OS_STATE_DIR

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fail() {
    echo "test-battery-limit: $*" >&2
    exit 1
}

assert_eq() {
    [[ $1 == "$2" ]] || fail "$3: expected '$2', got '$1'"
}

new_case() {
    work=$(mktemp -d "$tmp/case.XXXXXX")
    sys=$work/sys
    state=$work/state
    mkdir -p "$sys/class/power_supply" "$state"
}

run_h() {
    local sysdir=$1 statedir=$2
    shift 2
    CASE_OS_SYSFS="$sysdir" CASE_OS_STATE_DIR="$statedir" bash "$helper" "$@"
}

run_ok() {
    run_h "$@" >/dev/null || fail "helper failed: $*"
}

check_json() { # json class tooltip-substring
    python3 - "$1" "$2" "$3" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
if data.get("class") != sys.argv[2]:
    raise SystemExit(f"class is {data.get('class')!r}, expected {sys.argv[2]!r}")
if not data.get("text"):
    raise SystemExit("text is empty")
if sys.argv[3] not in data.get("tooltip", ""):
    raise SystemExit(f"tooltip is {data.get('tooltip')!r}, expected to contain {sys.argv[3]!r}")
PY
}

# No knob: available exits 1 silently, status --json prints {} and exits 1, status says so.
new_case
rc=0
out=$(run_h "$sys" "$state" available) || rc=$?
assert_eq "$rc" 1 "available with no knob exit status"
assert_eq "$out" "" "available with no knob prints nothing"
rc=0
out=$(run_h "$sys" "$state" status --json) || rc=$?
assert_eq "$rc" 1 "status --json with no knob exit status"
assert_eq "$out" "{}" "status --json with no knob output"
rc=0
err=$(run_h "$sys" "$state" status 2>&1 >/dev/null) || rc=$?
assert_eq "$rc" 1 "status with no knob exit status"
[[ $err == *"no battery charge-limit knob"* ]] || fail "status with no knob said: $err"
rc=0
run_h "$sys" "$state" on >/dev/null 2>&1 || rc=$?
assert_eq "$rc" 1 "on with no knob exit status"
[[ ! -e $state/battery-limit ]] || fail "on with no knob created a state file"

# A stored 'on' with no knob yet (driver has not bound) is not a failure: apply exits 0.
new_case
printf 'on\n' > "$state/battery-limit"
rc=0
err=$(run_h "$sys" "$state" apply 2>&1 >/dev/null) || rc=$?
assert_eq "$rc" 0 "apply with state on and no knob exit status"
[[ $err == *"no charge-limit knob is present yet"* ]] ||
    fail "apply with state on and no knob said: $err"

# Unknown arguments: usage, exit 2.
rc=0
run_h "$sys" "$state" bogus >/dev/null 2>&1 || rc=$?
assert_eq "$rc" 2 "unknown subcommand exit status"
rc=0
run_h "$sys" "$state" status --bogus >/dev/null 2>&1 || rc=$?
assert_eq "$rc" 2 "unknown status argument exit status"
rc=0
run_h "$sys" "$state" on extra >/dev/null 2>&1 || rc=$?
assert_eq "$rc" 2 "extra argument exit status"

# 1. charge_types offering Long_Life.
new_case
rm -rf "$state" # write_state also has to create the state directory
bat=$sys/class/power_supply/BAT0
mkdir -p "$bat"
ct=$bat/charge_types
printf '[Standard] Long_Life Fast\n' > "$ct"
run_ok "$sys" "$state" available
out=$(run_h "$sys" "$state" status --json)
check_json "$out" off "click to stop charging at about 80%"
out=$(run_h "$sys" "$state" status)
[[ $out == *"Kind:   charge_types"* && $out == *"Path:   $ct"* &&
   $out == *"Value:  Standard"* && $out == *"Limit:  off"* &&
   $out == *"Stored: none"* ]] || fail "charge_types status output: $out"
run_ok "$sys" "$state" on
assert_eq "$(cat "$ct")" "Long_Life" "charge_types on knob value"
assert_eq "$(cat "$state/battery-limit")" "on" "charge_types on state"
[[ $(ls -A "$state") == "battery-limit" ]] || fail "state dir has extra files: $(ls -A "$state")"
printf '[Long_Life] Standard Fast\n' > "$ct"
out=$(run_h "$sys" "$state" status --json)
check_json "$out" on "stops at about 80%"
out=$(run_h "$sys" "$state" status)
[[ $out == *"Value:  Long_Life"* && $out == *"Limit:  on"* &&
   $out == *"Stored: on"* ]] || fail "charge_types on status output: $out"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$ct")" "Standard" "charge_types toggle off knob value"
assert_eq "$(cat "$state/battery-limit")" "off" "charge_types toggle off state"
printf '[Standard] Long_Life Fast\n' > "$ct"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$ct")" "Long_Life" "charge_types toggle on knob value"
assert_eq "$(cat "$state/battery-limit")" "on" "charge_types toggle on state"
run_ok "$sys" "$state" off
assert_eq "$(cat "$ct")" "Standard" "charge_types off knob value"
assert_eq "$(cat "$state/battery-limit")" "off" "charge_types off state"
printf '[Standard] Long_Life Fast\n' > "$ct"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$ct")" "[Standard] Long_Life Fast" "apply with state off wrote nothing"
printf 'on\n' > "$state/battery-limit"
printf '[Standard] Long_Life Fast\n' > "$ct"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$ct")" "Long_Life" "apply with state on set the knob"
assert_eq "$(cat "$state/battery-limit")" "on" "apply left the state alone"
rm -f "$state/battery-limit"
printf '[Standard] Long_Life Fast\n' > "$ct"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$ct")" "[Standard] Long_Life Fast" "apply without state wrote nothing"
[[ ! -e $state/battery-limit ]] || fail "apply without state created a state file"

# 2a. charge_control_end_threshold without a start threshold.
new_case
bat=$sys/class/power_supply/BAT0
mkdir -p "$bat"
end=$bat/charge_control_end_threshold
printf '100\n' > "$end"
run_ok "$sys" "$state" available
out=$(run_h "$sys" "$state" status --json)
check_json "$out" off "click to stop charging at about 80%"
out=$(run_h "$sys" "$state" status)
[[ $out == *"Kind:   end_threshold"* && $out == *"Path:   $end"* &&
   $out == *"Value:  100"* && $out == *"Limit:  off"* &&
   $out == *"Stored: none"* ]] || fail "end_threshold status output: $out"
run_ok "$sys" "$state" on
assert_eq "$(cat "$end")" "80" "end_threshold on value"
assert_eq "$(cat "$state/battery-limit")" "on" "end_threshold on state"
out=$(run_h "$sys" "$state" status --json)
check_json "$out" on "stops at about 80%"
run_ok "$sys" "$state" off
assert_eq "$(cat "$end")" "100" "end_threshold off value"
assert_eq "$(cat "$state/battery-limit")" "off" "end_threshold off state"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$end")" "80" "end_threshold toggle on value"
assert_eq "$(cat "$state/battery-limit")" "on" "end_threshold toggle on state"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$end")" "100" "end_threshold toggle off value"
assert_eq "$(cat "$state/battery-limit")" "off" "end_threshold toggle off state"
# apply with state on restores an externally reset knob.
printf 'on\n' > "$state/battery-limit"
printf '100\n' > "$end"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$end")" "80" "end_threshold apply on value"
# apply with state off touches nothing.
printf 'off\n' > "$state/battery-limit"
printf '90\n' > "$end"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$end")" "90" "end_threshold apply off wrote nothing"

# 2b. charge_control_end_threshold with charge_control_start_threshold.
new_case
bat=$sys/class/power_supply/BAT0
mkdir -p "$bat"
end=$bat/charge_control_end_threshold
start=$bat/charge_control_start_threshold
printf '100\n' > "$end"
printf '0\n' > "$start"
run_ok "$sys" "$state" available
run_ok "$sys" "$state" on
assert_eq "$(cat "$end")" "80" "end/start on end value"
assert_eq "$(cat "$start")" "75" "end/start on start value"
assert_eq "$(cat "$state/battery-limit")" "on" "end/start on state"
out=$(run_h "$sys" "$state" status)
[[ $out == *"Start:  $start"* && $out == *"Value:  80"* &&
   $out == *"Start value: 75"* && $out == *"Limit:  on"* ]] ||
    fail "end/start status output: $out"
run_ok "$sys" "$state" off
assert_eq "$(cat "$end")" "100" "end/start off end value"
assert_eq "$(cat "$start")" "0" "end/start off start value"
assert_eq "$(cat "$state/battery-limit")" "off" "end/start off state"
# Turning on when the current end is below the new start raises end first.
printf '50\n' > "$end"
printf '0\n' > "$start"
run_ok "$sys" "$state" on
assert_eq "$(cat "$end")" "80" "end/start reorder on end value"
assert_eq "$(cat "$start")" "75" "end/start reorder on start value"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$end")" "100" "end/start toggle off end value"
assert_eq "$(cat "$start")" "0" "end/start toggle off start value"
assert_eq "$(cat "$state/battery-limit")" "off" "end/start toggle off state"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$end")" "100" "end/start apply with state off wrote nothing"
assert_eq "$(cat "$start")" "0" "end/start apply with state off wrote nothing to start"

# 3. ideapad_acpi conservation_mode, and preference order with a charge_types battery too.
new_case
bat=$sys/class/power_supply/BAT0
mkdir -p "$bat"
printf '100\n' > "$bat/charge_control_end_threshold"
ideapad=$sys/bus/platform/drivers/ideapad_acpi/VPC2004:00
mkdir -p "$ideapad"
cm=$ideapad/conservation_mode
printf '0\n' > "$cm"
run_ok "$sys" "$state" available
out=$(run_h "$sys" "$state" status)
[[ $out == *"Kind:   end_threshold"* ]] || fail "preference did not choose the threshold before ideapad: $out"
rm -f "$bat/charge_control_end_threshold"
out=$(run_h "$sys" "$state" status)
[[ $out == *"Kind:   ideapad_conservation"* && $out == *"Path:   $cm"* &&
   $out == *"Value:  0"* && $out == *"Limit:  off"* ]] ||
    fail "ideapad status output: $out"
out=$(run_h "$sys" "$state" status --json)
check_json "$out" off "click to stop charging at about 80%"
run_ok "$sys" "$state" on
assert_eq "$(cat "$cm")" "1" "ideapad on value"
assert_eq "$(cat "$state/battery-limit")" "on" "ideapad on state"
out=$(run_h "$sys" "$state" status --json)
check_json "$out" on "stops at about 80%"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$cm")" "0" "ideapad toggle off value"
assert_eq "$(cat "$state/battery-limit")" "off" "ideapad toggle off state"
run_ok "$sys" "$state" toggle
assert_eq "$(cat "$cm")" "1" "ideapad toggle on value"
assert_eq "$(cat "$state/battery-limit")" "on" "ideapad toggle on state"
run_ok "$sys" "$state" off
assert_eq "$(cat "$cm")" "0" "ideapad off value"
assert_eq "$(cat "$state/battery-limit")" "off" "ideapad off state"
printf 'on\n' > "$state/battery-limit"
printf '0\n' > "$cm"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$cm")" "1" "ideapad apply on value"
printf 'off\n' > "$state/battery-limit"
printf '0\n' > "$cm"
run_ok "$sys" "$state" apply
assert_eq "$(cat "$cm")" "0" "ideapad apply off wrote nothing"

echo "test-battery-limit: all checks passed"
