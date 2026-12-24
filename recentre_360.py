#!/usr/bin/env python3
"""
Keep the bike over the turntable centre. Run on UNSHADOWED transparent frames, then add shadows.
    python recentre_360.py output centred
    python shadow_360.py centred final_output
Needs: pip install pillow numpy scipy. Frame 1 = front view, evenly spaced.
"""
import argparse, glob, os, re
import numpy as np
from PIL import Image
from scipy.optimize import least_squares

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("dst")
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
rf, rr, pf, pr = p[4:]
M = [model(p, 0), model(p, 1)]
front = np.array([rf * np.sin(th + pf), rf * np.cos(th + pf)])
rear = np.array([rr * np.sin(th + pr + np.pi), rr * np.cos(th + pr + np.pi)])
X, Q = (front + rear) / 2                     # bike centre on the floor, per angle
Z = 1 - Q
mx, my = cx - F * X / Z, yh + c / Z           # where that centre appears on screen
err = np.zeros((N, 2)); cnt = np.zeros(N)
for i, w, x, y in obs:                        # small leftover bumps in single frames
    err[i] += (x - M[w][0][i], y - M[w][1][i]); cnt[i] += 1
err /= np.maximum(cnt, 1)[:, None]

for i in range(N):
    k = Z[i]                                  # farther than the axis -> enlarge, nearer -> shrink
    ox, oy = mx[i] + err[i, 0], my[i] + err[i, 1]
    tx, ty = W / 2, yh + c
    im = Image.fromarray(load(i)).convert("RGBa")
    out = im.transform((W, H), Image.AFFINE, (1/k, 0, ox - tx/k, 0, 1/k, oy - ty/k), Image.BICUBIC).convert("RGBA")
    al = np.array(out)[:, :, 3]
    if al[0].max() > 128 or al[-1].max() > 128 or al[:, 0].max() > 128 or al[:, -1].max() > 128:
        print("warning: bike touches the edge in frame", i + 1)
    out.save(os.path.join(a.dst, f"bike_{i+1}.webp"), "WEBP", lossless=True)
    print(f"frame {i+1}: moved {tx-ox:+.0f}px, {ty-oy:+.0f}px, size {100*k:.1f}%")
