#!/usr/bin/env python3
"""
Cut out, centre and size-normalise 360-degree turntable frames, with a ground shadow.

What it does for every frame:
  1. Removes the background (skipped if the image already has transparency).
  2. Measures the bike's outline.
  3. Scales every frame so the bike has the SAME HEIGHT (fixes zoomed in/out shots).
  4. Places the bike on the same ground line, centred horizontally.
  5. Adds a shadow under the bike (see --shadow).
  6. Saves square, transparent, sequentially numbered frames (bike_001.webp, ...).

Install once:   pip install pillow numpy "rembg[cpu]"
Run:            python normalize_frames.py  path/to/originals  path/to/output

Shadow modes:
  contact (default) a shadow that follows both tyres, with a dark patch under each one, so
         neither wheel looks like it hangs in the air even when perspective makes one
         wheel sit higher in the frame than the other.
  soft   a soft flat shadow under the lowest point of the bike.
  real   the real shadow from your photo, kept as a semi-transparent layer.
         Works best when your floor/backdrop was plain and light.
  none   no shadow.
"""
import argparse
import glob
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src", help="folder with the original frames")
    p.add_argument("dst", help="folder for the processed frames (created if missing)")
    p.add_argument("--glob", default="*.png", help="which files to read (default: *.png)")
    p.add_argument("--size", type=int, default=1600, help="output square size in px (default 1600)")
    p.add_argument("--margin", type=float, default=0.06, help="empty margin around the bike, as a fraction (default 0.06)")
    p.add_argument("--format", choices=["webp", "png"], default="webp", help="output format (default webp)")
    p.add_argument("--prefix", default="bike_", help="output file name prefix (default bike_)")
    p.add_argument("--model", default="isnet-general-use", help="rembg model (default isnet-general-use; u2net is the alternative)")
    p.add_argument("--keep-bg", action="store_true", help="do not remove backgrounds (use if they are already transparent)")
    p.add_argument("--shadow", choices=["contact", "soft", "real", "none"], default="contact",
                   help="shadow under the bike (default contact: follows each tyre)")
    p.add_argument("--shadow-strength", type=float, default=1.0, help="shadow darkness multiplier (default 1.0; try 0.6 or 1.4)")
    p.add_argument("--shadow-lift", type=float, default=0.0,
                   help="move the soft shadow up (positive) or down (negative), as a fraction of the bike height. Try 0.02 to 0.05")
    p.add_argument("--height-mode", choices=["equal", "smooth"], default="equal",
                   help="equal: every bike gets the same height. smooth: keep the natural size change between views, remove only sudden zoom jumps")
    p.add_argument("--smooth-window", type=int, default=7, help="neighbouring frames used by --height-mode smooth (default 7)")
    p.add_argument("--level", action="store_true",
                   help="straighten each frame so both tyres touch the same ground line (reduces the 'front/rear wheel lifted' look caused by perspective)")
    p.add_argument("--level-strength", type=float, default=1.0,
                   help="how much of the measured tilt to remove with --level: 1.0 = fully level, 0.6 = gentler (default 1.0)")
    p.add_argument("--report", action="store_true", help="print a measurement table for every frame")
    return p.parse_args()


def get_session(args):
    if args.keep_bg:
        return None
    try:
        from rembg import new_session
    except ImportError:
        sys.exit('rembg is not installed. Run:  pip install "rembg[cpu]"   (or use --keep-bg if frames are already transparent)')
    return new_session(args.model)


def cut_out(img, session):
    alpha = np.asarray(img.getchannel("A"))
    if alpha.min() < 250:          # already has transparent pixels
        return img
    if session is None:
        print("  warning: image is opaque and background removal is off; framing will be wrong", file=sys.stderr)
        return img
    from rembg import remove
    return remove(img, session=session).convert("RGBA")


def measure(img):
    """Return crop box and horizontal centre of the bike, ignoring tiny specks."""
    mask = np.asarray(img.getchannel("A")) > 128          # solid pixels only: faint ghosts/reflections are ignored
    cols = np.where(mask.sum(axis=0) >= 3)[0]
    rows = np.where(mask.sum(axis=1) >= 3)[0]
    if len(cols) == 0 or len(rows) == 0:
        return None
    min_row = max(3, int(0.004 * (cols[-1] - cols[0])))   # a row needs a few real pixels to count as part of the bike
    rows = np.where(mask.sum(axis=1) >= min_row)[0]
    x0, x1 = int(cols[0]), int(cols[-1]) + 1
    y0, y1 = int(rows[0]), int(rows[-1]) + 1
    cx = float(np.where(mask[y0:y1, x0:x1])[1].mean())   # centre of mass, relative to the crop
    return (x0, y0, x1, y1), cx


def circ_median(v, k):
    """Median of each value and its neighbours, wrapping around (the bike turns a full circle)."""
    r = min(max(k, 1) // 2, len(v) - 1)
    if r == 0:
        return np.array(v, float)
    p = np.concatenate([v[-r:], v, v[:r]])
    return np.array([np.median(p[i:i + 2 * r + 1]) for i in range(len(v))])


def contact_angle(layer):
    """Tilt in degrees of the line joining the two tyre contact points (None for end-on views)."""
    mask = np.asarray(layer.getchannel("A")) > 128
    h, w = mask.shape
    if w / h < 1.15:
        return None
    k = int(0.35 * w)
    pts = []
    for off in (0, w - k):
        sub = mask[:, off:off + k]
        rows = np.where(sub.sum(axis=1) >= 3)[0]
        yb = int(rows[-1])                                          # lowest solid row on this side
        xs = np.where(sub[max(0, yb - 3):yb + 1].any(axis=0))[0]    # where it touches the ground
        pts.append((off + float(xs.mean()), float(yb)))
    (xl, yl), (xr, yr) = pts
    return float(np.degrees(np.arctan2(yr - yl, xr - xl)))


def level_items(items, show, strength=1.0):
    n = len(items)
    raw = [contact_angle(it["layer"]) for it in items]
    ok = np.array([a is not None for a in raw])
    if ok.sum() < 3:
        print("  levelling skipped: not enough side-on frames to measure the tilt", file=sys.stderr)
        return
    idx = np.arange(n)
    ang = np.interp(idx, idx[ok], np.array([a for a in raw if a is not None]), period=n)   # end-on frames use their neighbours
    ang = np.clip(circ_median(ang, 3), -12, 12) * strength
    for it, a in zip(items, ang):
        layer = it["layer"].convert("RGBa").rotate(float(a), resample=Image.BICUBIC, expand=True).convert("RGBA")
        m = measure(layer)
        if m is None:
            continue
        box, cx = m
        it["layer"], it["bx"], it["cx"] = layer.crop(box), 0, cx
        it["bw"], it["bh"] = box[2] - box[0], box[3] - box[1]
    print(f"\nLevelling: frames rotated by up to {np.abs(ang).max():.1f} degrees")
    if show:
        print("  angles: " + " ".join(f"{a:+.1f}" for a in ang))


def print_report(items, full):
    hs = np.array([it["bh"] for it in items], float)
    asp = np.array([it["bw"] / it["bh"] for it in items], float)
    med = float(np.median(hs))
    n = len(items)
    rows, flagged = [], []
    for i, it in enumerate(items):
        nb = (asp[i - 1] + asp[(i + 1) % n]) / 2
        off_h = hs[i] / med - 1                     # zoom difference (handled by the script)
        off_a = asp[i] / nb - 1                     # shape jump compared with neighbours (bad cut-out?)
        bad = abs(off_a) > 0.15
        rows.append(f"{i + 1:>3}  {it['name']:<18} {int(hs[i]):>6}px {off_h:+7.0%} {asp[i]:>7.2f} {off_a:+8.0%}{'  <-- check' if bad else ''}")
        if bad:
            flagged.append(it["name"])
    if full:
        print("\n  #  file                 height  vs.med  w/h   vs.neighbours")
        print("\n".join(rows))
    if flagged:
        print("\nFrames whose outline jumps compared with their neighbours (check the cut-out):")
        print("  " + ", ".join(flagged))
    print()


def real_shadow(orig_rgb, bike_alpha, box, strength):
    """Rebuild the floor shadow from the original photo.
    Returns (crop box, shadow-opacity image for that box)."""
    W, H = orig_rgb.size
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    ex0, ex1 = max(0, x0 - int(0.35 * w)), min(W, x1 + int(0.35 * w))
    ey1 = min(H, y1 + int(0.40 * h))
    lum = np.asarray(orig_rgb.convert("L"), dtype=np.float32)
    outside = bike_alpha <= 24
    ref = float(np.percentile(lum[outside], 90)) if outside.any() else 255.0   # brightness of the empty backdrop
    ext = (ex0, y0, ex1, ey1)
    lum = lum[y0:ey1, ex0:ex1]
    outside = outside[y0:ey1, ex0:ex1]
    dark = np.clip((ref - lum) / max(ref, 1.0), 0, 1)       # how much darker than the backdrop
    dark[dark < 0.05] = 0                                   # ignore noise and faint vignetting
    dark[~outside] = 0                                      # the bike itself is not shadow
    zone = np.zeros_like(dark)
    zone[max(0, (y1 - int(0.30 * h)) - y0):, :] = 1         # only the floor area around the wheels
    zone = np.asarray(Image.fromarray((zone * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(1.0, 0.04 * h))), dtype=np.float32) / 255
    sh = np.clip(dark * zone * strength, 0, 1)
    sh = Image.fromarray((sh * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(1.0, 0.008 * w)))
    return ext, sh


def contact_points(layer):
    """The two tyre contact points ((xl, yl), (xr, yr)) in layer pixels, left to right.
    One point is searched in each half of the bike. If a half has nothing low enough to be a
    tyre (end-on views), that point is taken from the other half, so the two points coincide."""
    mask = np.asarray(layer.getchannel("A")) > 128
    h, w = mask.shape
    has = mask.any(axis=0)
    yb = np.where(has, h - 1 - np.argmax(mask[::-1], axis=0), -1)       # lowest solid pixel in every column
    cands = []
    for lo, hi in ((0, w // 2), (w // 2, w)):
        seg = yb[lo:hi]
        y = int(seg.max())
        x = lo + float(np.where(seg >= y - 1)[0].mean())
        cands.append((x, float(y)))
    low = max(c[1] for c in cands)
    pts = [c if c[1] >= low - 0.22 * h else max(cands, key=lambda q: q[1]) for c in cands]
    return pts[0], pts[1]


def contact_shadow(size, p1, p2, bike_h, strength):
    """Soft shadow along the line between the tyres, plus a darker patch under each tyre."""
    (x1, y1), (x2, y2) = p1, p2
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    ang = math.atan2(y2 - y1, x2 - x1)
    a = max(math.hypot(x2 - x1, y2 - y1) * 0.62, bike_h * 0.07)
    b = bike_h * 0.055
    my = my + 0.35 * b                                     # let more of the shadow show below the tyres
    xx = np.arange(size, dtype=np.float32)[None, :]
    yy = np.arange(size, dtype=np.float32)[:, None]
    u = (xx - mx) * math.cos(ang) + (yy - my) * math.sin(ang)
    v = -(xx - mx) * math.sin(ang) + (yy - my) * math.cos(ang)
    alpha = 0.50 * np.exp(-1.7 * ((u / a) ** 2 + (v / b) ** 2))
    sx, sy = bike_h * 0.08, bike_h * 0.02
    for px, py in (p1, p2):
        alpha = alpha + 0.50 * np.exp(-0.5 * (((xx - px) / sx) ** 2 + ((yy - (py + 0.2 * sy)) / sy) ** 2))
    alpha = np.clip(alpha * strength, 0, 0.85)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.putalpha(Image.fromarray((alpha * 255).astype(np.uint8), "L"))
    return layer


def soft_shadow(size, cx, ground_y, width, bike_h, strength, lift=0.0):
    """A soft elliptical contact shadow under the bike."""
    ground_y = ground_y - lift * bike_h
    rx = max(width * 0.46, bike_h * 0.03)
    ry = bike_h * 0.035
    sh = Image.new("L", (size, size), 0)
    ImageDraw.Draw(sh).ellipse([cx - rx, ground_y - ry * 1.2, cx + rx, ground_y + ry * 0.8],
                               fill=int(255 * min(1.0, 0.45 * strength)))
    sh = sh.filter(ImageFilter.GaussianBlur(bike_h * 0.018))
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.putalpha(sh)
    return layer


def main():
    args = parse_args()
    files = sorted(glob.glob(os.path.join(args.src, args.glob)), key=lambda f: os.path.basename(f).lower())
    if len(files) < 2:
        sys.exit(f"Found {len(files)} files matching {args.glob} in {args.src}")
    os.makedirs(args.dst, exist_ok=True)
    session = get_session(args)

    # Pass 1: cut out, measure, and keep the bike (plus its real shadow if asked)
    items = []
    for i, f in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {os.path.basename(f)}")
        orig = ImageOps.exif_transpose(Image.open(f)).convert("RGBA")
        img = cut_out(orig, session)
        m = measure(img)
        if m is None:
            print("  skipped: no bike found in this frame", file=sys.stderr)
            continue
        box, cx = m
        x0, y0, x1, y1 = box
        layer, bx = img.crop(box), 0
        if args.shadow == "real":
            if img is orig:
                print("  note: no background was removed here, so the real shadow cannot be separated", file=sys.stderr)
            else:
                ext, sh = real_shadow(orig.convert("RGB"), np.asarray(img.getchannel("A")), box, args.shadow_strength)
                shadow = Image.new("RGBA", sh.size, (0, 0, 0, 0))
                shadow.putalpha(sh)
                layer = Image.alpha_composite(shadow, img.crop(ext))
                bx = x0 - ext[0]
        items.append(dict(name=os.path.basename(f), layer=layer, bx=bx, bw=x1 - x0, bh=y1 - y0, cx=cx))

    print_report(items, args.report)
    if args.level:
        if args.shadow == "real":
            print("--level cannot be combined with --shadow real; levelling skipped", file=sys.stderr)
        else:
            level_items(items, args.report, args.level_strength)

    # Pass 2: consistent bike size, same ground line, centred
    S = args.size
    inner = S * (1 - 2 * args.margin)
    hs = np.array([it["bh"] for it in items], float)
    ref = np.ones(len(items)) if args.height_mode == "equal" else circ_median(hs, args.smooth_window)
    K = min(inner / ref.max(), min(inner * it["bh"] / (it["bw"] * r) for it, r in zip(items, ref)))
    targets = [max(1, int(round(K * r))) for r in ref]   # tall enough, while the widest view still fits
    ground_y = (S + max(targets)) // 2
    out_names = []
    thumbs = []
    for n, it in enumerate(items, 1):
        target_h = targets[n - 1]
        y = ground_y - target_h
        s = target_h / it["bh"]
        layer = it["layer"]
        new = layer.resize((max(1, int(round(layer.width * s))), max(1, int(round(layer.height * s)))), Image.LANCZOS)
        x = int(round(S / 2 - (it["bx"] + it["cx"]) * s))
        canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        if args.shadow == "contact":
            (lx1, ly1), (lx2, ly2) = contact_points(it["layer"])
            p1 = (x + (it["bx"] + lx1) * s, y + ly1 * s)
            p2 = (x + (it["bx"] + lx2) * s, y + ly2 * s)
            canvas = Image.alpha_composite(canvas, contact_shadow(S, p1, p2, target_h, args.shadow_strength))
        elif args.shadow == "soft":
            centre_x = x + (it["bx"] + it["bw"] / 2) * s
            canvas = Image.alpha_composite(canvas, soft_shadow(S, centre_x, y + target_h, it["bw"] * s, target_h, args.shadow_strength, args.shadow_lift))
        bike = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        bike.paste(new, (x, y))
        canvas = Image.alpha_composite(canvas, bike)
        thumbs.append(canvas.resize((300, 300), Image.LANCZOS))
        out = f"{args.prefix}{n:03d}.{args.format}"
        if args.format == "webp":
            canvas.save(os.path.join(args.dst, out), "WEBP", quality=90, method=6)
        else:
            canvas.save(os.path.join(args.dst, out), optimize=True)
        out_names.append(out)

    # One picture of all frames with guide lines, for checking alignment at a glance
    cols = 6
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 300, rows * 300), "white")
    gy = int(round(ground_y / S * 300))
    for k, t in enumerate(thumbs):
        tile = Image.new("RGBA", (300, 300), (255, 255, 255, 255))
        tile.alpha_composite(t)
        d = ImageDraw.Draw(tile)
        d.line([(150, 0), (150, 300)], fill=(255, 90, 90, 255), width=1)   # centre line
        d.line([(0, gy), (300, gy)], fill=(255, 90, 90, 255), width=1)      # ground line
        d.text((6, 6), str(k + 1), fill=(0, 0, 0, 255))
        sheet.paste(tile.convert("RGB"), ((k % cols) * 300, (k // cols) * 300))
    sheet.save(os.path.join(args.dst, "_contact_sheet.png"))

    print(f"\nDone: {len(out_names)} frames written to {args.dst}")
    print("A picture of all frames with guide lines was saved as _contact_sheet.png\n")
    print("Viewer settings (pattern method):")
    print(f'  pattern: "{args.prefix}{{n}}.{args.format}", count: {len(out_names)}, start: 1, pad: 3\n')


if __name__ == "__main__":
    main()