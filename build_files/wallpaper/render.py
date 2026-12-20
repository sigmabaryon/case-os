#!/usr/bin/env python3
"""Render the case-os logo wallpapers.

The background is native 640x360 pixel art (bg-640x360.png: the v3 wallpaper with its old
lettering removed by erase.py and the wave logo by erase_logo.py, as the desktop carries no
logo). It is scaled x4 and x6 with nearest neighbour, then "case-os"
is set in IBM Plex Sans SemiBold at the bottom right: two-tone ice (#D3E6F5 over #9BDCF8, split
58% down the letters), a #45ABE8 hyphen and a hard #04060A shadow. Sizes are the design
canvas's, given for a 1280x720 artboard and scaled to the output.

The 1920x1200 (16:10) wallpaper is a 480x300 crop of the native art at exactly x4 nearest
neighbour, from x=160..640, y=60..360 (the bright diagonal beam and the dark lower-right
corner), with the wordmark at the size it has on a 1920-wide canvas (u = 1920 / 1280).

  uv run --with pillow build_files/wallpaper/render.py \
      build_files/wallpaper/bg-640x360.png /usr/share/fonts/.../IBMPlexSans-SemiBold.otf \
      system_files/usr/share/backgrounds/case-os
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

TOP, LOWER, HYPHEN, SHADOW = "#D3E6F5", "#9BDCF8", "#45ABE8", "#04060A"
SIZE, TRACK, INSET, SHADOW_OFFSET, SPLIT = 32, 1, 64, 2, 0.58  # artboard px at 1280 wide
WIDE_CROP = (160, 60, 640, 360)


def draw_wordmark(im: Image.Image, font_path: str, u: float) -> Image.Image:
    W, H = im.size
    font = ImageFont.truetype(font_path, round(SIZE * u))
    track, inset, off = round(TRACK * u), round(INSET * u), round(SHADOW_OFFSET * u)
    glyphs = [(c, False) for c in "case"] + [("-", True)] + [(c, False) for c in "os"]
    widths = [font.getlength(c) for c, _ in glyphs]
    total = sum(widths) + track * (len(glyphs) - 1)
    _, descent = font.getmetrics()
    x, baseline = W - inset - total, H - inset - descent

    letters = Image.new("L", im.size, 0)
    hyphen = Image.new("L", im.size, 0)
    for (c, is_hyphen), w in zip(glyphs, widths):
        ImageDraw.Draw(hyphen if is_hyphen else letters).text(
            (x, baseline), c, font=font, fill=255, anchor="ls")
        x += w + track

    ink = Image.new("L", im.size, 0)
    ink.paste(255, (0, 0), letters)
    ink.paste(255, (0, 0), hyphen)
    shadow = ink.transform(im.size, Image.AFFINE, (1, 0, -off, 0, 1, -off))
    im.paste(SHADOW, (0, 0), shadow)

    top, bottom = letters.getbbox()[1], letters.getbbox()[3]
    split = top + round((bottom - top) * SPLIT)
    fill = Image.new("RGB", im.size, TOP)
    ImageDraw.Draw(fill).rectangle((0, split, W, H), fill=LOWER)
    im.paste(fill, (0, 0), letters)
    im.paste(HYPHEN, (0, 0), hyphen)
    return im


def render(bg: Image.Image, font_path: str, scale: int) -> Image.Image:
    im = bg.resize((640 * scale, 360 * scale), Image.NEAREST)
    return draw_wordmark(im, font_path, scale / 2)


def render_wide(bg: Image.Image, font_path: str) -> Image.Image:
    im = bg.crop(WIDE_CROP).resize((480 * 4, 300 * 4), Image.NEAREST)
    return draw_wordmark(im, font_path, 1920 / 1280)


def main() -> None:
    bg_path, font_path, outdir = sys.argv[1:4]
    bg = Image.open(bg_path).convert("RGB")
    for scale in (4, 6):
        path = f"{outdir}/case-os-{640 * scale}x{360 * scale}.png"
        if os.path.exists(path):
            continue  # leave the committed 16:9 renders byte-identical
        render(bg, font_path, scale).save(path, optimize=True)
    wide_path = f"{outdir}/case-os-1920x1200.png"
    render_wide(bg, font_path).save(wide_path, optimize=True)


if __name__ == "__main__":
    main()
