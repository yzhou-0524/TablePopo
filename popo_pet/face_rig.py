"""Live2D-style automatic eye-socket & neck-pivoted head rig extraction for Popo sprites."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap, QTransform


@dataclass(frozen=True)
class HeadRigSpec:
    """Neck pivot & cheek geometry in 320x320 normalized sprite coordinates."""

    neck_cx: float
    neck_y: float
    cheek_half_w: float
    chin_curve: float = 9.0
    max_head_rot: float = 5.5
    max_head_tx: float = 3.2
    max_head_ty: float = 2.1


@dataclass
class SpriteFaceRig:
    """Pre-split body, head, and hand-drawn pupil patches + exact eyelid clip path."""

    spec: HeadRigSpec | None
    body_img: QImage  # Body without head (or full sprite with clean irises when spec is None)
    head_img: QImage | None  # Separated head with clean irises (None if eye-only rig)
    pupils_img: QImage | None  # Original hand-drawn pupils & catchlights extracted cleanly
    eyes_clip_path: QPainterPath  # Exact union of both eye cavities in 320x320 space
    eye_count: int
    eye_max_tx: float  # Strictly unified horizontal travel across both eyes (zero strabismus!)
    eye_max_ty: float  # Strictly unified vertical travel across both eyes

    @property
    def has_head_split(self) -> bool:
        return self.spec is not None and self.head_img is not None

    @property
    def has_eyes(self) -> bool:
        return self.eye_count > 0 and self.pupils_img is not None


# Per-pose neck/head geometry (shared identically by bare & *_sweater aligned sprites)
HEAD_SPECS: dict[str, HeadRigSpec] = {
    "work_desk_idle": HeadRigSpec(142.0, 152.0, 68.0, chin_curve=8.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "work_desk_type_l": HeadRigSpec(142.0, 152.0, 68.0, chin_curve=8.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "work_desk_type_r": HeadRigSpec(142.0, 152.0, 68.0, chin_curve=8.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "work_desk_mouse": HeadRigSpec(160.0, 166.0, 68.0, chin_curve=8.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "work_desk_mouse_base": HeadRigSpec(160.0, 166.0, 68.0, chin_curve=8.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "peek_work": HeadRigSpec(160.0, 228.0, 90.0, chin_curve=10.0, max_head_rot=5.2, max_head_tx=3.5, max_head_ty=2.3),
    "idle_sit": HeadRigSpec(130.0, 166.0, 66.0, chin_curve=9.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "winter_sweater": HeadRigSpec(124.0, 154.0, 66.0, chin_curve=9.0, max_head_rot=5.5, max_head_tx=3.2, max_head_ty=2.1),
    "winter_clingy": HeadRigSpec(138.0, 166.0, 64.0, chin_curve=9.0, max_head_rot=5.2, max_head_tx=3.0, max_head_ty=2.0),
    "happy_pet": HeadRigSpec(134.0, 166.0, 66.0, chin_curve=9.0, max_head_rot=4.8, max_head_tx=2.8, max_head_ty=1.8),
    "angry_airplane": HeadRigSpec(134.0, 154.0, 68.0, chin_curve=10.0, max_head_rot=5.0, max_head_tx=2.8, max_head_ty=1.8),
    "nibble_bite": HeadRigSpec(122.0, 174.0, 64.0, chin_curve=10.0, max_head_rot=4.6, max_head_tx=2.6, max_head_ty=1.8),
    "summer_struggle": HeadRigSpec(166.0, 126.0, 60.0, chin_curve=8.0, max_head_rot=4.2, max_head_tx=2.4, max_head_ty=1.6),
}


def get_head_spec(sprite_name: str) -> HeadRigSpec | None:
    if sprite_name in HEAD_SPECS:
        return HEAD_SPECS[sprite_name]
    if sprite_name.endswith("_sweater_base"):
        base_key = sprite_name[: -len("_sweater_base")] + "_base"
        return HEAD_SPECS.get(base_key)
    if sprite_name.endswith("_sweater"):
        base_key = sprite_name[: -len("_sweater")]
        return HEAD_SPECS.get(base_key)
    return None


def _qimage_to_rgba(img: QImage) -> np.ndarray:
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    ptr = rgba.constBits()
    return np.frombuffer(ptr, dtype=np.uint8, count=w * h * 4).reshape((h, w, 4)).copy()


def _rgba_to_qimage(arr: np.ndarray) -> QImage:
    h, w, _ = arr.shape
    buf = np.ascontiguousarray(arr, dtype=np.uint8)
    return QImage(buf.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


def _flood_fill_bool(allowed: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    out = seeds & allowed
    while True:
        up = np.zeros_like(out)
        dn = np.zeros_like(out)
        lt = np.zeros_like(out)
        rt = np.zeros_like(out)
        up[:-1, :] = out[1:, :]
        dn[1:, :] = out[:-1, :]
        lt[:, :-1] = out[:, 1:]
        rt[:, 1:] = out[:, :-1]
        nxt = (out | up | dn | lt | rt) & allowed
        if np.array_equal(nxt, out):
            return out
        out = nxt


def _dilate1(m: np.ndarray) -> np.ndarray:
    out = m.copy()
    out[1:, :] |= m[:-1, :]
    out[:-1, :] |= m[1:, :]
    out[:, 1:] |= m[:, :-1]
    out[:, :-1] |= m[:, 1:]
    return out


def _add_mask_to_path(path: QPainterPath, mask: np.ndarray) -> None:
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return
    y_min, y_max = int(ys.min()), int(ys.max())
    for y in range(y_min, y_max + 1):
        row_xs = np.where(mask[y])[0]
        if len(row_xs) == 0:
            continue
        splits = np.where(np.diff(row_xs) > 1)[0] + 1
        starts = np.r_[0, splits]
        ends = np.r_[splits, len(row_xs)]
        for s, e in zip(starts, ends):
            x0 = float(row_xs[s])
            x1 = float(row_xs[e - 1] + 1)
            path.addRect(QRectF(x0, float(y), x1 - x0, 1.05))


def _extract_eyes_in_place(
    arr: np.ndarray,
) -> tuple[QImage | None, QPainterPath, int, float, float]:
    """Detect Popo's blue eyes, extract hand-drawn pupils+catchlights, and fill clean iris gradients."""
    h, w, _ = arr.shape
    r = arr[..., 0].astype(np.int16)
    b = arr[..., 2].astype(np.int16)
    a = arr[..., 3].astype(np.int16)

    # Sky-blue iris pixels strictly above desk mousepad (y < 268)
    blue = (a > 160) & ((b - r) > 22) & (b > 110) & (np.arange(h)[:, None] < 268)
    _, xs = np.where(blue)
    if len(xs) < 25:
        return None, QPainterPath(), 0, 0.0, 0.0

    ux = np.sort(np.unique(xs))
    gaps = np.diff(ux)
    clusters: list[np.ndarray] = []
    if len(gaps) > 0 and gaps.max() > 10:
        split_x = ux[np.argmax(gaps)] + gaps.max() / 2.0
        clusters.append(blue & (np.arange(w)[None, :] < split_x))
        clusters.append(blue & (np.arange(w)[None, :] >= split_x))
    else:
        clusters.append(blue)

    rf = arr[..., 0].astype(np.float32)
    gf = arr[..., 1].astype(np.float32)
    bf = arr[..., 2].astype(np.float32)
    af = arr[..., 3].astype(np.float32)
    luma = 0.299 * rf + 0.587 * gf + 0.114 * bf
    sat = np.maximum(np.maximum(rf, gf), bf) - np.minimum(np.minimum(rf, gf), bf)
    roi_y, roi_x = np.mgrid[0:h, 0:w]

    pupils_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    clip_path = QPainterPath()
    eye_infos: list[tuple[np.ndarray, tuple[int, int, int], tuple[int, int, int], float, float]] = []

    for cl in clusters:
        ys_c, xs_c = np.where(cl)
        if len(xs_c) < 15:
            continue

        bx0 = max(0, int(xs_c.min()) - 4)
        bx1 = min(w - 1, int(xs_c.max()) + 4)
        by0 = max(0, int(ys_c.min()) - 14)
        by1 = min(h - 1, int(ys_c.max()) + 3)
        in_box = (roi_x >= bx0) & (roi_x <= bx1) & (roi_y >= by0) & (roi_y <= by1)

        is_blue = (af > 120) & ((bf - rf) > 12) & (bf > 95)
        is_dark = (af > 120) & (luma < 92)
        is_white_hl = (af > 120) & (luma > 210) & (sat < 35)

        non_eye_barrier = (af < 120) | ((~is_blue) & (~is_dark) & (~is_white_hl))
        border_seeds = np.zeros((h, w), dtype=bool)
        border_seeds[by0, bx0 : bx1 + 1] = True
        border_seeds[by1, bx0 : bx1 + 1] = True
        border_seeds[by0 : by1 + 1, bx0] = True
        border_seeds[by0 : by1 + 1, bx1] = True
        outer_fur = _flood_fill_bool(in_box & non_eye_barrier, border_seeds)

        fur_touch = _dilate1(outer_fur)
        eyelid_outer = is_dark & fur_touch
        fur_2px = _dilate1(fur_touch)

        interior_allowed = (
            in_box & (~outer_fur) & (~eyelid_outer) & (~fur_touch) & (is_blue | is_dark | is_white_hl | (luma > 160))
        )
        cavity = _flood_fill_bool(interior_allowed, cl & (~fur_touch))
        cavity = (cavity & (~(is_dark & fur_2px))) | (cl & (~fur_touch))
        cavity = _flood_fill_bool(in_box & (~outer_fur) & (~eyelid_outer) & (~fur_touch), cavity)

        cy_idx, cx_idx = np.where(cavity)
        if len(cx_idx) < 25:
            continue

        erx = max(5.0, (cx_idx.max() - cx_idx.min() + 1) * 0.5)
        ery = max(5.0, (cy_idx.max() - cy_idx.min() + 1) * 0.5)

        # Extract the exact original hand-drawn dark pupil + white catchlight pixels!
        not_blue = (bf - rf) < 24
        dark_a = np.clip((118.0 - luma) / 48.0, 0.0, 1.0) * not_blue.astype(np.float32)
        hl_a = np.clip((luma - 190.0) / 35.0, 0.0, 1.0) * (sat < 45).astype(np.float32)
        near_dark = _dilate1(_dilate1(cavity & (luma < 85)))
        hl_a = np.where(near_dark, hl_a, 0.0)
        pupil_a = np.where(cavity, np.maximum(dark_a, hl_a), 0.0)

        pupils_rgba[cavity, :3] = arr[cavity, :3]
        pupils_rgba[cavity, 3] = np.clip(pupil_a[cavity] * 255.0, 0.0, 255.0).astype(np.uint8)

        b_ys, b_xs = np.where(cl)
        b_rgb = arr[b_ys, b_xs, :3].astype(np.float32)
        b_luma = 0.299 * b_rgb[:, 0] + 0.587 * b_rgb[:, 1] + 0.114 * b_rgb[:, 2]
        lo_idx = np.argsort(b_luma)
        top_rgb = tuple(int(v) for v in np.median(b_rgb[lo_idx[: max(1, len(lo_idx) // 3)]], axis=0))
        bot_rgb = tuple(int(v) for v in np.median(b_rgb[lo_idx[int(len(lo_idx) * 0.65) :]], axis=0))

        # Restrained natural travel so pupils never collide asymmetrically with eyelids or look cross-eyed!
        max_tx = max(1.6, min(3.0, erx * 0.24))
        max_ty = max(1.3, min(2.2, ery * 0.19))
        eye_infos.append((cavity, top_rgb, bot_rgb, max_tx, max_ty))

    if not eye_infos:
        return None, QPainterPath(), 0, 0.0, 0.0

    # Enforce strict binocular parallelism: both eyes ALWAYS shift by the exact same vector!
    shared_tx = min(info[3] for info in eye_infos)
    shared_ty = min(info[4] for info in eye_infos)

    for cavity, top_rgb, bot_rgb, _, _ in eye_infos:
        _add_mask_to_path(clip_path, cavity)
        cy_idx, cx_idx = np.where(cavity)
        y_min, y_max = float(cy_idx.min()), float(cy_idx.max())
        y_span = max(1.0, y_max - y_min)
        t = np.clip((roi_y[cavity] - y_min) / y_span, 0.0, 1.0)
        ao = np.where(t < 0.22, 0.78 + 0.22 * (t / 0.22), 1.0)
        g_t = np.power(t, 0.85)
        for ch in range(3):
            c_val = (top_rgb[ch] * (1.0 - g_t) + bot_rgb[ch] * g_t) * ao
            arr[cy_idx, cx_idx, ch] = np.clip(c_val, 0, 255).astype(np.uint8)
        arr[cy_idx, cx_idx, 3] = 255

    return _rgba_to_qimage(pupils_rgba), clip_path, len(eye_infos), shared_tx, shared_ty


def _split_head_and_body(
    arr_u8: np.ndarray,
    spec: HeadRigSpec,
    is_sweater: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Split clean-iris sprite into seamless (body_rgba, head_rgba) with zero-gap neck plug."""
    arr = arr_u8.astype(np.float32)
    h, w, _ = arr.shape
    yy, xx = np.mgrid[0:h, 0:w]

    r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    opaque = a > 12

    eff_neck_y = spec.neck_y + (10.0 if is_sweater else 0.0)
    norm_dx = (xx - spec.neck_cx) / max(24.0, spec.cheek_half_w)
    seam_y = eff_neck_y - spec.chin_curve * np.clip(norm_dx * norm_dx, 0.0, 1.4)

    collar_block = np.zeros((h, w), dtype=bool)
    if is_sweater:
        is_orange = (a > 60) & (r > 165) & ((r - b) > 82) & ((g - b) > 42) & (yy > spec.neck_y - 36)
        for x in range(w):
            oy = np.where(is_orange[:, x])[0]
            if len(oy) > 0:
                top_o = int(oy.min())
                collar_block[max(0, top_o - 2) :, x] = True

    above_seam = opaque & (yy <= seam_y + 3.0) & (~collar_block)
    seed = np.zeros((h, w), dtype=bool)
    sx = int(round(max(0, min(w - 1, spec.neck_cx))))
    sy = int(round(max(0, min(h - 1, spec.neck_y - 38))))
    seed[max(0, sy - 12) : min(h, sy + 12), max(0, sx - 16) : min(w, sx + 16)] = True
    head_cc = _flood_fill_bool(above_seam, seed)

    whisker_halo = _dilate1(_dilate1(_dilate1(head_cc))) & (~collar_block) & (yy <= seam_y + 3.0)
    head_region = head_cc | (whisker_halo & (a > 0))

    if is_sweater:
        head_m = np.where(head_region, 1.0, 0.0).astype(np.float32)
        collar_touch = _dilate1(collar_block) & head_region
        head_m = np.where(collar_touch, 0.85, head_m)
    else:
        feather_h = 9.0
        head_m = np.where(head_region, np.clip((seam_y + feather_h * 0.45 - yy) / feather_h, 0.0, 1.0), 0.0)

    head_arr = arr.copy()
    head_arr[..., 3] = arr[..., 3] * head_m

    body_arr = arr.copy()
    if is_sweater:
        erase_head = np.where(head_region, 1.0, 0.0)
    else:
        erase_head = np.where(head_region, np.clip((seam_y + 2.0 - yy) / 5.0, 0.0, 1.0), 0.0)
    body_arr[..., 3] = arr[..., 3] * (1.0 - erase_head)

    plug_half_w = spec.cheek_half_w * (0.64 if is_sweater else 0.62)
    x_min_plug = max(0, int(spec.neck_cx - plug_half_w))
    x_max_plug = min(w, int(spec.neck_cx + plug_half_w))
    for x in range(x_min_plug, x_max_plug):
        base_sy = int(round(spec.neck_y - spec.chin_curve * min(1.2, ((x - spec.neck_cx) / max(24.0, spec.cheek_half_w)) ** 2)))
        if is_sweater:
            col_ys = np.where(collar_block[:, x] & (a[:, x] > 140))[0]
            sy_top = int(col_ys.min()) if len(col_ys) > 0 else base_sy
            fur_y = max(0, sy_top - 4)
            if arr[fur_y, x, 3] > 180 and (arr[fur_y, x, 0] + arr[fur_y, x, 1] + arr[fur_y, x, 2]) > 300:
                col = arr[fur_y, x, :3] * 0.90
            else:
                col = np.array([218.0, 204.0, 186.0], dtype=np.float32)
        else:
            sy_top = base_sy
            sample_y = min(h - 1, max(0, sy_top + 4))
            if arr[sample_y, x, 3] <= 160:
                continue
            col = arr[sample_y, x, :3] * 0.98

        edge_t = abs(x - spec.neck_cx) / max(1.0, plug_half_w)
        horiz_fade = max(0.0, 1.0 - (edge_t ** 4))
        max_dy = int(round(20 * (1.0 - 0.40 * edge_t * edge_t)))
        for dy in range(-2, max_dy + 1):
            ty = sy_top - dy
            if ty < 0 or ty >= h:
                continue
            if dy < 0 and body_arr[ty, x, 3] > 200:
                continue
            if arr[ty, x, 3] > 140:
                vert_fade = 1.0 if dy <= 12 else max(0.0, 1.0 - (dy - 12) / max(1.0, float(max_dy - 12)))
                plug_a = 255.0 * vert_fade * horiz_fade
                if plug_a > body_arr[ty, x, 3]:
                    body_arr[ty, x, :3] = col
                    body_arr[ty, x, 3] = plug_a

    return np.clip(body_arr, 0, 255).astype(np.uint8), np.clip(head_arr, 0, 255).astype(np.uint8)


def build_sprite_face_rig(sprite_name: str, base_image: QImage) -> SpriteFaceRig:
    """Build cached face/head/pupil rig lazily for a sprite QImage."""
    arr = _qimage_to_rgba(base_image)
    pupils_img, clip_path, eye_count, max_tx, max_ty = _extract_eyes_in_place(arr)
    spec = get_head_spec(sprite_name)
    if spec is None:
        return SpriteFaceRig(
            spec=None,
            body_img=_rgba_to_qimage(arr),
            head_img=None,
            pupils_img=pupils_img,
            eyes_clip_path=clip_path,
            eye_count=eye_count,
            eye_max_tx=max_tx,
            eye_max_ty=max_ty,
        )

    is_sweater = "sweater" in sprite_name
    body_arr, head_arr = _split_head_and_body(arr, spec, is_sweater=is_sweater)
    return SpriteFaceRig(
        spec=spec,
        body_img=_rgba_to_qimage(body_arr),
        head_img=_rgba_to_qimage(head_arr),
        pupils_img=pupils_img,
        eyes_clip_path=clip_path,
        eye_count=eye_count,
        eye_max_tx=max_tx,
        eye_max_ty=max_ty,
    )


def apply_head_transform(
    painter: QPainter,
    spec: HeadRigSpec,
    draw_x: float,
    draw_y: float,
    scale: float,
    head_x: float,
    head_y: float,
) -> None:
    """Apply smooth neck-pivoted head turn, tilt, nod, and subtle 2.5D perspective onto `painter`."""
    px = draw_x + spec.neck_cx * scale
    py = draw_y + spec.neck_y * scale
    tx = head_x * spec.max_head_tx * scale
    ty = head_y * spec.max_head_ty * scale
    rot = head_x * spec.max_head_rot
    sx = 1.0 - abs(head_x) * 0.028
    sy = 1.0 - head_y * 0.018
    shx = head_x * 0.020

    painter.translate(px + tx, py + ty)
    if abs(rot) > 0.01:
        painter.rotate(rot)
    painter.setTransform(QTransform(sx, 0.0, shx, sy, 0.0, 0.0), combine=True)
    painter.translate(-px, -py)


def paint_tracking_pupils(
    painter: QPainter,
    rig: SpriteFaceRig,
    pm_pupils: QPixmap | None,
    draw_x: float,
    draw_y: float,
    scale: float,
    eye_x: float,
    eye_y: float,
) -> None:
    """Draw original hand-drawn pupils shifted in strict binocular parallel inside the eyelid cavities."""
    if not rig.has_eyes or pm_pupils is None:
        return

    mag = math.hypot(eye_x, eye_y)
    ux = eye_x / mag if mag > 1.0 else eye_x
    uy = eye_y / mag if mag > 1.0 else eye_y
    dx_px = ux * rig.eye_max_tx * scale
    dy_px = uy * rig.eye_max_ty * scale

    painter.save()
    clip_path = QTransform().translate(draw_x, draw_y).scale(scale, scale).map(rig.eyes_clip_path)
    painter.setClipPath(clip_path)
    painter.drawPixmap(QPointF(draw_x + dx_px, draw_y + dy_px), pm_pupils)
    painter.restore()
