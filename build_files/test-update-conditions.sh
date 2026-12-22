#!/usr/bin/env bash
# Test update-conditions' wait for power and network with a fake busctl and power_supply tree.
# Usage: test-update-conditions.sh SCRIPT
# The fake busctl reads "State Connectivity Metered" from one line of $T/nm per State query; the
# last line repeats. An empty file means NetworkManager does not answer. When $T/plug-at holds N,
# the charger comes online at the Nth poll (the fake sleep counts them).
set -euo pipefail
script=$(realpath "$1")
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export FAKE=$T
mkdir -p "$T/bin" "$T/sys/class/power_supply/AC" "$T/sys/class/power_supply/BAT0"
echo Mains > "$T/sys/class/power_supply/AC/type"
echo Battery > "$T/sys/class/power_supply/BAT0/type"

cat > "$T/bin/busctl" <<'FAKE_BUSCTL'
#!/usr/bin/env bash
[[ -s $FAKE/nm ]] || exit 1
prop=${!#}
n=$(<"$FAKE/n")
if [[ $prop == State ]]; then n=$((n + 1)); echo "$n" > "$FAKE/n"; fi
total=$(wc -l < "$FAKE/nm")
if (( n > total )); then n=$total; fi
read -r state connectivity metered < <(sed -n "${n}p" "$FAKE/nm")
case $prop in
    State) echo "u $state" ;;
    Connectivity) echo "u $connectivity" ;;
    Metered) echo "u $metered" ;;
esac
FAKE_BUSCTL
cat > "$T/bin/sleep" <<'FAKE_SLEEP'
#!/usr/bin/env bash
polls=$(( $(<"$FAKE/polls") + 1 ))
echo "$polls" > "$FAKE/polls"
if [[ $polls == "$(<"$FAKE/plug-at")" ]]; then echo 1 > "$FAKE/sys/class/power_supply/AC/online"; fi
exec /usr/bin/sleep "$@"
FAKE_SLEEP
chmod +x "$T/bin/busctl" "$T/bin/sleep"

# check LABEL STATUS OUTPUT POLLS(or -) POWER(ac|bat|bat-then-ac) [ARG] -- NM_LINES...
check() {
    local label=$1 want=$2 want_out=$3 want_polls=$4 power=$5 out status=0 polls
    shift 5
    local -a args=()
    while [[ $1 != -- ]]; do args+=("$1"); shift; done
    shift
    echo 0 > "$T/n"; echo 0 > "$T/polls"; echo none > "$T/plug-at"
    echo 0 > "$T/sys/class/power_supply/AC/online"
    case $power in
        ac) echo 1 > "$T/sys/class/power_supply/AC/online" ;;
        bat-then-ac) echo 2 > "$T/plug-at" ;;
    esac
    : > "$T/nm"
    if (( $# )); then printf '%s\n' "$@" > "$T/nm"; fi
    out=$(PATH="$T/bin:$PATH" CASE_OS_SYSFS="$T/sys" CASE_OS_UPDATE_WAIT="${WAIT:-10}" \
        CASE_OS_UPDATE_POLL=0.05 timeout 20 bash "$script" "${args[@]}" 2>&1) || status=$?
    if [[ $status != "$want" || $out != "$want_out" ]]; then
        echo "FAIL: $label: exit $status '$out', expected $want '$want_out'" >&2
        exit 1
    fi
    polls=$(<"$T/polls")
    if [[ $want_polls != - && $polls != "$want_polls" ]]; then
        echo "FAIL: $label: waited $polls times, expected $want_polls" >&2
        exit 1
    fi
    echo "ok: $label"
}

check "all good runs at once" 0 "" 0 ac -- "70 4 4"
check "waking up waits for the network" 0 "" 3 ac -- "10 0 0" "20 1 0" "40 1 0" "70 4 4"
check "limited at first, then full" 0 "" 1 ac -- "70 3 4" "70 4 4"
check "waking on battery waits for the charger" 0 "" 2 bat-then-ac -- "70 4 4"
check "metered is read after the network is up" 1 "network is metered" 2 ac -- \
    "10 0 0" "40 1 0" "70 4 1"
check "unknown state and connectivity proceed" 0 "" 0 ac -- "0 0 0"
check "no NetworkManager proceeds" 0 "" 0 ac --
check "network-only ignores battery and metered" 0 "" 1 bat --network-only -- "10 0 0" "70 4 1"
WAIT=1 check "offline skips" 1 "no network connectivity" - ac -- "20 1 0"
WAIT=1 check "captive portal skips" 1 "network is behind a captive portal" - ac -- "70 2 4"
WAIT=1 check "battery skips" 1 "on battery power" - bat -- "70 4 4"
WAIT=1 check "network-only offline skips" 1 "no network connectivity" - bat --network-only -- \
    "20 1 0"

status=0
bash "$script" --bogus >/dev/null 2>&1 || status=$?
[[ $status == 2 ]] || { echo "FAIL: unknown argument exits $status, expected 2" >&2; exit 1; }
echo "update-conditions tests passed"
