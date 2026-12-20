#!/usr/bin/env python3
"""
Remove the background from turntable frames and add a ground shadow. Nothing else.

What it does for every frame:
  1. Removes the background (skipped if the image already has transparency).
  2. Finds the bike's two tyre contact points.
  3. Adds a shadow under the bike.
  4. Saves the frame with the SAME canvas, framing and bike position as the original,
     as bike_001.webp, bike_002.webp, ...

What it does NOT do: no scaling to equal bike height, no centring, no levelling,
no cropping. If you want a smaller file size, --width resizes the WHOLE frame by the
same factor for every frame (the bike moves exactly as it did in your photos).

Install once:   pip install pillow numpy "rembg[cpu]"
Run:            python cutout_shadow.py  path/to/frames  path/to/output  --glob "*.png"

Shadow modes:
  contact (default)  follows both tyres, with a darker patch under each one.
  soft               a soft flat shadow under the lowest point of the bike.
  none               no shadow.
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
    p.add_argument("--glob", default="*.png", help='which files to read, in quotes (default: "*.png")')
    p.add_argument("--width", type=int, default=0,
                   help="resize every frame to this width in px, keeping its shape (0 = keep original size). "
                        "Done BEFORE the cut-out, which makes it faster. Never enlarges. Try 2400")
    p.add_argument("--format", choices=["webp", "png"], default="webp", help="output format (default webp)")
    p.add_argument("--quality", type=int, default=90, help="WebP quality 1-100 (default 90)")
    p.add_argument("--prefix", default="bike_", help="output file name prefix (default bike_)")
    p.add_argument("--start", type=int, default=1, help="number of the first output file (default 1; use 0 for 000.webp)")
    p.add_argument("--model", default="isnet-general-use", help="rembg model (default isnet-general-use; u2net is the alternative)")
    p.add_argument("--keep-bg", action="store_true", help="do not remove backgrounds (use if they are already transparent)")
    p.add_argument("--shadow", choices=["contact", "soft", "none"], default="contact", help="shadow under the bike (default contact)")
    p.add_argument("--shadow-strength", type=float, default=1.0, help="shadow darkness multiplier (default 1.0; try 0.6 or 1.4)")
    p.add_argument("--shadow-lift", type=float, default=0.0,
                   help="soft mode only: move the shadow up (positive) or down (negative), as a fraction of bike height")
    p.add_argument("--no-sheet", action="store_true", help="do not write _contact_sheet.png")
    p.add_argument("--report", action="store_true", help="print the measurements for every frame")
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
        print("  warning: image is opaque and background removal is off", file=sys.stderr)
        return img
    from rembg import remove
    return remove(img, session=session).convert("RGBA")


def measure(img):
    """Crop box (x0, y0, x1, y1) of the bike, ignoring tiny specks and faint ghosts."""
    mask = np.asarray(img.getchannel("A")) > 128
    cols = np.where(mask.sum(axis=0) >= 3)[0]
    rows = np.where(mask.sum(axis=1) >= 3)[0]
    if len(cols) == 0 or len(rows) == 0:
        return None
    min_row = max(3, int(0.004 * (cols[-1] - cols[0])))
    rows = np.where(mask.sum(axis=1) >= min_row)[0]
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def contact_points(layer):
    """The two tyre contact points ((xl, yl), (xr, yr)) in layer pixels, left to right.
    If a half of the bike has nothing low enough to be a tyre (end-on views), that point
    is taken from the other half, so the two points coincide."""
    mask = np.asarray(layer.getchannel("A")) > 128
    h, w = mask.shape
    has = mask.any(axis=0)
    yb = np.where(has, h - 1 - np.argmax(mask[::-1], axis=0), -1)      # lowest solid pixel in every column
    cands = []
    for lo, hi in ((0, w // 2), (w // 2, w)):
        seg = yb[lo:hi]
        y = int(seg.max())
        x = lo + float(np.where(seg >= y - 1)[0].mean())
        cands.append((x, float(y)))
    low = max(c[1] for c in cands)
    pts = [c if c[1] >= low - 0.22 * h else max(cands, key=lambda q: q[1]) for c in cands]
    return pts[0], pts[1]


def contact_shadow(W, H, p1, p2, bike_h, strength):
    """Soft shadow along the line between the tyres plus a darker patch under each tyre.
    Only a window around the bike's feet is computed, so large frames stay fast."""
    (x1, y1), (x2, y2) = p1, p2
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    ang = math.atan2(y2 - y1, x2 - x1)
    a = max(math.hypot(x2 - x1, y2 - y1) * 0.62, bike_h * 0.07)
    b = bike_h * 0.055
    my = my + 0.35 * b
    pad = int(a + bike_h * 0.35)
    wx0, wx1 = max(0, int(min(x1, x2) - pad)), min(W, int(max(x1, x2) + pad))
    wy0, wy1 = max(0, int(min(y1, y2) - pad)), min(H, int(max(y1, y2) + pad))
    xx = np.arange(wx0, wx1, dtype=np.float32)[None, :]
    yy = np.arange(wy0, wy1, dtype=np.float32)[:, None]
    u = (xx - mx) * math.cos(ang) + (yy - my) * math.sin(ang)
    v = -(xx - mx) * math.sin(ang) + (yy - my) * math.cos(ang)
    alpha = 0.50 * np.exp(-1.7 * ((u / a) ** 2 + (v / b) ** 2))
    sx, sy = bike_h * 0.08, bike_h * 0.02
    for px, py in (p1, p2):
        alpha = alpha + 0.50 * np.exp(-0.5 * (((xx - px) / sx) ** 2 + ((yy - (py + 0.2 * sy)) / sy) ** 2))
    alpha = np.clip(alpha * strength, 0, 0.85)
    win = Image.new("RGBA", (wx1 - wx0, wy1 - wy0), (0, 0, 0, 0))
    win.putalpha(Image.fromarray((alpha * 255).astype(np.uint8), "L"))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.paste(win, (wx0, wy0))
    return layer


def soft_shadow(W, H, cx, ground_y, width, bike_h, strength, lift=0.0):
    """A soft elliptical shadow under the lowest point of the bike."""
    ground_y = ground_y - lift * bike_h
    rx = max(width * 0.46, bike_h * 0.03)
    ry = bike_h * 0.035
    blur = bike_h * 0.018
    pad = int(blur * 3 + ry * 2)
    wx0, wx1 = max(0, int(cx - rx - pad)), min(W, int(cx + rx + pad))
    wy0, wy1 = max(0, int(ground_y - ry * 1.2 - pad)), min(H, int(ground_y + ry * 0.8 + pad))
    sh = Image.new("L", (wx1 - wx0, wy1 - wy0), 0)
    ImageDraw.Draw(sh).ellipse([cx - rx - wx0, ground_y - ry * 1.2 - wy0, cx + rx - wx0, ground_y + ry * 0.8 - wy0],
                               fill=int(255 * min(1.0, 0.45 * strength)))
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    win = Image.new("RGBA", sh.size, (0, 0, 0, 0))
    win.putalpha(sh)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.paste(win, (wx0, wy0))
    return layer


def main():
    args = parse_args()
    files = sorted(glob.glob(os.path.join(args.src, args.glob)), key=lambda f: os.path.basename(f).lower())
    if len(files) < 2:
        sys.exit(f"Found {len(files)} files matching {args.glob} in {args.src}")
    os.makedirs(args.dst, exist_ok=True)
    session = get_session(args)

    sizes, heights, thumbs, names = set(), [], [], []
    for i, f in enumerate(files):
        print(f"[{i + 1}/{len(files)}] {os.path.basename(f)}")
        img = ImageOps.exif_transpose(Image.open(f)).convert("RGBA")
        if args.width and img.width > args.width:                          # same factor for every frame (all frames share one size)
            img = img.resize((args.width, round(img.height * args.width / img.width)), Image.LANCZOS)
        W, H = img.size
        sizes.add((W, H))
        img = cut_out(img, session)
        box = measure(img)
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if box is None:
            print("  warning: no bike found in this frame (saved without a shadow)", file=sys.stderr)
            heights.append(0)
        else:
            x0, y0, x1, y1 = box
            bike_h = y1 - y0
            heights.append(bike_h)
            if args.shadow == "contact":
                (lx1, ly1), (lx2, ly2) = contact_points(img.crop(box))
                canvas = contact_shadow(W, H, (x0 + lx1, y0 + ly1), (x0 + lx2, y0 + ly2), bike_h, args.shadow_strength)
            elif args.shadow == "soft":
                canvas = soft_shadow(W, H, (x0 + x1) / 2, y1, x1 - x0, bike_h, args.shadow_strength, args.shadow_lift)
            if args.report:
                print(f"  bike box {x1 - x0} x {bike_h}px at ({x0},{y0})")
        canvas = Image.alpha_composite(canvas, img)
        out = f"{args.prefix}{args.start + i:03d}.{args.format}"
        path = os.path.join(args.dst, out)
        if args.format == "webp":
            canvas.save(path, "WEBP", quality=args.quality, method=4)
        else:
            canvas.save(path, optimize=True)
        names.append(out)
        if not args.no_sheet:
            thumbs.append(canvas.resize((300, max(1, round(300 * H / W))), Image.LANCZOS))

    hs = np.array([h for h in heights if h], float)
    if len(hs):
        med = float(np.median(hs))
        odd = [names[i] for i, h in enumerate(heights) if h and abs(h / med - 1) > 0.15]
        if odd:
            print("\nFrames whose bike height differs by more than 15% from the median (check the cut-out):")
            print("  " + ", ".join(odd))
    if len(sizes) > 1:
        print("\nwarning: the frames do not all have the same size: " + ", ".join(f"{w}x{h}" for w, h in sorted(sizes)), file=sys.stderr)
        print("  the viewer needs identical sizes; re-export the odd ones or use --width", file=sys.stderr)

    if thumbs:
        cols = 6
        th = thumbs[0].height
        rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 300, rows * th), "white")
        for k, t in enumerate(thumbs):
            tile = Image.new("RGBA", t.size, (255, 255, 255, 255))
            tile.alpha_composite(t)
            ImageDraw.Draw(tile).text((6, 6), str(k + 1), fill=(0, 0, 0, 255))
            sheet.paste(tile.convert("RGB"), ((k % cols) * 300, (k // cols) * th))
        sheet.save(os.path.join(args.dst, "_contact_sheet.png"))

    print(f"\nDone: {len(names)} frames written to {args.dst}")
    if thumbs:
        print("A picture of all frames was saved as _contact_sheet.png (delete it before deploying)\n")
    print("Viewer settings (pattern method):")
    print(f'  pattern: "{args.prefix}{{n}}.{args.format}", count: {len(names)}, start: {args.start}, pad: 3\n')


if __name__ == "__main__":
    main()