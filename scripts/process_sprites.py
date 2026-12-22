"""Chroma-key extraction, slicing, alignment, and QA contact sheet generator for Popo sprites."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image, ImageDraw

OUTPUT_SIZE = 320
BOTTOM_PAD = 12  # Ground baseline pad for standing/sitting/sleeping poses


def chroma_key_green(img: Image.Image) -> Image.Image:
    """Remove solid neon-green (#00FF00) background with clean alpha matting and zero green spill."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]

    max_rb = np.maximum(r, b)
    g_excess = g - max_rb

    # Calibrated thresholds for JPEG-compressed #00FF00 chroma green against zero-green cat palette
    low_t = 26.0   # <= low_t is definitely opaque foreground
    high_t = 205.0 # >= high_t is definitely transparent green background

    alpha = np.clip((high_t - g_excess) / (high_t - low_t), 0.0, 1.0)
    # Slightly sharpen near-zero tail to kill faint JPEG ringing halos
    alpha = np.where(alpha < 0.06, 0.0, alpha)
    alpha = np.where(alpha > 0.96, 1.0, alpha)

    # Un-mix pure green (0, 255, 0) background from semi-transparent edge pixels (preserves white whiskers!)
    safe_a = np.maximum(alpha, 0.08)
    out_r = np.where(alpha < 1.0, np.clip(r / safe_a, 0.0, 255.0), r)
    out_b = np.where(alpha < 1.0, np.clip(b / safe_a, 0.0, 255.0), b)
    out_g_unmixed = (g - (1.0 - alpha) * 255.0) / safe_a
    out_g = np.where(alpha < 1.0, np.clip(out_g_unmixed, 0.0, 255.0), g)

    # Despill: Popo has zero green in her fur/eyes/nose/sweater, so clamp residual green spill
    out_max_rb = np.maximum(out_r, out_b)
    spill_mask = (out_g > out_max_rb + 6.0)
    out_g = np.where(spill_mask, out_max_rb + 2.0, out_g)

    # Zero RGB on fully transparent pixels for clean bilinear downscaling
    transparent = alpha <= 0.0
    out_r = np.where(transparent, 0.0, out_r)
    out_g = np.where(transparent, 0.0, out_g)
    out_b = np.where(transparent, 0.0, out_b)

    rgba = np.stack([out_r, out_g, out_b, alpha * 255.0], axis=-1).astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def find_split_coord(alpha_arr: np.ndarray, axis: int) -> int:
    """Find the cleanest empty-green gutter near the midpoint (35%..65%) to split a 2x2 sheet."""
    proj = alpha_arr.sum(axis=axis)  # axis=0 -> column sums (vertical split), axis=1 -> row sums (horizontal split)
    n = len(proj)
    lo, hi = int(n * 0.36), int(n * 0.64)
    window = proj[lo:hi]
    min_val = window.min()
    # Pick the candidate closest to exact center among minimal-overlap positions
    candidates = np.where(window <= min_val + 100)[0] + lo
    center = n // 2
    best = int(candidates[np.argmin(np.abs(candidates - center))])
    return best


def clean_stray_specks(rgba: Image.Image) -> Image.Image:
    """Remove tiny isolated alpha speckles far from the main subject while preserving whiskers."""
    arr = np.asarray(rgba).copy()
    mask = arr[..., 3] > 20
    if not mask.any():
        return rgba

    # Find bounding box of core solid body (alpha > 180)
    core = arr[..., 3] > 180
    if not core.any():
        return rgba
    ys, xs = np.where(core)
    # Keep anything within a generous margin of the solid body (whiskers stick out ~18% of width)
    w = xs.max() - xs.min() + 1
    h = ys.max() - ys.min() + 1
    pad_x = max(24, int(w * 0.22))
    pad_y = max(24, int(h * 0.16))
    y0 = max(0, ys.min() - pad_y)
    y1 = min(arr.shape[0], ys.max() + pad_y)
    x0 = max(0, xs.min() - pad_x)
    x1 = min(arr.shape[1], xs.max() + pad_x)

    keep = np.zeros_like(mask)
    keep[y0:y1, x0:x1] = True
    arr[~keep] = 0
    return Image.fromarray(arr, mode="RGBA")


def normalize_sprite(
    rgba: Image.Image,
    mode: str = "ground",
    target_size: int = OUTPUT_SIZE,
    fill_ratio: float = 0.86,
) -> Image.Image:
    """Crop tightly and place consistently onto a target_size x target_size transparent canvas.

    Modes:
    - 'ground': feet/belly aligned to consistent bottom baseline (target_size - BOTTOM_PAD)
    - 'peek': flush to very bottom pixel (y = target_size) so Popo peeks right above taskbar
    - 'center': vertically and horizontally centered (for dangling/held poses)
    - 'sploot': wide low posture aligned to bottom baseline, scaled gracefully to width
    """
    rgba = clean_stray_specks(rgba)
    arr = np.asarray(rgba)
    mask = arr[..., 3] > 20
    if not mask.any():
        return Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))

    ys, xs = np.where(mask)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    cropped = rgba.crop((x0, y0, x1, y1))

    cw, ch = cropped.size
    max_dim = int(target_size * fill_ratio)
    scale = min(max_dim / cw, max_dim / ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))

    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))

    px = (target_size - nw) // 2
    if mode == "peek":
        py = target_size - nh
    elif mode == "center":
        py = (target_size - nh) // 2
    else:  # 'ground' or 'sploot'
        py = target_size - BOTTOM_PAD - nh

    canvas.alpha_composite(resized, (px, max(0, py)))
    return canvas


def split_2x2_sheet(sheet_path: Path) -> dict[str, Image.Image]:
    """Chroma-key and cleanly split a 2x2 pose sheet into tl, tr, bl, br RGBA images."""
    raw = Image.open(sheet_path)
    keyed = chroma_key_green(raw)
    alpha = np.asarray(keyed)[..., 3]

    sx = find_split_coord(alpha, axis=0)
    sy = find_split_coord(alpha, axis=1)
    w, h = keyed.size

    return {
        "tl": keyed.crop((0, 0, sx, sy)),
        "tr": keyed.crop((sx, 0, w, sy)),
        "bl": keyed.crop((0, sy, sx, h)),
        "br": keyed.crop((sx, sy, w, h)),
    }


def make_qa_contact_sheet(sprites: dict[str, Image.Image], out_path: Path) -> None:
    """Render every sprite over split light/dark checkerboard so edge quality is unmistakably visible."""
    names = list(sprites.keys())
    cols = 4
    rows = (len(names) + cols - 1) // cols
    cell = 260
    pad = 16
    label_h = 28

    sheet_w = cols * cell + (cols + 1) * pad
    sheet_h = rows * (cell + label_h) + (rows + 1) * pad
    out = Image.new("RGBA", (sheet_w, sheet_h), (32, 34, 40, 255))
    draw = ImageDraw.Draw(out)

    for idx, name in enumerate(names):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell + pad)
        y0 = pad + r * (cell + label_h + pad)

        # Left half light desktop, right half dark desktop to expose any halos
        draw.rectangle([x0, y0, x0 + cell // 2, y0 + cell], fill=(242, 240, 235, 255))
        draw.rectangle([x0 + cell // 2, y0, x0 + cell, y0 + cell], fill=(38, 42, 52, 255))
        # Baseline guide line
        base_y = y0 + int(cell * (OUTPUT_SIZE - BOTTOM_PAD) / OUTPUT_SIZE)
        draw.line([x0, base_y, x0 + cell, base_y], fill=(255, 120, 120, 120), width=1)

        spr = sprites[name].resize((cell, cell), Image.Resampling.LANCZOS)
        out.alpha_composite(spr, (x0, y0))
        draw.text((x0 + 6, y0 + cell + 6), name, fill=(235, 235, 240, 255))

    out.convert("RGB").save(out_path, quality=95)


def process_all(manifest_path: Path, output_dir: Path, qa_path: Path) -> list[str]:
    """Process master + sheets according to JSON manifest."""
    spec = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    output_dir.mkdir(parents=True, exist_ok=True)
    sprites: dict[str, Image.Image] = {}

    # Single images
    for item in spec.get("singles", []):
        img = chroma_key_green(Image.open(item["src"]))
        spr = normalize_sprite(
            img,
            mode=item.get("mode", "ground"),
            fill_ratio=item.get("fill_ratio", 0.86),
        )
        name = item["name"]
        spr.save(output_dir / f"{name}.png")
        sprites[name] = spr

    # 2x2 sheets
    for sheet in spec.get("sheets", []):
        quads = split_2x2_sheet(Path(sheet["src"]))
        for quad_key, item in sheet["quads"].items():
            name = item["name"]
            spr = normalize_sprite(
                quads[quad_key],
                mode=item.get("mode", "ground"),
                fill_ratio=item.get("fill_ratio", 0.86),
            )
            spr.save(output_dir / f"{name}.png")
            sprites[name] = spr

    make_qa_contact_sheet(sprites, qa_path)
    return list(sprites.keys())


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 4:
        print("Usage: python process_sprites.py <manifest.json> <output_dir> <qa_out.png>")
        raise SystemExit(1)

    names = process_all(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(f"Processed {len(names)} sprites: {', '.join(names)}")
