#!/bin/bash
# Everything this image changes relative to Fedora Sway Atomic. Every package below comes from
# Fedora's own repositories except Ghostty, SwayOSD, Vicinae and Sunshine, which come from
# COPRs, intel-media-driver and ffmpeg, which come from RPM Fusion, and mise, starship, yazi,
# bluetui, calinator, zed, wlr-which-key, uosc and the gtklock modules, which are pinned releases
# in Containerfile stages.
set -ouex pipefail

### Drop slow mirrors during the build: abort a transfer below minrate after timeout seconds and
# try the next mirror. Removed again at the end so the shipped image keeps Fedora's dnf defaults.
mkdir -p /etc/dnf/libdnf5.conf.d
printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf

# The Containerfile keeps /var/cache in a cache mount across local builds, so repository metadata
# can outlive a package it lists: an update replaced runc-1.5.3 with 1.6.0 while cached metadata
# still named 1.5.3, and every mirror answered 404. --refresh re-checks each repository's repomd
# and downloads metadata only where it changed.
dnf5 makecache --refresh

### Compositor and login screen
# MangoWC replaces sway. sddm goes with it: on this base its greeter runs inside sway
# (sddm-wayland-sway), so it cannot outlive sway. greetd + gtkgreet is the login screen instead.
dnf5 remove -y sway sway-config-fedora sway-systemd grimshot sddm sddm-wayland-sway
# Zen (a Flatpak, installed on first boot) is the browser; swaync replaces dunst for notifications;
# fuzzel replaces rofi and wlogout; wiremix and bluetui replace pavucontrol and blueman;
# gtklock replaces swaylock.
dnf5 remove -y firefox firefox-langpacks dunst rofi rofi-themes pavucontrol blueman swaylock

### Default command-line tools. bat, btop, duf, eza, fd-find, fzf, gh, jq, lazygit, restic, ripgrep
# and zoxide from Fedora, plus starship and yazi from Containerfile stages, ship in the image, so
# they update with it. The dotfiles turn the same tools off in mise on case-os and bring their
# configs; agent CLIs, language toolchains and language servers stay in mise. git-delta is not
# added because the dotfiles do not use it. `restic mount` in `case-os backup browse` execs
# `fusermount` (FUSE 2), not fuse3's `fusermount3`, so the `fuse` package provides it.
# perl-File-MimeInfo's mimetype is how xdg-mime's generic path reads shared-MIME filename globs.
dnf5 install -y --setopt=install_weak_deps=False \
    mango \
    greetd greetd-selinux \
    cage gtkgreet gtklock wlopm wlr-randr wl-mirror \
    SwayNotificationCenter fuzzel wiremix swappy \
    adw-gtk3-theme NetworkManager-tui playerctl libva-utils \
    ddcutil \
    file perl-File-MimeInfo ffmpeg-free 7zip jq poppler-utils fd-find ripgrep fzf zoxide ImageMagick wl-clipboard \
    bat btop duf eza gh lazygit restic fuse \
    ibm-plex-sans-fonts ibm-plex-serif-fonts ibm-plex-mono-fonts \
    chezmoi \
    tailscale \
    moby-engine docker-compose docker-buildx \
    git just
[[ -x /usr/bin/fusermount ]] || { echo "missing: /usr/bin/fusermount" >&2; exit 1; }

### Full codecs from RPM Fusion, for remote desktop and for media in general. Fedora's
# libva-intel-media-driver is built with H.264 and HEVC compiled out (encode and decode), and
# Sunshine refuses a VA-API encoder without H.264; ffmpeg-free has no H.264 or HEVC decoders
# (yazi's video previews). RPM Fusion's intel-media-driver and ffmpeg replace them, Fedora's own
# libva stays. The swap keeps every package that linked the -free libraries (gstreamer1-plugin-libav,
# libheif-ffmpeg, libchromaprint), which move to ffmpeg-libs; Thunar's thumbnailer (tumbler) has no
# ffmpeg plugin here, so it is untouched. No GStreamer freeworld plugins. negativo17 (Universal
# Blue's choice) was declined for RPM Fusion. The release packages are removed again afterwards,
# like the COPRs below, so nothing else can ever come from RPM Fusion; a rebuild re-fetches them.
FEDORA_RELEASE=$(rpm -E %fedora)
dnf5 -y install \
    "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-${FEDORA_RELEASE}.noarch.rpm" \
    "https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-${FEDORA_RELEASE}.noarch.rpm"
dnf5 -y swap libva-intel-media-driver intel-media-driver
dnf5 -y swap ffmpeg-free ffmpeg --allowerasing
dnf5 -y remove rpmfusion-free-release rpmfusion-nonfree-release
rpm -q intel-media-driver ffmpeg ffmpeg-libs libva
# (Not `! cmd`: set -e ignores a negated command, so it would never stop the build.)
if rpm -q libva-intel-media-driver || rpm -q ffmpeg-free; then echo "Fedora's codec packages are still installed" >&2; exit 1; fi
if grep -rlis rpmfusion /etc/yum.repos.d/; then echo "an RPM Fusion repository is still configured" >&2; exit 1; fi
# The list is captured first: grep -q stops reading at its match, and pipefail would then count
# ffmpeg's SIGPIPE as a failure.
decoders=$(ffmpeg -hide_banner -decoders)
grep -qE '^ V\S* h264 ' <<<"$decoders" || { echo "ffmpeg: no h264 decoder" >&2; exit 1; }
grep -qE '^ V\S* hevc ' <<<"$decoders" || { echo "ffmpeg: no hevc decoder" >&2; exit 1; }

### mpv, Fedora's package (0.41.0), installed after the RPM Fusion swap so it links ffmpeg-libs'
# full libavcodec instead of ffmpeg-free's. Weak dependencies are off; uosc comes from the
# Containerfile's uosc-fetch stage and its config/system links from system_files and below.
dnf5 install -y --setopt=install_weak_deps=False mpv
rpm -q mpv || { echo "mpv: rpm -q mpv failed" >&2; exit 1; }
if rpm -q libavcodec-free ffmpeg-free; then echo "mpv: Fedora's -free codec packages are installed" >&2; exit 1; fi
# The libavcodec.so.* mpv resolves must be ffmpeg-libs' (the RPM Fusion build).
mpv_libavcodec=$(ldd /usr/bin/mpv | awk '/libavcodec\.so/{print $3}')
[[ -n $mpv_libavcodec ]] || { echo "mpv: ldd found no libavcodec.so" >&2; exit 1; }
mpv_libavcodec=$(readlink -f "$mpv_libavcodec")
mpv_libavcodec_rpm=$(rpm -qf "$mpv_libavcodec") || { echo "mpv: rpm -qf $mpv_libavcodec failed" >&2; exit 1; }
[[ $mpv_libavcodec_rpm == ffmpeg-libs-* ]] ||
    { echo "mpv: libavcodec is owned by $mpv_libavcodec_rpm, not ffmpeg-libs" >&2; exit 1; }
# The decoder listings are captured first: grep -q stops reading at its match, and pipefail
# would then count mpv's SIGPIPE as a failure.
mpv_vd=$(mpv --no-config --vd=help)
for dec in h264 hevc av1 vp9; do
    grep -qE "^[[:space:]]+($dec|[^ ]+ \($dec\)) - " <<<"$mpv_vd" ||
        { echo "mpv: --vd=help has no $dec decoder" >&2; exit 1; }
done
mpv_ad=$(mpv --no-config --ad=help)
for dec in aac opus; do
    grep -qE "^[[:space:]]+($dec|[^ ]+ \($dec\)) - " <<<"$mpv_ad" ||
        { echo "mpv: --ad=help has no $dec decoder" >&2; exit 1; }
done

### Ghostty, from the COPR the Ghostty documentation points Fedora users to. The repository is
# switched off again so nothing else can ever be pulled from it.
dnf5 -y copr enable scottames/ghostty
dnf5 -y install ghostty
dnf5 -y copr disable scottames/ghostty

### SwayOSD, from the upstream author's COPR (replaces wob; adds icons and caps lock feedback).
dnf5 -y copr enable erikreider/swayosd
dnf5 -y install --setopt=install_weak_deps=False swayosd
dnf5 -y copr disable erikreider/swayosd
# Guard only: no such files were found when this was re-checked (`rpm -ql swayosd` puts nothing in /),
# but a stray file in / fails bootc container lint.
rm -f /SwayOSD-*.tar.gz /swayosd.rpkg.spec
# SwayOSD names its volume and microphone icons sink-volume-* and source-volume-*, which its
# GResource does not carry and no icon theme has: without these links its popups show the
# missing-image placeholder (seen in the VM). They point at Adwaita's own symbolic SVGs. The
# lock-key icons are not linked: SwayOSD's GResource has those, and an Adwaita name would
# shadow its keycap.
icondir=/usr/share/icons/Adwaita/symbolic/status
for lvl in high medium low muted overamplified; do
    ln -sf "audio-volume-${lvl}-symbolic.svg" "$icondir/sink-volume-${lvl}-symbolic.svg"
done
for lvl in high medium low muted; do
    ln -sf "microphone-sensitivity-${lvl}-symbolic.svg" "$icondir/source-volume-${lvl}-symbolic.svg"
done
# GTK finds icons through Adwaita's icon-theme.cache, and in an ostree image every mtime is 0, so
# the cache never looks stale: without a rebuild the links above are invisible (seen in the VM).
gtk-update-icon-cache -f /usr/share/icons/Adwaita
grep -q sink-volume-high /usr/share/icons/Adwaita/icon-theme.cache || { echo "icon cache lacks sink-volume" >&2; exit 1; }

### Vicinae, the launcher ($mod+Space), from scottames/vicinae, the same packager's COPR as
# Ghostty's, switched off again the same way. cmark-gfm-lib comes from that COPR too. nodejs is
# named because the COPR build runs Raycast-style extensions with the system node and never
# downloads its own; weak dependencies are off so node's docs, full-i18n and npm stay out.
dnf5 -y copr enable scottames/vicinae
dnf5 -y install --setopt=install_weak_deps=False vicinae nodejs
dnf5 -y copr disable scottames/vicinae
grep -qx 'enabled=0' '/etc/yum.repos.d/_copr:copr.fedorainfracloud.org:scottames:vicinae.repo' || { echo "vicinae COPR is still enabled" >&2; exit 1; }

### Sunshine, the remote-desktop host that Moonlight connects to, from LizardByte's own COPR
# (Fedora does not package it). Every case-os machine carries it and every one can be a host, but
# it stays off until `case-os remote-host enable <user>`: the RPM ships no preset, so its user
# unit is not enabled, and our drop-in in /usr/lib/systemd/user also requires /etc/case-os/remote-host.
# The Flatpak was declined: on Wayland it captures only through the portal, which asks a chooser
# nobody is at the host to answer.
dnf5 -y copr enable lizardbyte/stable
dnf5 -y install --setopt=install_weak_deps=False Sunshine
dnf5 -y copr disable lizardbyte/stable
# The RPM gives /usr/bin/sunshine cap_sys_admin,cap_sys_nice=p, for KMS capture. case-os captures a
# MangoWC output through wlroots screencopy, which needs neither KMS nor CAP_SYS_ADMIN, so only
# cap_sys_nice (encoder thread priority) is kept.
setcap cap_sys_nice+p /usr/bin/sunshine
[[ $(getcap /usr/bin/sunshine) == "/usr/bin/sunshine cap_sys_nice=p" ]] || { echo "sunshine: unexpected file capabilities" >&2; exit 1; }

### SELinux alerts and disk health
# setroubleshoot-server provides sedispatch (the active audit dispatcher plugin in
# /etc/audit/plugins.d/sedispatch.conf), setroubleshootd and sealert. The setroubleshoot
# package is not installed: it is the seapplet GTK tray applet, and case-os has its own
# notification listener instead. smartmontools brings smartd and its SELinux module.
dnf5 install -y --setopt=install_weak_deps=False setroubleshoot-server smartmontools

### Image identity, marked the way Universal Blue marks its images (ublue-os/bluefin,
# build_files/base/00-image-info.sh, commit 86422ce): VARIANT_ID names the image, which is what
# the dotfiles detect a case-os machine by, and image-info.json records where updates come from.
# ID stays fedora, so nothing that keys on the distribution changes.
IMAGE_NAME=case-os            # image-template.env
IMAGE_VENDOR=sigmabaryon      # image-template.env; disk_config/iso.toml switches installs to this registry
BASE_IMAGE_NAME=fedora-sway-atomic
# shellcheck source=/dev/null
FEDORA_MAJOR_VERSION=$(. /usr/lib/os-release && echo "$VERSION_ID")
mkdir -p /usr/share/case-os
cat > /usr/share/case-os/image-info.json <<EOF
{
  "image-name": "$IMAGE_NAME",
  "image-vendor": "$IMAGE_VENDOR",
  "image-ref": "ostree-unverified-registry:ghcr.io/$IMAGE_VENDOR/$IMAGE_NAME",
  "image-tag": "latest",
  "base-image-name": "$BASE_IMAGE_NAME",
  "fedora-version": "$FEDORA_MAJOR_VERSION"
}
EOF
sed -i -e "s|^VARIANT_ID=.*|VARIANT_ID=$IMAGE_NAME|" -e 's|^VARIANT=.*|VARIANT="case-os"|' \
    -e 's|(Sway Atomic)|(case-os)|' -e "s|^LOGO=.*|LOGO=$IMAGE_NAME|" /usr/lib/os-release
grep -q '^LOGO=' /usr/lib/os-release || echo "LOGO=$IMAGE_NAME" >> /usr/lib/os-release
echo "IMAGE_ID=\"$IMAGE_NAME\"" >> /usr/lib/os-release
grep -qx "VARIANT_ID=$IMAGE_NAME" /usr/lib/os-release || { echo "os-release: VARIANT_ID not set" >&2; exit 1; }
grep -qx "LOGO=$IMAGE_NAME" /usr/lib/os-release || { echo "os-release: LOGO not set" >&2; exit 1; }

### Verify generated theme and key files match their sources before copying anything.
python3 /ctx/gen-theme.py --check --root /ctx
python3 /ctx/gen-keys.py --check --root /ctx
# Re-check the curated Ghostty defaults against the installed binary's own keybind list.
python3 /ctx/gen-keys.py --verify-ghostty --root /ctx

### Files from system_files/. Copied after the packages, so a config file of ours replaces the
# packaged one instead of the package writing an .rpmnew beside it.
cp -avf /ctx/system_files/. /

### mpv and uosc: the uosc-fetch stage's files live in /usr/share/case-os/mpv/uosc; mpv's system
# config dir is /etc/mpv, so link uosc's script and fonts there (mpv-mpris links its script into
# /etc/mpv/scripts the same way).
mkdir -p /etc/mpv/scripts
ln -sfn /usr/share/case-os/mpv/uosc/scripts/uosc /etc/mpv/scripts/uosc
ln -sfn /usr/share/case-os/mpv/uosc/fonts /etc/mpv/fonts
for f in /etc/mpv/scripts/uosc/main.lua /etc/mpv/fonts/uosc_icons.otf; do
    [[ -f $f ]] || { echo "missing: $f" >&2; exit 1; }
done
# mpv must see the system config as a fresh account would: with a throwaway HOME and no
# XDG_CONFIG_HOME, `~~/fonts` and find_config_file must resolve under /etc/mpv. (mpv 0.41 has no
# script-list property, so the loaded-script list is not checked.)
mpv_probe_home=$(mktemp -d)
mpv_probe_dir=$(mktemp -d)
mpv_probe_lua="$mpv_probe_dir/probe.lua"
cat > "$mpv_probe_lua" <<'LUA'
local function out(k, v) print('CASEOS ' .. k .. '=' .. tostring(v)) end
out('fonts', mp.command_native({'expand-path', '~~/fonts'}))
out('scripts_uosc', mp.find_config_file('scripts/uosc/main.lua'))
out('uosc_conf', mp.find_config_file('script-opts/uosc.conf'))
out('input_conf', mp.find_config_file('input.conf'))
out('mpv_conf', mp.find_config_file('mpv.conf'))
mp.commandv('quit')
LUA
mpv_probe_out=$(HOME="$mpv_probe_home" XDG_CONFIG_HOME= timeout 20 mpv --idle=once --vo=null --ao=null --script="$mpv_probe_lua" </dev/null 2>&1) ||
    { echo "mpv: fresh-account probe failed: $mpv_probe_out" >&2; rm -rf "$mpv_probe_home" "$mpv_probe_dir"; exit 1; }
rm -rf "$mpv_probe_home" "$mpv_probe_dir"
for pair in fonts:/etc/mpv/fonts \
            scripts_uosc:/etc/mpv/scripts/uosc/main.lua \
            uosc_conf:/etc/mpv/script-opts/uosc.conf \
            input_conf:/etc/mpv/input.conf \
            mpv_conf:/etc/mpv/mpv.conf; do
    key=${pair%%:*}
    want=${pair#*:}
    got=$(sed -n "s/.*CASEOS $key=//p" <<<"$mpv_probe_out")
    [[ $got == "$want" ]] ||
        { echo "mpv: fresh-account $key resolved to '${got:-nothing}', expected $want" >&2; exit 1; }
done
# Every video/* and audio/* MIME type in Fedora mpv's desktop entry opens in mpv through the
# XDG defaults; images are the next block. xdg-mime confirms the defaults are readable with a
# fresh HOME.
mpv_mimes=$(grep '^MimeType=' /usr/share/applications/mpv.desktop | cut -d= -f2- | tr ';' '\n' |
    grep -E '^(video|audio)/' || true)
[[ -n $mpv_mimes ]] || { echo "mpv: no video/audio MIME types in mpv.desktop" >&2; exit 1; }
while IFS= read -r mime; do
    [[ -n $mime ]] || continue
    grep -qxF "$mime=mpv.desktop" /etc/xdg/mimeapps.list ||
        { echo "mimeapps.list: missing $mime=mpv.desktop" >&2; exit 1; }
done <<<"$mpv_mimes"
mpv_default=$(XDG_CONFIG_HOME=/nonexistent XDG_DATA_HOME=/nonexistent timeout 10 xdg-mime query default video/x-matroska) ||
    { echo "mimeapps.list: xdg-mime query default video/x-matroska failed" >&2; exit 1; }
[[ $mpv_default == mpv.desktop ]] ||
    { echo "mimeapps.list: video/x-matroska opens in '${mpv_default:-nothing}', expected mpv.desktop" >&2; exit 1; }
# Every image/* MIME type in Fedora imv-dir's desktop entry opens in imv-dir (the folder opener),
# overriding Zen's Flatpak export; xdg-mime confirms it with a fresh HOME.
imv_mimes=$(grep '^MimeType=' /usr/share/applications/imv-dir.desktop | cut -d= -f2- | tr ';' '\n' |
    grep -E '^image/' || true)
[[ -n $imv_mimes ]] || { echo "imv-dir: no image MIME types in imv-dir.desktop" >&2; exit 1; }
while IFS= read -r mime; do
    [[ -n $mime ]] || continue
    grep -qxF "$mime=imv-dir.desktop" /etc/xdg/mimeapps.list ||
        { echo "mimeapps.list: missing $mime=imv-dir.desktop" >&2; exit 1; }
done <<<"$imv_mimes"
imv_default=$(XDG_CONFIG_HOME=/nonexistent XDG_DATA_HOME=/nonexistent timeout 10 xdg-mime query default image/png) ||
    { echo "mimeapps.list: xdg-mime query default image/png failed" >&2; exit 1; }
[[ $imv_default == imv-dir.desktop ]] ||
    { echo "mimeapps.list: image/png opens in '${imv_default:-nothing}', expected imv-dir.desktop" >&2; exit 1; }
# Outside GNOME/KDE, xdg-mime's generic path reads the shared MIME filename globs only through
# mimetype (perl-File-MimeInfo): probe filetypes with XDG_CURRENT_DESKTOP unset.
mime_probe_dir=$(mktemp -d)
printf 'print(1)\n' > "$mime_probe_dir/x.py"
printf 'echo hi\n' > "$mime_probe_dir/x.sh"
printf 'hello\n' > "$mime_probe_dir/x.md"
printf 'hello\n' > "$mime_probe_dir/t.txt"
for pair in x.py:text/x-python \
            x.sh:text/x-shellscript \
            x.md:text/markdown \
            t.txt:text/plain; do
    mime_file=${pair%%:*}
    mime_want=${pair#*:}
    mime_got=$(env -u XDG_CURRENT_DESKTOP timeout 10 xdg-mime query filetype "$mime_probe_dir/$mime_file") ||
        { echo "xdg-mime: query filetype $mime_file failed" >&2; rm -rf "$mime_probe_dir"; exit 1; }
    [[ $mime_got == "$mime_want" ]] ||
        { echo "xdg-mime: $mime_file is '${mime_got:-nothing}', expected $mime_want" >&2; rm -rf "$mime_probe_dir"; exit 1; }
done
rm -rf "$mime_probe_dir"
# Re-check the curated mpv keys against the installed mpv's built-in bindings, the shipped
# input.conf against uosc's bindings and no unexpected shadowing of a built-in.
python3 /ctx/gen-keys.py --verify-mpv --root /ctx

### SELinux: dontaudit the harmless loadkeys write probe on tty1 (see the module's comments).
# The policy store is /etc/selinux on this base, so semodule installs into the image's store.
semodule -i /usr/share/selinux/packages/case-os/case-os-loadkeys.cil
semodule -l | grep -qx 'case-os-loadkeys' || { echo "SELinux: case-os-loadkeys module is not loaded" >&2; exit 1; }

### SELinux: dontaudit systemd-getty-generator's write probe on a serial tty a user is logged in on.
semodule -i /usr/share/selinux/packages/case-os/case-os-getty-generator.cil
semodule -l | grep -qx 'case-os-getty-generator' || { echo "SELinux: case-os-getty-generator module is not loaded" >&2; exit 1; }

chmod 0755 /etc/mango/autostart.sh /usr/libexec/luks-enable-tpm2-autounlock.sh /usr/libexec/luks-disable-tpm2-autounlock.sh \
    /usr/libexec/case-os/osd /usr/libexec/case-os/lock /usr/libexec/case-os/power-menu \
    /usr/libexec/case-os/launcher \
    /usr/libexec/case-os/tpm-enroll /usr/libexec/case-os/mango-ipc /usr/libexec/case-os/keys-picker \
    /usr/libexec/case-os/menu /usr/libexec/case-os/share-picker /usr/libexec/case-os/wifi-picker \
    /usr/libexec/case-os/screenshot /usr/libexec/case-os/color-picker \
    /usr/libexec/case-os/last-tag /usr/libexec/case-os/focus-urgent /usr/libexec/case-os/navigator \
    /usr/libexec/case-os/brightness /usr/libexec/case-os/display /usr/libexec/case-os/bluetooth \
    /usr/libexec/case-os/stream-output /usr/libexec/case-os/moonlight /usr/libexec/case-os/wallpaper \
    /usr/libexec/case-os/ghostty-config-migrate /usr/libexec/case-os/greeter \
    /usr/libexec/case-os/runtime-pm /usr/libexec/case-os/zed-config /usr/libexec/case-os/zen-prefs /usr/libexec/case-os/brotab-mediator \
    /usr/libexec/case-os/open-url /usr/libexec/case-os/open-with /usr/libexec/case-os/webapp \
    /usr/libexec/case-os/nightlight \
    /usr/libexec/case-os/backup /usr/libexec/case-os/hold /usr/bin/case-os
chmod 0755 /usr/libexec/case-os/groups
chmod 0644 /usr/libexec/case-os/zenlib.py \
    /etc/greetd/config.toml /etc/greetd/environments /etc/greetd/gtkgreet.css /etc/greetd/colors.css \
    /etc/profile.d/zz-case-os-shell.sh /etc/gitconfig

# greetd sources /etc/profile, and so /etc/profile.d/brew.sh, as its system user (uid 961,
# xdm_t) before starting the greeter; SELinux denies xdm_t executing Homebrew, which belongs
# to uid 1000 and refuses root anyway. System accounts (uid < 1000) leave it alone; normal
# users keep Homebrew on PATH. sed inserts right after brew.sh's shebang, leaving ublue's
# logic untouched so a brew image bump only needs the same prepended guard.
sed -i '2i\
# System accounts (uid < 1000, such as greetd, which sources /etc/profile as xdm_t) leave\
# Homebrew alone: it belongs to uid 1000 and SELinux denies the greeter executing it.\
[ "${EUID:-$(id -u)}" -ge 1000 ] || return 0' /etc/profile.d/brew.sh
brew_guard='[ "${EUID:-$(id -u)}" -ge 1000 ] || return 0'
[[ $(grep -Fxc "$brew_guard" /etc/profile.d/brew.sh) -eq 1 ]] ||
    { echo "brew.sh: uid guard is missing or duplicated" >&2; exit 1; }
grep -q 'brew shellenv' /etc/profile.d/brew.sh ||
    { echo "brew.sh: brew shellenv is missing" >&2; exit 1; }
root_brew=$(bash -c '. /etc/profile.d/brew.sh; echo "${HOMEBREW_PREFIX-unset}"') ||
    { echo "brew.sh: failed to source as root" >&2; exit 1; }
[[ $root_brew == unset ]] ||
    { echo "brew.sh: root did not skip Homebrew: $root_brew" >&2; exit 1; }
user_brew=$(setpriv --reuid=1000 --regid=1000 --clear-groups bash -c '. /etc/profile.d/brew.sh; echo ok') ||
    { echo "brew.sh: failed to source as uid 1000" >&2; exit 1; }
[[ $user_brew == ok ]] ||
    { echo "brew.sh: uid 1000 did not source brew.sh: $user_brew" >&2; exit 1; }

# bat reads themes only from its cache, and /usr is read-only at run time, so build the
# cache from the image's theme here and fail unless bat lists it.
BAT_CACHE_PATH=/usr/share/case-os/bat/cache bat cache --build --source /usr/share/case-os/bat
bat_themes=$(BAT_CACHE_PATH=/usr/share/case-os/bat/cache bat --list-themes --color=never)
grep -qx 'Dark Modern HC' <<<"$bat_themes" ||
    { echo "bat cache: Dark Modern HC theme is missing" >&2; exit 1; }

### Zed, from the Containerfile's zed-fetch stage. The CLI finds libexec/zed-editor relative to its
# resolved path, so a relative symlink into /usr/lib/zed.app works; read-only /usr means updates
# come only with the image.
ln -sf ../lib/zed.app/bin/zed /usr/bin/zed
cp /usr/lib/zed.app/share/applications/dev.zed.Zed.desktop /usr/share/applications/dev.zed.Zed.desktop
sed -i 's|^Icon=.*|Icon=zed|' /usr/share/applications/dev.zed.Zed.desktop
grep -qx 'Icon=zed' /usr/share/applications/dev.zed.Zed.desktop || { echo "zed desktop entry: Icon is not zed" >&2; exit 1; }
desktop-file-validate /usr/share/applications/dev.zed.Zed.desktop
# Confirm text/x-python resolves to Zed as /etc/xdg/mimeapps.list names it.
zed_default=$(env -u XDG_CURRENT_DESKTOP XDG_CONFIG_HOME=/nonexistent XDG_DATA_HOME=/nonexistent timeout 10 xdg-mime query default text/x-python) ||
    { echo "mimeapps.list: xdg-mime query default text/x-python failed" >&2; exit 1; }
[[ $zed_default == dev.zed.Zed.desktop ]] ||
    { echo "mimeapps.list: text/x-python opens in '${zed_default:-nothing}', expected dev.zed.Zed.desktop" >&2; exit 1; }
# Icons go into hicolor so Icon=zed resolves; the cache is rebuilt later, after Calinator's icon is
# in place too (see Waybar widgets).
cp -a /usr/lib/zed.app/share/icons/hicolor/. /usr/share/icons/hicolor/
for f in /usr/lib/zed.app/libexec/zed-editor /usr/bin/zed \
         /usr/share/applications/dev.zed.Zed.desktop; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
zed_icons=(/usr/share/icons/hicolor/*/apps/zed.*)
[[ -e ${zed_icons[0]} ]] || { echo "missing: hicolor zed icon" >&2; exit 1; }
# The build runs as root, which the CLI refuses unless told; this only prints the version.
zed_version=$(ZED_ALLOW_ROOT=true zed --version)
grep -q '^Zed 1\.33\.0' <<<"$zed_version" || { echo "zed: unexpected version: $zed_version" >&2; exit 1; }

### Launcher entries nobody here opens from the launcher. Hidden in place with NoDisplay, the way
# Bazzite hides input-remapper (build_files/bazzite-deck/04-finalize.sh). foot stays installed:
# $mod+Shift+Return opens it, the terminal that still works when Ghostty's OpenGL does not.
# Print Settings stays too (system-config-printer from a terminal), as do Thunar's two extra entries.
# xfce4-panel cannot be removed, because Thunar links its libxfce4panel, so its "Panel" entry is hidden.
# btop's entry is a terminal app, which fuzzel has no terminal configured to open; it runs from a shell.
# Sunshine's three launcher entries are hidden because `case-os remote-host` is how it is turned on,
# and a launcher-started Sunshine would run outside its unit.
# Vicinae's own entry is hidden for the same reason: its Exec starts a second server outside vicinae.service.
for f in foot footclient foot-server system-config-printer thunar-bulk-rename thunar-settings panel-preferences btop dev.lizardbyte.app.Sunshine dev.lizardbyte.app.Sunshine.kwin dev.lizardbyte.app.Sunshine.terminal vicinae; do
    desktop-file-edit --set-key=NoDisplay --set-value=true "/usr/share/applications/$f.desktop"
done
# Fedora's Swappy entry has an Exec that GLib cannot parse, so no "Open with" list offers Swappy for
# images. Give it a plain one, and check that GLib now loads it and lists it.
desktop-file-edit --set-key=Exec --set-value='swappy -f %f' /usr/share/applications/swappy.desktop
update-desktop-database /usr/share/applications
gio mime image/png | grep 'swappy\.desktop' >/dev/null ||
    { echo "swappy.desktop: still not offered for image/png" >&2; exit 1; }

# XDG autostart runs under MangoWC (see /usr/lib/systemd/user/mango-session.target.d/). The stock
# nm-applet entry would start a second applet without --indicator, which waybar's tray needs;
# autostart.sh starts the right one. sed, not desktop-file-edit, which refuses "mango" as a desktop
# name it does not know; systemd's autostart condition only compares it with XDG_CURRENT_DESKTOP.
sed -i -E 's/^(NotShowIn=.*;)$/\1mango;/' /etc/xdg/autostart/nm-applet.desktop
grep -qx 'NotShowIn=.*;mango;' /etc/xdg/autostart/nm-applet.desktop || { echo "nm-applet.desktop: NotShowIn not extended" >&2; exit 1; }
# 1Password's autostart is the image's own entry; a user hides it with a copy in
# ~/.config/autostart containing Hidden=true.
desktop-file-validate /etc/xdg/autostart/com.onepassword.OnePassword.desktop

# Every file a config here points at must exist, or the screen it draws comes up broken.
for f in /usr/share/backgrounds/case-os/default.png \
         /usr/share/backgrounds/case-os/case-os-2560x1440.png /usr/share/backgrounds/case-os/case-os-3840x2160.png \
         /usr/share/backgrounds/case-os/case-os-1920x1200.png \
         /usr/share/icons/hicolor/512x512/apps/case-os.png /usr/share/pixmaps/case-os.png \
         /etc/xdg/fuzzel/fuzzel.ini /etc/xdg/wlr-which-key/config.yaml \
         "/usr/share/ghostty/themes/Dark Modern HC" /usr/libexec/lxqt-policykit-agent \
         /usr/share/homebrew.tar.zst /etc/profile.d/brew.sh \
         /usr/share/icons/Adwaita/symbolic/status/sink-volume-high-symbolic.svg \
         /usr/share/icons/Adwaita/symbolic/status/source-volume-high-symbolic.svg \
         /usr/lib/firewalld/zones/tailscale.xml /usr/lib/firewalld/services/sunshine.xml \
         /usr/lib/firewalld/services/localsend.xml /usr/lib/firewalld/policies/case-os-localsend.xml \
         /usr/share/case-os/sunshine/sunshine.conf /usr/share/case-os/sunshine/apps.json \
         /usr/share/vicinae/themes/dark-modern-hc.toml /usr/share/case-os/vicinae/settings.json /usr/share/case-os/vicinae/case-os.jsonc /usr/bin/node \
         /usr/share/case-os/ghostty/config /usr/share/case-os/ghostty/stub.ghostty /etc/skel/.config/ghostty/config.ghostty /usr/libexec/case-os/ghostty-config-migrate \
         /usr/share/case-os/zed/settings.json /usr/share/case-os/zed/keymap.json /usr/share/case-os/zed/tasks.json \
         "/usr/share/case-os/zed/themes/Dark Modern HC.json" \
         /etc/profile.d/zz-case-os-shell.sh /usr/share/case-os/starship.toml \
         /usr/libexec/case-os/greeter /usr/libexec/case-os/wallpaper \
         /usr/libexec/case-os/runtime-pm /usr/lib/systemd/system/case-os-runtime-pm.service \
         /usr/libexec/case-os/zen-prefs /usr/libexec/case-os/brotab-mediator \
         /usr/libexec/case-os/zenlib.py /usr/libexec/case-os/open-url /usr/libexec/case-os/webapp \
         /usr/libexec/case-os/open-with \
         /usr/libexec/case-os/navigator /usr/share/case-os/navigator.conf \
         /usr/share/applications/case-os-links.desktop /etc/xdg/mimeapps.list \
         /usr/lib/systemd/user/case-os-webapp-fix.path /usr/lib/systemd/user/case-os-webapp-fix.service \
         /usr/share/case-os/flatpak/overrides/app.zen_browser.zen \
         /usr/lib/tmpfiles.d/case-os-flatpak-overrides.conf \
         /etc/xdg/autostart/com.onepassword.OnePassword.desktop \
         /usr/lib/NetworkManager/conf.d/50-case-os-wifi-powersave-off.conf \
         /usr/share/case-os/bat/config /usr/share/case-os/bat/cache "/usr/share/case-os/bat/themes/Dark Modern HC.tmTheme" /usr/share/case-os/eza/theme.yml /usr/share/case-os/lazygit/config.yml /usr/share/case-os/ripgrep/config \
         /usr/share/case-os/theme/env.sh /usr/share/case-os/theme/glamour.json /usr/share/case-os/inputrc /usr/share/btop/themes/dark-modern-hc.theme \
         /usr/share/case-os/opencode/themes/dark-modern-hc.json /usr/share/case-os/agy/themes/dark-modern-hc.json \
         /usr/share/case-os/codex/themes/dark-modern-hc.tmTheme /usr/share/case-os/wiremix/wiremix.toml \
         /usr/share/case-os/calinator/dark-modern-hc/colors.toml \
         /usr/libexec/case-os/notify-capture /usr/libexec/case-os/notify-summary \
         /usr/share/case-os/yazi/yazi.toml /usr/share/case-os/yazi/init.lua /usr/share/case-os/yazi/plugins/git.yazi/main.lua \
         /etc/gitconfig; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
# yazi has no --debug flag; `ya env` (on a pty, since it asks for the terminal size) prints its
# config paths and versions without starting the UI.
yazi_env=$(python3 - <<'PY'
import os, pty
env = os.environ | {'YAZI_CONFIG_HOME': '/usr/share/case-os/yazi'}
pid, fd = pty.fork()
if pid == 0:
    os.execvpe('ya', ['ya', 'env'], env)
out = b''
while True:
    try:
        chunk = os.read(fd, 4096)
    except OSError:
        break
    if not chunk:
        break
    out += chunk
_, status = os.waitpid(pid, 0)
print(out.decode(errors='replace'))
raise SystemExit(os.waitstatus_to_exitcode(status))
PY
) || { echo "yazi config: ya env failed" >&2; exit 1; }
grep -q /usr/share/case-os/yazi <<<"$yazi_env" ||
    { echo "yazi config: YAZI_CONFIG_HOME is not loaded" >&2; exit 1; }
[[ $(git config --system init.defaultBranch) == main ]] ||
    { echo "gitconfig: init.defaultBranch is not main" >&2; exit 1; }
[[ $(git config --system color.diff.new) =~ ^#[0-9a-fA-F]{6}$ ]] ||
    { echo "gitconfig: color.diff.new is not a #rrggbb colour" >&2; exit 1; }
# Every default the profile.d script sets must point at the image's files, and a user's own
# file created mid-session must win when the image's values are inherited.
profile_home=$(mktemp -d)
values=$(env -i HOME="$profile_home" PATH=/usr/bin:/usr/sbin sh -c '. /etc/profile.d/zz-case-os-shell.sh; printf "%s %s %s %s %s %s\n" "$BAT_CONFIG_PATH" "$EZA_CONFIG_DIR" "$RIPGREP_CONFIG_PATH" "$LG_CONFIG_FILE" "$INPUTRC" "$YAZI_CONFIG_HOME"')
read -r bat_config eza_config rg_config lg_config inputrc yazi_config <<<"$values"
[[ $bat_config == /usr/share/case-os/bat/config && $eza_config == /usr/share/case-os/eza &&
   $rg_config == /usr/share/case-os/ripgrep/config &&
   $lg_config == /usr/share/case-os/lazygit/config.yml &&
   $inputrc == /usr/share/case-os/inputrc &&
   $yazi_config == /usr/share/case-os/yazi ]] ||
    { echo "shell defaults: unexpected fresh-account values: $values" >&2; exit 1; }
mkdir -p "$profile_home/.config/bat" "$profile_home/.config/ripgrep"
touch "$profile_home/.config/bat/config" "$profile_home/.config/ripgrep/config"
values=$(env -i HOME="$profile_home" PATH=/usr/bin:/usr/sbin BAT_CONFIG_PATH="$bat_config" EZA_CONFIG_DIR="$eza_config" \
    RIPGREP_CONFIG_PATH="$rg_config" LG_CONFIG_FILE="$lg_config" INPUTRC="$inputrc" \
    sh -c '. /etc/profile.d/zz-case-os-shell.sh; printf "%s %s\n" "${BAT_CONFIG_PATH-unset}" "$RIPGREP_CONFIG_PATH"')
[[ $values == "unset $profile_home/.config/ripgrep/config" ]] ||
    { echo "shell defaults: user files did not override inherited defaults: $values" >&2; exit 1; }
rm -rf "$profile_home"
# zed-config seeds a new account's ~/.config/zed and leaves existing files alone; exercise it.
T=$(mktemp -d)
HOME=$T /usr/libexec/case-os/zed-config
for f in settings.json keymap.json tasks.json; do
    [[ -f $T/.config/zed/$f ]] || { echo "zed-config: did not seed $f" >&2; exit 1; }
done
grep -q "$T/.local/share/mise/installs/claude" "$T/.config/zed/settings.json" ||
    { echo "zed-config: CLAUDE_CODE_EXECUTABLE did not expand HOME" >&2; exit 1; }
if grep -q '@HOME@' "$T/.config/zed/settings.json"; then
    echo "zed-config: settings.json still contains @HOME@" >&2; exit 1
fi
theme_link="$T/.config/zed/themes/Dark Modern HC.json"
[[ -L $theme_link && -e $theme_link ]] || { echo "zed-config: theme is not a live symlink" >&2; exit 1; }
second=$(HOME=$T /usr/libexec/case-os/zed-config)
[[ -z $second ]] || { echo "zed-config: second run printed: $second" >&2; exit 1; }
HOME=$T /usr/libexec/case-os/zed-config --check || { echo "zed-config --check: expected 0" >&2; exit 1; }
python3 - "$T/.config/zed/settings.json" "$T/.config/zed/keymap.json" "$T/.config/zed/tasks.json" <<'PY'
import json, sys

def strip_jsonc(text):
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                i += 1
                if c == '\\' and i < n:
                    out.append(text[i])
                    i += 1
                elif c == '"':
                    break
        elif text.startswith('//', i):
            j = text.find('\n', i)
            i = n if j == -1 else j
        elif text.startswith('/*', i):
            j = text.find('*/', i + 2)
            i = n if j == -1 else j + 2
        else:
            out.append(ch)
            i += 1
    text = ''.join(out)
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                i += 1
                if c == '\\' and i < n:
                    out.append(text[i])
                    i += 1
                elif c == '"':
                    break
        elif ch == ',':
            j = i + 1
            while j < n and text[j] in ' \t\r\n':
                j += 1
            if j < n and text[j] in '}]':
                i += 1
                continue
            out.append(ch)
            i += 1
        else:
            out.append(ch)
            i += 1
    return ''.join(out)

for path in sys.argv[1:]:
    try:
        json.loads(strip_jsonc(open(path, encoding='utf-8').read()))
    except Exception as exc:
        print(f"zed-config: {path} is not valid JSONC: {exc}", file=sys.stderr)
        sys.exit(1)
PY
rm "$T/.config/zed/keymap.json"
rc=0
HOME=$T /usr/libexec/case-os/zed-config --check || rc=$?
[[ $rc -eq 2 ]] || { echo "zed-config --check: expected 2, got $rc" >&2; exit 1; }
rm -rf "$T"
# 802.11 power save made Wi-Fi unusable on an RTL8852CE; it must never be turned on. PPD's
# power-saver selects tuned's powersave, whose script enables 802.11 power save, so point the
# [profiles] power-saver entry at our derived profile that drops only that script. The other
# PPD profiles point at case-os-* wrappers too: tuned 2.29 injects a bootloader unit and runs
# `bootc loader-entries set-options-for-source` on every profile apply. From tuned_t bootc has no
# transition to install_t, so its SELinux self-test (chcon of invalid_bootcinstall_testlabel_t,
# denied capability2 mac_admin) logs an AVC, then it logs `No changes needed for source 'tuned'`.
# The call is a no-op, but each apply spawns rpm-ostree and bootc for nothing and logs the denial.
# case-os kernel arguments come from the image (kargs.d), never from tuned.
sed -i 's/^power-saver=powersave$/power-saver=case-os-powersave/' /etc/tuned/ppd.conf
grep -qx 'power-saver=case-os-powersave' /etc/tuned/ppd.conf || { echo "ppd.conf: power-saver is not case-os-powersave" >&2; exit 1; }
sed -i 's/^balanced=balanced$/balanced=case-os-balanced/' /etc/tuned/ppd.conf
grep -qx 'balanced=case-os-balanced' /etc/tuned/ppd.conf || { echo "ppd.conf: balanced is not case-os-balanced" >&2; exit 1; }
sed -i 's/^performance=throughput-performance$/performance=case-os-performance/' /etc/tuned/ppd.conf
grep -qx 'performance=case-os-performance' /etc/tuned/ppd.conf || { echo "ppd.conf: performance is not case-os-performance" >&2; exit 1; }
sed -i 's/^balanced=balanced-battery$/balanced=case-os-balanced-battery/' /etc/tuned/ppd.conf
grep -qx 'balanced=case-os-balanced-battery' /etc/tuned/ppd.conf || { echo "ppd.conf: battery balanced is not case-os-balanced-battery" >&2; exit 1; }
for p in case-os-powersave case-os-balanced case-os-balanced-battery case-os-performance; do
    [[ -e /usr/lib/tuned/profiles/$p/tuned.conf ]] || { echo "missing: /usr/lib/tuned/profiles/$p/tuned.conf" >&2; exit 1; }
done
# The recommender must pick our balanced wrapper on first boot, before tuned-ppd runs.
recommended=$(python3 -c 'from tuned.utils.profile_recommender import ProfileRecommender; print(ProfileRecommender().recommend())') ||
    { echo "tuned: ProfileRecommender failed" >&2; exit 1; }
[[ $recommended == case-os-balanced ]] ||
    { echo "tuned: recommender chose $recommended, not case-os-balanced" >&2; exit 1; }
# Load each case-os profile with tuned's own loader: the disabled bootloader unit is what
# keeps tuned from running bootc on every apply, and case-os-powersave must also drop its
# 802.11 power-save script.
python3 - <<'PY' || { echo "tuned: case-os profiles do not disable the units they should" >&2; exit 1; }
import tuned.consts as consts
import tuned.profiles as profiles
from tuned.utils.global_config import GlobalConfig

config = GlobalConfig()
loader = profiles.Loader(
    profiles.Locator(config.get_list(consts.CFG_PROFILE_DIRS, consts.CFG_DEF_PROFILE_DIRS)),
    profiles.Factory(), profiles.Merger(), config, profiles.variables.Variables())
for name in ("case-os-powersave", "case-os-balanced",
             "case-os-balanced-battery", "case-os-performance"):
    profile = loader.load(name)
    if profile.units["bootloader"].enabled is not False:
        raise SystemExit("tuned: %s does not disable [bootloader]" % name)
if loader.load("case-os-powersave").units["script"].enabled is not False:
    raise SystemExit("tuned: case-os-powersave does not disable [script]")
PY
cmp -s /etc/skel/.config/ghostty/config.ghostty /usr/share/case-os/ghostty/stub.ghostty || { echo "ghostty stub differs from /etc/skel" >&2; exit 1; }
ghostty +validate-config --config-file=/usr/share/case-os/ghostty/config
# The default starship prompt must parse; print-config also expands every module.
STARSHIP_CONFIG=/usr/share/case-os/starship.toml starship print-config >/dev/null
# print-config does not parse the per-state git_status formats; a repository with a stash, a staged,
# a modified and an untracked file does. Any warning fails.
prompt_repo=$(mktemp -d)
(
    cd "$prompt_repo"
    export HOME=$prompt_repo GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
    git init -q .
    echo 1 > a; git add a; git commit -qm a
    echo 2 > a; git stash -q
    echo 3 > a; echo 1 > b; git add b; echo 1 > c
)
prompt=$(HOME=$prompt_repo STARSHIP_CACHE=$prompt_repo/.cache STARSHIP_CONFIG=/usr/share/case-os/starship.toml \
    starship module git_status --path "$prompt_repo" 2>&1)
rm -rf "$prompt_repo"
if [[ $prompt == *WARN* || $prompt != *'$1'* ]]; then
    echo "starship: git_status is wrong: $prompt" >&2
    exit 1
fi
# The shell's init cache (zz-case-os-shell.sh) keys /usr binaries on this stamp, because
# ostree gives every /usr file mtime 0. Add any /usr binary the cache is used for to the list.
sha256sum /usr/bin/starship /usr/bin/zoxide /usr/bin/fzf /usr/bin/mise | sha256sum | cut -c1-16 > /usr/share/case-os/shell-init.stamp
[[ -e /usr/share/case-os/shell-init.stamp ]] || { echo "missing: /usr/share/case-os/shell-init.stamp" >&2; exit 1; }
# A fresh account's interactive bash gets yazi's y, zoxide's z, history sharing and size, and a
# cached starship init whose header ends in the stamp.
shell_home=$(mktemp -d)
env -i HOME="$shell_home" PATH=/usr/bin:/usr/sbin TERM=xterm \
    bash -i -c '. /etc/profile.d/zz-case-os-shell.sh
        [[ $(type -t y) == function && $(type -t z) == function &&
           $PROMPT_COMMAND == *"history -a"* && $HISTSIZE == 100000 ]]' \
    </dev/null ||
    { echo "interactive shell: missing y, z, history -a or HISTSIZE in a fresh home" >&2; exit 1; }
read -r stamp < /usr/share/case-os/shell-init.stamp
[[ -s "$shell_home/.cache/case-os/bash/starship.sh" ]] ||
    { echo "interactive shell: starship init was not cached" >&2; exit 1; }
read -r cache_header < "$shell_home/.cache/case-os/bash/starship.sh"
[[ $cache_header == *"$stamp" ]] ||
    { echo "interactive shell: starship cache header has no stamp: $cache_header" >&2; exit 1; }
rm -rf "$shell_home"
# The tailscale0 zone, the LocalSend policy and the Sunshine and LocalSend services
# (system_files/usr/lib/firewalld) must load.
firewall-offline-cmd --check-config
[[ $(firewall-offline-cmd --get-zone-of-interface=tailscale0) == tailscale ]] || { echo "firewalld: tailscale0 is not in the tailscale zone" >&2; exit 1; }
# The LocalSend policy ships in /usr/lib/firewalld/policies: zones live in /etc on an installed
# machine and bootc's /etc merge keeps the installer's copy, while /usr/lib updates with the image.
firewall-offline-cmd --policy=case-os-localsend --query-service=localsend || { echo "firewalld: localsend is not in the case-os-localsend policy" >&2; exit 1; }
[[ ! -e /etc/firewalld/zones/public.xml ]] || { echo "firewalld: image must not ship /etc/firewalld/zones/public.xml" >&2; exit 1; }

### Night light: wlsunset on fixed times, off by default; the bar's moon toggles it.
[[ -e /usr/libexec/case-os/nightlight && -e /usr/lib/systemd/user/case-os-nightlight.service ]] ||
    { echo "nightlight: script or user unit missing" >&2; exit 1; }
bash -n /usr/libexec/case-os/nightlight
nl_home=$(mktemp -d)
nl_defaults=$(env -u XDG_CONFIG_HOME HOME="$nl_home" /usr/libexec/case-os/nightlight config)
rm -rf "$nl_home"
[[ $nl_defaults == $'day_temp=6500\nnight_temp=5000\nsunrise=07:00\nsunset=19:00' ]] ||
    { echo "nightlight: unexpected defaults: $nl_defaults" >&2; exit 1; }

### SELinux alerts, disk health and ModemManager
# The listeners, units and configs added above exist and parse; sealert comes from
# setroubleshoot-server, without the seapplet package.
for f in /usr/libexec/case-os/selinux-alerts /usr/libexec/case-os/notify-session \
         /usr/libexec/case-os/smartd-alert-hook /usr/libexec/case-os/smartd-notify \
         /usr/lib/systemd/user/case-os-selinux-alerts.service \
         /usr/lib/systemd/system/case-os-smartd-notify.service \
         /usr/lib/systemd/system/smartd.service.d/10-case-os.conf \
         /etc/smartmontools/smartd.conf /etc/sysconfig/smartmontools \
         /usr/bin/sealert /usr/bin/setroubleshootd /usr/bin/sedispatch /usr/bin/smartd; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
chmod 0755 /usr/libexec/case-os/selinux-alerts /usr/libexec/case-os/notify-session \
    /usr/libexec/case-os/smartd-alert-hook /usr/libexec/case-os/smartd-notify
bash -n /usr/libexec/case-os/notify-session
bash -n /usr/libexec/case-os/smartd-alert-hook
for f in /usr/libexec/case-os/selinux-alerts /usr/libexec/case-os/smartd-notify \
         /usr/libexec/case-os/share-picker; do
    python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$f"
done
if rpm -q setroubleshoot >/dev/null 2>&1; then
    echo "setroubleshoot applet is installed" >&2
    exit 1
fi
grep -qx 'active = yes' /etc/audit/plugins.d/sedispatch.conf ||
    { echo "sedispatch is not active in audit plugins.d" >&2; exit 1; }
grep -qx 'DEVICESCAN -H -m <nomailer> -M exec /usr/libexec/case-os/smartd-alert-hook' \
    /etc/smartmontools/smartd.conf ||
    { echo "smartd.conf: unexpected DEVICESCAN line" >&2; exit 1; }
grep -q -- '-q nodev0' /etc/sysconfig/smartmontools ||
    { echo "smartmontools: nodev0 quit mode is not set" >&2; exit 1; }

systemctl enable smartd.service case-os-smartd-notify.service
systemctl --global enable case-os-selinux-alerts.service
for u in smartd.service case-os-smartd-notify.service; do
    state=$(systemctl is-enabled "$u" 2>/dev/null || true)
    [[ $state == enabled ]] || { echo "$u is not enabled: $state" >&2; exit 1; }
done
state=$(systemctl --global is-enabled case-os-selinux-alerts.service 2>/dev/null || true)
[[ $state == enabled ]] ||
    { echo "case-os-selinux-alerts.service is not enabled globally: $state" >&2; exit 1; }

# Case-os machines have no WWAN modem. NetworkManager's ModemManager plugin depends on
# the package, so it stays installed, but the unit and its D-Bus activation alias go so
# nothing starts ModemManager at boot or on demand.
systemctl disable ModemManager.service
mm_state=$(systemctl is-enabled ModemManager.service 2>&1 || true)
[[ $mm_state == disabled ]] ||
    { echo "ModemManager.service is not disabled: $mm_state" >&2; exit 1; }
mm_alias=$(systemctl is-enabled dbus-org.freedesktop.ModemManager1.service 2>&1 || true)
if [[ $mm_alias != not-found ||
      -e /etc/systemd/system/dbus-org.freedesktop.ModemManager1.service ||
      -L /etc/systemd/system/dbus-org.freedesktop.ModemManager1.service ]]; then
    echo "ModemManager D-Bus alias is still present: $mm_alias" >&2
    exit 1
fi

### Zen: zen-prefs pins the image's prefs in the active profile's user.js at every login, and
# brotab-mediator vendors brotab's mediator into Zen's sandbox. Check the scripts' syntax and
# exercise zen-prefs against a throwaway home so a regression fails the build.
bash -n /usr/libexec/case-os/brotab-mediator
T=$(mktemp -d)
zdir="$T/.var/app/app.zen_browser.zen/.zen"
mkdir -p "$zdir/abc.default"
printf '[Install4F96D1932A9F858E]\nDefault=abc.default\n\n[Profile0]\nName=default\nIsRelative=1\nPath=abc.default\nDefault=1\n' \
    > "$zdir/profiles.ini"
printf 'user_pref("browser.tabs.loadInBackground", true);\n' > "$zdir/abc.default/user.js"
rc=0
HOME=$T /usr/libexec/case-os/zen-prefs --check || rc=$?
[[ $rc -eq 2 ]] || { echo "zen-prefs --check before write exited $rc, expected 2" >&2; exit 1; }
HOME=$T /usr/libexec/case-os/zen-prefs >/dev/null
grep -q '^// >>> case-os zen-prefs: written by /usr/libexec/case-os/zen-prefs, do not edit$' "$zdir/abc.default/user.js" || { echo "zen-prefs: missing BEGIN marker" >&2; exit 1; }
grep -qx 'user_pref("zen.workspaces.hide-default-container-indicator", false);' "$zdir/abc.default/user.js" || { echo "zen-prefs: pref not written" >&2; exit 1; }
grep -qx 'user_pref("widget.use-xdg-desktop-portal.native-messaging", 0);' "$zdir/abc.default/user.js" || { echo "zen-prefs: native-messaging pref not written" >&2; exit 1; }
grep -qx 'user_pref("browser.taskbarTabs.enabled", true);' "$zdir/abc.default/user.js" || { echo "zen-prefs: taskbar-tabs pref not written" >&2; exit 1; }
grep -qx 'user_pref("browser.tabs.loadInBackground", true);' "$zdir/abc.default/user.js" || { echo "zen-prefs: unrelated line lost" >&2; exit 1; }
second=$(HOME=$T /usr/libexec/case-os/zen-prefs)
[[ -z $second ]] || { echo "zen-prefs: second run printed: $second" >&2; exit 1; }
HOME=$T /usr/libexec/case-os/zen-prefs --check
rm "$zdir/profiles.ini"
silent=$(HOME=$T /usr/libexec/case-os/zen-prefs)
[[ -z $silent ]] || { echo "zen-prefs: no-profile run printed: $silent" >&2; exit 1; }
HOME=$T /usr/libexec/case-os/zen-prefs --check
rm -rf "$T"

# Links, web apps, the navigator and "Open with": the link chooser's desktop entry must validate, the
# Python must parse, and the synthetic tests must pass without leaving __pycache__ in
# /usr/libexec/case-os.
desktop-file-validate /usr/share/applications/case-os-links.desktop
desktop-file-validate /usr/share/applications/case-os-ticktick.desktop
for f in /usr/libexec/case-os/zenlib.py /usr/libexec/case-os/open-url /usr/libexec/case-os/webapp \
         /usr/libexec/case-os/navigator /usr/libexec/case-os/open-with; do
    python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$f"
done
chmod 0755 /usr/libexec/case-os/ticktick
python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' /usr/libexec/case-os/ticktick
for f in /usr/lib/systemd/user/case-os-ticktick-retry.service /usr/lib/systemd/user/case-os-ticktick-retry.timer; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
systemctl --global enable case-os-ticktick-retry.timer
state=$(systemctl --global is-enabled case-os-ticktick-retry.timer 2>/dev/null || true)
[[ $state == enabled ]] || { echo "case-os-ticktick-retry.timer is not enabled globally: $state" >&2; exit 1; }
find /usr/share/icons/Adwaita -name 'alarm-symbolic.svg' | grep -q . ||
    { echo "missing: Adwaita alarm-symbolic.svg" >&2; exit 1; }
[[ -f /ctx/test-zenlinks.py ]] || { echo "missing: /ctx/test-zenlinks.py" >&2; exit 1; }
python3 -B /ctx/test-zenlinks.py /usr/libexec/case-os
[[ -f /ctx/test-navigator.py ]] || { echo "missing: /ctx/test-navigator.py" >&2; exit 1; }
python3 -B /ctx/test-navigator.py /usr/libexec/case-os
[[ -f /ctx/test-open-with.py ]] || { echo "missing: /ctx/test-open-with.py" >&2; exit 1; }
python3 -B /ctx/test-open-with.py /usr/libexec/case-os
for t in test-greeter.sh test-wallpaper.sh test-update-apps.sh test-notify.py test-tui-themes.py; do
    [[ -f /ctx/$t ]] || { echo "missing: /ctx/$t" >&2; exit 1; }
done
bash -n /ctx/test-greeter.sh
bash /ctx/test-greeter.sh /usr/libexec/case-os/greeter
bash -n /ctx/test-wallpaper.sh
bash /ctx/test-wallpaper.sh /usr/libexec/case-os/wallpaper
bash -n /ctx/test-update-apps.sh
bash /ctx/test-update-apps.sh /usr/libexec/case-os/update-apps
python3 -B /ctx/test-notify.py /usr/libexec/case-os
python3 -B /ctx/test-tui-themes.py
[[ -f /ctx/test-ticktick.py && -f /ctx/ticktick-mock.py ]] ||
    { echo "missing: /ctx/test-ticktick.py or /ctx/ticktick-mock.py" >&2; exit 1; }
for z in America/New_York Europe/Berlin; do
    [[ -e /usr/share/zoneinfo/$z ]] || { echo "missing tzdata zone $z (test-ticktick.py needs it)" >&2; exit 1; }
done
python3 -B /ctx/test-ticktick.py /usr/libexec/case-os
command -v wl-mirror >/dev/null || { echo "missing: wl-mirror" >&2; exit 1; }
[[ -f /ctx/test-display-mirror.py ]] || { echo "missing: /ctx/test-display-mirror.py" >&2; exit 1; }
python3 -B /ctx/test-display-mirror.py /usr/libexec/case-os/display
[[ -f /ctx/test-bluetooth.sh ]] || { echo "missing: /ctx/test-bluetooth.sh" >&2; exit 1; }
bash /ctx/test-bluetooth.sh /usr/libexec/case-os/bluetooth
if find /usr/libexec/case-os -name __pycache__ | grep -q .; then echo "__pycache__ left in /usr/libexec/case-os" >&2; exit 1; fi

### Theme defaults: compile the dconf system database, register the fonts.
dconf update
fc-cache -s

### swaync: notifications in the top right, below the bar; title with Clear all, DND, Summarize,
# media controls and inhibitors above the cards (style.css is generated by gen-theme.py).
python3 - <<'PY'
import json
p = '/etc/xdg/swaync/config.json'
c = json.load(open(p))
c.update({'positionX': 'right', 'positionY': 'top', 'timeout': 6, 'timeout-low': 4,
          'control-center-margin-top': 8, 'control-center-margin-right': 8,
          'control-center-margin-bottom': 8, 'control-center-width': 420,
          'notification-window-width': 420, 'text-empty': 'No notifications',
          'widgets': ['title', 'dnd', 'buttons-grid', 'mpris', 'inhibitors', 'notifications']})
widgets = c.setdefault('widget-config', {})
widgets['title'] = {'text': 'Notifications', 'clear-all-button': True, 'button-text': 'Clear all'}
widgets['dnd'] = {'text': 'Do Not Disturb'}
widgets['buttons-grid'] = {
    'buttons-per-row': 1,
    'actions': [{
        'label': 'Summarize',
        'command': "sh -c 'setsid systemd-run --user --scope --collect --quiet case-os notify-summary --from-panel </dev/null >/dev/null 2>&1 &'",
    }],
}
json.dump(c, open(p, 'w'), indent=2)
PY

### Battery charge limit: an optional ~80% stop for laptops, driven by the kernel's own knob
# (charge_types Long_Life, charge_control thresholds or ideapad conservation_mode), off by default.
# The helper is the waybar module's toggle and the boot unit's apply; the polkit action lets an
# active local session toggle without a prompt. The udev rule starts the unit when a battery or
# ideapad platform device appears after early boot.
chmod 0755 /usr/libexec/case-os/battery-limit
bash -n /usr/libexec/case-os/battery-limit
bash -n /usr/bin/case-os
[[ -f /ctx/test-battery-limit.sh ]] || { echo "missing: /ctx/test-battery-limit.sh" >&2; exit 1; }
bash -n /ctx/test-battery-limit.sh
for f in /usr/libexec/case-os/battery-limit \
         /usr/lib/systemd/system/case-os-battery-limit.service \
         /usr/lib/udev/rules.d/70-case-os-battery-limit.rules \
         /usr/share/polkit-1/actions/org.case-os.battery-limit.policy; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
if command -v xmllint >/dev/null 2>&1; then
    xmllint --noout /usr/share/polkit-1/actions/org.case-os.battery-limit.policy
else
    python3 -c 'import sys, xml.etree.ElementTree as ET; ET.parse(sys.argv[1])' /usr/share/polkit-1/actions/org.case-os.battery-limit.policy
fi
# The state directory and its file get Fedora's normal /var/lib label; the helper creates it with
# mkdir -p at runtime and the service runs unconfined from /usr/libexec, so no policy change.
state_label=$(matchpathcon /var/lib/case-os) ||
    { echo "SELinux: matchpathcon failed for /var/lib/case-os" >&2; exit 1; }
grep -q 'object_r:var_lib_t:' <<<"$state_label" ||
    { echo "SELinux: /var/lib/case-os is not var_lib_t: $state_label" >&2; exit 1; }
bash /ctx/test-battery-limit.sh /usr/libexec/case-os/battery-limit
systemctl enable case-os-battery-limit.service

### MangoWC's system default config: the packaged file with its keyboard binds taken out, a few
# settings changed, and build_files/mango-keys.conf appended. Starting from the packaged file
# keeps every other option at the name and default this version of MangoWC expects. A user's own
# ~/.config/mango/config.conf replaces all of it.
cfg=/etc/mango/config.conf
grep -v -E '^(bind[a-z]*|(root|border|focus|urgent|maximized_screen|scratchpad)_color|view_current_to_back) *=' "$cfg" > /tmp/mango.conf
set_opt() {    # change one existing option; fail the build if upstream renamed or dropped it
    [[ $(grep -c -E "^$1 *=" /tmp/mango.conf) -eq 1 ]] || { echo "mango option $1: expected exactly once" >&2; exit 1; }
    sed -i -E "s|^$1 *=.*|$1=$2|" /tmp/mango.conf
}
# Animations on but short, so motion shows where a window went without making a key press wait;
# layer surfaces — bar, launcher, popups, notifications — stay instant. Thin, slightly rounded
# borders; colours live in /etc/mango/colors.conf.
set_opt animations 1
set_opt layer_animations 0
set_opt animation_duration_open 180
set_opt animation_duration_close 150
set_opt animation_duration_move 180
set_opt animation_duration_tag 200
set_opt animation_duration_focus 0
set_opt animation_duration_workspace_overview_open 200
set_opt animation_duration_workspace_overview_close 180
set_opt animation_duration_workspace_overview_move 220
set_opt border_px 2
set_opt border_radius 8
set_opt gap_inner_horizontal 6
set_opt gap_inner_vertical 6
set_opt gap_outer_horizontal 8
set_opt gap_outer_vertical 8
# The packaged file maximizes a window on a plain middle click, which takes the click away from
# paste and from opening links in a new tab. $mod+m does the same.
[[ $(grep -c '^mousebind=NONE,btn_middle,' /tmp/mango.conf) -eq 1 ]] ||
    { echo "mango: expected exactly one plain middle-click bind" >&2; exit 1; }
sed -i '/^mousebind=NONE,btn_middle,/d' /tmp/mango.conf
cat /tmp/mango.conf /ctx/mango-keys.conf > "$cfg"
# Touch from Moonlight's Android client on a window without wl_touch (Ghostty, most GTK3 apps)
# becomes pointer clicks instead of being dropped; harmless on a machine with no touchscreen.
# Not in the packaged file, so it is appended rather than set with set_opt.
printf '\n# Touch on windows without touch support becomes pointer input.\ntouch_enable_mouse_emulation=1\n' >> "$cfg"

### 1Password, with BlueBuild's installer script unmodified. It needs /opt to be a real directory
# inside the image, which the Containerfile arranges before this script runs.
/ctx/1password.sh
# Two things that script does not cover, found by building with dnf in a container:
# - The package's own scripts add its groups to /etc/group with the next free ids, 1000 to 1002
#   here, which are the ids the first real user gets. They are removed so that the fixed ids in
#   sysusers.d are what gets created at boot.
# - 1Password 8.12 added a third group, for its MCP helpers. It gets a fixed id the same way.
GID_ONEPASSWORDMCP=1700
chgrp "$GID_ONEPASSWORDMCP" /opt/1Password/1password-mcp /opt/1Password/pam-mcp
chmod 2755 /opt/1Password/1password-mcp /opt/1Password/pam-mcp
echo "g onepassword-mcp $GID_ONEPASSWORDMCP" > /usr/lib/sysusers.d/onepassword-mcp.conf
for g in onepassword onepassword-cli onepassword-mcp; do groupdel "$g"; done

### Health check: `case-os doctor` and the after-update notification. doctor is a read-only
# report; after-update runs 90 s after the user manager starts at login and notifies the session
# once when an update or rollback leaves problems behind. Both source health-lib.sh.
chmod 0755 /usr/libexec/case-os/doctor /usr/libexec/case-os/after-update
systemctl --global enable case-os-after-update.timer
for f in /usr/libexec/case-os/health-lib.sh /usr/libexec/case-os/doctor /usr/libexec/case-os/after-update \
         /usr/lib/systemd/user/case-os-after-update.service /usr/lib/systemd/user/case-os-after-update.timer; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
for f in /usr/libexec/case-os/health-lib.sh /usr/libexec/case-os/doctor /usr/libexec/case-os/after-update; do
    bash -n "$f"
done

### Waybar widgets: calendar (Calinator), its Secret Service, and the agent usage reader.
# calinator comes from a Containerfile stage; oo7-daemon is enabled for every user because
# calinator keeps sign-ins in the Secret Service and nothing else starts it under MangoWC.
chmod 0755 /usr/libexec/case-os/agent-usage
gtk-update-icon-cache -f /usr/share/icons/hicolor
systemctl --global enable oo7-daemon.service calinator.path
for f in /usr/bin/calinator /usr/share/icons/hicolor/scalable/apps/calinator.svg \
         /usr/share/applications/calinator.desktop /usr/libexec/case-os/agent-usage \
         /usr/lib/systemd/user/oo7-daemon.service /etc/skel/.config/calinator/config.toml; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
[[ $(/usr/bin/calinator --version) == "calinator 0.2.8" ]] || { echo "calinator: unexpected version" >&2; exit 1; }
desktop-file-validate /usr/share/applications/calinator.desktop

### Every application's desktop entry must load in GLib, which leaves out one it cannot load (as it did
# Fedora's Swappy entry) without a word, so that no "Open with" list shows the application. An entry
# whose TryExec program is not installed is left out by design.
python3 - <<'PY'
import glob
import shutil
import sys

import gi

gi.require_version("GioUnix", "2.0")
from gi.repository import GioUnix, GLib

paths = glob.glob("/usr/share/applications/**/*.desktop", recursive=True)
bad = []
for path in paths:
    try:
        GioUnix.DesktopAppInfo.new_from_filename(path)
        continue
    except TypeError:  # PyGObject's word for NULL.
        pass
    entry = GLib.KeyFile()
    try:
        entry.load_from_file(path, GLib.KeyFileFlags.NONE)
        try_exec = entry.get_string("Desktop Entry", "TryExec")
    except GLib.Error:
        try_exec = ""
    if not try_exec or shutil.which(try_exec):
        bad.append(path)
if bad or not paths:
    sys.exit(f"desktop entries GLib cannot load: {', '.join(bad) or 'none found at all'}")
PY

### Toolchain (mise) and per-user setup
# mise is a pinned release from the Containerfile's mise-fetch stage. The system config lists
# the toolchain every account installs for itself at login by case-os-user-setup.service (see
# "Per-user setup" in README.md); /usr is read-only, so the marker file turns off self-update.
chmod 0755 /usr/libexec/case-os/user-setup
for f in /usr/libexec/case-os/user-setup.d/[0-9][0-9]-*; do
    [[ -f $f ]] || continue
    chmod 0755 "$f"
    bash -n "$f"
done
systemctl --global enable case-os-user-setup.service
# Captures desktop notifications for on-demand summaries (case-os notify-summary).
systemctl --global enable case-os-notify-capture.service
for f in /usr/bin/mise /etc/mise/config.toml \
         /usr/lib/systemd/user/case-os-user-setup.service \
         /usr/libexec/case-os/user-setup /usr/lib/mise/.disable-self-update; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
# Captured first and matched with a pattern, not piped through grep, so pipefail cannot count a
# writer's SIGPIPE. The throwaway HOME keeps mise's state writes out of /root.
home=$(mktemp -d)
mise_version=$(HOME="$home" mise --version)
[[ $mise_version == 2026.12.5* ]] || { echo "mise: unexpected version: $mise_version" >&2; rm -rf "$home"; exit 1; }
# The system config must parse as root with an empty HOME, offline, and name its file.
mise_config=$(HOME="$home" mise -C / config ls) || { echo "mise config ls failed" >&2; rm -rf "$home"; exit 1; }
rm -rf "$home"
grep -q '/etc/mise/config.toml' <<<"$mise_config" || { echo "mise: system config not listed" >&2; exit 1; }

### Automatic app updates: Flatpaks (system and per user), Homebrew and mise tools.
# Both timers are gated by update-conditions (AC, unmetered, online); case-os-update-user.timer
# runs in each real user's manager and replaces ublue's brew timers, which ran as User=1000 with
# no AC or metered check. brew-setup.service stays. See "Flatpak, Homebrew and mise" in README.md.
chmod 0755 /usr/libexec/case-os/update /usr/libexec/case-os/update-apps /usr/libexec/case-os/update-conditions
for f in /usr/libexec/case-os/update /usr/libexec/case-os/update-apps /usr/libexec/case-os/update-conditions; do
    bash -n "$f"
done
for f in /usr/lib/systemd/system/case-os-update-flatpaks.service \
         /usr/lib/systemd/system/case-os-update-flatpaks.timer \
         /usr/lib/systemd/user/case-os-update-user.service \
         /usr/lib/systemd/user/case-os-update-user.timer; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
systemctl enable case-os-update-flatpaks.timer
systemctl --global enable case-os-update-user.timer
systemctl disable brew-update.timer brew-upgrade.timer
for t in brew-update.timer brew-upgrade.timer; do
    state=$(systemctl is-enabled "$t" 2>/dev/null || true)
    [[ $state == disabled ]] || { echo "brew timer $t is $state, expected disabled" >&2; exit 1; }
done
[[ -f /ctx/test-update-conditions.sh ]] || { echo "missing: /ctx/test-update-conditions.sh" >&2; exit 1; }
bash -n /ctx/test-update-conditions.sh
bash /ctx/test-update-conditions.sh /usr/libexec/case-os/update-conditions
# Self-test update-conditions' AC logic against fake power_supply trees. CASE_OS_UPDATE_IGNORE_NM=1
# keeps NetworkManager out of the build container.
T=$(mktemp -d)
mk_supply() {
    local root=$1 name=$2 type=$3 online=${4:-} scope=${5:-}
    mkdir -p "$root/class/power_supply/$name"
    printf '%s\n' "$type" > "$root/class/power_supply/$name/type"
    if [[ -n $online ]]; then
        printf '%s\n' "$online" > "$root/class/power_supply/$name/online"
    fi
    if [[ -n $scope ]]; then
        printf '%s\n' "$scope" > "$root/class/power_supply/$name/scope"
    fi
}
check_conditions() {
    local label=$1 root=$2 expected=$3 out status
    status=0
    out=$(CASE_OS_SYSFS="$root" CASE_OS_UPDATE_IGNORE_NM=1 CASE_OS_UPDATE_WAIT=0 /usr/libexec/case-os/update-conditions 2>&1) || status=$?
    if [[ $status -ne $expected ]]; then
        echo "update-conditions: $label exited $status, expected $expected ($out)" >&2
        rm -rf "$T"
        exit 1
    fi
    if [[ $expected -ne 0 && -z $out ]]; then
        echo "update-conditions: $label printed no skip reason" >&2
        rm -rf "$T"
        exit 1
    fi
}
mk_supply "$T/ac" AC Mains 1
mk_supply "$T/battery" BAT0 Battery
mk_supply "$T/battery-offline" BAT0 Battery
mk_supply "$T/battery-offline" AC Mains 0
mk_supply "$T/usb" usb USB 1 System
mkdir -p "$T/desktop/class/power_supply"
check_conditions "AC online" "$T/ac" 0
check_conditions "battery only" "$T/battery" 1
check_conditions "battery with AC offline" "$T/battery-offline" 1
check_conditions "desktop with no supplies" "$T/desktop" 0
check_conditions "USB-C charger" "$T/usb" 0
rm -rf "$T"

### Flathub as a system remote. Apps themselves are installed per user.
mkdir -p /etc/flatpak/remotes.d
curl -fsSL -o /etc/flatpak/remotes.d/flathub.flatpakrepo https://dl.flathub.org/repo/flathub.flatpakrepo
grep -q '^GPGKey=' /etc/flatpak/remotes.d/flathub.flatpakrepo

### Claude Code and agent defaults (case-os-user-setup steps)
# The status line wrapper caches Claude Code's rate limits for agent-usage and draws the status
# line; case-os-user-setup seeds the themed configs and agent defaults only where an account has
# nothing yet.
chmod 0755 /usr/libexec/case-os/claude-statusline
for f in /usr/libexec/case-os/claude-statusline \
         /usr/share/case-os/claude/themes/vscode-dark-modern.json \
         /usr/share/case-os/herdr/theme.toml \
         /usr/share/case-os/herdr/config.toml \
         /usr/share/case-os/opencode/opencode.json \
         /etc/skel/.config/btop/btop.conf \
         /usr/libexec/case-os/user-setup.d/05-applications-dir \
         /usr/libexec/case-os/user-setup.d/10-herdr-config \
         /usr/libexec/case-os/user-setup.d/11-opencode-config \
         /usr/libexec/case-os/user-setup.d/12-btop-theme \
         /usr/libexec/case-os/user-setup.d/13-calinator-pins \
         /usr/libexec/case-os/user-setup.d/14-claude-theme \
         /usr/libexec/case-os/user-setup.d/15-claude-settings \
         /usr/libexec/case-os/user-setup.d/16-zed-config \
         /usr/libexec/case-os/user-setup.d/17-tui-themes \
         /usr/libexec/case-os/user-setup.d/30-herdr-integrations \
         /usr/libexec/case-os/user-setup.d/31-codex-plugin \
         /usr/libexec/case-os/user-setup.d/40-zen-prefs \
         /usr/libexec/case-os/user-setup.d/41-brotab-mediator \
         /usr/libexec/case-os/user-setup.d/42-webapp-fix; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 1; }
done
herdr_config=$(mktemp)
cat /usr/share/case-os/herdr/config.toml /usr/share/case-os/herdr/theme.toml > "$herdr_config"
python3 -c 'import tomllib,sys; tomllib.load(open(sys.argv[1],"rb"))' "$herdr_config"
rm -f "$herdr_config"
jq -e . /usr/share/case-os/opencode/opencode.json >/dev/null
jq -e . /usr/share/case-os/claude/themes/vscode-dark-modern.json >/dev/null

### Services
# greetd.service carries Alias=display-manager.service, so enabling it makes it the login screen.
systemctl enable greetd.service tailscaled.service docker.socket case-os-flatpaks.service case-os-tpm-enroll.service swayosd-libinput-backend.service case-os-stage-updates.timer
# Homebrew's units, enabled by the preset that comes with them (ublue-os/brew's README).
systemctl preset brew-setup.service
# Puts the wheel users in the docker group (usr/libexec/case-os/groups).
systemctl enable case-os-groups.service
# PCI runtime PM on laptops only; the unit's battery condition leaves desktops and remote hosts
# alone, and the script keeps network controllers and their bridges on.
systemctl enable case-os-runtime-pm.service
# swaync runs as Fedora's user unit, started with graphical-session.target (which MangoWC's
# mango-session.target reaches) and D-Bus activated otherwise. Starting it from autostart.sh as
# well raced the activation, and the copy that lost left swaync.service failed.
systemctl --global enable swaync.service
# Vicinae's server is the RPM's user unit (WantedBy=graphical-session.target), enabled the swaync
# way. MangoWC imports MANGO_INSTANCE_SIGNATURE into the user manager before it starts its session
# target, which is how Vicinae finds MangoWC's IPC socket for window switching.
systemctl --global enable vicinae.service
# Seed or migrate ~/.config/ghostty/config.ghostty so image updates to /usr/share/case-os/ghostty/config
# reach existing accounts (leaves edited files untouched).
systemctl --global enable case-os-ghostty-config.service
# Hourly check for the USB restic backup; it skips until `case-os backup setup` writes the config.
systemctl --global enable case-os-backup.timer
# Repairs the Exec= the DynamicLauncher portal writes for Zen's taskbar-tab web apps.
systemctl --global enable case-os-webapp-fix.path
# grub2-tools' user timer marks the boot successful in /boot/grub2/grubenv two minutes into each
# session. /boot is read-only on an image-based system, so it can only fail, every session.
systemctl --global mask grub-boot-success.timer
systemctl set-default graphical.target

### Boot splash: the case-os Plymouth theme (rendered in the Containerfile's plymouth-theme stage by
# build_files/gen-plymouth.py) becomes the default, and the initramfs, which is where Plymouth runs
# until the root is mounted, is rebuilt to carry it. See "Boot splash" in README.md.
theme=/usr/share/plymouth/themes/case-os
for f in case-os.plymouth watermark.png throbber-0001.png throbber-0024.png animation-0001.png \
         animation-0024.png box.png entry.png lock.png bullet.png capslock.png; do
    [[ -f $theme/$f ]] || { echo "plymouth theme: missing $f" >&2; exit 1; }
done
# The default lives in /usr with the rest of the image (it was bgrt); /etc/plymouth/plymouthd.conf
# stays the package's empty file.
sed -i 's/^Theme=.*/Theme=case-os/' /usr/share/plymouth/plymouthd.defaults
[[ $(plymouth-set-default-theme) == case-os ]] || { echo "plymouth: the default theme is not case-os" >&2; exit 1; }
[[ -f /usr/lib/bootc/kargs.d/10-case-os-splash.toml ]] || { echo "missing: splash kernel arguments" >&2; exit 1; }
# One kernel per image (bootc container lint checks the same), and dracut is told its version,
# because dracut's default is the running kernel: the build host's.
kdirs=(/usr/lib/modules/*/)
[[ ${#kdirs[@]} -eq 1 ]] || { echo "expected exactly one kernel in /usr/lib/modules" >&2; exit 1; }
kver=$(basename "${kdirs[0]}")
initramfs=/usr/lib/modules/$kver/initramfs.img
dracut_modules() { lsinitrd -m "$1" | sed -n '/^dracut modules:$/,/^=\+$/p'; }
modules_before=$(dracut_modules "$initramfs")
[[ -n $modules_before ]] || { echo "initramfs: empty dracut module list" >&2; exit 1; }
for m in plymouth crypt systemd-cryptsetup tpm2-tss; do
    grep -qx "$m" <<<"$modules_before" || { echo "initramfs: dracut modules lack $m" >&2; exit 1; }
done
mode=$(stat -c %a "$initramfs")
# The base image's /usr/lib/dracut/dracut.conf.d already carries the image settings (not host-only,
# the ostree and bootc modules, tpm2-tss, reproducible), so a plain run rebuilds the same initramfs
# with the theme in it. This is the form bootc's documentation gives (docs/src/bootc-initramfs.7.md);
# DRACUT_NO_XATTR because extended attributes cannot be carried over in a container build.
# /root is a symlink to var/roothome, which does not exist during the container build, so dracut
# cannot install /root; create the target around dracut and remove it again so /var stays clean.
roothome=
if [[ -L /root && ! -e /root ]]; then
    roothome=$(readlink -m /root)
    mkdir "$roothome"
fi
DRACUT_NO_XATTR=1 dracut --force "$initramfs" "$kver"
if [[ -n $roothome ]]; then rmdir "$roothome"; fi
# dracut writes the image 0600; the base image ships it with its own mode.
chmod "$mode" "$initramfs"
# The same dracut modules as the base image's initramfs: crypt, systemd-cryptsetup and tpm2-tss
# among them, which the TPM unlock depends on.
modules_after=$(dracut_modules "$initramfs")
if [[ $modules_after != "$modules_before" ]]; then
    echo "initramfs: the dracut modules changed" >&2
    diff <(echo "$modules_before") <(echo "$modules_after") >&2 || true
    exit 1
fi
# (The listing is captured first: grep -q would stop reading early and pipefail would count the
# writer's SIGPIPE as a failure.)
listing=$(lsinitrd "$initramfs")
for f in root \
         usr/share/plymouth/themes/case-os/case-os.plymouth usr/share/plymouth/themes/case-os/watermark.png \
         usr/share/plymouth/themes/case-os/animation-0024.png usr/lib64/plymouth/two-step.so \
         usr/bin/systemd-cryptsetup usr/lib64/cryptsetup/libcryptsetup-token-systemd-tpm2.so \
         kernel/x86/microcode/GenuineIntel.bin; do
    grep -qE " $f( -> .*)?\$" <<<"$listing" || { echo "initramfs: missing $f" >&2; exit 1; }
done
# Captured first for the same SIGPIPE reason as the listing above.
defaults=$(lsinitrd -f usr/share/plymouth/plymouthd.defaults "$initramfs")
grep -qx 'Theme=case-os' <<<"$defaults" ||
    { echo "initramfs: plymouthd.defaults does not name case-os" >&2; exit 1; }

# The mirror settings were only for the build; the shipped image keeps Fedora's dnf defaults.
rm -f /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
