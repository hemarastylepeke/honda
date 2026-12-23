#!/usr/bin/env python3
"""
Measure each cut-out frame and write www/cutouts/align.json.

For every frame it records, in pixels of that frame:
  gy  ground line (lowest opaque row, lightly smoothed over neighbouring frames)
  cx  horizontal anchor (centre of the opaque mass in the lower 60% of the bike, smoothed)
  h   bike height (top of bike to ground line, smoothed)
The viewer uses these to draw every frame at the same size, on the same ground line,
around the same centre, so the bike no longer bobs or slides while you sweep.

Run:  python align_frames.py www/cutouts --glob "bike_*.webp"
"""
import argparse, glob, json, os
import numpy as np
from PIL import Image

def smooth_circular(v, k=3):
    v = np.asarray(v, float); n = len(v); r = k // 2
    return np.array([np.mean([v[(i + j) % n] for j in range(-r, r + 1)]) for i in range(n)])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder"); ap.add_argument("--glob", default="bike_*.webp")
    ap.add_argument("--smooth", type=int, default=3, help="neighbouring frames to average (odd, 1 = off)")
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.folder, a.glob)))
    gy, cx, h, sizes = [], [], [], []
    for f in files:
        im = Image.open(f).convert("RGBA"); al = np.asarray(im)[:, :, 3]
        ys, xs = np.where(al > 20)
        top, bot = ys.min(), ys.max()
        lo = al[int(top + 0.4 * (bot - top)):bot + 1].astype(float)   # wheels / engine / frame, not mirrors
        cols = lo.sum(axis=0)
        cx.append(float((cols * np.arange(al.shape[1])).sum() / cols.sum()))
        gy.append(float(bot)); h.append(float(bot - top)); sizes.append(im.size)
    gy, cx, h = (smooth_circular(v, a.smooth) for v in (gy, cx, h))
    out = {"frames": [{"file": os.path.basename(f), "w": s[0], "h_img": s[1],
                       "gy": round(float(g), 1), "cx": round(float(c), 1), "h": round(float(hh), 1)}
                      for f, s, g, c, hh in zip(files, sizes, gy, cx, h)]}
    path = os.path.join(a.folder, "align.json")
    json.dump(out, open(path, "w"), separators=(",", ":"))
    print(f"{len(files)} frames -> {path}")
    print("ground y  before smoothing range / after:", f"{min(gy):.0f}-{max(gy):.0f}")

main()
