#!/bin/bash
# Build-time self-test for /usr/libexec/case-os/update-apps. Not shipped in the image.
# Uses fake mise, flatpak, brew and notify-send in a temp HOME, never the real ones.
set -euo pipefail

helper=${1:-$(cd "$(dirname "$0")/.." && pwd)/system_files/usr/libexec/case-os/update-apps}
[[ -f $helper ]] || { echo "test-update-apps: update-apps not found: $helper" >&2; exit 1; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
chmod 0755 "$tmp"

fail() {
    echo "test-update-apps: $*" >&2
    exit 1
}

stubs=$tmp/stubs
mkdir -p "$stubs"
chmod 0755 "$stubs"

cat > "$stubs/mise" <<'EOF'
#!/bin/sh
{
    printf 'call\t%s' "$PWD"
    printf '\t%s' "$@"
    printf '\n'
} >> "$CASE_OS_TEST_MISE_LOG"
if [ "${1:-}" = ls ]; then
    cat "$CASE_OS_TEST_MISE_LISTING"
    exit 0
fi
printf '%s\n' "$CASE_OS_TEST_MISE_OUTPUT"
exit "${CASE_OS_TEST_MISE_RC:-0}"
EOF
cat > "$stubs/flatpak" <<'EOF'
#!/bin/sh
exit 0
EOF
cat > "$stubs/brew" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$CASE_OS_TEST_BREW_LOG"
exit 0
EOF
cat > "$stubs/notify-send" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$CASE_OS_TEST_NOTIFY_LOG"
exit 0
EOF
chmod 0755 "$stubs/mise" "$stubs/flatpak" "$stubs/brew" "$stubs/notify-send"

run_update() { # case-name listing upgrade-rc
    local name=$1 listing=$2 upgrade_rc=$3 rc=0
    case_dir=$tmp/$name
    mkdir -p "$case_dir/home" "$case_dir/state" "$case_dir/log"
    printf '%s\n' "$listing" > "$case_dir/listing.json"
    local -a run_env=(
        "HOME=$case_dir/home"
        "XDG_STATE_HOME=$case_dir/state"
        "PATH=$stubs:/usr/bin:/bin"
        "CASE_OS_MISE=$stubs/mise"
        "CASE_OS_BREW=$stubs/brew"
        "CASE_OS_TEST_MISE_LISTING=$case_dir/listing.json"
        "CASE_OS_TEST_MISE_LOG=$case_dir/log/mise.log"
        "CASE_OS_TEST_MISE_RC=$upgrade_rc"
        "CASE_OS_TEST_MISE_OUTPUT=$name output"
        "CASE_OS_TEST_BREW_LOG=$case_dir/log/brew.log"
        "CASE_OS_TEST_NOTIFY_LOG=$case_dir/log/notify.log"
    )
    if (( EUID == 0 )); then
        chown -R 1000:1000 "$case_dir"
        setpriv --reuid=1000 --regid=1000 --clear-groups \
            env "${run_env[@]}" bash "$helper" user \
            > "$case_dir/log/out" 2> "$case_dir/log/err" || rc=$?
    else
        env "${run_env[@]}" bash "$helper" user \
            > "$case_dir/log/out" 2> "$case_dir/log/err" || rc=$?
    fi
    last_rc=$rc
    stamp=$case_dir/state/case-os/updates/mise
}

stamp_field() {
    sed -n "s/^$1=//p" "$stamp"
}

# Image-only tools are upgraded in one run from $HOME with exactly -C $HOME --yes upgrade.
run_update image-only \
    '{"opencode":{"version":"2.4.2","source":{"path":"/etc/mise/config.toml"}},"claude":{"version":"1.0.0","source":{"path":"/etc/mise/config.toml"}}}' 0
[[ $last_rc -eq 0 ]] || fail "image-only: update-apps exited $last_rc: $(cat "$case_dir/log/err")"
[[ -f $stamp ]] || fail "image-only: missing mise stamp"
[[ $(stamp_field result) == ok ]] || fail "image-only: result is $(stamp_field result)"
mapfile -t calls < "$case_dir/log/mise.log"
[[ ${#calls[@]} -eq 2 ]] || fail "image-only: expected ls and upgrade calls, got ${calls[*]}"
home=$case_dir/home
expected_upgrade=$'call\t'"$home"$'\t-C\t'"$home"$'\t--yes\tupgrade'
[[ ${calls[1]} == "$expected_upgrade" ]] ||
    fail "image-only: upgrade call was '${calls[1]}', expected '$expected_upgrade'"
if grep -q -- '--bump' "$case_dir/log/mise.log"; then
    fail "image-only: mise was called with --bump"
fi

# An empty tool list skips with "no mise tools" and does not upgrade.
run_update empty '{}' 0
[[ $last_rc -eq 0 ]] || fail "empty: update-apps exited $last_rc: $(cat "$case_dir/log/err")"
[[ -f $stamp ]] || fail "empty: missing mise stamp"
[[ $(stamp_field result) == skipped ]] || fail "empty: result is $(stamp_field result)"
[[ $(stamp_field detail) == "no mise tools" ]] || fail "empty: detail is $(stamp_field detail)"
[[ $(wc -l < "$case_dir/log/mise.log") -eq 1 ]] ||
    fail "empty: mise upgrade ran: $(cat "$case_dir/log/mise.log")"

# A failing upgrade writes result=failed.
run_update failing '{"opencode":{"version":"2.4.2","source":{"path":"/etc/mise/config.toml"}}}' 1
[[ $last_rc -eq 1 ]] || fail "failing: update-apps exited $last_rc, expected 1"
[[ -f $stamp ]] || fail "failing: missing mise stamp"
[[ $(stamp_field result) == failed ]] || fail "failing: result is $(stamp_field result)"
grep -q '^detail=.*mise upgrade exited 1' "$stamp" ||
    fail "failing: detail is $(stamp_field detail)"
[[ -s $case_dir/log/notify.log ]] || fail "failing: no notification sent"

echo "test-update-apps: ok"
