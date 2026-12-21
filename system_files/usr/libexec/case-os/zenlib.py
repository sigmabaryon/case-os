"""Shared Zen helpers for case-os: URL checks, profile paths, containers,
Spaces, routing and taskbar-tab (web app) entries.

Used by /usr/libexec/case-os/open-url, /usr/libexec/case-os/webapp and
/usr/libexec/case-os/zen-prefs. Standard library only; browsers are started
with argv lists, never a shell.
"""

import configparser
import json
import os
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

MAX_URL_LENGTH = 8192
ALLOWED_SCHEMES = ("http", "https")

FLATPAK = "/usr/bin/flatpak"
ZEN_APP = "app.zen_browser.zen"
CONTAINER_LINK_EXTENSION = "{f069aec0-43c5-4bbf-b6b4-df95c4326b98}"


class UrlError(ValueError):
    """The handler refuses the URL (the message is shown in a notification)."""


class ContainersError(Exception):
    """containers.json exists but cannot be read."""


class SpacesError(Exception):
    """zen-sessions.jsonlz4 exists but cannot be read."""


class RoutingError(Exception):
    """zen-space-routing.jsonlz4 exists but cannot be read."""


# URLs ---------------------------------------------------------------------


def _bad_char(ch):
    # C0/C1 controls, DEL, and line/paragraph separators: never part of a
    # link someone clicked, and they would break the display and logs.
    return ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F or unicodedata.category(ch) in ("Zl", "Zp")


def validate_url(raw):
    """Check a URL given to the handler and return it (unchanged apart from
    surrounding whitespace; an absolute path becomes a file: URI).

    Raises UrlError for anything but http, https and local file URLs,
    control characters, and absurd lengths.
    """
    if not isinstance(raw, str):
        raise UrlError("not a string")
    url = raw.strip(" \t\r\n")
    if not url:
        raise UrlError("empty URL")
    if len(url) > MAX_URL_LENGTH:
        raise UrlError(f"URL longer than {MAX_URL_LENGTH} characters")
    if any(_bad_char(ch) for ch in url):
        raise UrlError("URL contains control characters")
    if url.startswith("/"):
        return Path(url).as_uri()
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError for a bad port
    except ValueError as e:
        raise UrlError(f"malformed URL: {e}") from None
    scheme = parts.scheme.lower()
    if scheme in ALLOWED_SCHEMES:
        if not host:
            raise UrlError("URL has no host")
        return url
    if scheme == "file":
        if parts.netloc not in ("", "localhost"):
            raise UrlError("remote file: URLs are not handled")
        if not parts.path.startswith("/"):
            raise UrlError("file: URL without an absolute path")
        return url
    shown = f'"{scheme}:"' if scheme else "no scheme"
    raise UrlError(f"{shown} links are not handled (only http, https and local files)")


def is_local_file(raw):
    """Whether a URL or path names a local file rather than a web link.

    An absolute path, or a file: URL with an empty/localhost netloc and an
    absolute path. Everything else is not a local file.
    """
    if not isinstance(raw, str):
        return False
    url = raw.strip(" \t\r\n")
    if url.startswith("/"):
        return True
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme.lower() == "file"
        and parts.netloc in ("", "localhost")
        and parts.path.startswith("/")
    )


def _display_clean(text):
    return "".join(
        ch for ch in text
        if not (ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F or unicodedata.category(ch) in ("Cc", "Cf"))
    )


def _clip_middle(text, limit=60):
    if len(text) <= limit:
        return text
    keep = limit - 1
    left = (keep + 1) // 2
    right = keep - left
    return text[:left] + "…" + (text[-right:] if right else "")


def header(url):
    """The chooser's header line: host and path, never the query, fragment,
    userinfo or port.

    The path is percent-decoded for display only and control characters are
    removed; the result is truncated in the middle to 60 characters with an
    ellipsis. A bare "/" path shows just the host.
    """
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        # xn--... labels are shown decoded, like browsers do.
        host = host.encode("ascii").decode("idna") if "xn--" in host else host
    except UnicodeError:
        pass
    path = unquote(parts.path, errors="replace")
    if path == "/":
        path = ""
    label = _display_clean(host) + _display_clean(path)
    return _clip_middle(label, 60)


# Zen's profile and containers ---------------------------------------------------


def zen_root(home=None):
    """The directory holding Zen's profiles.ini.

    The flatpak keeps it in .zen, the directory it persists by name: that is
    where 1.23.2b put its profile. The same build run outside the sandbox
    with no ~/.zen chose $XDG_CONFIG_HOME/zen instead, which in the flatpak
    would be config/zen, so that is looked at second. The first with a
    profiles.ini wins.
    """
    app = Path(home or Path.home()) / ".var/app" / ZEN_APP
    roots = [app / ".zen", app / "config/zen"]
    return next((r for r in roots if (r / "profiles.ini").is_file()), roots[0])


def _profile_path(root, section):
    path = section.get("Path")
    if not path:
        return None
    return root / path if section.get("IsRelative", "1") == "1" else Path(path)


def zen_profile(root):
    """The profile Zen actually uses.

    Like the Firefox it is built on (since 67), it picks the Default of its
    [Install<hash>] section and only falls back to the [Profile*] marked
    Default=1 without one, so an Install default wins even when a stale
    Default=1 profile exists. Returns a Path or None.
    """
    root = Path(root)
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    try:
        with open(root / "profiles.ini", encoding="utf-8") as f:
            ini.read_file(f)
    except (OSError, configparser.Error, UnicodeDecodeError):
        return None

    candidates = []
    for name in ini.sections():
        if name.startswith("Install") and ini[name].get("Default"):
            default = ini[name]["Default"]
            candidates.append(Path(default) if os.path.isabs(default) else root / default)
    profiles = [ini[n] for n in ini.sections() if n.startswith("Profile")]
    candidates += [_profile_path(root, p) for p in profiles if p.get("Default") == "1"]
    candidates += [_profile_path(root, p) for p in profiles]
    for path in candidates:
        if path and path.is_dir():
            return path
    return None


# Built-in containers store an l10nId instead of a name.
_L10N_NAMES = {
    "user-context-personal": "Personal",
    "user-context-work": "Work",
    "user-context-banking": "Banking",
    "user-context-shopping": "Shopping",
    "userContextPersonal.label": "Personal",
    "userContextWork.label": "Work",
    "userContextBanking.label": "Banking",
    "userContextShopping.label": "Shopping",
}


def _l10n_name(l10n_id):
    if l10n_id in _L10N_NAMES:
        return _L10N_NAMES[l10n_id]
    word = l10n_id.removeprefix("user-context-").removeprefix("userContext").removesuffix(".label")
    return word.replace("-", " ").strip().title() or l10n_id


def parse_containers(data):
    """Public containers from parsed containers.json, in file order:
    [{"id": userContextId, "name", "color", "icon"}]."""
    if not isinstance(data, dict) or not isinstance(data.get("identities"), list):
        raise ContainersError("containers.json has no identities list")
    result = []
    for ident in data["identities"]:
        if not isinstance(ident, dict) or ident.get("public") is not True:
            continue
        cid = ident.get("userContextId")
        if not isinstance(cid, int) or isinstance(cid, bool) or cid <= 0:
            continue
        name = ident.get("name")
        if not isinstance(name, str) or not name.strip():
            l10n = ident.get("l10nId") or ident.get("l10nID")
            name = _l10n_name(l10n) if isinstance(l10n, str) and l10n else f"Container {cid}"
        result.append({
            "id": cid,
            "name": name.strip(),
            "color": ident.get("color") if isinstance(ident.get("color"), str) else "",
            "icon": ident.get("icon") if isinstance(ident.get("icon"), str) else "",
        })
    return result


def parse_extension_active(data, extension_id=CONTAINER_LINK_EXTENSION):
    """Whether the profile's extensions.json marks extension_id installed and active."""
    if not isinstance(data, dict):
        return False
    addons = data.get("addons")
    if not isinstance(addons, list):
        return False
    for addon in addons:
        if not isinstance(addon, dict) or addon.get("id") != extension_id:
            continue
        if addon.get("active") is True and not addon.get("userDisabled"):
            return True
    return False


def read_extension_active(profile, attempts=3, delay=0.05):
    """Whether the Open external links in a container extension is active in a profile.

    A missing or unreadable extensions.json means it is not.
    """
    path = Path(profile) / "extensions.json"
    for attempt in range(attempts):
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return False
        except (OSError, UnicodeDecodeError):
            return False
        try:
            return parse_extension_active(json.loads(text))
        except json.JSONDecodeError:
            if attempt + 1 < attempts:
                time.sleep(delay)
    return False


def read_containers(profile, attempts=3, delay=0.05):
    """Containers of a profile. A missing file means none; a file that does
    not parse is read again (the browser may be writing it), then an error."""
    path = Path(profile) / "containers.json"
    error = None
    for attempt in range(attempts):
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError) as e:
            raise ContainersError(f"containers.json: {e.__class__.__name__}: {e.strerror if isinstance(e, OSError) else e}") from None
        try:
            return parse_containers(json.loads(text))
        except json.JSONDecodeError as e:
            error = e
            if attempt + 1 < attempts:
                time.sleep(delay)
    raise ContainersError(f"containers.json: invalid JSON ({error})")


# Spaces -----------------------------------------------------------------------
#
# Zen keeps its Spaces in the profile's zen-sessions.jsonlz4, under a top-level
# "spaces" list in display order: {uuid, name, icon?, containerTabId, theme…}.
# containerTabId is the Space's default container, 0 for none. The file is
# Mozilla's "mozLz4" framing: the 8 bytes "mozLz40\0", the decompressed size as
# a little-endian u32, then one raw LZ4 block. The standard library has no LZ4,
# so the block format is decoded here; it is thirty lines.

MOZLZ4_MAGIC = b"mozLz40\0"
# The whole session lives in that file, tabs and history entries included, so
# it is megabytes on a busy profile. This is a sanity bound, not a quota.
MAX_SESSION_BYTES = 256 * 1024 * 1024


def lz4_block(src, size):
    """Decompress one raw LZ4 block that must come to exactly size bytes."""
    out = bytearray()
    i, n = 0, len(src)
    try:
        while i < n:
            token = src[i]
            i += 1
            length = token >> 4
            if length == 15:
                while True:
                    extra = src[i]
                    i += 1
                    length += extra
                    if extra != 255:
                        break
            if i + length > n:
                raise ValueError("literal run past the end")
            out += src[i:i + length]
            i += length
            if i >= n:
                break  # the last sequence is literals only
            offset = src[i] | src[i + 1] << 8
            i += 2
            if offset == 0 or offset > len(out):
                raise ValueError("match offset outside the output")
            length = token & 15
            if length == 15:
                while True:
                    extra = src[i]
                    i += 1
                    length += extra
                    if extra != 255:
                        break
            length += 4
            if len(out) + length > size:
                raise ValueError("more output than the header declared")
            start = len(out) - offset
            if offset >= length:
                out += out[start:start + length]
            else:
                # The match overlaps what it is writing: the last offset bytes repeat.
                chunk = bytes(out[start:])
                out += (chunk * (length // offset + 1))[:length]
    except IndexError:
        raise ValueError("truncated block") from None
    if len(out) != size:
        raise ValueError(f"{len(out)} bytes, the header declared {size}")
    return bytes(out)


def read_mozlz4(path):
    """The parsed JSON of a .jsonlz4 file. Raises OSError or ValueError."""
    data = Path(path).read_bytes()
    if data[:8] != MOZLZ4_MAGIC or len(data) < 12:
        raise ValueError("not a mozLz4 file")
    size = int.from_bytes(data[8:12], "little")
    if size > MAX_SESSION_BYTES:
        raise ValueError(f"declares {size} bytes")
    return json.loads(lz4_block(data[12:], size))


def parse_spaces(data):
    """Spaces from a parsed zen-sessions file, in Zen's order:
    [{"uuid", "name", "container": userContextId or 0}]."""
    if not isinstance(data, dict) or not isinstance(data.get("spaces"), list):
        raise SpacesError("zen-sessions.jsonlz4 has no spaces list")
    result = []
    for space in data["spaces"]:
        if not isinstance(space, dict) or not isinstance(space.get("uuid"), str):
            continue
        name = space.get("name")
        cid = space.get("containerTabId")
        result.append({
            "uuid": space["uuid"],
            "name": name.strip() if isinstance(name, str) and name.strip() else "Space",
            "container": cid if isinstance(cid, int) and not isinstance(cid, bool) and cid > 0 else 0,
        })
    return result


def read_spaces(profile, attempts=3, delay=0.05):
    """Spaces of a profile. A missing file means none (Zen writes it on its
    first session save); one that does not decode is read again, because Zen
    rewrites it while running, then an error."""
    path = Path(profile) / "zen-sessions.jsonlz4"
    error = None
    for attempt in range(attempts):
        try:
            return parse_spaces(read_mozlz4(path))
        except FileNotFoundError:
            return []
        except OSError as e:
            raise SpacesError(f"zen-sessions.jsonlz4: {e.__class__.__name__}: {e.strerror}") from None
        except (ValueError, RecursionError) as e:
            error = e
            if attempt + 1 < attempts:
                time.sleep(delay)
    raise SpacesError(f"zen-sessions.jsonlz4: {error}")


# Space routing ----------------------------------------------------------------
#
# zen-space-routing.jsonlz4 is a mozLz4 JSON object:
#   {"routes": [{"id", "reference", "openIn", "matchType"}],
#    "defaultRouteExternal"?: str}
# openIn is a Space uuid, "most-recent-space" or "little-window". Missing
# defaultRouteExternal means "little-window". The first route that matches
# wins. Matching mirrors Zen's JS exactly: empty/whitespace references never
# match; "contains" is a case-insensitive substring test; "equal-to" strips,
# lowercases, drops a leading http(s):// and www., and one trailing "/"; and
# "regex" is a case-insensitive search with invalid patterns never matching.


def parse_routing(data):
    """Routing from a parsed zen-space-routing file ->
    {"routes": [...valid route dicts...], "default": str}."""
    if not isinstance(data, dict) or not isinstance(data.get("routes"), list):
        raise RoutingError("zen-space-routing.jsonlz4 has no routes list")
    routes = []
    for route in data["routes"]:
        if not isinstance(route, dict):
            continue
        reference = route.get("reference")
        open_in = route.get("openIn")
        match_type = route.get("matchType")
        if (
            not isinstance(reference, str)
            or not isinstance(open_in, str)
            or not open_in
            or not isinstance(match_type, str)
        ):
            continue
        ident = route.get("id")
        routes.append({
            "id": ident if isinstance(ident, str) else "",
            "reference": reference,
            "openIn": open_in,
            "matchType": match_type,
        })
    default = data.get("defaultRouteExternal")
    if not isinstance(default, str) or not default:
        default = "little-window"
    return {"routes": routes, "default": default}


def read_routing(profile, attempts=3, delay=0.05):
    """Routing rules of a profile. A missing file means no routes and
    "little-window"; one that does not decode is read again, then an error."""
    path = Path(profile) / "zen-space-routing.jsonlz4"
    error = None
    for attempt in range(attempts):
        try:
            data = read_mozlz4(path)
        except FileNotFoundError:
            return {"routes": [], "default": "little-window"}
        except OSError as e:
            raise RoutingError(f"zen-space-routing.jsonlz4: {e.__class__.__name__}: {e.strerror}") from None
        except (ValueError, RecursionError) as e:
            error = e
            if attempt + 1 < attempts:
                time.sleep(delay)
            continue
        return parse_routing(data)
    raise RoutingError(f"zen-space-routing.jsonlz4: {error}")


def _normalize_equal(value):
    value = value.lower().strip()
    if value.startswith("http://"):
        value = value[len("http://"):]
    elif value.startswith("https://"):
        value = value[len("https://"):]
    if value.startswith("www."):
        value = value[len("www."):]
    if value.endswith("/"):
        value = value[:-1]
    return value


def route_for(url, routing):
    """The openIn value for an external link, following Zen's Space routing:
    first matching route wins, otherwise the default (little-window)."""
    if not isinstance(routing, dict):
        return "little-window"
    routes = routing.get("routes")
    if not isinstance(routes, list):
        routes = []
    for route in routes:
        if not isinstance(route, dict):
            continue
        reference = route.get("reference")
        match_type = route.get("matchType")
        open_in = route.get("openIn")
        if (
            not isinstance(reference, str)
            or not reference.strip()
            or not isinstance(match_type, str)
            or not isinstance(open_in, str)
            or not open_in
        ):
            continue
        matched = False
        if match_type == "contains":
            matched = reference.lower() in url.lower()
        elif match_type == "equal-to":
            matched = _normalize_equal(url) == _normalize_equal(reference)
        elif match_type == "regex":
            try:
                matched = re.search(reference, url, re.I) is not None
            except re.error:
                matched = False
        if matched:
            return open_in
    default = routing.get("default")
    if isinstance(default, str) and default:
        return default
    return "little-window"


# Taskbar tabs (web apps) -----------------------------------------------------
#
# taskbartabs/taskbartabs.json holds the web apps created with Zen's "Add tab
# to taskbar" button. Entries look like {id, scopes: [{hostname}], userContextId,
# startUrl, name, shortcutRelativePath}. The top-level shape has not been
# confirmed, so read it tolerantly: a list, an object holding it under
# taskbarTabs, or any single key holding a list of such objects.


def taskbar_entries(data):
    """The raw taskbar-tab entries list and the top-level key holding it
    (None when data itself is the list)."""
    if isinstance(data, list):
        return data, None
    if isinstance(data, dict):
        if isinstance(data.get("taskbarTabs"), list):
            return data["taskbarTabs"], "taskbarTabs"
        lists = [(k, v) for k, v in data.items() if isinstance(v, list)]
        for key, value in lists:
            if any(
                isinstance(item, dict) and ("id" in item or "startUrl" in item)
                for item in value
            ):
                return value, key
        if lists:
            return lists[0][1], lists[0][0]
    return [], None


def parse_taskbar_tabs(data):
    """Web app entries from parsed taskbartabs.json, in file order:
    [{"id", "name", "start_url", "hosts": [hostnames], "container": int,
      "shortcut_relative_path"}].

    name is the raw JSON name (empty when Zen left it blank); callers fall back
    to the desktop entry's Name= and then the id. shortcut_relative_path is
    the raw shortcutRelativePath value, empty when absent.
    """
    entries, _ = taskbar_entries(data)
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ident = entry.get("id")
        start_url = entry.get("startUrl")
        if not isinstance(ident, str) or not ident:
            continue
        if not isinstance(start_url, str) or not start_url.strip():
            continue
        name = entry.get("name")
        if not isinstance(name, str):
            name = ""
        shortcut = entry.get("shortcutRelativePath")
        if not isinstance(shortcut, str):
            shortcut = ""
        hosts = []
        scopes = entry.get("scopes")
        if isinstance(scopes, list):
            for scope in scopes:
                if not isinstance(scope, dict):
                    continue
                host = scope.get("hostname")
                if isinstance(host, str) and host.strip():
                    hosts.append(host.strip())
        cid = entry.get("userContextId")
        result.append({
            "id": ident,
            "name": name.strip(),
            "start_url": start_url.strip(),
            "hosts": hosts,
            "container": cid if isinstance(cid, int) and not isinstance(cid, bool) and cid > 0 else 0,
            "shortcut_relative_path": shortcut.strip(),
        })
    return result


def read_taskbar_tabs(profile):
    """Web apps of a profile. A missing file means none; malformed entries
    are ignored."""
    path = Path(profile) / "taskbartabs" / "taskbartabs.json"
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    return parse_taskbar_tabs(data)
