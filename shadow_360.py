#!/usr/bin/env python3
"""
Floor shadow for a turntable spin. Fits ONE floor and both tyre paths across all frames,
so the shadow turns with the bike. Needs: pip install pillow numpy scipy
    python shadow_360.py  output  final_output  --strength 1.0
Assumes transparent frames, evenly spaced, same size, frame 1 = front view.
"""
import argparse, glob, os, re
import numpy as np
from PIL import Image
from scipy.optimize import least_squares

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("dst")
ap.add_argument("--strength", type=float, default=1.0)
a = ap.parse_args()
if os.path.abspath(a.src) == os.path.abspath(a.dst):
    raise SystemExit("Use a different output folder.")
os.makedirs(a.dst, exist_ok=True)

files = {int(re.findall(r"\d+", os.path.basename(f))[-1]): f for f in glob.glob(os.path.join(a.src, "*.webp"))}
N = len(files)
if sorted(files) != list(range(1, N + 1)):
    raise SystemExit(f"Frame numbers must run 1..{N} without gaps or duplicates.")

def load(i):
    px = np.array(Image.open(files[i + 1]).convert("RGBA"))
    px[px[:, :, 3] <= 8, 3] = 0
    return px

prof = []                                     # lowest solid pixel in every column
for i in range(N):
    m = load(i)[:, :, 3] > 128
    prof.append(np.where(m.any(0), m.shape[0] - 1 - np.argmax(m[::-1], 0), -1))
H, W = m.shape
th = np.arange(N) * 2 * np.pi / N

def model(p, w):
    """Screen path of the front (w=0) or rear (w=1) tyre contact."""
    cx, yh, c, F, rf, rr, pf, pr = p
    r, ph = (rf, pf) if w == 0 else (rr, pr + np.pi)
    z = 1 - r * np.cos(th + ph)
    return cx - F * r * np.sin(th + ph) / z, yh + c / z

def near(p, x, half):
    lo, hi = max(0, int(x - half)), min(len(p), int(x + half))
    s = p[lo:hi]
    if len(s) == 0 or s.max() < 0:
        return x, -1
    return lo + np.where(s >= s.max() - 1)[0].mean(), s.max()

s = W / 1920
bounds = ([800*s, 0, 50*s, 500*s, .02, .02, -.6, -.6], [1120*s, 900*s, 900*s, 6000*s, .6, .6, .6, .6])

def res(p, obs):
    M = [model(p, 0), model(p, 1)]
    return np.array([v for i, w, x, y in obs for v in (M[w][0][i] - x, (M[w][1][i] - y) * 2)])

# first guess: the lowest point is the nearer tyre (front in the front half of the turn)
obs = []
for i in range(N):
    x, y = near(prof[i], np.argmax(prof[i]), 8)
    obs.append((i, 0 if np.cos(th[i]) > 0 else 1, x, y))
p = least_squares(res, [960*s, 500*s, 400*s, 1500*s, .2, .2, 0, 0], bounds=bounds, args=(obs,), loss="soft_l1", f_scale=15*s).x
for tol in (70, 45, 30, 25, 22, 20):
    M = [model(p, 0), model(p, 1)]
    obs = []
    for i in range(N):
        for w in (0, 1):
            x, y = near(prof[i], M[w][0][i], 45*s)
            if y > 0 and abs(y - M[w][1][i]) < tol*s:
                obs.append((i, w, x, y))
    p = least_squares(res, p, bounds=bounds, args=(obs,), loss="soft_l1", f_scale=10*s).x
err = np.median(np.abs(res(p, obs)[1::2])) / 2
print(f"tyre points matched: {len(obs)}/{2*N}, typical height error {err:.1f}px")

cx, yh, c, F = p[:4]
M = [model(p, 0), model(p, 1)]
seen = {(i, w): (x, y) for i, w, x, y in obs}
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
Z = c / np.maximum(yy - yh, 1)                # every pixel mapped onto the floor
X, Q = (cx - xx) * Z / F, 1 - Z

def floor(x, y):
    z = c / (y - yh)
    return np.array([(cx - x) * z / F, 1 - z])

for i in range(N):
    pts = []
    for w in (0, 1):
        x, y = M[w][0][i], M[w][1][i]
        if (i, w) in seen and abs(seen[i, w][1] - y) < 10*s:
            x, y = seen[i, w]                 # snap to the real tyre when it agrees
        pts.append(floor(x, y))
    f, r = pts
    mid, axis = (f + r) / 2, f - r
    L = np.linalg.norm(axis); ux, uq = axis / L

    def blob(centre, along, across, power=1):
        dx, dq = X - centre[0], Q - centre[1]
        u, v = dx * ux + dq * uq, -dx * uq + dq * ux
        return np.exp(-(((u / along) ** 2 + (v / across) ** 2) ** power))

    al = 0.34 * blob(mid, 0.62 * L, 0.19 * L, 2)              # under the whole bike
    for q in (f, r):                                          # under each tyre
        al = 1 - (1 - al) * (1 - 0.35 * blob(q, 0.15 * L, 0.09 * L)) * (1 - 0.6 * blob(q, 0.07 * L, 0.035 * L))
    al = np.where(yy > yh + 1, np.clip(al * a.strength, 0, 0.85), 0)

    shadow = np.zeros((H, W, 4), np.uint8)
    shadow[:, :, 3] = (al * 255).astype(np.uint8)
    px = load(i)
    ys, xs = np.where(px[:, :, 3] > 128)                      # erase leftovers outside the bike
    keep = np.zeros((H, W), bool)
    keep[max(0, ys.min()-6):ys.max()+6, max(0, xs.min()-6):xs.max()+6] = True
    px[~keep, 3] = 0
    Image.alpha_composite(Image.fromarray(shadow), Image.fromarray(px)).save(
        os.path.join(a.dst, f"bike_{i+1}.webp"), "WEBP", quality=88, method=4)
print(f"{N} frames written to {a.dst}")
