#!/usr/bin/env python3
"""
Remove the background from turntable frames. Nothing else: no shadow, no scaling to
equal size, no centring, no cropping.

Every frame keeps its own canvas, framing and bike position. The result is a transparent
PNG (default) that you can check, retouch, or pass on to the shadow script later.

Install once:   pip install pillow numpy "rembg[cpu]"
Run:            python cutout_only.py  path/to/frames  path/to/output  --glob "*.png"

Use "." for the folder you are standing in:
                python cutout_only.py . cutouts --glob "IMG_*.png"
"""
import argparse
import glob
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageOps


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src", help='folder with the original frames ("." = the current folder)')
    p.add_argument("dst", help="folder for the cut-out frames (created if missing)")
    p.add_argument("--glob", default="*.png", help='which files to read, in quotes (default: "*.png")')
    p.add_argument("--width", type=int, default=0,
                   help="resize every frame to this width in px, keeping its shape (0 = keep original size). "
                        "Done BEFORE the cut-out, which makes it faster. Never enlarges. Try 2400")
    p.add_argument("--format", choices=["png", "webp"], default="png", help="output format (default png, lossless)")
    p.add_argument("--quality", type=int, default=90, help="WebP quality 1-100 (default 90)")
    p.add_argument("--prefix", default="bike_", help="output file name prefix (default bike_)")
    p.add_argument("--start", type=int, default=1, help="number of the first output file (default 1)")
    p.add_argument("--keep-names", action="store_true", help="keep the original file names instead of numbering them")
    p.add_argument("--model", default="isnet-general-use", help="rembg model (default isnet-general-use; u2net is the alternative)")
    p.add_argument("--keep-bg", action="store_true", help="do not remove backgrounds (only resize/convert; use for frames already transparent)")
    p.add_argument("--sheet", action="store_true", help="also write _contact_sheet.png (cut-outs on a light checkerboard, to spot halos)")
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
    if alpha.min() < 250:          # already has transparent pixels: leave it alone
        print("  already transparent, background removal skipped")
        return img
    if session is None:
        return img
    from rembg import remove
    return remove(img, session=session).convert("RGBA")


def main():
    args = parse_args()
    files = sorted(glob.glob(os.path.join(args.src, args.glob)), key=lambda f: os.path.basename(f).lower())
    if len(files) < 1:
        sys.exit(f"Found 0 files matching {args.glob} in {args.src}")
    os.makedirs(args.dst, exist_ok=True)
    session = get_session(args)

    sizes, thumbs, empty = set(), [], []
    for i, f in enumerate(files):
        print(f"[{i + 1}/{len(files)}] {os.path.basename(f)}")
        img = ImageOps.exif_transpose(Image.open(f)).convert("RGBA")
        if args.width and img.width > args.width:                           # same factor for every frame
            img = img.resize((args.width, round(img.height * args.width / img.width)), Image.LANCZOS)
        sizes.add(img.size)
        img = cut_out(img, session)
        if (np.asarray(img.getchannel("A")) > 128).sum() < 500:
            empty.append(os.path.basename(f))
        base = os.path.splitext(os.path.basename(f))[0] if args.keep_names else f"{args.prefix}{args.start + i:03d}"
        path = os.path.join(args.dst, f"{base}.{args.format}")
        if args.format == "webp":
            img.save(path, "WEBP", quality=args.quality, method=4)
        else:
            img.save(path, optimize=True)
        if args.sheet:
            thumbs.append(img.resize((300, max(1, round(300 * img.height / img.width))), Image.LANCZOS))

    if empty:
        print("\nwarning: almost nothing was left after the cut-out in: " + ", ".join(empty), file=sys.stderr)
    if len(sizes) > 1:
        print("\nwarning: the frames do not all have the same size: " + ", ".join(f"{w}x{h}" for w, h in sorted(sizes)), file=sys.stderr)

    if thumbs:
        cols, th = 6, thumbs[0].height
        rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 300, rows * th), "white")
        for k, t in enumerate(thumbs):
            tile = Image.new("RGBA", t.size, (255, 255, 255, 255))
            d = ImageDraw.Draw(tile)
            for yy in range(0, t.height, 20):
                for xx in range(0, t.width, 20):
                    if (xx // 20 + yy // 20) % 2 == 0:
                        d.rectangle([xx, yy, xx + 19, yy + 19], fill=(225, 225, 225, 255))
            tile.alpha_composite(t)
            ImageDraw.Draw(tile).text((6, 6), str(k + 1), fill=(0, 0, 0, 255))
            sheet.paste(tile.convert("RGB"), ((k % cols) * 300, (k // cols) * th))
        sheet.save(os.path.join(args.dst, "_contact_sheet.png"))

    print(f"\nDone: {len(files)} frames written to {args.dst}")


if __name__ == "__main__":
    main()