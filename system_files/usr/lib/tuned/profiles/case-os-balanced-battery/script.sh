#!/bin/bash
# 802.11 power save on battery, via tuned's Wi-Fi helpers. This is radio power save between
# beacons, NOT PCI runtime PM. stop() turns it back off when plugged in (PPD switches to
# balanced), so the radio keeps low latency on AC.
. /usr/lib/tuned/functions

start() {
    enable_wifi_powersave
    return 0
}

stop() {
    disable_wifi_powersave
    return 0
}

process $@
