# Remove the old "case-os" lettering from the native 640x360 v3 wallpaper: rebuild the
# background under it from the surrounding Bayer-dithered density field, copying the two
# plane-edge lines along their own slope.  uv run --with pillow erase.py SRC OUT
import os, sys
from PIL import Image
src = Image.open(sys.argv[1]).convert("RGB"); s = src.load(); W, H = src.size
RAMP = [(8,11,16),(16,28,39),(23,50,74),(34,84,121)]
LV = {c:i for i,c in enumerate(RAMP)}
B = [[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]]
e1 = lambda y: 381 - y/2; e2 = lambda y: 476.7 - y/3
x0,x1,y0,y1 = 208,434,222,270
def lv(x,y): return LV.get(s[x,y])
def vest(x,y):  # continuous value from 4x4 window mean
    vals=[lv(i,j) for i in range(x-2,x+2) for j in range(y-2,y+2) if lv(i,j) is not None]
    return sum(vals)/len(vals) if vals else None
def dith(v,x,y,ox,oy,T):
    m = B[(y+oy)%4][(x+ox)%4] if not T else B[(x+ox)%4][(y+oy)%4]
    base=int(v); fr=v-base
    return min(3, base + (1 if fr > (m+0.5)/16 else 0))
# fit phase on a clean block above the rect
best=None
for T in (0,1):
  for ox in range(4):
    for oy in range(4):
      ok=0;n=0
      for y in range(190,220):
        for x in range(200,440):
          if abs(x-e1(y))<3 or abs(x-e2(y))<3 or lv(x,y) is None: continue
          v=vest(x,y)
          if v is None: continue
          n+=1; ok += dith(v,x,y,ox,oy,T)==lv(x,y)
      if best is None or ok/n>best[0]: best=(ok/n,ox,oy,T)
print("phase fit", best, file=sys.stderr)
_,ox,oy,T = best
out = src.copy(); o = out.load()
K = 0.42
ya, yb = y0-3, y1+3
for y in range(y0,y1+1):
  t=(y-ya)/(yb-ya)
  for x in range(x0,x1+1):
    near1=abs(x-e1(y))<3.5; near2=abs(x-e2(y))<3.5
    if near1 or near2:
      d=(-24,48) if near1 else (-16,48); o[x,y]=s[x+d[0],y+d[1]]; continue
    k = 0.5 if x < e1(y) else (1/3 if x > e2(y) else K)
    xa = round(x + (y-ya)*k); xb = round(x - (yb-y)*k)
    va = vest(xa, ya-2); vb = vest(xb, yb+2)
    if va is None or vb is None: continue
    v = va*(1-t) + vb*t
    o[x,y] = RAMP[dith(v,x,y,ox,oy,T)]
out.save(sys.argv[2])
