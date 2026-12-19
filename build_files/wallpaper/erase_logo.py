# Remove the wave logo from the native 640x360 background (already without lettering) for the
# desktop wallpaper.  uv run --with pillow --with numpy erase_logo.py IN OUT [x0,x1,y0,y1]
# a region-aware Laplace fill of the dither density field, re-dithered with the image's own
# 4x4 Bayer phase; the two plane-edge lines are copied along their own slope.
import sys
import numpy as np
from PIL import Image
src = Image.open(sys.argv[1]).convert("RGB"); a = np.array(src)
H, W, _ = a.shape
RAMP = np.array([(8,11,16),(16,28,39),(23,50,74),(34,84,121)])
B = np.array([[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]])
x0, x1, y0, y1 = [int(t) for t in sys.argv[3].split(",")] if len(sys.argv) > 3 else (236, 414, 34, 210)
yy, xx = np.mgrid[0:H, 0:W]
e1 = 381 - yy/2; e2 = 476.7 - yy/3
region = np.where(xx < e1, 0, np.where(xx < e2, 1, 2))
online = (np.abs(xx - e1) < 1.2) | (np.abs(xx - e2) < 1.2)
lvl = np.full((H, W), np.nan)
for i, c in enumerate(RAMP):
    lvl[(a == c).all(-1)] = i
# continuous value outside: 4x4 window mean of ramp levels within the same region
known = ~np.isnan(lvl) & ~online
val = np.zeros((H, W)); cnt = np.zeros((H, W))
for dy in range(-2, 2):
    for dx in range(-2, 2):
        sh_l = np.roll(np.roll(np.where(known, lvl, 0), dy, 0), dx, 1)
        sh_k = np.roll(np.roll(known, dy, 0), dx, 1)
        sh_r = np.roll(np.roll(region, dy, 0), dx, 1)
        ok = sh_k & (sh_r == region)
        val += np.where(ok, sh_l, 0); cnt += ok
v = np.where(cnt >= 14, val / np.maximum(cnt, 1), np.nan)
inside = np.zeros((H, W), bool); inside[y0:y1+1, x0:x1+1] = True
v[inside] = np.nan
free = np.isnan(v)
for r in range(3):
    ring = (region == r) & ~free & (np.abs(yy - (y0+y1)/2) < (y1-y0)/2 + 12) & (np.abs(xx - (x0+x1)/2) < (x1-x0)/2 + 12)
    v[(region == r) & free] = v[ring].mean() if ring.any() else 1.0
# Jacobi iterations, neighbours only from the same region
nb = [(-1,0),(1,0),(0,-1),(0,1)]
same = [np.roll(np.roll(region, dy, 0), dx, 1) == region for dy, dx in nb]
for _ in range(6000):
    acc = np.zeros_like(v); n = np.zeros_like(v)
    for (dy, dx), sm in zip(nb, same):
        acc += np.where(sm, np.roll(np.roll(v, dy, 0), dx, 1), 0); n += sm
    nv = acc / np.maximum(n, 1)
    v = np.where(free & ~online, nv, v)
out = a.copy()
ys, xs = np.nonzero(inside | (free & (np.abs(yy - (y0+y1)/2) < (y1-y0)/2 + 6) & (np.abs(xx - (x0+x1)/2) < (x1-x0)/2 + 6)))
for y, x in zip(ys, xs):
    if online[y, x]:
        d = (-24, 48) if abs(x - e1[y, x]) < 1.2 else (-16, 48)
        k = 1
        while y + d[1]*k <= y1: k += 1
        out[y, x] = a[y + d[1]*k, x + d[0]*k]
        continue
    t = v[y, x]; base = int(np.floor(t)); fr = t - base
    lv = min(3, max(0, base + (1 if fr > (B[y % 4, x % 4] + 0.5)/16 else 0)))
    out[y, x] = RAMP[lv]
Image.fromarray(out.astype(np.uint8)).save(sys.argv[2])
