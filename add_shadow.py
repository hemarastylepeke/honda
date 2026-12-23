#!/usr/bin/env python3
"""
Add a ground shadow to frames that are ALREADY transparent.
Same canvas, same bike position, same file names. Keep cutout_shadow.py in the same folder.

    python add_shadow.py  path/to/frames  path/to/output  --strength 1.0
"""
import argparse, glob, os, re
import numpy as np
from PIL import Image
from cutout_shadow import measure, contact_points, contact_shadow

p = argparse.ArgumentParser()
p.add_argument("src"); p.add_argument("dst")
p.add_argument("--glob", default="bike_*.webp")
p.add_argument("--strength", type=float, default=1.0)
a = p.parse_args()
if os.path.abspath(a.src) == os.path.abspath(a.dst):
    raise SystemExit("Use a different output folder, so your originals are not overwritten.")
os.makedirs(a.dst, exist_ok=True)

for f in sorted(glob.glob(os.path.join(a.src, a.glob))):
    px = np.array(Image.open(f).convert("RGBA"))
    px[px[:, :, 3] <= 8, 3] = 0                      # drop near-invisible haze
    box = measure(Image.fromarray(px))
    if box is None:
        print("no bike found:", f); continue
    x0, y0, x1, y1 = box
    # erase leftover background outside the bike's box
    keep = np.zeros(px.shape[:2], bool)
    keep[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6] = True
    px[~keep, 3] = 0
    bike = Image.fromarray(px)
    (lx, ly), (rx, ry) = contact_points(bike.crop(box))
    W, H = bike.size
    shadow = contact_shadow(W, H, (x0 + lx, y0 + ly), (x0 + rx, y0 + ry), y1 - y0, a.strength)
    Image.alpha_composite(shadow, bike).save(os.path.join(a.dst, os.path.basename(f)), "WEBP", quality=90, method=4)
    print("done:", os.path.basename(f))
