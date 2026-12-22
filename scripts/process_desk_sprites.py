"""Process and pixel-align Popo's 4 full-body desk-worker sprites (idle, type_l, type_r, mouse)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from process_sprites import (
    BOTTOM_PAD,
    OUTPUT_SIZE,
    clean_stray_specks,
    make_qa_contact_sheet,
    split_2x2_sheet,
)


def crop_tight(rgba: Image.Image) -> Image.Image:
    rgba = clean_stray_specks(rgba)
    arr = np.asarray(rgba)
    ys, xs = np.where(arr[..., 3] > 20)
    return rgba.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))


def place_on_canvas(cropped: Image.Image, scale: float, dx: int = 0, dy: int = 0) -> Image.Image:
    nw = max(1, int(round(cropped.width * scale)))
    nh = max(1, int(round(cropped.height * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (OUTPUT_SIZE, OUTPUT_SIZE), (0, 0, 0, 0))
    px = (OUTPUT_SIZE - nw) // 2 + dx
    py = OUTPUT_SIZE - BOTTOM_PAD - nh + dy
    canvas.alpha_composite(resized, (px, py))
    return canvas


def align_to_anchor(anchor: Image.Image, candidate_crop: Image.Image, base_scale: float) -> Image.Image:
    """Align candidate full-body desk pose to anchor by matching the keyboard & mousepad silhouette/luma."""
    a_arr = np.asarray(anchor, dtype=np.float32)
    # Bottom region (y=245..312) contains the keyboard + blue mousepad (fixed desk props!)
    roi_y0, roi_y1 = 242, 314
    a_roi = a_arr[roi_y0:roi_y1, :, :3] * (a_arr[roi_y0:roi_y1, :, 3:4] / 255.0)
    a_alpha = a_arr[roi_y0:roi_y1, :, 3] / 255.0

    best_score = float("inf")
    best_params = (base_scale, 0, 0)

    # Coarse-to-fine search over small scale & translation deltas
    for s_mul in np.linspace(0.95, 1.05, 11):
        sc = base_scale * float(s_mul)
        cand_base = place_on_canvas(candidate_crop, sc, 0, 0)
        c_arr = np.asarray(cand_base, dtype=np.float32)
        c_roi_full = c_arr[roi_y0:roi_y1, :, :3] * (c_arr[roi_y0:roi_y1, :, 3:4] / 255.0)
        c_alpha_full = c_arr[roi_y0:roi_y1, :, 3] / 255.0

        for dy in range(-8, 9, 2):
            for dx in range(-12, 13, 2):
                shifted_rgb = np.roll(np.roll(c_roi_full, dy, axis=0), dx, axis=1)
                shifted_a = np.roll(np.roll(c_alpha_full, dy, axis=0), dx, axis=1)
                # Focus strongly on keyboard left-center & mousepad right-bottom
                diff_rgb = np.abs(a_roi - shifted_rgb).mean()
                diff_a = np.abs(a_alpha - shifted_a).mean() * 140.0
                score = float(diff_rgb + diff_a)
                if score < best_score:
                    best_score = score
                    best_params = (sc, dx, dy)

    # Fine 1-pixel refinement around best
    sc0, dx0, dy0 = best_params
    for s_mul in (0.992, 0.996, 1.0, 1.004, 1.008):
        sc = sc0 * s_mul
        for dy in range(dy0 - 2, dy0 + 3):
            for dx in range(dx0 - 2, dx0 + 3):
                cand = place_on_canvas(candidate_crop, sc, dx, dy)
                c_arr = np.asarray(cand, dtype=np.float32)
                c_roi = c_arr[roi_y0:roi_y1, :, :3] * (c_arr[roi_y0:roi_y1, :, 3:4] / 255.0)
                c_a = c_arr[roi_y0:roi_y1, :, 3] / 255.0
                score = float(np.abs(a_roi - c_roi).mean() + np.abs(a_alpha - c_a).mean() * 140.0)
                if score < best_score:
                    best_score = score
                    best_params = (sc, dx, dy)

    sc_f, dx_f, dy_f = best_params
    print(f"  aligned scale={sc_f:.4f}, dx={dx_f}, dy={dy_f}, score={best_score:.2f}")
    return place_on_canvas(candidate_crop, sc_f, dx_f, dy_f)


def make_grid_debug(img: Image.Image, out_path: Path) -> None:
    """Save zoomed 2x debug image with 20px coordinate grid to inspect exact mousepad/paw coords."""
    bg = Image.new("RGBA", (OUTPUT_SIZE * 2, OUTPUT_SIZE * 2), (42, 46, 56, 255))
    big = img.resize((OUTPUT_SIZE * 2, OUTPUT_SIZE * 2), Image.Resampling.NEAREST)
    bg.alpha_composite(big, (0, 0))
    draw = ImageDraw.Draw(bg)
    for coord in range(0, OUTPUT_SIZE, 20):
        c2 = coord * 2
        draw.line([(c2, 0), (c2, OUTPUT_SIZE * 2)], fill=(255, 255, 100, 90), width=1)
        draw.line([(0, c2), (OUTPUT_SIZE * 2, c2)], fill=(255, 255, 100, 90), width=1)
        draw.text((c2 + 2, 2), str(coord), fill=(255, 255, 120, 220))
        draw.text((2, c2 + 2), str(coord), fill=(255, 255, 120, 220))
    bg.convert("RGB").save(out_path, quality=95)


def main() -> None:
    sheet_path = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    qa_dir = Path(sys.argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)

    quads = split_2x2_sheet(sheet_path)
    crops = {
        "work_desk_idle": crop_tight(quads["tl"]),
        "work_desk_type_l": crop_tight(quads["tr"]),
        "work_desk_type_r": crop_tight(quads["bl"]),
        "work_desk_mouse": crop_tight(quads["br"]),
    }

    # Normalize anchor (work_desk_idle) generously so full-body + keyboard + mouse look super crisp
    idle_crop = crops["work_desk_idle"]
    max_dim = int(OUTPUT_SIZE * 0.92)
    base_scale = min(max_dim / idle_crop.width, max_dim / idle_crop.height)
    sprites: dict[str, Image.Image] = {}
    sprites["work_desk_idle"] = place_on_canvas(idle_crop, base_scale)

    for name in ("work_desk_type_l", "work_desk_type_r", "work_desk_mouse"):
        print(f"Aligning {name}...")
        c = crops[name]
        c_scale = min(max_dim / c.width, max_dim / c.height)
        sprites[name] = align_to_anchor(sprites["work_desk_idle"], c, c_scale)

    for name, spr in sprites.items():
        spr.save(out_dir / f"{name}.png")

    make_qa_contact_sheet(sprites, qa_dir / "qa_desk_sprites.png")
    make_grid_debug(sprites["work_desk_mouse"], qa_dir / "debug_mouse_grid.png")
    make_grid_debug(sprites["work_desk_idle"], qa_dir / "debug_idle_grid.png")
    print("Done! Saved 4 aligned desk sprites and QA sheets.")


if __name__ == "__main__":
    main()
