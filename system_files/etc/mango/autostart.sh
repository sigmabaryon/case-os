#!/bin/sh
# Session programs for case-os's default MangoWC config, each its own process: one of them
# crashing takes nothing else with it. Their configs are the system defaults in /etc/xdg, which
# a user's own ~/.config replaces program by program.

swaybg -m fill -i /usr/share/backgrounds/case-os/default.png &
waybar &
swaync &                              # notifications and the notification centre
/usr/libexec/case-os/osd daemon &     # the volume and brightness bar
/usr/libexec/lxqt-policykit-agent &
nm-applet --indicator &               # network menu in the tray
blueman-applet &                      # bluetooth menu in the tray
wl-paste --watch cliphist store &

# Idle: dim at 4 minutes, lock at 5 (the lock screen fades to a clock, which is the screensaver),
# screens off at 6, and always lock before sleep. Not in a virtual machine: there the host's lock
# is the lock, and a guest that locks itself is only in the way.
if ! systemd-detect-virt --quiet --vm; then
    swayidle -w \
        timeout 240 'brightnessctl -q -s set 25%' resume 'brightnessctl -q -r' \
        timeout 300 '/usr/libexec/case-os/lock' \
        timeout 360 'wlopm --off "*"' resume 'wlopm --on "*"' \
        before-sleep '/usr/libexec/case-os/lock' \
        lock '/usr/libexec/case-os/lock' &
fi
