# WooCommerce Product Image Normalizer

Normalizes every product image in this repository to a **perfect 1:1 square
canvas of 1200 × 1200 px** with a **transparent background**, ready for
WooCommerce.

Results are written to the [`images/`](images) folder. Source files are never modified.

## Usage

```bash
python3 normalize_images.py --verify
```

Options:

| Flag        | Description                                                        |
|-------------|--------------------------------------------------------------------|
| `--src DIR` | Source folder (default: repository root)                            |
| `--out DIR` | Output folder (default: `images/`)                                  |
| `--verify`  | Re-open every output file and assert size / mode / centering / fill |
| `--png-ext` | Additionally write copies renamed to a real `.png` extension        |

Requirements: `pillow`, `numpy`.

## Rules applied

| Requirement                                   | Implementation |
|-----------------------------------------------|----------------|
| Perfect 1:1 square canvas                     | Fixed 1200 × 1200 output |
| Keep transparent background                   | RGBA output, alpha 0 padding — no white background is ever added |
| No cropping of the product                    | Only fully-transparent padding is trimmed; a hard clamp guarantees the product never exceeds the canvas |
| No stretching / distortion                    | Single uniform scale factor for both axes |
| Do not reduce the product size unnecessarily  | Product is scaled *up* to the target fill whenever possible |
| Centered horizontally and vertically          | Equal padding on opposing sides (≤ 1 px difference on odd remainders) |
| Taller than wide → pad left + right           | Handled by the centering step |
| Wider than tall → pad top + bottom            | Handled by the centering step |
| Already square → unchanged                    | Square, edge-to-edge sources are passed through untouched |
| Transparent PNG output                        | `format="PNG"`, mode `RGBA` |
| 1200 × 1200 final dimensions                  | Verified for all 63 files |
| Highest possible quality                      | Lossless PNG, LANCZOS resampling at 16-bit precision |
| Product occupies ~85–90 % of canvas           | Longest product side = **87.5 %** of the canvas |
| Identical process for every image             | Same code path, same constants for all files |
| Filename kept exactly the same                | Output basenames are byte-identical to the sources |

## Notes on the source files

* **The `.jpg` extension is misleading.** 62 of the 63 source files are in fact
  **PNG** files carrying an alpha channel; only
  `granules-directs-de-fer-d-acide-folique-et-de-vitamine-c-20-granules.jpg`
  is a genuine JPEG. The script detects the real format from the file
  content rather than from the extension.
* Because the requirement is to *keep the filename exactly the same*, the
  outputs keep the `.jpg` names while being real PNG data — exactly like the
  sources. Use `--png-ext` if you would rather have correct `.png` extensions.
* The single real JPEG has an opaque photographic background (a wooden table
  and a wall). It is already 1200 × 1200 and square, so per the
  "already square → leave unchanged" rule it is passed through as-is. There
  is no transparency in it to preserve, and inventing one would require
  background removal, which the brief explicitly does not ask for.

### Anti-halo resizing

Scaling an RGBA image with straight alpha blends the meaningless colour values
stored behind fully transparent pixels into the product's edges, producing a
visible dark or white halo. This script premultiplies alpha before resampling
and un-premultiplies afterwards, so product edges stay clean.

## Verification

`--verify` re-opens every generated file and checks:

* dimensions are exactly 1200 × 1200
* format is PNG and mode is RGBA
* the product bounding box is centered within 1 px on both axes
* the reported canvas fill percentage

All 63 outputs pass.
