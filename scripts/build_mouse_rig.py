"""Extract seamless 3-layer real-time mouse-gliding rig from aligned work_desk_mouse & work_desk_idle."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SPRITES_DIR = ROOT / "assets" / "sprites"

# Rig anchor constants in 320x320 normalized sprite coordinates (shared with pet_window.py!)
SHOULDER_Y = 206.0
WRIST_Y = 266.0  # Arm spans y=206..266 (length = 60px)


def poly_mask(size: tuple[int, int], pts: list[tuple[float, float]], feather: float = 0.0) -> np.ndarray:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(feather))
    return np.asarray(m, dtype=np.float32) / 255.0


def build_rig(qa_out: Path) -> None:
    mouse_img = Image.open(SPRITES_DIR / "work_desk_mouse.png").convert("RGBA")
    idle_img = Image.open(SPRITES_DIR / "work_desk_idle.png").convert("RGBA")

    m_arr = np.asarray(mouse_img, dtype=np.float32)
    i_arr = np.asarray(idle_img, dtype=np.float32)
    h, w, _ = m_arr.shape

    # 1. Identify pastel-blue mousepad pixels on work_desk_mouse (strong B > R + 18 in pad bbox)
    yy, xx = np.mgrid[0:h, 0:w]
    in_pad_box = (xx >= 184) & (xx <= 279) & (yy >= 274) & (yy <= 308)
    r, g, b, a = m_arr[..., 0], m_arr[..., 1], m_arr[..., 2], m_arr[..., 3]
    is_blue_pad = in_pad_box & (a > 120) & ((b - r) > 16) & (b > 130)

    # Compute smooth clean pastel-blue surface fill per row (matches exact lighting gradient of the pad!)
    clean_pad_rgb = np.zeros((h, w, 3), dtype=np.float32)
    pad_med_rgb = np.median(m_arr[is_blue_pad, :3], axis=0)  # Approx [150, 195, 224]
    for row in range(274, 308):
        row_blue = is_blue_pad[row]
        if row_blue.sum() >= 6:
            med = np.median(m_arr[row, row_blue, :3], axis=0)
        else:
            med = pad_med_rgb
        clean_pad_rgb[row, :, :] = med

    # 2. Extract exact white-mouse + right-paw foreground mask (lower half, y >= 260)
    # Inside the mousepad region (y >= 275), anything that is NOT pastel-blue and NOT transparent
    # inside the mouse bounding box x=206..256, y=274..300 belongs to the mouse or paw!
    in_mouse_box = (xx >= 206) & (xx <= 257) & (yy >= 274) & (yy <= 301)
    # Separate mouse+outline from surrounding blue pad: mouse is warm white/grey/dark-brown (B - R < 14)
    is_mouse_fg = in_mouse_box & (a > 40) & ((b - r) < 14)

    # Polygon tracing Popo's right arm + paw cleanly along its outer ink borders (from debug_mouse_grid.png)
    arm_and_paw_poly = [
        (202, 204),
        (232, 204),
        (236, 226),
        (244, 248),
        (249, 268),
        (248, 281),
        (214, 282),
        (212, 266),
        (202, 248),
        (194, 232),
        (197, 214),
    ]
    arm_poly_m = poly_mask((w, h), arm_and_paw_poly, feather=0.8)

    # Combined foreground mask for the movable arm + paw + white mouse
    fg_raw = np.maximum(arm_poly_m * (a / 255.0), is_mouse_fg.astype(np.float32) * (a / 255.0))
    # Prevent cutting into blue pad pixels around the paw toes
    fg_raw = np.where(is_blue_pad & (yy >= 276), 0.0, fg_raw)

    # Soft feather at the top shoulder joint (y=204..216) so the sheared arm blends seamlessly into torso!
    shoulder_ramp = np.clip((yy - 203.0) / 13.0, 0.0, 1.0)
    fg_arm_full = fg_raw * shoulder_ramp

    # Split cleanly into:
    # - ARM piece (y <= WRIST_Y + 3, feathered out over y=264..269) -> sheared smoothly in QPainter
    # - PAW + MOUSE piece (y >= WRIST_Y - 3, feathered in over y=262..267) -> translated rigidly in QPainter
    wrist_to_paw = np.clip((yy - (WRIST_Y - 4.0)) / 6.0, 0.0, 1.0)
    arm_alpha = fg_arm_full * (1.0 - wrist_to_paw * 0.85)  # Slight overlap at wrist prevents 1px crack!
    arm_alpha = np.where(yy > WRIST_Y + 4, 0.0, arm_alpha)
    paw_alpha = fg_raw * wrist_to_paw

    arm_rgba = m_arr.copy()
    arm_rgba[..., 3] = np.clip(arm_alpha * 255.0, 0.0, 255.0)
    paw_rgba = m_arr.copy()
    paw_rgba[..., 3] = np.clip(paw_alpha * 255.0, 0.0, 255.0)

    # 3. Build CLEAN FIXED BASE (`work_desk_mouse_base.png`):
    #    - Keeps Popo's exact head, left arm on keyboard, keyboard, tail, and mousepad outline from work_desk_mouse
    #    - Inside the white mouse footprint on the blue pad -> cleanly filled with matching pastel-blue pad surface!
    #    - Behind the right arm (y=212..278) -> gently filled with Popo's clean flank/haunch from work_desk_idle
    #      shifted slightly (+7px right, +7px down) to match work_desk_mouse's slight lean!
    base = m_arr.copy()

    # Step 3a: Fill the mouse footprint on the mousepad with clean pastel-blue surface
    # Expand mouse footprint by 1px to remove mouse bottom shadow cleanly
    mouse_footprint_img = Image.fromarray((is_mouse_fg * 255).astype(np.uint8), mode="L")
    mouse_footprint_dil = np.asarray(mouse_footprint_img.filter(ImageFilter.MaxFilter(3)), dtype=np.float32) / 255.0
    # Only paint pastel blue strictly INSIDE the mousepad oval (exclude bottom dark outline of pad at y >= 301)
    pad_interior_poly = [
        (192, 294),
        (204, 281),
        (225, 277),
        (256, 278),
        (272, 284),
        (271, 293),
        (252, 301),
        (214, 301),
    ]
    pad_interior = poly_mask((w, h), pad_interior_poly, feather=1.0)
    erase_mouse_m = mouse_footprint_dil * pad_interior
    for c in range(3):
        base[..., c] = base[..., c] * (1.0 - erase_mouse_m) + clean_pad_rgb[..., c] * erase_mouse_m
    base[..., 3] = np.where(erase_mouse_m > 0.2, 255.0, base[..., 3])

    # Step 3b: Behind Popo's right arm (between shoulder and mousepad, y=208..281), composite clean
    # creamy flank/haunch/tail-gap from work_desk_idle aligned to work_desk_mouse's body!
    # Shift idle slightly (+6px x, +6px y) to align her right flank & haunch with work_desk_mouse
    idle_shifted = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    idle_shifted.alpha_composite(idle_img, (6, 6))
    is_arr = np.asarray(idle_shifted, dtype=np.float32)

    # Also keep exact clean blue mousepad pixels where idle doesn't cover
    under_arm_poly = [
        (198, 212),
        (236, 210),
        (246, 238),
        (250, 278),
        (206, 280),
        (194, 240),
    ]
    under_arm_m = poly_mask((w, h), under_arm_poly, feather=3.5)
    # Don't overwrite the pastel-blue mousepad interior we just cleaned!
    under_arm_m = under_arm_m * (1.0 - pad_interior)

    # Blend shifted idle body underneath arm region
    for c in range(4):
        base[..., c] = base[..., c] * (1.0 - under_arm_m) + is_arr[..., c] * under_arm_m

    # Ensure crisp clean blue mousepad sits cleanly on top of any hind-paw edge in pad_interior
    # (only where mouse was erased)
    base_img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGBA")
    arm_img = Image.fromarray(np.clip(arm_rgba, 0, 255).astype(np.uint8), mode="RGBA")
    paw_img = Image.fromarray(np.clip(paw_rgba, 0, 255).astype(np.uint8), mode="RGBA")

    base_img.save(SPRITES_DIR / "work_desk_mouse_base.png")
    arm_img.save(SPRITES_DIR / "work_desk_mouse_arm.png")
    paw_img.save(SPRITES_DIR / "work_desk_mouse_paw.png")

    # 4. Render 5-pose visual QA verification using real Qt QPainter shear/translate!
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    pm_base = QPixmap(str(SPRITES_DIR / "work_desk_mouse_base.png"))
    pm_arm = QPixmap(str(SPRITES_DIR / "work_desk_mouse_arm.png"))
    pm_paw = QPixmap(str(SPRITES_DIR / "work_desk_mouse_paw.png"))

    poses = [
        ("Left (-15, 0)", -15.0, 0.0),
        ("Center (0, 0)", 0.0, 0.0),
        ("Right (+15, 0)", 15.0, 0.0),
        ("Up-Left (-12, -5)", -12.0, -5.0),
        ("Down-Right (+12, +5)", 12.0, 5.0),
    ]

    cell = 260
    pad = 12
    out = QPixmap(len(poses) * cell + (len(poses) + 1) * pad, cell + 44)
    out.fill(QColor(34, 38, 46))
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    arm_len = WRIST_Y - SHOULDER_Y
    for idx, (label, mdx, mdy) in enumerate(poses):
        x0 = pad + idx * (cell + pad)
        y0 = pad
        p.fillRect(x0, y0, cell // 2, cell, QColor(242, 240, 235))
        p.fillRect(x0 + cell // 2, y0, cell // 2, cell, QColor(40, 44, 54))

        # Render composite at 320x320 then scale smoothly into cell
        frame = QPixmap(320, 320)
        frame.fill(Qt.GlobalColor.transparent)
        fp = QPainter(frame)
        fp.setRenderHint(QPainter.RenderHint.Antialiasing)
        fp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        fp.drawPixmap(0, 0, pm_base)

        # Sheared forearm anchored at SHOULDER_Y -> WRIST_Y
        fp.save()
        fp.translate(0.0, SHOULDER_Y)
        sh_x = mdx / arm_len
        sy = (arm_len + mdy) / arm_len
        fp.setTransform(QTransform(1.0, 0.0, sh_x, sy, 0.0, 0.0), combine=True)
        fp.translate(0.0, -SHOULDER_Y)
        fp.drawPixmap(0, 0, pm_arm)
        fp.restore()

        # Rigid translated paw + wireless mouse
        fp.drawPixmap(int(round(mdx)), int(round(mdy)), pm_paw)
        fp.end()

        p.drawPixmap(x0, y0, frame.scaled(cell, cell, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        p.setPen(QColor(235, 235, 242))
        p.drawText(x0 + 6, y0 + cell + 22, label)

    p.end()
    out.save(str(qa_out))
    print(f"Saved mouse rig layers and 5-pose QA -> {qa_out}")


if __name__ == "__main__":
    import sys

    out_path = Path(sys.argv[1])
    build_rig(out_path)
