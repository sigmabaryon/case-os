#!/usr/bin/env python3
"""Render the case-os Plymouth two-step boot theme and review previews.

    build_files/gen-plymouth.py OUT_DIR
    build_files/gen-plymouth.py OUT_DIR --preview PREV_DIR [--font FONT_FILE]
    build_files/gen-plymouth.py OUT_DIR --root /ctx

Needs Pillow and rsvg-convert. Theme PNGs are drawn on an art-pixel grid and
scaled 2x nearest so the logo, ring and dialog stay crisp.
"""

import argparse
import math
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCALE = 2
LOGO = 170
LOGO_CANVAS = (170, 270)
THROBBER_CANVAS = (30, 158)

RING_Y = 64  # screen-centred art px below the screen centre line
RING_R = 10.0
RING_HALF = 0.8
THROBBER_FRAMES = 24
END_FRAMES = 24

# A pixel's lag behind the comet head maps to one of the logo's seven colours.
LAG_RAMP = (
    (0.03, 6),
    (0.10, 5),
    (0.20, 4),
    (0.32, 3),
    (0.46, 2),
)
LAG_TRACK = 1

HIGHLIGHT_FIRST = 2
HIGHLIGHT_LAST = 21
BAND_SLANT = 0.6
BAND_FRINGE = 9.0

# BACKGROUND: the wallpaper's darkest navy is an ordered dither of #080b10 and
# #101c27 (bottom edge and corners of case-os-*.png); #0c141c is their 50/50
# mix, what the eye sees.
BACKGROUND = "#0c141c"

HALIGN = 0.5
VALIGN = 0.5
WATERMARK_HALIGN = 0.5
WATERMARK_VALIGN = 0.5
DIALOG_HALIGN = 0.5
# 0.7 keeps the box below the logo on screens down to 720 logical px tall
# (box top = 0.7 * (H - 84) >= H/2 + 70 + 16 at H = 720).
DIALOG_VALIGN = 0.7
TITLE_HALIGN = 0.5
TITLE_VALIGN = 0.72
PROGRESS_VALIGN = 0.86

SCREEN_W = 1920
SCREEN_H = 1080
# preview mock-up only; Plymouth shows the real prompt text at boot.
PROMPT_TEXT = "Please enter passphrase for disk luks-00000000-0000-0000-0000-000000000000"
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

LOCK_SPRITE = (
    "..#######..",
    ".##.....##.",
    "##.......##",
    "##.......##",
    "##.......##",
    "BBBBBBBBBBB",
    "BHHHHHHHHHB",
    "BBBBBKBBBBB",
    "BBBBKKKBBBB",
    "BBBBBKBBBBB",
    "BBBBBKBBBBB",
    "DDDDDDDDDDD",
)

CAPSLOCK_SPRITE = (
    "....Y....",
    "...YYY...",
    "..YYYYY..",
    ".YYYYYYY.",
    "YYYYYYYYY",
    "..YYYYY..",
    "..YYYYY..",
    "..YYYYY..",
    ".........",
    "..YYYYY..",
    "..YYYYY..",
)


def rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgba(h: str, alpha: int = 255):
    r, g, b = rgb(h)
    return (r, g, b, alpha)


def hex_bare(h: str) -> str:
    return h.lstrip("#")


def _linear(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance_rgb(colour) -> float:
    r, g, b = (_linear(c) for c in colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def new_rgba(w: int, h: int):
    return Image.new("RGBA", (w, h), (0, 0, 0, 0))


def upscale(img):
    w, h = img.size
    return img.resize((w * SCALE, h * SCALE), Image.NEAREST)


def save_png(img, path: Path):
    img.save(path, format="PNG")


def load_palette(root: Path):
    path = root / "theme" / "dark-modern-hc.toml"
    try:
        with path.open("rb") as f:
            pal = tomllib.load(f)
    except OSError as exc:
        sys.exit(f"gen-plymouth: cannot read {path}: {exc}")
    except tomllib.TOMLDecodeError as exc:
        sys.exit(f"gen-plymouth: cannot parse {path}: {exc}")
    try:
        values = {
            "bg_dark": pal["base"]["bg_dark"],
            "bg": pal["base"]["bg"],
            "border": pal["ui"]["border"],
            "accent": pal["ui"]["accent"],
            "bright_white": pal["ansi"]["bright_white"],
            "yellow": pal["ansi"]["yellow"],
        }
    except KeyError as exc:
        sys.exit(f"gen-plymouth: palette missing key {exc}")
    for name, value in values.items():
        if not isinstance(value, str) or not HEX_RE.match(value):
            sys.exit(f"gen-plymouth: palette {name} = {value!r} is not #rrggbb")
    return {k: v.lower() for k, v in values.items()}


def rasterise_logo(root: Path):
    svg = root / "system_files" / "usr" / "share" / "case-os" / "case-os.svg"
    if not svg.exists():
        sys.exit(f"gen-plymouth: missing logo {svg}")
    with tempfile.TemporaryDirectory(prefix="gen-plymouth-") as tmp:
        out = Path(tmp) / "logo.png"
        cmd = ["rsvg-convert", "-w", str(LOGO), "-h", str(LOGO), str(svg), "-o", str(out)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except FileNotFoundError:
            sys.exit("gen-plymouth: rsvg-convert not found")
        except subprocess.CalledProcessError as exc:
            lines = (exc.stderr or "").strip().splitlines()
            detail = lines[-1] if lines else f"exit {exc.returncode}"
            sys.exit(f"gen-plymouth: rsvg-convert failed: {detail}")
        try:
            with Image.open(out) as im:
                logo = im.convert("RGBA")
        except OSError as exc:
            sys.exit(f"gen-plymouth: rsvg-convert produced no image: {exc}")
    if logo.size != (LOGO, LOGO):
        sys.exit(f"gen-plymouth: logo is {logo.size}, expected {LOGO}x{LOGO}")
    raw = logo.load()
    alphas = set()
    opaque = set()
    for y in range(LOGO):
        for x in range(LOGO):
            p = raw[x, y]
            alphas.add(p[3])
            if p[3] == 255:
                opaque.add(p[:3])
    if not alphas <= {0, 255}:
        sys.exit("gen-plymouth: logo has semi-transparent pixels; did SVG lose crispEdges?")
    if len(opaque) != 7:
        sys.exit(f"gen-plymouth: logo has {len(opaque)} opaque colours, expected 7; palette changed?")
    ramp = [
        f"#{r:02x}{g:02x}{b:02x}"
        for r, g, b in sorted(opaque, key=luminance_rgb)
    ]
    return logo, ramp


def render_sprite(rows, colours):
    w = len(rows[0])
    h = len(rows)
    img = new_rgba(w, h)
    for y, row in enumerate(rows):
        if len(row) != w:
            sys.exit(f"gen-plymouth: sprite row {y} is {len(row)} wide, expected {w}")
        for x, ch in enumerate(row):
            colour = colours.get(ch)
            if colour is not None:
                img.putpixel((x, y), rgba(colour))
    return img


def rounded_rect(w, h, r, fill_rgba, border_rgba, border_px):
    inside = [[False] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            cx, cy = x + 0.5, y + 0.5
            ox = oy = None
            if x < r and y < r:
                ox, oy = r, r
            elif x >= w - r and y < r:
                ox, oy = w - r, r
            elif x < r and y >= h - r:
                ox, oy = r, h - r
            elif x >= w - r and y >= h - r:
                ox, oy = w - r, h - r
            if ox is None or math.hypot(cx - ox, cy - oy) <= r:
                inside[y][x] = True
    img = new_rgba(w, h)
    for y in range(h):
        for x in range(w):
            if not inside[y][x]:
                continue
            on_border = False
            for dy in range(-border_px, border_px + 1):
                for dx in range(-border_px, border_px + 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if not (0 <= nx < w and 0 <= ny < h) or not inside[ny][nx]:
                        on_border = True
                        break
                if on_border:
                    break
            img.putpixel((x, y), border_rgba if on_border else fill_rgba)
    return img


def ring_pixels(frame: int, fade: int):
    """Ring pixels in screen-centred art coords -> ramp index.

    fade == 0 is the full throbber (including spray); fade > 0 lowers every
    index by fade (floored at the track colour) and suppresses the spray.
    """
    tau = 2 * math.pi
    head = tau * frame / THROBBER_FRAMES
    out = {}
    for Y in range(RING_Y - 15, RING_Y + 15):
        for X in range(-15, 15):
            dx = X + 0.5
            dy = Y + 0.5 - RING_Y
            d = math.hypot(dx, dy)
            if abs(d - RING_R) < RING_HALF:
                theta = math.atan2(dx, -dy) % tau
                lag = ((head - theta) % tau) / tau
                idx = LAG_TRACK
                for threshold, ramp_idx in LAG_RAMP:
                    if lag < threshold:
                        idx = ramp_idx
                        break
                if fade:
                    idx = max(1, idx - fade)
                out[(X, Y)] = idx
            elif (fade == 0 and RING_R + 1.5 <= d < RING_R + 3.0
                  and (X + Y + frame) % 2 == 0):
                # X + Y has the same parity as canvas x + y because every
                # canvas's half-width plus half-height is even (15+79, 85+135).
                theta = math.atan2(dx, -dy) % tau
                lag = ((head - theta) % tau) / tau
                if lag < 0.08:
                    out[(X, Y)] = 5
    return out


def paint_ring(img, pixels, ramp_rgba):
    cw, ch = img.size
    hw, hh = cw // 2, ch // 2
    for (X, Y), idx in pixels.items():
        x, y = X + hw, Y + hh
        if 0 <= x < cw and 0 <= y < ch:
            img.putpixel((x, y), ramp_rgba[idx])


def build_throbber(ramp_rgba):
    frames = []
    for f in range(THROBBER_FRAMES):
        img = new_rgba(*THROBBER_CANVAS)
        paint_ring(img, ring_pixels(f, 0), ramp_rgba)
        frames.append(img)
    return frames


def build_end_frames(ramp_rgba, logo_pixels):
    cw, ch = LOGO_CANVAS
    hw, hh = cw // 2, ch // 2
    us = [x + BAND_SLANT * y for x, y, idx in logo_pixels if idx != 0]
    u_min, u_max = min(us), max(us)
    band_start = u_min - BAND_FRINGE
    band_end = u_max + BAND_FRINGE
    frames = []
    for i in range(END_FRAMES):
        img = new_rgba(cw, ch)
        if i < 6:
            for (X, Y), idx in ring_pixels(23, i + 1).items():
                x, y = X + hw, Y + hh
                if 0 <= x < cw and 0 <= y < ch:
                    img.putpixel((x, y), ramp_rgba[idx])
        elif i in (6, 7):
            # Fade 6 floors every ring pixel to the track colour and drops the spray.
            for (X, Y), idx in ring_pixels(23, 6).items():
                x, y = X + hw, Y + hh
                if (x + y + i) % 2 == 0:
                    img.putpixel((x, y), ramp_rgba[idx])
        if HIGHLIGHT_FIRST <= i <= HIGHLIGHT_LAST:
            c = band_start + (
                (band_end - band_start)
                * (i - HIGHLIGHT_FIRST)
                / (HIGHLIGHT_LAST - HIGHLIGHT_FIRST)
            )
            for x, y, idx in logo_pixels:
                if idx == 0:
                    continue
                t = abs(x + BAND_SLANT * y - c)
                if t < 2.5:
                    bump = 2
                elif t < 6.0:
                    bump = 1
                elif t < BAND_FRINGE and (x + y) % 2 == 0:
                    bump = 1
                else:
                    bump = 0
                if bump:
                    new_idx = min(6, idx + bump)
                    if new_idx != idx:
                        img.putpixel((x, y), ramp_rgba[new_idx])
        frames.append(img)
    assert frames[22].getbbox() is None, "gen-plymouth: end frame 22 is not transparent"
    assert frames[23].getbbox() is None, "gen-plymouth: last end frame is not transparent"
    return frames


def align_str(value: float) -> str:
    return f"{value:g}".lstrip("0")


def render_plymouth(ramp):
    lines = [
        "[Plymouth Theme]",
        "Name=case-os",
        "Description=The case-os wave on navy with a pixel ring; generated by build_files/gen-plymouth.py",
        "ModuleName=two-step",
        "",
        "[two-step]",
        "Font=IBM Plex Sans 12",
        "TitleFont=IBM Plex Sans Light 24",
        "ImageDir=/usr/share/plymouth/themes/case-os",
        f"HorizontalAlignment={align_str(HALIGN)}",
        f"VerticalAlignment={align_str(VALIGN)}",
        f"WatermarkHorizontalAlignment={align_str(WATERMARK_HALIGN)}",
        f"WatermarkVerticalAlignment={align_str(WATERMARK_VALIGN)}",
        f"DialogHorizontalAlignment={align_str(DIALOG_HALIGN)}",
        f"DialogVerticalAlignment={align_str(DIALOG_VALIGN)}",
        f"TitleHorizontalAlignment={align_str(TITLE_HALIGN)}",
        f"TitleVerticalAlignment={align_str(TITLE_VALIGN)}",
        f"ProgressBarVerticalAlignment={align_str(PROGRESS_VALIGN)}",
        "Transition=none",
        "TransitionDuration=0.0",
        f"BackgroundStartColor=0x{hex_bare(BACKGROUND)}",
        f"BackgroundEndColor=0x{hex_bare(BACKGROUND)}",
        f"ProgressBarBackgroundColor=0x{hex_bare(ramp[1])}",
        f"ProgressBarForegroundColor=0x{hex_bare(ramp[4])}",
        "MessageBelowAnimation=true",
        "",
        "[boot-up]",
        "UseEndAnimation=true",
        "",
        "[shutdown]",
        "UseEndAnimation=false",
        "",
        "[reboot]",
        "UseEndAnimation=false",
    ]
    for section, title in (
        ("updates", "Installing Updates..."),
        ("system-upgrade", "Upgrading System..."),
        ("firmware-upgrade", "Upgrading Firmware..."),
        ("system-reset", "Resetting System..."),
    ):
        lines += [
            "",
            f"[{section}]",
            "SuppressMessages=true",
            "ProgressBarShowPercentComplete=true",
            "UseProgressBar=true",
            f"Title={title}",
            "SubTitle=Do not turn off your computer",
        ]
    return "\n".join(lines) + "\n"


def place(W: int, H: int, w: int, h: int):
    return int(0.5 * W - w / 2), int(0.5 * H - h / 2)


def overlay_parts(img):
    return img.convert("RGB"), img.getchannel("A")


def paste_parts(dst, parts, pos):
    dst.paste(parts[0], pos, parts[1])


def paste_rgba(dst, img, pos):
    paste_parts(dst, overlay_parts(img), pos)


def load_font(font_file):
    if font_file is None:
        return ImageFont.load_default()
    try:
        return ImageFont.truetype(str(font_file), 16)
    except OSError as exc:
        sys.exit(f"gen-plymouth: cannot load font {font_file}: {exc}")


def draw_prompt(img, font, box_bottom):
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), PROMPT_TEXT, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    x = (img.width - text_w) // 2 - bbox[0]
    y = box_bottom + 10 - bbox[1]
    draw.text((x, y), PROMPT_TEXT, font=font, fill=(255, 255, 255))
    return box_bottom + 10 + text_h


def build_dialog(W, H, watermark_logical, box_logical, entry_logical,
                 lock_logical, bullet_logical, font, capslock_logical=None):
    img = Image.new("RGB", (W, H), rgb(BACKGROUND))
    paste_rgba(img, watermark_logical, place(W, H, *watermark_logical.size))

    box_w, box_h = box_logical.size
    box_x = int((W - box_w) * DIALOG_HALIGN)
    box_y = int((H - box_h) * DIALOG_VALIGN)
    paste_rgba(img, box_logical, (box_x, box_y))

    lock_w, lock_h = lock_logical.size
    entry_w, entry_h = entry_logical.size
    row_w = lock_w + entry_w
    row_h = max(lock_h, entry_h)
    row_x = int(box_x + (box_w - row_w) * 0.5)
    row_y = int(box_y + (box_h - row_h) * 0.5)
    paste_rgba(img, lock_logical, (row_x, row_y))
    entry_x = row_x + lock_w
    entry_y = row_y + (row_h - entry_h) // 2
    paste_rgba(img, entry_logical, (entry_x, entry_y))

    bullet_w, bullet_h = bullet_logical.size
    bullet_y = entry_y + (entry_h - bullet_h) // 2
    for i in range(9):
        bx = entry_x + i * bullet_w + bullet_w // 2
        paste_rgba(img, bullet_logical, (bx, bullet_y))

    text_bottom = draw_prompt(img, font, box_y + box_h)
    if capslock_logical is not None:
        cap_w, cap_h = capslock_logical.size
        cap_x = int(W * 0.5 - cap_w / 2)
        cap_y = text_bottom + 11 + 4
        paste_rgba(img, capslock_logical, (cap_x, cap_y))
    return img


def splash_sequence(base, throbber_parts, end_parts, throb_pos, anim_pos, crop=None):
    if crop is None:
        base_start = base
        tpos = throb_pos
        apos = anim_pos
    else:
        x0, y0, x1, y1 = crop
        base_start = base.crop(crop)
        tpos = (throb_pos[0] - x0, throb_pos[1] - y0)
        apos = (anim_pos[0] - x0, anim_pos[1] - y0)
    frames = []
    for loop_frame in range(THROBBER_FRAMES * 2):
        frame = base_start.copy()
        paste_parts(frame, throbber_parts[loop_frame % THROBBER_FRAMES], tpos)
        frames.append(frame)
    for i in range(END_FRAMES):
        frame = base_start.copy()
        paste_parts(frame, end_parts[i], apos)
        frames.append(frame)
    frames.append(base_start.copy())
    return frames


def save_animation(frames, durations, png_path: Path, gif_path: Path):
    frames[0].save(
        png_path,
        format="PNG",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
    )
    for i, frame in enumerate(frames):
        frames[i] = frame.convert("P", palette=Image.ADAPTIVE)
    frames[0].save(
        gif_path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
    )


def build_frames_sheet(throbber_logical, end_logical):
    cell = 60 * 4
    gap = 4
    margin = 4
    cols = THROBBER_FRAMES
    rows = 2
    sheet = Image.new(
        "RGB",
        (margin * 2 + cols * cell + (cols - 1) * gap,
         margin * 2 + rows * cell + (rows - 1) * gap),
        rgb(BACKGROUND),
    )
    bg = rgb(BACKGROUND)
    for row, frames in enumerate((throbber_logical, end_logical)):
        for col, frame in enumerate(frames):
            if row == 0:
                ring_crop = (0, 256, 60, 316)
            else:
                ring_crop = (140, 368, 200, 428)
            chip = Image.new("RGB", (60, 60), bg)
            paste_rgba(chip, frame.crop(ring_crop), (0, 0))
            chip = chip.resize((cell, cell), Image.NEAREST)
            x = margin + col * (cell + gap)
            y = margin + row * (cell + gap)
            sheet.paste(chip, (x, y))
    return sheet


def write_previews(prev_dir: Path, font_file, ramp, colors, logo, watermark_logical,
                   throbber_logical, end_logical, box_logical, entry_logical,
                   lock_logical, bullet_logical, capslock_logical):
    prev_dir.mkdir(parents=True, exist_ok=True)
    W, H = SCREEN_W, SCREEN_H
    font = load_font(font_file)

    base = Image.new("RGB", (W, H), rgb(BACKGROUND))
    paste_parts(base, overlay_parts(watermark_logical), place(W, H, *watermark_logical.size))

    throbber_parts = [overlay_parts(f) for f in throbber_logical]
    end_parts = [overlay_parts(f) for f in end_logical]
    throb_pos = place(W, H, *throbber_logical[0].size)
    anim_pos = place(W, H, *end_logical[0].size)
    durations = [83] * (THROBBER_FRAMES * 2) + [33] * END_FRAMES + [1500]

    frames = splash_sequence(base, throbber_parts, end_parts, throb_pos, anim_pos)
    save_animation(frames, durations, prev_dir / "splash.png", prev_dir / "splash.gif")
    del frames

    crop_box = (580, 180, 1340, 900)
    frames = splash_sequence(base, throbber_parts, end_parts, throb_pos, anim_pos, crop_box)
    save_animation(frames, durations, prev_dir / "splash-crop.png", prev_dir / "splash-crop.gif")
    del frames

    dialog = build_dialog(W, H, watermark_logical, box_logical, entry_logical,
                          lock_logical, bullet_logical, font)
    save_png(dialog, prev_dir / "dialog.png")

    dialog_caps = build_dialog(W, H, watermark_logical, box_logical, entry_logical,
                               lock_logical, bullet_logical, font, capslock_logical)
    save_png(dialog_caps, prev_dir / "dialog-capslock.png")

    sheet = build_frames_sheet(throbber_logical, end_logical)
    save_png(sheet, prev_dir / "frames.png")
    print(f"gen-plymouth: previews in {prev_dir}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description="Render the case-os Plymouth boot theme")
    ap.add_argument("out_dir", type=Path, help="directory for the generated theme")
    ap.add_argument("--preview", type=Path, help="also write review previews here")
    ap.add_argument("--font", type=Path, help="font file for the preview prompt text")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent,
                    help="repository or build context root")
    args = ap.parse_args()

    for cw, ch in (LOGO_CANVAS, THROBBER_CANVAS):
        assert cw % 2 == 0 and ch % 2 == 0, "gen-plymouth: canvas dimensions must be even"
        assert (cw // 2 + ch // 2) % 2 == 0, \
            "gen-plymouth: canvas half-width plus half-height must be even"

    colors = load_palette(args.root)
    logo, ramp = rasterise_logo(args.root)
    ramp_rgba = [rgba(h) for h in ramp]
    ramp_index = {rgb(h): i for i, h in enumerate(ramp)}

    logo_pixels = []
    for y in range(LOGO):
        for x in range(LOGO):
            r, g, b, a = logo.getpixel((x, y))
            if a == 255:
                logo_pixels.append((x, y, ramp_index[(r, g, b)]))

    watermark = new_rgba(*LOGO_CANVAS)
    watermark.paste(logo, (0, 0))
    throbber = build_throbber(ramp_rgba)
    end_frames = build_end_frames(ramp_rgba, logo_pixels)

    box = rounded_rect(200, 42, 7, rgba(colors["bg_dark"], 194),
                       rgba(colors["border"]), 1)
    entry = rounded_rect(150, 20, 4, rgba(colors["bg"], 235),
                         rgba(colors["accent"]), 1)

    lock_colours = {
        "#": ramp[5],
        "B": ramp[3],
        "H": ramp[4],
        "K": ramp[0],
        "D": ramp[2],
    }
    lock = new_rgba(18, 20)
    lock.paste(render_sprite(LOCK_SPRITE, lock_colours), (2, 4))

    bullet = new_rgba(7, 7)
    bullet_colour = rgba(colors["bright_white"])
    for y in range(2, 5):
        for x in range(2, 5):
            bullet.putpixel((x, y), bullet_colour)

    capslock = render_sprite(CAPSLOCK_SPRITE, {"Y": colors["yellow"]})

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    watermark_logical = upscale(watermark)
    save_png(watermark_logical, out / "watermark.png")
    print("gen-plymouth: watermark.png", file=sys.stderr)

    throbber_logical = []
    for idx, frame in enumerate(throbber, 1):
        logical = upscale(frame)
        throbber_logical.append(logical)
        save_png(logical, out / f"throbber-{idx:04d}.png")
    print(f"gen-plymouth: {len(throbber_logical)} throbber frames", file=sys.stderr)

    end_logical = []
    for idx, frame in enumerate(end_frames, 1):
        logical = upscale(frame)
        end_logical.append(logical)
        save_png(logical, out / f"animation-{idx:04d}.png")
    print(f"gen-plymouth: {len(end_logical)} end frames", file=sys.stderr)

    box_logical = upscale(box)
    entry_logical = upscale(entry)
    lock_logical = upscale(lock)
    bullet_logical = upscale(bullet)
    capslock_logical = upscale(capslock)
    for name, img in (
        ("box.png", box_logical),
        ("entry.png", entry_logical),
        ("lock.png", lock_logical),
        ("bullet.png", bullet_logical),
        ("capslock.png", capslock_logical),
    ):
        save_png(img, out / name)
    print("gen-plymouth: 5 dialog images", file=sys.stderr)

    plymouth = render_plymouth(ramp)
    (out / "case-os.plymouth").write_bytes(plymouth.encode("utf-8"))
    print("gen-plymouth: case-os.plymouth", file=sys.stderr)

    if args.preview is not None:
        write_previews(args.preview, args.font, ramp, colors, logo, watermark_logical,
                       throbber_logical, end_logical, box_logical, entry_logical,
                       lock_logical, bullet_logical, capslock_logical)


if __name__ == "__main__":
    main()
