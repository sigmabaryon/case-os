#!/bin/sh
# Session programs for case-os's default MangoWC config, each its own process: one of them
# crashing takes nothing else with it. Their configs are the system defaults in /etc/xdg, which
# a user's own ~/.config replaces program by program.

swaybg -m fill -i /usr/share/backgrounds/case-os/default.png &
waybar &
# swaync is not started here: Fedora's swaync.service starts it with the graphical session (build.sh).
swayosd-server &                      # volume, brightness and caps-lock OSD
/usr/libexec/lxqt-policykit-agent &
nm-applet --indicator &               # network menu in the tray
wl-paste --watch cliphist store &

# A remote host: greetd logged in by itself, so the session is locked from the first second, and
# the virtual output exists before the lock screen draws so it is on the stream too; no dimming
# and no screens-off, since a virtual output has nothing to power down and switching outputs off
# would starve the capture.
if [ -e /etc/case-os/remote-host ]; then
    /usr/libexec/case-os/stream-output ensure
    /usr/libexec/case-os/lock
    swayidle -w \
        timeout 300 '/usr/libexec/case-os/lock' \
        before-sleep '/usr/libexec/case-os/lock' \
        lock '/usr/libexec/case-os/lock' &
# Otherwise idle: dim at 4 minutes, lock at 5 (the lock screen fades to a clock, which is the
# screensaver), screens off at 6, and always lock before sleep. Not in a virtual machine: there
# the host's lock is the lock, and a guest that locks itself is only in the way.
elif ! systemd-detect-virt --quiet --vm; then
    swayidle -w \
        timeout 240 'brightnessctl -q -s set 25%' resume 'brightnessctl -q -r' \
        timeout 300 '/usr/libexec/case-os/lock' \
        timeout 360 'wlopm --off "*"' resume 'wlopm --on "*"' \
        before-sleep '/usr/libexec/case-os/lock' \
        lock '/usr/libexec/case-os/lock' &
fi
