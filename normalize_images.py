#!/usr/bin/env python3
"""
Normalize product images to a perfect 1:1 square canvas (1200 x 1200)
while preserving the original transparent background.

Rules implemented
-----------------
* Keep the original transparent background (never add a white/solid background).
* Never crop any part of the product.
* Never stretch / distort / change the aspect ratio (uniform scale only).
* Never reduce the product size more than necessary.
* Product stays centered horizontally and vertically.
* Taller than wide -> equal transparent space added left + right.
* Wider than tall  -> equal transparent space added top + bottom.
* Already square    -> canvas untouched (only re-exported).
* Output: transparent PNG, 1200 x 1200, highest quality (lossless).
* Product occupies ~85-90% of the canvas (longest side = 87.5%).
* Filenames are preserved exactly.

Notes
-----
The source files in this repository carry a ".jpg" extension but the vast
majority are in fact PNG files that already contain an alpha channel.
The script detects the real format from the file content, not the extension.

Resizing is done with premultiplied alpha so that the RGB values hidden
behind fully transparent pixels can never bleed into the product edges
(the classic dark / white "halo" artefact).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# Pillow safety: these are product photos, not decompression bombs.
Image.MAX_IMAGE_PIXELS = None

CANVAS = 1200               # final square canvas, in pixels
TARGET_FILL = 0.875         # longest product side = 87.5% of the canvas (85-90% band)
ALPHA_THRESHOLD = 8         # alpha value above which a pixel counts as "product"
SOURCE_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = SOURCE_DIR / "images"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def load_rgba(path: Path) -> tuple[Image.Image, bool]:
    """Open an image as RGBA. Returns (image, had_real_transparency)."""
    with Image.open(path) as src:
        src.load()
        had_alpha = src.mode in ("RGBA", "LA") or "transparency" in src.info
        img = src.convert("RGBA")
    return img, had_alpha


def alpha_bbox(arr: np.ndarray) -> tuple[int, int, int, int] | None:
    """Bounding box (left, top, right, bottom) of every non-transparent pixel."""
    alpha = arr[:, :, 3]
    rows = np.where(alpha.max(axis=1) > ALPHA_THRESHOLD)[0]
    cols = np.where(alpha.max(axis=0) > ALPHA_THRESHOLD)[0]
    if rows.size == 0 or cols.size == 0:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def resize_premultiplied(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """
    High quality LANCZOS resize performed in premultiplied-alpha space.

    Straight-alpha resampling mixes the (meaningless) RGB values of fully
    transparent pixels into the edge pixels of the product, producing halos.
    Premultiplying before the resize and un-premultiplying afterwards removes
    that artefact entirely.
    """
    arr = np.asarray(img, dtype=np.float64) / 255.0
    rgb, alpha = arr[:, :, :3], arr[:, :, 3:4]

    premultiplied = np.concatenate([rgb * alpha, alpha], axis=2)

    # Resize each channel separately at 16-bit precision to avoid rounding loss.
    channels = []
    for c in range(4):
        plane = np.clip(premultiplied[:, :, c] * 65535.0 + 0.5, 0, 65535).astype(np.uint16)
        ch = Image.fromarray(plane, mode="I;16").resize(size, Image.LANCZOS)
        channels.append(np.asarray(ch, dtype=np.float64) / 65535.0)

    out = np.stack(channels, axis=2)
    out_alpha = np.clip(out[:, :, 3:4], 0.0, 1.0)

    with np.errstate(divide="ignore", invalid="ignore"):
        out_rgb = np.where(out_alpha > 1e-6, out[:, :, :3] / out_alpha, 0.0)
    out_rgb = np.clip(out_rgb, 0.0, 1.0)

    final = np.concatenate([out_rgb, out_alpha], axis=2)
    return Image.fromarray(np.clip(final * 255.0 + 0.5, 0, 255).astype(np.uint8), mode="RGBA")


def save_png(img: Image.Image, path: Path) -> None:
    """Lossless PNG export, maximum (still lossless) compression."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG", optimize=True, compress_level=9)


# --------------------------------------------------------------------------- #
# core
# --------------------------------------------------------------------------- #
def normalize(path: Path) -> tuple[Image.Image, dict]:
    """Return the normalized 1200x1200 RGBA image plus a stats dict."""
    img, had_alpha = load_rgba(path)
    src_w, src_h = img.size
    arr = np.asarray(img)

    info: dict = {
        "file": path.name,
        "source_size": f"{src_w}x{src_h}",
        "had_alpha": had_alpha,
        "already_square": src_w == src_h,
    }

    box = alpha_bbox(arr) if had_alpha else None

    # --- opaque images (no transparency to preserve) ----------------------- #
    if box is None:
        info["note"] = "opaque source - no alpha to preserve"
        if src_w == src_h:
            # Rule: an already square image is left unchanged.
            out = img if src_w == CANVAS else resize_premultiplied(img, (CANVAS, CANVAS))
            info.update(product_box="full frame", scale=round(CANVAS / src_w, 6), fill="100.0%")
            return out, info
        # Non square opaque image: pad to square with transparency, no cropping.
        box = (0, 0, src_w, src_h)

    left, top, right, bottom = box
    prod_w, prod_h = right - left, bottom - top
    info["product_box"] = f"{prod_w}x{prod_h}"

    # Already a perfect square whose product fills the frame -> leave unchanged.
    if src_w == src_h and (left, top, right, bottom) == (0, 0, src_w, src_h):
        out = img if src_w == CANVAS else resize_premultiplied(img, (CANVAS, CANVAS))
        info.update(scale=round(CANVAS / src_w, 6), fill="100.0%",
                    note=info.get("note", "already square - canvas unchanged"))
        return out, info

    product = img.crop(box)  # trims transparent padding only, never the product

    # Uniform scale: longest product side -> TARGET_FILL of the canvas.
    scale = (CANVAS * TARGET_FILL) / max(prod_w, prod_h)
    new_w = max(1, int(round(prod_w * scale)))
    new_h = max(1, int(round(prod_h * scale)))
    # Hard guarantee: the product can never exceed the canvas (i.e. never cropped).
    if new_w > CANVAS or new_h > CANVAS:
        shrink = min(CANVAS / new_w, CANVAS / new_h)
        new_w, new_h = max(1, int(new_w * shrink)), max(1, int(new_h * shrink))

    product = resize_premultiplied(product, (new_w, new_h))

    # Centre on a fully transparent square canvas (equal padding on both sides).
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.paste(product, ((CANVAS - new_w) // 2, (CANVAS - new_h) // 2))

    info.update(
        scale=round(scale, 6),
        placed=f"{new_w}x{new_h}",
        fill=f"{max(new_w, new_h) / CANVAS * 100:.1f}%",
        pad_x=(CANVAS - new_w) // 2,
        pad_y=(CANVAS - new_h) // 2,
    )
    return canvas, info


def verify(path: Path) -> str:
    """Sanity check a produced file and describe it."""
    with Image.open(path) as im:
        im.load()
        w, h = im.size
        mode, fmt = im.mode, im.format
        arr = np.asarray(im.convert("RGBA"))
    box = alpha_bbox(arr)
    problems = []
    if (w, h) != (CANVAS, CANVAS):
        problems.append(f"size {w}x{h}")
    if fmt != "PNG":
        problems.append(f"format {fmt}")
    if mode != "RGBA":
        problems.append(f"mode {mode}")
    if box:
        l, t, r, b = box
        cx_off = abs((l + r) / 2 - CANVAS / 2)
        cy_off = abs((t + b) / 2 - CANVAS / 2)
        if cx_off > 1 or cy_off > 1:
            problems.append(f"off-centre {cx_off:.1f},{cy_off:.1f}")
        fill = max(r - l, b - t) / CANVAS
    else:
        fill = 0.0
    status = "OK " if not problems else "!! "
    return f"{status}{path.name:72s} {w}x{h} {mode} fill={fill*100:5.1f}% {' '.join(problems)}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=SOURCE_DIR, help="source folder")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder")
    ap.add_argument("--png-ext", action="store_true",
                    help="also write a copy whose extension is renamed to .png")
    ap.add_argument("--verify", action="store_true", help="verify the output afterwards")
    args = ap.parse_args()

    src_dir: Path = args.src.resolve()
    out_dir: Path = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    png_dir = out_dir.parent / f"{out_dir.name}-png-extension"

    files = sorted(
        p for p in src_dir.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
    )
    if not files:
        print(f"No images found in {src_dir}", file=sys.stderr)
        return 1

    print(f"Source : {src_dir}")
    print(f"Output : {out_dir}")
    print(f"Canvas : {CANVAS}x{CANVAS}  |  target fill {TARGET_FILL*100:.1f}%")
    print(f"Images : {len(files)}\n")

    rows = []
    for i, f in enumerate(files, 1):
        img, info = normalize(f)
        save_png(img, out_dir / f.name)          # filename kept exactly as the original
        if args.png_ext:
            save_png(img, png_dir / (f.stem + ".png"))
        rows.append(info)
        print(f"[{i:2d}/{len(files)}] {f.name[:60]:60s} "
              f"{info['source_size']:>10s} -> {CANVAS}x{CANVAS}  fill={info.get('fill','-'):>6s}"
              f"{'  (' + info['note'] + ')' if info.get('note') else ''}")

    print(f"\nDone. {len(rows)} images written to {out_dir}")
    if args.png_ext:
        print(f"      .png-extension copies written to {png_dir}")

    if args.verify:
        print("\nVerification")
        print("-" * 110)
        for f in files:
            print(verify(out_dir / f.name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
