# Layout from Universal Blue's image-template (commit 43906e4): build scripts are bind-mounted
# from a scratch stage, so they never become a layer of the image.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files
COPY theme /theme

# wlr-which-key v1.3.0 (not packaged in Fedora 45): built from pinned upstream tarball verified by SHA-256.
FROM quay.io/fedora/fedora:45 AS wlr-which-key-builder
# Drop mirrors slower than minrate for timeout seconds and try the next one.
RUN mkdir -p /etc/dnf/libdnf5.conf.d && printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
# Shared libdnf5 cache: metadata is fetched once per build across stages and builds. No
# `dnf5 clean all`: the cache lives in the mount, not the stage layer, and must persist.
RUN --mount=type=cache,id=case-os-dnf,dst=/var/cache/libdnf5,sharing=locked \
    dnf5 install -y --setopt=install_weak_deps=False \
        cargo rust pkg-config pango-devel cairo-devel cairo-gobject-devel glib2-devel libxkbcommon-devel curl tar gzip
WORKDIR /src
RUN curl -fsSL -o wlr-which-key.tar.gz \
        https://github.com/MaxVerevkin/wlr-which-key/archive/refs/tags/v1.3.0.tar.gz \
    && echo "50fc06f60e67dc678ffe7bb167d662910d98085e185d2030c09ebd5793bf2794  wlr-which-key.tar.gz" | sha256sum -c - \
    && tar -xzf wlr-which-key.tar.gz --strip-components=1 \
    && cargo build --release --locked

# lswt v2.0.0 (not packaged in Fedora 45): built from pinned upstream tarball verified by
# SHA-256; the JSON identifier quoting is patched at build time.
FROM quay.io/fedora/fedora:45 AS lswt-builder
RUN mkdir -p /etc/dnf/libdnf5.conf.d && printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
# Shared libdnf5 cache, as in wlr-which-key-builder; no `dnf5 clean all` so it persists.
RUN --mount=type=cache,id=case-os-dnf,dst=/var/cache/libdnf5,sharing=locked \
    dnf5 install -y --setopt=install_weak_deps=False \
        gcc make wayland-devel curl tar gzip
WORKDIR /src
# lswt 2.0.0 prints toplevel identifiers unquoted in `lswt -j`; the patch uses write_json() so they
# are quoted (or null) and escaped; the build fails if the patch does not apply.
RUN curl -fsSL -o lswt.tar.gz \
        https://git.sr.ht/~leon_plickat/lswt/archive/v2.0.0.tar.gz \
    && echo "8e23cc5c00bb715b0a1610938111cb76eb9efe1eea87408123620a8a7155e6ab  lswt.tar.gz" | sha256sum -c - \
    && tar -xzf lswt.tar.gz \
    && sed -i \
        -e 's|fprintf(stdout, "            \\"identifier\\": %s,\\n", toplevel->identifier);|{ fputs("            \\"identifier\\": ", stdout); write_json(toplevel->identifier, stdout); fputs(",\\n", stdout); }|' \
        lswt-v2.0.0/lswt.c \
    && { grep -qF '{ fputs("            \"identifier\": ", stdout); write_json(toplevel->identifier, stdout); fputs(",\n", stdout); }' lswt-v2.0.0/lswt.c && ! grep -qF 'fprintf(stdout, "            \"identifier\": %s,' lswt-v2.0.0/lswt.c || { echo 'lswt: the JSON identifier quoting patch did not apply' >&2; exit 1; }; } \
    && make -C lswt-v2.0.0

# bluetui v0.8.3 (not packaged in Fedora 45): pinned upstream static musl binary verified by SHA-256.
FROM quay.io/fedora/fedora:45 AS bluetui-fetch
RUN curl -fsSL -o /bluetui \
        https://github.com/pythops/bluetui/releases/download/v0.8.3/bluetui-x86_64-linux-musl \
    && echo "45df073c86b6e09fe5cb605532aa05e05632ff820ab48489001c5e758ec021a4  /bluetui" | sha256sum -c - \
    && chmod 0755 /bluetui

# calinator v0.2.8 (not packaged in Fedora 45): pinned upstream release tarball verified by SHA-256; the binary and its icon (the desktop entry is ours, in system_files).
FROM quay.io/fedora/fedora:45 AS calinator-fetch
RUN curl -fsSL -o /tmp/calinator.tar.gz \
        https://github.com/smanookian/calinator/releases/download/v0.2.8/calinator-x86_64-linux.tar.gz \
    && echo "d016757adadd08570e0d6fa4982b4e9d906ac5388cf6ce3ada773bf6a4b8ec2b  /tmp/calinator.tar.gz" | sha256sum -c - \
    && mkdir /out && tar --no-same-owner -xzf /tmp/calinator.tar.gz -C /out ./calinator ./calinator.svg && chmod 0755 /out/calinator

# yazi v26.9.1 (not packaged in Fedora 45): pinned upstream musl zip verified by SHA-256; binaries only (the image's default config is system_files/usr/share/case-os/yazi).
FROM quay.io/fedora/fedora:45 AS yazi-fetch
RUN mkdir -p /etc/dnf/libdnf5.conf.d && printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
# Shared libdnf5 cache, as in wlr-which-key-builder; no `dnf5 clean all` so it persists.
RUN --mount=type=cache,id=case-os-dnf,dst=/var/cache/libdnf5,sharing=locked \
    dnf5 install -y --setopt=install_weak_deps=False curl unzip
RUN curl -fsSL -o /tmp/yazi.zip \
        https://github.com/sxyazi/yazi/releases/download/v26.9.1/yazi-x86_64-unknown-linux-musl.zip \
    && echo "9b9c39decccf8cb0ff53a7d637d38f8a79d93bbd0099f4ea9c619ef6bb392f5d  /tmp/yazi.zip" | sha256sum -c - \
    && unzip -j /tmp/yazi.zip '*/yazi' '*/ya' -d /out \
    && chmod 0755 /out/yazi /out/ya

# uosc 5.13.0 (not packaged in Fedora 45): pinned upstream release zip and LGPL-2.1 licence verified
# by SHA-256. The zip carries Linux, Darwin and Windows ziggy helpers; only Linux's static binary
# is kept. The default menu's "Update uosc" entry is patched out: uosc's updater runs `curl | bash`
# from upstream into ~/.config/mpv, which would put a second copy beside this image's (mpv loads
# scripts from every config directory) and fight the image's updates.
FROM quay.io/fedora/fedora:45 AS uosc-fetch
RUN mkdir -p /etc/dnf/libdnf5.conf.d && printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
# Shared libdnf5 cache, as in yazi-fetch; no `dnf5 clean all` so it persists.
RUN --mount=type=cache,id=case-os-dnf,dst=/var/cache/libdnf5,sharing=locked \
    dnf5 install -y --setopt=install_weak_deps=False curl unzip
RUN curl -fsSL -o /tmp/uosc.zip \
        https://github.com/tomasklaen/uosc/releases/download/5.13.0/uosc.zip \
    && echo "4be9da3289285300fa374496c3f1bfd7bb20ac08e890d25bd5a06b28eebe4882  /tmp/uosc.zip" | sha256sum -c - \
    && curl -fsSL -o /tmp/LICENSE.LGPL \
        https://raw.githubusercontent.com/tomasklaen/uosc/5.13.0/LICENSE.LGPL \
    && echo "dc626520dcd53a22f727af3ee42c770e56c97a64fe3adb063799d8ab032fe551  /tmp/LICENSE.LGPL" | sha256sum -c - \
    && mkdir -p /out/uosc && unzip -q /tmp/uosc.zip -d /out/uosc \
    && cp /tmp/LICENSE.LGPL /out/uosc/LICENSE.LGPL \
    && rm -f /out/uosc/scripts/uosc/bin/ziggy-darwin /out/uosc/scripts/uosc/bin/ziggy-windows.exe \
    && chmod 0755 /out/uosc/scripts/uosc/bin/ziggy-linux \
    && sed -i -e "/{title = t('Update uosc'), value = 'script-binding uosc\/update'},/d" /out/uosc/scripts/uosc/main.lua \
    && { grep -qF "uosc_version = '5.13.0'" /out/uosc/scripts/uosc/main.lua && ! grep -qF "{title = t('Update uosc'), value = 'script-binding uosc/update'}," /out/uosc/scripts/uosc/main.lua || { echo 'uosc: the Update uosc menu patch did not apply or the version changed' >&2; exit 1; }; }

# Zed 1.33.0: pinned upstream release tarball, not the Flathub build because its sandbox hides the
# per-user mise language servers on PATH; /usr is read-only, so its self-updater is off (auto_update
# false in the seeded settings, batch 4.2).
FROM quay.io/fedora/fedora:45 AS zed-fetch
RUN curl -fsSL -o /tmp/zed.tar.gz \
        https://github.com/zed-industries/zed/releases/download/v1.33.0/zed-linux-x86_64.tar.gz \
    && echo "6faf1458d6b77315b9db8d1e5d2ce8d38bf0b0ed31b70d546abc040760da3eba  /tmp/zed.tar.gz" | sha256sum -c - \
    && mkdir /out && tar --no-same-owner -xzf /tmp/zed.tar.gz -C /out

# starship v1.28.0 (not packaged in Fedora 45, and the atim/starship COPR has failed every Fedora
# build since 1.19): pinned upstream static musl binary verified by SHA-256.
FROM quay.io/fedora/fedora:45 AS starship-fetch
RUN curl -fsSL -o /tmp/starship.tar.gz \
        https://github.com/starship/starship/releases/download/v1.28.0/starship-x86_64-unknown-linux-musl.tar.gz \
    && echo "fbb1a6b10f148b0cc7a174601430d0f29b80df2a115f2ab2cfc3b1c744df0e04  /tmp/starship.tar.gz" | sha256sum -c - \
    && tar --no-same-owner -xzf /tmp/starship.tar.gz -C / starship \
    && chmod 0755 /starship

# mise v2026.12.5 (not packaged in Fedora 45): pinned upstream static musl binary verified by
# SHA-256.
FROM quay.io/fedora/fedora:45 AS mise-fetch
RUN curl -fsSL -o /mise \
        https://github.com/jdx/mise/releases/download/v2026.12.5/mise-v2026.12.5-linux-x64-musl \
    && echo "a3c6367e05302bb28650da1937ea0c1f3aeef252a74bb1df84cb1c2bb670e1d8  /mise" | sha256sum -c - \
    && chmod 0755 /mise

# The Plymouth boot splash: every PNG and case-os.plymouth rendered from the logo SVG and the palette
# by build_files/gen-plymouth.py (see "Boot splash" in README.md). Rendered here, not committed: the
# frames are binary output of one script, and the machine this repo is edited on has neither
# rsvg-convert nor Pillow.
FROM quay.io/fedora/fedora:45 AS plymouth-theme
RUN mkdir -p /etc/dnf/libdnf5.conf.d && printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
# Shared libdnf5 cache, as in wlr-which-key-builder; no `dnf5 clean all` so it persists.
RUN --mount=type=cache,id=case-os-dnf,dst=/var/cache/libdnf5,sharing=locked \
    dnf5 install -y --setopt=install_weak_deps=False librsvg2-tools python3 python3-pillow
COPY build_files/gen-plymouth.py /src/build_files/gen-plymouth.py
COPY system_files/usr/share/case-os/case-os.svg /src/system_files/usr/share/case-os/case-os.svg
COPY theme/dark-modern-hc.toml /src/theme/dark-modern-hc.toml
RUN python3 /src/build_files/gen-plymouth.py /out

# gtklock 4.0 modules (not packaged in Fedora 45): userinfo v4.0.1, playerctl v4.0.0, and our minimal battery module.
FROM quay.io/fedora/fedora:45 AS gtklock-modules-builder
RUN mkdir -p /etc/dnf/libdnf5.conf.d && printf '[main]\nminrate=200k\ntimeout=20\nmax_parallel_downloads=10\n' > /etc/dnf/libdnf5.conf.d/90-case-os-mirrors.conf
# Shared libdnf5 cache, as in wlr-which-key-builder; no `dnf5 clean all` so it persists.
RUN --mount=type=cache,id=case-os-dnf,dst=/var/cache/libdnf5,sharing=locked \
    dnf5 install -y --setopt=install_weak_deps=False \
        gcc meson ninja-build pkg-config gtk3-devel accountsservice-devel playerctl-devel libsoup3-devel curl tar gzip
WORKDIR /src
# userinfo-module v4.0.1 falls back to avatar-default-symbolic when AccountsService has no icon;
# the sed below makes that fallback load the case-os avatar in /usr/share/pixmaps/case-os.png; the build fails if the patch does not apply.
RUN curl -fsSL -o userinfo.tar.gz \
        https://github.com/jovanlanik/gtklock-userinfo-module/archive/refs/tags/v4.0.1.tar.gz \
    && echo "0478a7628ba0499a34213bbf40548e2840843ecd0f503df88f9436c5d7fbf0da  userinfo.tar.gz" | sha256sum -c - \
    && mkdir userinfo && tar -xzf userinfo.tar.gz -C userinfo --strip-components=1 \
    && sed -i \
        -e '/GtkIconTheme \*theme = gtk_icon_theme_get_default();/d' \
        -e '/GtkIconInfo \*icon =/d' \
        -e '/gtk_icon_theme_lookup_icon(theme, "avatar-default-symbolic"/d' \
        -e 's|pixbuf = gtk_icon_info_load_icon(icon, &error);|pixbuf = gdk_pixbuf_new_from_file_at_size("/usr/share/pixmaps/case-os.png", image_size, image_size, \&error);|' \
        userinfo/source.c \
    && { grep -q '/usr/share/pixmaps/case-os.png' userinfo/source.c && ! grep -q 'avatar-default-symbolic' userinfo/source.c || { echo 'userinfo-module: the case-os avatar fallback patch did not apply' >&2; exit 1; }; } \
    && meson setup userinfo/build userinfo --prefix=/usr --libdir=/usr/lib64 \
    && ninja -C userinfo/build && DESTDIR=/out ninja -C userinfo/build install \
    && curl -fsSL -o playerctl.tar.gz \
        https://github.com/jovanlanik/gtklock-playerctl-module/archive/refs/tags/v4.0.0.tar.gz \
    && echo "e2da10ed032cf3af57929f022ffc5e6120c486fc2e0586736f845cf0a68b5f03  playerctl.tar.gz" | sha256sum -c - \
    && mkdir playerctl && tar -xzf playerctl.tar.gz -C playerctl --strip-components=1 \
    && meson setup playerctl/build playerctl --prefix=/usr --libdir=/usr/lib64 \
    && ninja -C playerctl/build && DESTDIR=/out ninja -C playerctl/build install
COPY build_files/gtklock-battery-module /src/battery
RUN cp /src/userinfo/gtklock-module.h /src/battery/gtklock-module.h \
    && meson setup battery/build battery --prefix=/usr --libdir=/usr/lib64 \
    && ninja -C battery/build && DESTDIR=/out ninja -C battery/build install

# Homebrew the Universal Blue way: ublue-os/brew's OCI image carries a pre-installed Homebrew
# tarball, brew-setup.service (unpacks it into /home/linuxbrew, i.e. /var/home/linuxbrew, owned by
# uid 1000, on the first boot), the brew-update and brew-upgrade timers, /etc/profile.d/brew.sh and
# a limits.d file. Pinned by digest, as Bluefin pins it; tag latest.20261213 is Homebrew 5.0.8.
FROM ghcr.io/ublue-os/brew:latest.20261213@sha256:76e03a8e391b7a333fa9a857ba930e9b8d95c674418db3d09888ce972382db88 AS brew

# Fedora's own Sway Atomic image: the maintained wlroots desktop (audio, portals, polkit agent,
# network, firmware, tuned, thermald) with a Fedora-signed kernel, so Secure Boot needs no key
# enrolment. build.sh swaps the compositor and the login screen and leaves the rest alone.
FROM quay.io/fedora/fedora-sway-atomic:45

# /opt on this base is a symlink into /var, which an image update never touches, so a package
# installed there (1Password) would be frozen at whatever the first install carried. Making it a
# real directory puts its contents in the image. The price: nothing can write to /opt at run time.
RUN rm /opt && mkdir /opt

COPY --from=wlr-which-key-builder /src/target/release/wlr-which-key /usr/bin/wlr-which-key
COPY --from=lswt-builder /src/lswt-v2.0.0/lswt /usr/bin/lswt
COPY --from=lswt-builder /src/lswt-v2.0.0/lswt.1 /usr/share/man/man1/lswt.1
COPY --from=bluetui-fetch /bluetui /usr/bin/bluetui
COPY --from=calinator-fetch /out/calinator /usr/bin/calinator
COPY --from=calinator-fetch /out/calinator.svg /usr/share/icons/hicolor/scalable/apps/calinator.svg
COPY --from=yazi-fetch /out/yazi /usr/bin/yazi
COPY --from=yazi-fetch /out/ya /usr/bin/ya
COPY --from=uosc-fetch /out/uosc/ /usr/share/case-os/mpv/uosc/
COPY --from=zed-fetch /out/zed.app /usr/lib/zed.app
COPY --from=gtklock-modules-builder /out/usr/lib64/gtklock/ /usr/lib64/gtklock/
COPY --from=starship-fetch /starship /usr/bin/starship
COPY --from=mise-fetch /mise /usr/bin/mise
COPY --from=brew /system_files /
COPY --from=plymouth-theme /out/ /usr/share/plymouth/themes/case-os/

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build.sh

# Fails the build if the result is not a valid bootable image.
RUN bootc container lint
