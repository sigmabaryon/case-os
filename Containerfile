# Layout from Universal Blue's image-template (commit 43906e4): build scripts are bind-mounted
# from a scratch stage, so they never become a layer of the image.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files
COPY theme /theme

# wlr-which-key v1.3.0 (not packaged in Fedora 45): built from pinned upstream tarball verified by SHA-256.
FROM quay.io/fedora/fedora:45 AS wlr-which-key-builder
RUN dnf5 install -y --setopt=install_weak_deps=False \
        cargo rust pkg-config pango-devel cairo-devel cairo-gobject-devel glib2-devel libxkbcommon-devel curl tar gzip \
    && dnf5 clean all
WORKDIR /src
RUN curl -fsSL -o wlr-which-key.tar.gz \
        https://github.com/MaxVerevkin/wlr-which-key/archive/refs/tags/v1.3.0.tar.gz \
    && echo "50fc06f60e67dc678ffe7bb167d662910d98085e185d2030c09ebd5793bf2794  wlr-which-key.tar.gz" | sha256sum -c - \
    && tar -xzf wlr-which-key.tar.gz --strip-components=1 \
    && cargo build --release --locked

# Fedora's own Sway Atomic image: the maintained wlroots desktop (audio, portals, polkit agent,
# network, firmware, tuned, thermald) with a Fedora-signed kernel, so Secure Boot needs no key
# enrolment. build.sh swaps the compositor and the login screen and leaves the rest alone.
FROM quay.io/fedora/fedora-sway-atomic:45

# /opt on this base is a symlink into /var, which an image update never touches, so a package
# installed there (1Password) would be frozen at whatever the first install carried. Making it a
# real directory puts its contents in the image. The price: nothing can write to /opt at run time.
RUN rm /opt && mkdir /opt

COPY --from=wlr-which-key-builder /src/target/release/wlr-which-key /usr/bin/wlr-which-key

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build.sh

# Fails the build if the result is not a valid bootable image.
RUN bootc container lint
