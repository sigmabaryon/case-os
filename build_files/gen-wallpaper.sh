#!/bin/bash
# Generate system_files/usr/share/backgrounds/case-os/default.png (2560x1440) from the
# Dark Modern HC palette using ImageMagick (no stock art).
#
# Run inside any environment with `magick` (e.g., case-os-vm-runner:latest):
#   docker run --rm --security-opt label=disable --user "$(id -u):$(id -g)" \
#     -v "$PWD:/work" -w /work case-os-vm-runner:latest bash build_files/gen-wallpaper.sh
set -euo pipefail

out="${1:-system_files/usr/share/backgrounds/case-os/default.png}"
mkdir -p "$(dirname "$out")"

# Pull palette colors from theme/dark-modern-hc.toml so the wallpaper agrees with the desktop.
eval "$(python3 - <<'PY'
import tomllib
p = tomllib.load(open("theme/dark-modern-hc.toml", "rb"))
print(f"BG_DARK={p['base']['bg_dark']}")
print(f"BG={p['base']['bg']}")
print(f"BG_LIST={p['base']['bg_list_active']}")
print(f"BG_SEL={p['base']['bg_selection']}")
print(f"ACCENT={p['ui']['accent']}")
PY
)"

# Deep charcoal base with a restrained Dark Modern HC blue radial glow, subtle architectural
# diagonal planes, and very light monochromatic grain so it stays calm behind floating UI.
magick -size 2560x1440 "xc:${BG_DARK}" \
    \( -size 2560x1440 -define gradient:center=1820,420 -define gradient:extent=farthest-corner \
       "radial-gradient:${BG_SEL}-none" -alpha set -channel A -evaluate multiply 0.52 +channel \) \
       -compose over -composite \
    \( -size 2560x1440 -define gradient:center=460,1180 -define gradient:extent=farthest-corner \
       "radial-gradient:${BG_LIST}-none" -alpha set -channel A -evaluate multiply 0.45 +channel \) \
       -compose over -composite \
    \( -size 2560x1440 xc:none \
       -fill "rgba(0,120,212,0.10)" -draw "polygon 1520,0 2560,0 2560,960 1120,1440 860,1440" \
       -fill "rgba(255,255,255,0.035)" -draw "polygon 1900,0 2560,0 2560,680 1600,1440 1380,1440" \
       -fill "rgba(4,57,94,0.16)" -draw "polygon 0,920 740,1440 0,1440" \
       -stroke "rgba(42,170,255,0.22)" -strokewidth 1.5 -fill none -draw "line 1520,0 860,1440" \
       -stroke "rgba(255,255,255,0.08)" -strokewidth 1 -fill none -draw "line 1900,0 1380,1440" \
       -blur 0x0.6 \) -compose over -composite \
    -depth 8 -strip -define png:compression-level=9 "$out"

echo "generated $out"
