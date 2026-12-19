# shellcheck shell=bash
# Shared read-only checks for /usr/libexec/case-os/doctor and
# /usr/libexec/case-os/after-update, so the two agree on what is broken.
# This file is sourced and does nothing by itself.

HEALTH_CMD_TIMEOUT=${HEALTH_CMD_TIMEOUT:-3}

health_user_manager_reachable() {
    [[ -n ${XDG_RUNTIME_DIR:-} && -S ${XDG_RUNTIME_DIR}/systemd/private ]]
}

# Print the failed system unit lines, one per line.  Exits 1 with the command's
# diagnostic on stderr if systemctl itself failed.
health_failed_system_units() {
    local out rc=0
    out=$(timeout "$HEALTH_CMD_TIMEOUT" systemctl --failed --no-legend --plain 2>&1) || rc=$?
    if (( rc != 0 )); then
        printf '%s\n' "${out:-systemctl --failed exited $rc}" >&2
        return 1
    fi
    if [[ -n $out ]]; then
        printf '%s\n' "$out"
    fi
    return 0
}

# Print the failed user unit lines.  Exits 2 when there is no user manager in
# this environment, 1 when systemctl --user itself failed.
health_failed_user_units() {
    health_user_manager_reachable || return 2
    local out rc=0
    out=$(timeout "$HEALTH_CMD_TIMEOUT" systemctl --user --failed --no-legend --plain 2>&1) || rc=$?
    if (( rc != 0 )); then
        printf '%s\n' "${out:-systemctl --user --failed exited $rc}" >&2
        return 1
    fi
    if [[ -n $out ]]; then
        printf '%s\n' "$out"
    fi
    return 0
}

# Print an AVC denial report for this boot.  The first line is "ok <count>",
# "skip <reason>" or "error <reason>"; on ok up to five one-line summaries
# follow: comm, permission, scontext type, tcontext type and tclass.
# Returns 0 on ok, 2 when a normal user cannot read the journal, 1 on error.
health_avc_report() {
    local raw="" rc=0 errf err parsed prc=0
    if [[ $EUID -eq 0 ]]; then
        if ! command -v ausearch >/dev/null 2>&1; then
            printf 'error ausearch not installed\n'
            return 1
        fi
        raw=$(timeout "$HEALTH_CMD_TIMEOUT" ausearch -m AVC,USER_AVC -ts boot -i 2>&1) || rc=$?
        if (( rc != 0 )) && [[ $raw != *"<no matches>"* ]]; then
            raw=${raw//$'\n'/ }
            printf 'error ausearch failed (exit %s): %s\n' "$rc" "$raw"
            return 1
        fi
        if [[ $raw == *"<no matches>"* ]]; then
            raw=""
        fi
    else
        if ! command -v journalctl >/dev/null 2>&1; then
            printf 'error journalctl not installed\n'
            return 1
        fi
        errf=$(timeout 1 mktemp) || { printf 'error mktemp failed\n'; return 1; }
        raw=$(timeout "$HEALTH_CMD_TIMEOUT" journalctl -b -q --no-pager _TRANSPORT=audit 2>"$errf") || rc=$?
        err=$(<"$errf")
        timeout 1 rm -f "$errf"
        if (( rc == 124 )); then
            printf 'error journalctl timed out\n'
            return 1
        fi
        if (( rc != 0 )) || [[ $err == *"insufficient permissions"* || $err == *"Not seeing messages"* ||
                                $err == *"Permission denied"* || $err == *"No journal files"* ||
                                $err == *"Failed to open"* || $err == *"Failed to read"* ]]; then
            printf 'skip journal not readable by this user\n'
            return 2
        fi
    fi

    parsed=$(timeout "$HEALTH_CMD_TIMEOUT" python3 -c '
import re, sys

text = sys.stdin.read()
lines = text.splitlines()

def is_avc(line):
    if "_AUDIT_TYPE_NAME=AVC" in line or "_AUDIT_TYPE=1400" in line:
        return True
    if "avc:" in line or re.search(r"(?:^|\s)type=(?:USER_)?AVC\b", line):
        return True
    return False

avc = [line for line in lines if is_avc(line) and "denied" in line]

def field(line, name):
    m = re.search(r"(?:^|\s)" + name + r"=(\"([^\"]*)\"|([^\s,]+))", line)
    if not m:
        return "-"
    return m.group(2) if m.group(2) is not None else m.group(3)

def context_type(line, name):
    value = field(line, name)
    if value == "-":
        return "-"
    parts = value.split(":")
    return parts[2] if len(parts) >= 3 else value

print("ok %d" % len(avc))
for line in avc[:5]:
    comm = field(line, "comm")
    m = re.search(r"\{([^}]*)\}", line)
    perm = " ".join(m.group(1).split()) if m else "-"
    sctx = context_type(line, "scontext")
    tctx = context_type(line, "tcontext")
    tclass = field(line, "tclass")
    print("comm=%s permission=%s scontext=%s tcontext=%s tclass=%s" % (comm, perm, sctx, tctx, tclass))
' <<<"$raw") || prc=$?
    if (( prc != 0 )); then
        printf 'error could not parse AVC log\n'
        return 1
    fi
    printf '%s\n' "$parsed"
    return 0
}

# Print the image status as normalized JSON:
# {"source":..., "booted":{...}, "staged":{...}|null, "rollback":{...}|null,
#  "update_staged":true|false}.  Prefers rpm-ostree status over D-Bus (which
# works without root) and falls back to bootc status --json.  Returns 1 if
# neither reports a booted image.
health_image_json() {
    local raw="" norm=""
    if command -v rpm-ostree >/dev/null 2>&1; then
        raw=$(timeout "$HEALTH_CMD_TIMEOUT" rpm-ostree status --json 2>/dev/null) || raw=""
        if [[ -n $raw ]]; then
            norm=$(timeout "$HEALTH_CMD_TIMEOUT" python3 -c '
import json, sys

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
deps = data.get("deployments")
if not isinstance(deps, list) or not deps:
    sys.exit(1)
booted = next((d for d in deps if d.get("booted") is True), None)
staged = next((d for d in deps if d.get("staged") is True), None)
if booted is None:
    sys.exit(1)
rollback = None
for d in deps:
    if d.get("booted") is not True and d.get("staged") is not True:
        rollback = d
        break

def conv(d):
    if d is None:
        return None
    return {
        "image_ref": d.get("container-image-reference") or "",
        "digest": d.get("container-image-reference-digest") or "",
        "checksum": d.get("checksum") or "",
        "version": d.get("version") or "",
        "timestamp": d.get("timestamp") if d.get("timestamp") is not None else "",
    }

print(json.dumps({
    "source": "rpm-ostree",
    "booted": conv(booted),
    "staged": conv(staged),
    "rollback": conv(rollback),
    "update_staged": staged is not None,
}, separators=(",", ":")))
' <<<"$raw" 2>/dev/null) || norm=""
            if [[ -n $norm ]]; then
                printf '%s\n' "$norm"
                return 0
            fi
        fi
    fi
    if command -v bootc >/dev/null 2>&1; then
        raw=$(timeout "$HEALTH_CMD_TIMEOUT" bootc status --json 2>/dev/null) || raw=""
        if [[ -n $raw ]]; then
            norm=$(timeout "$HEALTH_CMD_TIMEOUT" python3 -c '
import json, sys

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
status = data.get("status")
if not isinstance(status, dict):
    sys.exit(1)

def conv(d):
    if not isinstance(d, dict) or not d:
        return None
    img = d.get("image")
    if not isinstance(img, dict):
        img = {}
    refobj = img.get("image")
    if isinstance(refobj, dict):
        ref = refobj.get("image") or ""
        transport = refobj.get("transport") or ""
    elif isinstance(refobj, str):
        ref = refobj
        transport = img.get("transport") or ""
    else:
        ref = ""
        transport = ""
    if ref and transport and transport != "registry":
        ref = transport + ":" + ref
    ostree = d.get("ostree")
    if not isinstance(ostree, dict):
        ostree = {}
    return {
        "image_ref": ref,
        "digest": img.get("imageDigest") or "",
        "checksum": ostree.get("checksum") or "",
        "version": img.get("version") or "",
        "timestamp": img.get("timestamp") or "",
    }

booted = conv(status.get("booted"))
if booted is None:
    sys.exit(1)
staged = conv(status.get("staged"))
rollback = conv(status.get("rollback"))
print(json.dumps({
    "source": "bootc",
    "booted": booted,
    "staged": staged,
    "rollback": rollback,
    "update_staged": staged is not None,
}, separators=(",", ":")))
' <<<"$raw" 2>/dev/null) || norm=""
            if [[ -n $norm ]]; then
                printf '%s\n' "$norm"
                return 0
            fi
        fi
    fi
    return 1
}

# Print the booted image's digest, or the ostree deployment checksum when the
# digest is not recorded.  Returns 1 if the image status cannot be read.
health_booted_signature() {
    local json sig rc=0
    json=$(health_image_json) || return 1
    sig=$(timeout "$HEALTH_CMD_TIMEOUT" python3 -c '
import json, sys
d = json.load(sys.stdin).get("booted") or {}
print(d.get("digest") or d.get("checksum") or "")
' <<<"$json" 2>/dev/null) || rc=$?
    if (( rc != 0 )) || [[ -z $sig ]]; then
        return 1
    fi
    printf '%s\n' "$sig"
    return 0
}
