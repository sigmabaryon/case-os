# Layout from Universal Blue's image-template (commit 43906e4): build scripts are bind-mounted
# from a scratch stage, so they never become a layer of the image.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files
COPY theme /theme

# Fedora's own Sway Atomic image: the maintained wlroots desktop (audio, portals, polkit agent,
# network, firmware, tuned, thermald) with a Fedora-signed kernel, so Secure Boot needs no key
# enrolment. build.sh swaps the compositor and the login screen and leaves the rest alone.
FROM quay.io/fedora/fedora-sway-atomic:45

# /opt on this base is a symlink into /var, which an image update never touches, so a package
# installed there (1Password) would be frozen at whatever the first install carried. Making it a
# real directory puts its contents in the image. The price: nothing can write to /opt at run time.
RUN rm /opt && mkdir /opt

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build.sh

# Fails the build if the result is not a valid bootable image.
RUN bootc container lint
