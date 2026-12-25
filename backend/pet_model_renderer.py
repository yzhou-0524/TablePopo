"""Illustrated 2-Pass 2D Full-Body Articulated Chibi Pet Model Renderer + 8-Outfit Wardrobe + Multi-Photo Fusion.

Upgrades over v1:
- Multi-photo feature fusion (1-4 photos: front + side/full-body + back/markings) for accurate coat,
  pattern (solid / bicolor / tabby / pointed / spotted), white socks, eye color, fluffiness & leg build.
- Sculpted storybook chibi limbs: plump thigh haunches (大鸡腿), curved knee/elbow bends with fur tufts,
  tapered ankles, volumetric 3-tone cel-shading, natural white socks / tabby stripes, and scalloped 3-toe paws!
- Full 8-outfit wardrobe rendered at exact anatomical Z-layers (behind front paws & head, tailored to sitting,
  walking, splooting, curled sleeping, mid-air struggle, and full-body desk keyboard + live mouse rig!).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image, ImageDraw

OUT_SIZE = 320
SS = 2  # 2x supersampling (640x640 -> 320x320 LANCZOS)
S = OUT_SIZE * SS
INK = (68, 46, 38, 255)


OUTFIT_CATALOG: list[dict[str, str]] = [
    {"id": "none", "name": "原生毛绒", "icon": "🐾", "speech": "脱掉衣服最自在，毛绒绒原生态~"},
    {"id": "bear_hoodie", "name": "小熊卫衣", "icon": "🧸", "speech": "穿上焦糖小熊卫衣，暖呼呼超软萌！"},
    {"id": "sailor", "name": "海军水手", "icon": "⚓", "speech": "水手领系好啦！今天也要元气出航~"},
    {"id": "strawberry", "name": "草莓甜心", "icon": "🍓", "speech": "甜甜的草莓小毛衣，是不是超级可爱！"},
    {"id": "bee", "name": "小蜜蜂装", "icon": "🐝", "speech": "嗡嗡嗡~ 勤劳小蜜蜂陪你努力搬砖！"},
    {"id": "work_tie", "name": "打工领带", "icon": "👔", "speech": "领带工牌戴齐啦，今天也是模范打工人！"},
    {"id": "scarf", "name": "红格围巾", "icon": "🧣", "speech": "围上红格子暖围巾，冬天完全不怕冷~"},
    {"id": "frog_cape", "name": "青蛙斗篷", "icon": "🐸", "speech": "呱呱！披上小青蛙斗篷卖萌成功~"},
]
VALID_OUTFIT_IDS = {item["id"] for item in OUTFIT_CATALOG}


@dataclass
class PetCoat:
    main: tuple[int, int, int]        # Primary coat fur
    belly: tuple[int, int, int]       # Chest / muzzle / blaze
    paw_fur: tuple[int, int, int]     # Lower leg sock / mitten color
    shadow: tuple[int, int, int]      # Volumetric shadow tone
    highlight: tuple[int, int, int]   # Soft sunlit top highlight
    accent: tuple[int, int, int]      # Stripes / spots / ear tips / tail rings
    ear_inner: tuple[int, int, int]   # Soft warm peach-pink inner ear
    eye: tuple[int, int, int]         # Expressive iris color
    nose: tuple[int, int, int]        # Nose color
    pad: tuple[int, int, int]         # Paw pad color
    pattern: str = "bicolor"          # solid | bicolor | tabby | pointed | spotted
    has_blaze: bool = True            # White forehead/muzzle blaze
    has_tabby_m: bool = False         # Tabby forehead M
    has_socks: bool = True            # Cute distinct lower-leg socks
    fluffy: bool = False              # Extra fluffy cheek/chest/tail tufts
    short_legs: bool = False          # Extra chunky short corgi/munchkin legs


def _clamp(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _tint(rgb: tuple[int, int, int], mul: float) -> tuple[int, int, int]:
    return (_clamp(rgb[0] * mul), _clamp(rgb[1] * mul), _clamp(rgb[2] * mul))


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        _clamp(a[0] * (1.0 - t) + b[0] * t),
        _clamp(a[1] * (1.0 - t) + b[1] * t),
        _clamp(a[2] * (1.0 - t) + b[2] * t),
    )


def _rgba(rgb: tuple[int, int, int], a: int = 255) -> tuple[int, int, int, int]:
    return (rgb[0], rgb[1], rgb[2], a)


def _sample_single_photo_fg(photo_path: Path) -> tuple[np.ndarray, float, float]:
    """Extract foreground pixels, lower-region brightness ratio (socks cue), and texture variance (fluff/tabby cue)."""
    raw = Image.open(photo_path).convert("RGB")
    w, h = raw.size
    side = min(w, h)
    left = int((w - side) * 0.5)
    top = int((h - side) * 0.22)
    crop = raw.crop((left, top, left + side, top + side)).resize((160, 160), Image.Resampling.LANCZOS)
    arr = np.asarray(crop, dtype=np.float32)

    # Border ring = background/wall estimate
    border = np.concatenate(
        [
            arr[:10, :, :].reshape(-1, 3),
            arr[-10:, :, :].reshape(-1, 3),
            arr[:, :10, :].reshape(-1, 3),
            arr[:, -10:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border, axis=0)

    center = arr[20:146, 22:138]
    dist_bg = np.linalg.norm(center - bg_med[None, None, :], axis=2)
    fg_mask = dist_bg > 26.0
    fg = center[fg_mask]
    if len(fg) < 220:
        fg = center.reshape(-1, 3)

    # Lower band brightness (detects white chest / white socks on full-body photos!)
    lower = arr[102:148, 30:130]
    lower_dist = np.linalg.norm(lower - bg_med[None, None, :], axis=2)
    lower_fg = lower[lower_dist > 24.0]
    if len(lower_fg) < 40:
        lower_fg = lower.reshape(-1, 3)
    lower_lum = 0.299 * lower_fg[:, 0] + 0.587 * lower_fg[:, 1] + 0.114 * lower_fg[:, 2]
    white_sock_ratio = float(np.mean(lower_lum > 188.0))

    # Local luminance gradient energy inside foreground (detects striped tabby / fluffy texture)
    gray = 0.299 * center[:, :, 0] + 0.587 * center[:, :, 1] + 0.114 * center[:, :, 2]
    gx = np.abs(np.diff(gray, axis=1))
    gy = np.abs(np.diff(gray, axis=0))
    texture_energy = float(np.mean(gx) + np.mean(gy))

    return fg, white_sock_ratio, texture_energy


def extract_pet_coat_multi(
    photo_paths: Iterable[Path],
    style_id: str = "sticker",
    species: str = "auto",
) -> tuple[PetCoat, str, dict]:
    """Fuse 1-4 photos of the same pet for accurate coat, socks, markings, fluffiness & species detection."""
    paths = [Path(p) for p in photo_paths if Path(p).is_file()]
    if not paths:
        raise ValueError("At least one valid photo path is required")

    fg_chunks: list[np.ndarray] = []
    sock_ratios: list[float] = []
    tex_scores: list[float] = []
    for p in paths[:4]:
        fg, sr, te = _sample_single_photo_fg(p)
        fg_chunks.append(fg)
        sock_ratios.append(sr)
        tex_scores.append(te)

    fg_all = np.concatenate(fg_chunks, axis=0)
    avg_sock_ratio = float(np.mean(sock_ratios))
    avg_tex = float(np.mean(tex_scores))

    cmax = fg_all.max(axis=1)
    cmin = fg_all.min(axis=1)
    sat = (cmax - cmin) / np.maximum(cmax, 1.0)
    lum = 0.299 * fg_all[:, 0] + 0.587 * fg_all[:, 1] + 0.114 * fg_all[:, 2]

    colorful = fg_all[(sat > 0.19) & (lum > 50) & (lum < 232)]
    bright_frac = float(np.mean(lum > 195))
    dark_frac = float(np.mean(lum < 78))

    if len(colorful) >= max(80, int(len(fg_all) * 0.13)):
        main_raw = np.median(colorful, axis=0)
        m_avg = main_raw.mean()
        main_raw = m_avg + (main_raw - m_avg) * 1.14
    else:
        mid_fg = fg_all[(lum > 46) & (lum < 236)]
        if len(mid_fg) < 40:
            mid_fg = fg_all
        main_raw = np.median(mid_fg, axis=0)

    main_rgb = (_clamp(main_raw[0]), _clamp(main_raw[1]), _clamp(main_raw[2]))

    bright_fg = fg_all[lum >= np.percentile(lum, 76)]
    if len(bright_fg) < 30:
        bright_fg = fg_all
    belly_raw = np.median(bright_fg, axis=0)
    belly_rgb = _blend((_clamp(belly_raw[0]), _clamp(belly_raw[1]), _clamp(belly_raw[2])), (254, 249, 241), 0.54)

    # Style palette harmonizing
    if style_id == "chibi":
        main_rgb = _blend(main_rgb, (255, 212, 220), 0.11)
        belly_rgb = _blend(belly_rgb, (255, 247, 250), 0.35)
    elif style_id == "cozy":
        main_rgb = _blend(main_rgb, (242, 214, 178), 0.13)

    resolved_species = species if species in ("cat", "dog") else "cat"
    warm_gold = main_rgb[0] > 168 and main_rgb[1] > 105 and (main_rgb[0] - main_rgb[2]) > 50
    bright_white = belly_rgb[0] > 232 and belly_rgb[1] > 226 and belly_rgb[2] > 216
    if species == "auto":
        resolved_species = "dog" if (warm_gold and bright_white) else "cat"

    # Infer coat pattern from fused multi-photo statistics
    has_socks = avg_sock_ratio > 0.22 or (bright_frac > 0.16 and warm_gold)
    fluffy = avg_tex > 18.0
    if dark_frac > 0.16 and bright_frac > 0.24 and len(colorful) < len(fg_all) * 0.25:
        pattern = "spotted"  # Tuxedo / cow-cat / spotted
        pattern_cn = "奶牛/双色斑纹"
    elif resolved_species == "cat" and avg_tex > 16.5 and not warm_gold:
        pattern = "tabby"
        pattern_cn = "虎斑/狸花条纹"
    elif resolved_species == "cat" and dark_frac > 0.12 and main_rgb[0] > 165 and main_rgb[2] > 140:
        pattern = "pointed"
        pattern_cn = "重点色手套"
    elif bright_frac > 0.16 or has_socks:
        pattern = "bicolor"
        pattern_cn = "金白双色·白袜子" if warm_gold else "双色围脖·白袜子"
    else:
        pattern = "solid"
        pattern_cn = "纯色毛绒"

    shadow_rgb = _tint(main_rgb, 0.85)
    highlight_rgb = _blend(main_rgb, (255, 250, 240), 0.18)
    accent_rgb = _tint(main_rgb, 0.56)
    if pattern == "pointed":
        paw_fur = _blend(accent_rgb, (96, 78, 68), 0.45)
        has_socks = True
    elif has_socks:
        paw_fur = belly_rgb
    else:
        paw_fur = _blend(main_rgb, belly_rgb, 0.32)

    ear_inner = _blend(belly_rgb, (246, 174, 170), 0.52)
    pad_rgb = (224, 146, 148) if (has_socks and resolved_species == "cat") else (96, 68, 58)

    if resolved_species == "dog":
        eye_rgb = (84, 54, 38)
        nose_rgb = (64, 46, 40)
        has_blaze = True
        has_tabby_m = False
        short_legs = warm_gold and bright_white
    else:
        blue_mask = (fg_all[:, 2] > fg_all[:, 0] + 18) & (fg_all[:, 2] > 105)
        amber_mask = (fg_all[:, 0] > 170) & (fg_all[:, 1] > 125) & (fg_all[:, 2] < 95)
        if blue_mask.sum() > 25:
            eye_rgb = (102, 154, 198)
        elif amber_mask.sum() > 60:
            eye_rgb = (176, 128, 54)
        else:
            eye_rgb = (114, 160, 194)
        nose_rgb = (214, 134, 124)
        has_blaze = pattern in ("bicolor", "spotted") and bright_frac > 0.28
        has_tabby_m = pattern in ("tabby", "pointed")
        short_legs = False

    coat = PetCoat(
        main=main_rgb,
        belly=belly_rgb,
        paw_fur=paw_fur,
        shadow=shadow_rgb,
        highlight=highlight_rgb,
        accent=accent_rgb,
        ear_inner=ear_inner,
        eye=eye_rgb,
        nose=nose_rgb,
        pad=pad_rgb,
        pattern=pattern,
        has_blaze=has_blaze,
        has_tabby_m=has_tabby_m,
        has_socks=has_socks,
        fluffy=fluffy,
        short_legs=short_legs,
    )

    n_photos = min(4, len(paths))
    confidence = min(96, 72 + (n_photos - 1) * 8)
    analysis = {
        "photoCount": n_photos,
        "detectedSpecies": resolved_species,
        "speciesLabel": "柯基/萌狗" if resolved_species == "dog" else "萌猫体型",
        "pattern": pattern,
        "patternLabel": pattern_cn,
        "hasSocks": has_socks,
        "fluffy": fluffy,
        "confidence": confidence,
        "tip": (
            f"已融合 {n_photos} 张照片特征（准确度 {confidence}%）· {pattern_cn}"
            if n_photos > 1
            else f"单图特征提取（准确度 {confidence}%）· 再补 1~3 张侧面/全身照可让四肢和花纹更还原"
        ),
    }
    return coat, resolved_species, analysis


def extract_pet_coat(photo_path: Path, style_id: str = "sticker", species: str = "auto") -> tuple[PetCoat, str]:
    coat, sp, _ = extract_pet_coat_multi([photo_path], style_id=style_id, species=species)
    return coat, sp


# --- Illustrated Curve & Sculpted Anatomy Helpers ---

def _p(x: float, y: float) -> tuple[float, float]:
    return (x * SS, y * SS)


def _sample_curve_with_tangents(pts: list[tuple[float, float]], steps: int = 24) -> list[tuple[float, float, float, float]]:
    """Sample curve points (in logical 320px coords) along with unit normal vectors (nx, ny)."""
    raw: list[tuple[float, float]] = []
    if len(pts) == 3:
        p0, p1, p2 = pts
        for i in range(steps + 1):
            t = i / float(steps)
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            raw.append((x, y))
    else:
        seg_steps = max(8, steps // max(1, len(pts) - 1))
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            for j in range(seg_steps):
                t = j / float(seg_steps)
                raw.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
        raw.append(pts[-1])

    out: list[tuple[float, float, float, float]] = []
    n = len(raw)
    for i, (x, y) in enumerate(raw):
        i0 = max(0, i - 1)
        i1 = min(n - 1, i + 1)
        dx = raw[i1][0] - raw[i0][0]
        dy = raw[i1][1] - raw[i0][1]
        length = math.hypot(dx, dy) or 1.0
        # Normal perpendicular to tangent
        nx, ny = -dy / length, dx / length
        out.append((x, y, nx, ny))
    return out


def _limb_radius_profile(t: float, base_w: float, kind: str) -> float:
    """Anatomical sculpted radius along a limb (0=hip/shoulder -> 1=wrist/ankle)."""
    half = base_w * 0.5
    if kind == "hind":
        # Plump furry drumstick thigh at top (1.42x), smooth hock bend at mid (0.94x), cute tapered ankle (0.74x)!
        thigh = 0.44 * math.exp(-((t - 0.18) / 0.28) ** 2)
        hock = 0.08 * math.exp(-((t - 0.56) / 0.14) ** 2)
        taper = 1.02 - 0.28 * (t ** 1.15)
        return half * (taper + thigh + hock)
    if kind == "tail":
        # Fluffy plume tail: slightly narrower base -> lush thick mid -> soft brush tip!
        plume = 0.28 * math.sin(math.pi * min(1.0, t * 1.08))
        tip = 1.0 - 0.34 * (t ** 2.1)
        return half * (tip + plume)
    # Front leg: broad soft shoulder (1.24x) -> gentle elbow fullness (1.03x) -> dainty wrist (0.76x)
    shoulder = 0.26 * math.exp(-((t - 0.12) / 0.24) ** 2)
    elbow = 0.10 * math.exp(-((t - 0.46) / 0.16) ** 2)
    taper = 1.00 - 0.24 * (t ** 1.1)
    return half * (taper + shoulder + elbow)


def _draw_sculpted_tube(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    base_w: float,
    color: tuple[int, int, int, int],
    kind: str = "front",
    extra_r: float = 0.0,
    t_start: float = 0.0,
    t_end: float = 1.0,
    offset_normal: float = 0.0,
) -> None:
    samples = _sample_curve_with_tangents(pts, steps=26)
    n = max(1, len(samples) - 1)
    for i, (x, y, nx, ny) in enumerate(samples):
        t = i / float(n)
        if t < t_start or t > t_end:
            continue
        r = _limb_radius_profile(t, base_w, kind) + extra_r
        cx = (x + nx * offset_normal) * SS
        cy = (y + ny * offset_normal) * SS
        rs = r * SS
        draw.ellipse([cx - rs, cy - rs, cx + rs, cy + rs], fill=color)


def _draw_fur_tuft(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    angle_rad: float,
    size: float,
    fill: tuple[int, int, int, int],
    draw_outline: bool = True,
) -> None:
    """Small hand-drawn curved fur tuft triangle to break geometric smoothness!"""
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    px, py = -sa, ca
    tip = _p(x + ca * size, y + sa * size)
    b1 = _p(x + px * size * 0.48, y + py * size * 0.48)
    b2 = _p(x - px * size * 0.48, y - py * size * 0.48)
    if draw_outline:
        tip_o = _p(x + ca * (size + 3.2), y + sa * (size + 3.2))
        b1_o = _p(x + px * (size * 0.56 + 2.4), y + py * (size * 0.56 + 2.4))
        b2_o = _p(x - px * (size * 0.56 + 2.4), y - py * (size * 0.56 + 2.4))
        draw.polygon([b1_o, tip_o, b2_o], fill=INK)
    draw.polygon([b1, tip, b2], fill=fill)


def _draw_sculpted_paw(
    draw: ImageDraw.ImageDraw,
    paw: tuple[float, float],
    coat: PetCoat,
    show_pads: bool,
    outline: float = 3.0,
    rx: float = 15.5,
    ry: float = 11.5,
    angle_deg: float = 0.0,
    pass_mode: str = "both",  # "outline" | "fill" | "both"
) -> None:
    """Rich 3-toe scalloped chibi paw with soft toe beans or curved toe clefts + highlight!"""
    px, py = paw
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def rot(dx: float, dy: float) -> tuple[float, float]:
        return (px + dx * ca - dy * sa, py + dx * sa + dy * ca)

    # 3 plump overlapping toe bulbs + main palm base (snug organic spacing)
    toe_specs = [
        (-rx * 0.42, ry * 0.22, rx * 0.40, ry * 0.56),
        (0.0, ry * 0.28, rx * 0.44, ry * 0.62),
        (rx * 0.42, ry * 0.22, rx * 0.40, ry * 0.56),
    ]

    if pass_mode in ("outline", "both"):
        # Outer unified silhouette of palm + 3 scalloped toes
        draw.ellipse(
            [(px - rx * 0.92 - outline) * SS, (py - ry * 0.86 - outline) * SS, (px + rx * 0.92 + outline) * SS, (py + ry * 0.78 + outline) * SS],
            fill=INK,
        )
        for dx, dy, trx, try_ in toe_specs:
            tx, ty = rot(dx, dy)
            draw.ellipse(
                [(tx - trx - outline) * SS, (ty - try_ - outline) * SS, (tx + trx + outline) * SS, (ty + try_ + outline) * SS],
                fill=INK,
            )

    if pass_mode in ("fill", "both"):
        paw_col = _rgba(coat.paw_fur)
        paw_shd = _rgba(_tint(coat.paw_fur, 0.90))
        # Palm + slight bottom shading
        draw.ellipse(
            [(px - rx * 0.92) * SS, (py - ry * 0.86) * SS, (px + rx * 0.92) * SS, (py + ry * 0.78) * SS],
            fill=paw_shd,
        )
        draw.ellipse(
            [(px - rx * 0.88) * SS, (py - ry * 0.88) * SS, (px + rx * 0.88) * SS, (py + ry * 0.48) * SS],
            fill=paw_col,
        )
        for dx, dy, trx, try_ in toe_specs:
            tx, ty = rot(dx, dy)
            draw.ellipse([(tx - trx) * SS, (ty - try_) * SS, (tx + trx) * SS, (ty + try_) * SS], fill=paw_col)

        if show_pads:
            # Cute heart/clover main paw pad + 3 plump glossy toe beans!
            mx, my = rot(0.0, ry * 0.14)
            draw.ellipse([(mx - rx * 0.38) * SS, (my - ry * 0.34) * SS, (mx + rx * 0.38) * SS, (my + ry * 0.40) * SS], fill=_rgba(coat.pad))
            draw.ellipse([(mx - rx * 0.20) * SS, (my - ry * 0.18) * SS, (mx - rx * 0.04) * SS, (my - ry * 0.02) * SS], fill=(255, 255, 255, 110))
            for bx, by in ((-rx * 0.44, -ry * 0.38), (0.0, -ry * 0.56), (rx * 0.44, -ry * 0.38)):
                tx, ty = rot(bx, by)
                draw.ellipse([(tx - 3.1) * SS, (ty - 2.9) * SS, (tx + 3.1) * SS, (ty + 2.9) * SS], fill=_rgba(coat.pad))
                draw.ellipse([(tx - 1.2) * SS, (ty - 1.3) * SS, (tx + 0.3) * SS, (ty + 0.2) * SS], fill=(255, 255, 255, 130))
        else:
            # Crisp curved toe separation lines + tiny soft fur highlight on middle toe
            for sep_x in (-rx * 0.26, rx * 0.26):
                p1 = rot(sep_x, ry * 0.02)
                p2 = rot(sep_x * 1.08, ry * 0.86)
                draw.line([_p(*p1), _p(*p2)], fill=INK, width=int(2.1 * SS))
            hx, hy = rot(-rx * 0.08, -ry * 0.30)
            draw.ellipse([(hx - 3.2) * SS, (hy - 1.8) * SS, (hx + 3.2) * SS, (hy + 1.8) * SS], fill=(255, 255, 255, 110))


def _outfit_sleeve_color(outfit_id: str) -> tuple[int, int, int, int] | None:
    return {
        "bear_hoodie": (106, 70, 50, 255),
        "sailor": (56, 78, 122, 255),
        "strawberry": (252, 194, 206, 255),
        "bee": (250, 204, 52, 255),
        "work_tie": (248, 246, 242, 255),
        "frog_cape": (122, 186, 108, 255),
    }.get(outfit_id)


def _draw_outfit_back(
    draw: ImageDraw.ImageDraw,
    torso: tuple[float, float, float, float],
    outfit_id: str,
    pose_kind: str = "sit",
) -> None:
    """Outfit parts behind the pet's torso (e.g. bee fairy wings, frog cape hem)."""
    tcx, tcy, trx, try_ = torso
    if outfit_id == "bee":
        # Two adorable translucent ice-blue fairy bee wings fluttering behind back!
        wing_y = tcy - try_ * (0.48 if pose_kind in ("walk", "sploot") else 0.34)
        for side in (-1, 1):
            wx = tcx + side * (trx * (0.35 if pose_kind == "walk" else 0.92))
            wy = wing_y - (18 if pose_kind == "walk" else 8)
            rx, ry = (22, 14) if pose_kind == "walk" else (24, 15)
            draw.ellipse(
                [(wx - rx) * SS, (wy - ry) * SS, (wx + rx) * SS, (wy + ry) * SS],
                fill=(218, 244, 255, 210),
                outline=(104, 152, 188, 255),
                width=int(2.4 * SS),
            )
            draw.ellipse(
                [(wx - rx * 0.48) * SS, (wy - ry * 0.45) * SS, (wx + rx * 0.18) * SS, (wy + ry * 0.12) * SS],
                fill=(255, 255, 255, 185),
            )
    elif outfit_id == "frog_cape" and pose_kind in ("sit", "desk", "struggle"):
        # Gently flared matcha-green cape back silhouette
        cape = [
            _p(tcx - trx * 0.94, tcy - try_ * 0.56),
            _p(tcx + trx * 0.94, tcy - try_ * 0.56),
            _p(tcx + trx * 1.18, tcy + try_ * 0.72),
            _p(tcx - trx * 1.18, tcy + try_ * 0.72),
        ]
        draw.polygon(cape, fill=(102, 164, 90, 255), outline=INK)
        draw.line(cape + [cape[0]], fill=INK, width=int(3.0 * SS), joint="curve")


def _draw_outfit_torso(
    draw: ImageDraw.ImageDraw,
    torso: tuple[float, float, float, float],
    outfit_id: str,
    pose_kind: str = "sit",  # sit | walk | sploot | curl | struggle | desk
) -> None:
    """Tailored garment drawn directly onto torso (underneath front paws & head for natural 3D layering!)."""
    if outfit_id == "none":
        return
    tcx, tcy, trx, try_ = torso
    out = 3.0

    if outfit_id == "scarf":
        # Plaid red winter scarf stays around neck only — leaves natural fur torso visible!
        return

    # Base garment coverage ellipse (clipped nicely over torso)
    gx, gy = tcx, tcy - try_ * 0.04
    grx = trx * (0.98 if pose_kind != "sploot" else 0.84)
    gry = try_ * (0.92 if pose_kind not in ("walk", "sploot") else 0.96)

    if outfit_id == "bear_hoodie":
        col = (106, 70, 50, 255)
        shd = (84, 54, 38, 255)
        draw.ellipse([(gx - grx - 1) * SS, (gy - gry - 1) * SS, (gx + grx + 1) * SS, (gy + gry + 1) * SS], fill=shd)
        draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry * 0.78) * SS], fill=col)
        # Creamy hoodie front strip + warm bear belly pouch
        if pose_kind in ("sit", "struggle", "desk"):
            draw.rounded_rectangle(
                [(tcx - 18) * SS, (tcy - try_ * 0.56) * SS, (tcx + 18) * SS, (tcy + try_ * 0.82) * SS],
                radius=int(13 * SS),
                fill=(248, 240, 224, 255),
                outline=(186, 152, 120, 255),
                width=int(1.6 * SS),
            )
            # Cute embroidered golden bear face patch on chest!
            bx, by = tcx, tcy + try_ * 0.14
            for s in (-1, 1):
                draw.ellipse([(bx + s * 9 - 4.5) * SS, (by - 11) * SS, (bx + s * 9 + 4.5) * SS, (by - 2) * SS], fill=(218, 154, 86, 255), outline=INK, width=int(1.5 * SS))
            draw.ellipse([(bx - 11) * SS, (by - 9) * SS, (bx + 11) * SS, (by + 9) * SS], fill=(228, 166, 98, 255), outline=INK, width=int(1.8 * SS))
            draw.ellipse([(bx - 4) * SS, (by - 2) * SS, (bx - 1.5) * SS, (by + 0.5) * SS], fill=INK)
            draw.ellipse([(bx + 1.5) * SS, (by - 2) * SS, (bx + 4) * SS, (by + 0.5) * SS], fill=INK)
            draw.ellipse([(bx - 2.5) * SS, (by + 1) * SS, (bx + 2.5) * SS, (by + 4.5) * SS], fill=INK)
        else:
            # Side cream stripe along belly when walking/splooting
            draw.ellipse([(gx - grx * 0.68) * SS, (gy + gry * 0.16) * SS, (gx + grx * 0.68) * SS, (gy + gry * 0.88) * SS], fill=(248, 240, 224, 255))

    elif outfit_id == "sailor":
        navy = (56, 78, 122, 255)
        navy_shd = (42, 60, 98, 255)
        draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry) * SS], fill=navy_shd)
        draw.ellipse([(gx - grx * 0.96) * SS, (gy - gry * 0.96) * SS, (gx + grx * 0.96) * SS, (gy + gry * 0.72) * SS], fill=navy)
        # Crisp white sailor hem trim
        draw.arc([(gx - grx * 0.92) * SS, (gy - gry * 0.20) * SS, (gx + grx * 0.92) * SS, (gy + gry * 0.88) * SS], start=20, end=160, fill=(252, 252, 255, 255), width=int(3.6 * SS))
        if pose_kind in ("sit", "struggle", "desk"):
            # White bib insert
            bib = [_p(tcx - 22, tcy - try_ * 0.68), _p(tcx + 22, tcy - try_ * 0.68), _p(tcx, tcy + try_ * 0.22)]
            draw.polygon(bib, fill=(252, 252, 255, 255), outline=INK)

    elif outfit_id == "strawberry":
        pink = (252, 194, 206, 255)
        pink_shd = (238, 162, 178, 255)
        draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry) * SS], fill=pink_shd)
        draw.ellipse([(gx - grx * 0.96) * SS, (gy - gry * 0.96) * SS, (gx + grx * 0.96) * SS, (gy + gry * 0.76) * SS], fill=pink)
        # Tiny adorable strawberry prints across the sweater!
        berry_pts = (
            [(tcx, tcy + 8), (tcx - 24, tcy + 16), (tcx + 24, tcy + 16)]
            if pose_kind in ("sit", "struggle", "desk")
            else [(tcx - 16, tcy), (tcx + 14, tcy + 4)]
        )
        for bx, by in berry_pts:
            draw.polygon([_p(bx - 6.5, by - 4), _p(bx + 6.5, by - 4), _p(bx, by + 8.5)], fill=(236, 76, 96, 255), outline=INK)
            draw.polygon([_p(bx - 6, by - 5), _p(bx + 6, by - 5), _p(bx, by - 1)], fill=(96, 176, 86, 255))
            draw.ellipse([(bx - 1.4) * SS, (by - 0.5) * SS, (bx + 1.4) * SS, (by + 2.2) * SS], fill=(255, 236, 170, 255))

    elif outfit_id == "bee":
        yellow = (252, 208, 56, 255)
        stripe = (68, 48, 36, 255)
        draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry) * SS], fill=yellow)
        # Bold cute horizontal/vertical bee stripes!
        if pose_kind in ("walk", "sploot", "curl"):
            for dx in (-grx * 0.42, 0.0, grx * 0.42):
                draw.rounded_rectangle(
                    [(gx + dx - 8) * SS, (gy - gry * 0.86) * SS, (gx + dx + 8) * SS, (gy + gry * 0.86) * SS],
                    radius=int(6 * SS),
                    fill=stripe,
                )
        else:
            for dy in (-gry * 0.34, gry * 0.14, gry * 0.56):
                span = grx * (0.90 if abs(dy) < gry * 0.4 else 0.72)
                draw.rounded_rectangle(
                    [(gx - span) * SS, (gy + dy - 7) * SS, (gx + span) * SS, (gy + dy + 7) * SS],
                    radius=int(6 * SS),
                    fill=stripe,
                )

    elif outfit_id == "work_tie":
        shirt = (250, 248, 244, 255)
        shirt_shd = (228, 230, 236, 255)
        draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry) * SS], fill=shirt_shd)
        draw.ellipse([(gx - grx * 0.96) * SS, (gy - gry * 0.96) * SS, (gx + grx * 0.96) * SS, (gy + gry * 0.76) * SS], fill=shirt)
        if pose_kind in ("sit", "struggle", "desk"):
            # Crisp red necktie + office badge (centered cleanly between sitting paws!)
            tie = [
                _p(tcx - 5.5, tcy - try_ * 0.66),
                _p(tcx + 5.5, tcy - try_ * 0.66),
                _p(tcx + 11.5, tcy + try_ * 0.22),
                _p(tcx, tcy + try_ * 0.54),
                _p(tcx - 11.5, tcy + try_ * 0.22),
            ]
            draw.polygon(tie, fill=(214, 62, 68, 255), outline=INK)
            draw.line(tie + [tie[0]], fill=INK, width=int(2.2 * SS))
            draw.line([_p(tcx - 7, tcy - 4), _p(tcx + 8, tcy + 8)], fill=(250, 214, 110, 255), width=int(2.8 * SS))
            # Cute little employee ID badge on right chest!
            ix, iy = tcx + 23, tcy + 2
            draw.rounded_rectangle([(ix - 10) * SS, (iy - 7) * SS, (ix + 10) * SS, (iy + 7) * SS], radius=int(2.6 * SS), fill=(255, 255, 255, 255), outline=(74, 128, 198, 255), width=int(2.0 * SS))
            draw.rectangle([(ix - 7) * SS, (iy - 4) * SS, (ix - 1) * SS, (iy + 3) * SS], fill=(134, 186, 238, 255))
            draw.line([_p(ix + 1, iy - 2), _p(ix + 7, iy - 2)], fill=(120, 128, 142, 255), width=int(1.6 * SS))
            draw.line([_p(ix + 1, iy + 2), _p(ix + 6, iy + 2)], fill=(120, 128, 142, 255), width=int(1.6 * SS))
        else:
            # Cute shirt button line & pocket on side view!
            px, py = tcx + grx * 0.18, tcy - 2
            draw.rounded_rectangle([(px - 11) * SS, (py - 8) * SS, (px + 11) * SS, (py + 8) * SS], radius=int(3 * SS), fill=(240, 242, 248, 255), outline=(140, 152, 174, 255), width=int(1.8 * SS))
            draw.line([_p(px - 7, py - 4), _p(px - 3, py - 10)], fill=(214, 62, 68, 255), width=int(3.0 * SS))

    elif outfit_id == "frog_cape":
        green = (122, 188, 108, 255)
        green_shd = (98, 160, 86, 255)
        draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry) * SS], fill=green_shd)
        draw.ellipse([(gx - grx * 0.96) * SS, (gy - gry * 0.96) * SS, (gx + grx * 0.96) * SS, (gy + gry * 0.74) * SS], fill=green)
        # Soft creamy frog belly circle
        if pose_kind in ("sit", "struggle", "desk"):
            draw.ellipse([(tcx - 24) * SS, (tcy - 10) * SS, (tcx + 24) * SS, (tcy + try_ * 0.76) * SS], fill=(238, 246, 214, 255))

    # Clean outer hem outline so garment pops crisply
    draw.ellipse([(gx - grx) * SS, (gy - gry) * SS, (gx + grx) * SS, (gy + gry) * SS], outline=INK, width=int(out * SS))


def _draw_outfit_collar(
    draw: ImageDraw.ImageDraw,
    neck_pos: tuple[float, float],
    neck_rx: float,
    outfit_id: str,
) -> None:
    """Neckline collar / scarf / bow / sherpa hood drawn cleanly right under the head!"""
    if outfit_id == "none":
        return
    nx, ny = neck_pos
    out = int(2.8 * SS)

    if outfit_id == "bear_hoodie":
        # Fluffy warm orange sherpa collar with little bear ears!
        draw.rounded_rectangle(
            [(nx - neck_rx * 1.04) * SS, (ny - 15) * SS, (nx + neck_rx * 1.04) * SS, (ny + 18) * SS],
            radius=int(15 * SS),
            fill=(242, 152, 62, 255),
            outline=INK,
            width=out,
        )
        for side in (-1, 1):
            ex = nx + side * (neck_rx * 0.98)
            ey = ny + 1
            draw.ellipse([(ex - 11) * SS, (ey - 9) * SS, (ex + 11) * SS, (ey + 9) * SS], fill=(242, 152, 62, 255), outline=INK, width=int(2.4 * SS))
            draw.ellipse([(ex - 5) * SS, (ey - 4) * SS, (ex + 5) * SS, (ey + 4) * SS], fill=(252, 232, 200, 255))

    elif outfit_id == "sailor":
        # Iconic crisp white sailor flap collar + double navy trim + big red ribbon bow!
        for side in (-1, 1):
            flap = [
                _p(nx, ny + 8),
                _p(nx + side * neck_rx * 1.06, ny - 6),
                _p(nx + side * neck_rx * 0.86, ny + 24),
                _p(nx + side * 12, ny + 20),
            ]
            draw.polygon(flap, fill=(252, 253, 255, 255))
            draw.line(flap + [flap[0]], fill=INK, width=out, joint="curve")
            draw.line([_p(nx + side * neck_rx * 0.92, ny + 2), _p(nx + side * neck_rx * 0.78, ny + 18)], fill=(68, 108, 168, 255), width=int(2.4 * SS))
        # Red sailor bow + fluttering ribbons
        draw.polygon([_p(nx - 4, ny + 10), _p(nx - 14, ny + 32), _p(nx - 2, ny + 28)], fill=(224, 64, 74, 255), outline=INK)
        draw.polygon([_p(nx + 4, ny + 10), _p(nx + 14, ny + 32), _p(nx + 2, ny + 28)], fill=(224, 64, 74, 255), outline=INK)
        for side in (-1, 1):
            draw.polygon([_p(nx, ny + 12), _p(nx + side * 18, ny + 3), _p(nx + side * 16, ny + 20)], fill=(236, 72, 82, 255), outline=INK)
        draw.ellipse([(nx - 6) * SS, (ny + 6) * SS, (nx + 6) * SS, (ny + 18) * SS], fill=(246, 98, 106, 255), outline=INK, width=int(2.0 * SS))

    elif outfit_id == "strawberry":
        # Scalloped creamy lace Peter Pan collar + red velvet bow
        for i in range(-3, 4):
            cx = nx + i * (neck_rx * 0.28)
            cy = ny + 6 + (abs(i) * 1.4)
            draw.ellipse([(cx - 11) * SS, (cy - 9) * SS, (cx + 11) * SS, (cy + 9) * SS], fill=(255, 250, 246, 255), outline=INK, width=int(2.2 * SS))
        for side in (-1, 1):
            draw.polygon([_p(nx, ny + 13), _p(nx + side * 15, ny + 5), _p(nx + side * 14, ny + 21)], fill=(238, 76, 96, 255), outline=INK)
        draw.ellipse([(nx - 5.5) * SS, (ny + 8) * SS, (nx + 5.5) * SS, (ny + 18) * SS], fill=(248, 112, 128, 255), outline=INK, width=int(2.0 * SS))

    elif outfit_id == "bee":
        # Fluffy cream bee neck ruff!
        for i in range(-3, 4):
            cx = nx + i * (neck_rx * 0.27)
            cy = ny + 4 + abs(i) * 1.1
            draw.ellipse([(cx - 11.5) * SS, (cy - 9.5) * SS, (cx + 11.5) * SS, (cy + 9.5) * SS], fill=(255, 248, 224, 255), outline=INK, width=int(2.2 * SS))

    elif outfit_id == "work_tie":
        # Crisp pointed white dress shirt collar + red knot + visible fluttering tie tip!
        for side in (-1, 1):
            col_pts = [_p(nx, ny + 8), _p(nx + side * 34, ny - 4), _p(nx + side * 24, ny + 20)]
            draw.polygon(col_pts, fill=(255, 255, 255, 255))
            draw.line(col_pts + [col_pts[0]], fill=INK, width=int(2.4 * SS), joint="curve")
        draw.polygon([_p(nx - 6, ny + 14), _p(nx + 6, ny + 14), _p(nx + 9, ny + 34), _p(nx, ny + 44), _p(nx - 9, ny + 34)], fill=(214, 62, 68, 255), outline=INK)
        draw.polygon([_p(nx - 7, ny + 6), _p(nx + 7, ny + 6), _p(nx + 5, ny + 18), _p(nx - 5, ny + 18)], fill=(214, 62, 68, 255), outline=INK)

    elif outfit_id == "scarf":
        # Cozy Scottish red-plaid knitted scarf with fluttering tasseled tail!
        # Hanging scarf tail on right side
        tail_pts = [_p(nx + 14, ny + 10), _p(nx + 36, ny + 10), _p(nx + 42, ny + 50), _p(nx + 18, ny + 50)]
        draw.polygon(tail_pts, fill=(212, 58, 56, 255))
        draw.line([_p(nx + 22, ny + 12), _p(nx + 27, ny + 48)], fill=(246, 212, 146, 255), width=int(2.4 * SS))
        draw.line([_p(nx + 16, ny + 28), _p(nx + 38, ny + 28)], fill=(142, 32, 34, 255), width=int(3.2 * SS))
        draw.line([_p(nx + 18, ny + 38), _p(nx + 40, ny + 38)], fill=(246, 212, 146, 255), width=int(2.2 * SS))
        draw.line(tail_pts + [tail_pts[0]], fill=INK, width=int(2.6 * SS), joint="curve")
        # Fringe tassels
        for fx in (21, 27, 33, 39):
            draw.line([_p(nx + fx, ny + 50), _p(nx + fx + 1, ny + 58)], fill=INK, width=int(2.2 * SS))
        # Main cozy wrapped scarf band
        draw.rounded_rectangle(
            [(nx - neck_rx * 1.04) * SS, (ny - 12) * SS, (nx + neck_rx * 1.04) * SS, (ny + 18) * SS],
            radius=int(13 * SS),
            fill=(220, 64, 60, 255),
            outline=INK,
            width=out,
        )
        # Plaid lines on band
        draw.line([_p(nx - neck_rx * 0.94, ny + 3), _p(nx + neck_rx * 0.94, ny + 3)], fill=(142, 32, 34, 255), width=int(3.2 * SS))
        for px in (-0.62, -0.22, 0.22, 0.62):
            xline = nx + neck_rx * px
            draw.line([_p(xline, ny - 10), _p(xline, ny + 16)], fill=(248, 218, 154, 255), width=int(2.4 * SS))

    elif outfit_id == "frog_cape":
        # Matcha cape collar + cute cream ribbon bow!
        draw.rounded_rectangle(
            [(nx - neck_rx * 1.02) * SS, (ny - 10) * SS, (nx + neck_rx * 1.02) * SS, (ny + 16) * SS],
            radius=int(12 * SS),
            fill=(136, 202, 120, 255),
            outline=INK,
            width=out,
        )
        for side in (-1, 1):
            draw.polygon([_p(nx, ny + 12), _p(nx + side * 16, ny + 4), _p(nx + side * 14, ny + 20)], fill=(252, 232, 134, 255), outline=INK)
        draw.ellipse([(nx - 5.5) * SS, (ny + 7) * SS, (nx + 5.5) * SS, (ny + 17) * SS], fill=(255, 240, 168, 255), outline=INK, width=int(2.0 * SS))


def _draw_outfit_head_accessory(
    d: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    outfit_id: str,
) -> None:
    """Adorable headwear drawn in the head's own local layer so it rotates/tilts cleanly with the head!"""
    if outfit_id == "bee":
        # Bouncy golden-black bee antennae on top of head!
        for side in (-1, 1):
            pts = [_p(cx + side * 14, cy - ry * 0.90), _p(cx + side * 26, cy - ry * 1.28), _p(cx + side * 36, cy - ry * 1.38)]
            d.line(pts, fill=INK, width=int(3.6 * SS), joint="curve")
            bx, by = cx + side * 36, cy - ry * 1.38
            d.ellipse([(bx - 8.5) * SS, (by - 8.5) * SS, (bx + 8.5) * SS, (by + 8.5) * SS], fill=(252, 208, 56, 255), outline=INK, width=int(2.6 * SS))
            d.ellipse([(bx - 3.5) * SS, (by - 4.0) * SS, (bx - 0.5) * SS, (by - 1.0) * SS], fill=(255, 255, 255, 220))

    elif outfit_id == "frog_cape":
        # Cute matcha frog hood crown resting neatly between the ears with two popping frog eyes!
        d.chord(
            [(cx - rx * 0.66) * SS, (cy - ry * 1.12) * SS, (cx + rx * 0.66) * SS, (cy - ry * 0.36) * SS],
            start=180,
            end=360,
            fill=(122, 188, 108, 255),
            outline=INK,
            width=int(3.0 * SS),
        )
        for side in (-1, 1):
            fx = cx + side * 22
            fy = cy - ry * 1.14
            d.ellipse([(fx - 13) * SS, (fy - 13) * SS, (fx + 13) * SS, (fy + 13) * SS], fill=(122, 188, 108, 255), outline=INK, width=int(2.8 * SS))
            d.ellipse([(fx - 8.5) * SS, (fy - 8.5) * SS, (fx + 8.5) * SS, (fy + 8.5) * SS], fill=(255, 255, 255, 255), outline=INK, width=int(1.8 * SS))
            d.ellipse([(fx - 4.5) * SS, (fy - 4.5) * SS, (fx + 4.5) * SS, (fy + 4.5) * SS], fill=(42, 34, 32, 255))
            d.ellipse([(fx - 3.0) * SS, (fy - 3.2) * SS, (fx - 0.8) * SS, (fy - 1.0) * SS], fill=(255, 255, 255, 240))

    elif outfit_id == "sailor":
        # Jaunty tiny tilted white sailor cap resting playfully between ears!
        cap_x, cap_y = cx, cy - ry * 0.98
        d.ellipse([(cap_x - 28) * SS, (cap_y - 16) * SS, (cap_x + 28) * SS, (cap_y + 10) * SS], fill=(252, 253, 255, 255), outline=INK, width=int(2.8 * SS))
        d.rounded_rectangle([(cap_x - 24) * SS, (cap_y + 1) * SS, (cap_x + 24) * SS, (cap_y + 12) * SS], radius=int(5 * SS), fill=(56, 78, 122, 255), outline=INK, width=int(2.4 * SS))
        # Tiny gold anchor dot
        d.ellipse([(cap_x - 3.5) * SS, (cap_y + 3.5) * SS, (cap_x + 3.5) * SS, (cap_y + 9.5) * SS], fill=(250, 212, 92, 255))

    elif outfit_id == "strawberry":
        # Cute little red strawberry hairclip near left ear!
        sx, sy = cx - rx * 0.42, cy - ry * 0.72
        d.polygon([_p(sx - 9, sy - 5), _p(sx + 9, sy - 5), _p(sx, sy + 11)], fill=(238, 74, 96, 255), outline=INK)
        d.line([_p(sx - 9, sy - 5), _p(sx + 9, sy - 5), _p(sx, sy + 11), _p(sx - 9, sy - 5)], fill=INK, width=int(2.2 * SS), joint="curve")
        d.polygon([_p(sx - 8, sy - 6), _p(sx + 8, sy - 6), _p(sx, sy - 1)], fill=(96, 178, 86, 255), outline=INK)
        d.ellipse([(sx - 2) * SS, (sy - 0.5) * SS, (sx + 1) * SS, (sy + 2.5) * SS], fill=(255, 238, 172, 255))


def _paint_limb_details(
    draw: ImageDraw.ImageDraw,
    lb: dict,
    coat: PetCoat,
    fill_col: tuple[int, int, int, int],
    shd_col: tuple[int, int, int, int],
    hi_col: tuple[int, int, int, int],
    is_sleeved: bool,
    outline: float,
) -> None:
    """Paint volumetric cel-shading, fur tufts, tabby stripes, and fluffy white socks on a sculpted limb."""
    pts = lb["pts"]
    w = lb.get("w", 24.0)
    kind = lb.get("kind", "front")

    # 1. Smooth organic fill first (no harsh dark shadow cap at shoulder!) + soft lower/side shading + gentle highlight
    _draw_sculpted_tube(draw, pts, w, fill_col, kind=kind)
    _draw_sculpted_tube(draw, pts, w * 0.72, shd_col, kind=kind, t_start=0.22, t_end=0.96, offset_normal=w * 0.14)
    _draw_sculpted_tube(draw, pts, w * 0.80, fill_col, kind=kind, t_start=0.0, t_end=0.96, offset_normal=-w * 0.04)
    _draw_sculpted_tube(draw, pts, w * 0.30, hi_col, kind=kind, t_start=0.14, t_end=0.62, offset_normal=-w * 0.18)

    # 2. Natural fur markings on bare limbs (socks / tabby stripes — NO spiky inner thorns!)
    if not is_sleeved:
        samples = _sample_curve_with_tangents(pts, steps=20)
        if coat.pattern == "tabby":
            for frac in (0.28, 0.52):
                sidx = int(frac * 20)
                sx, sy, snx, sny = samples[sidx]
                rs = _limb_radius_profile(frac, w, kind) * 0.72
                draw.line(
                    [_p(sx - snx * rs, sy - sny * rs), _p(sx + snx * rs, sy + sny * rs)],
                    fill=_rgba(coat.accent),
                    width=int(3.2 * SS),
                )

        if coat.has_socks:
            # Crisp fluffy lower-leg sock cuff flowing seamlessly into the 3-toe paw!
            _draw_sculpted_tube(draw, pts, w * 0.96, _rgba(coat.paw_fur), kind=kind, t_start=0.64, t_end=1.0)
            cidx = 13
            cx, cy, cnx, cny = samples[cidx]
            rc = _limb_radius_profile(0.65, w, kind) * 0.52
            for k in (-0.65, 0.0, 0.65):
                bx = cx + cnx * rc * k
                by = cy + cny * rc * k
                draw.ellipse([(bx - 4.0) * SS, (by - 4.0) * SS, (bx + 4.0) * SS, (by + 4.0) * SS], fill=_rgba(coat.paw_fur))
    else:
        # Cute knitted sleeve cuff ring above the wrist!
        samples = _sample_curve_with_tangents(pts, steps=20)
        cx, cy, cnx, cny = samples[16]
        rc = _limb_radius_profile(0.80, w, kind) * 1.04
        draw.line(
            [_p(cx - cnx * rc, cy - cny * rc), _p(cx + cnx * rc, cy + cny * rc)],
            fill=(248, 242, 232, 255),
            width=int(5.2 * SS),
        )


def draw_seamless_body_and_limbs(
    draw: ImageDraw.ImageDraw,
    torso: tuple[float, float, float, float],  # (cx, cy, rx, ry)
    limbs: list[dict],
    coat: PetCoat,
    outline: float = 3.2,
    belly_shift_x: float = 0.0,
    outfit_id: str = "none",
    pose_kind: str = "sit",
    neck_pos: tuple[float, float] | None = None,
) -> None:
    """Illustrated 2-pass silhouette rendering: sculpted thighs/shoulders + 3-tone shading + Z-layered outfit!"""
    tcx, tcy, trx, try_ = torso
    sleeve_col = _outfit_sleeve_color(outfit_id)

    # Back outfit parts (wings / flared cape) behind body & back limbs
    _draw_outfit_back(draw, torso, outfit_id, pose_kind=pose_kind)

    back_limbs = [lb for lb in limbs if lb.get("layer") == "back"]
    front_limbs = [lb for lb in limbs if lb.get("layer") != "back"]

    # --- BACK LIMBS (sculpted with darker ambient shadow for clear 3D depth!) ---
    for lb in back_limbs:
        w = lb.get("w", 23.0)
        kind = lb.get("kind", "hind")
        is_sleeved = bool(sleeve_col is not None and lb.get("sleeve", kind == "front"))
        col = _rgba(_tint(sleeve_col[:3], 0.84)) if is_sleeved and sleeve_col else _rgba(coat.shadow)
        shd = _rgba(_tint(col[:3], 0.86))
        hi = _rgba(_blend(col[:3], (255, 250, 240), 0.16))
        _draw_sculpted_tube(draw, lb["pts"], w, INK, kind=kind, extra_r=outline)
        _draw_sculpted_paw(draw, lb["pts"][-1], coat, lb.get("show_pads", False), outline, lb.get("paw_rx", 15.0), lb.get("paw_ry", 11.0), lb.get("paw_angle", 0.0), pass_mode="outline")
        _paint_limb_details(draw, lb, coat, col, shd, hi, is_sleeved, outline)
        _draw_sculpted_paw(draw, lb["pts"][-1], coat, lb.get("show_pads", False), outline, lb.get("paw_rx", 15.0), lb.get("paw_ry", 11.0), lb.get("paw_angle", 0.0), pass_mode="fill")

    # --- PASS 1: UNIFIED PEAR-PLUMP TORSO + FRONT LIMBS SILHOUETTE OUTLINE ---
    # Slightly plumper lower hips (pear-shaped chibi body feels way cuter & livelier than a rigid oval!)
    draw.ellipse([(tcx - trx - outline) * SS, (tcy - try_ - outline) * SS, (tcx + trx + outline) * SS, (tcy + try_ + outline) * SS], fill=INK)
    if pose_kind in ("sit", "desk"):
        draw.ellipse(
            [(tcx - trx * 1.07 - outline) * SS, (tcy - try_ * 0.24 - outline) * SS, (tcx + trx * 1.07 + outline) * SS, (tcy + try_ * 1.02 + outline) * SS],
            fill=INK,
        )
    for lb in front_limbs:
        w = lb.get("w", 24.0)
        kind = lb.get("kind", "front")
        _draw_sculpted_tube(draw, lb["pts"], w, INK, kind=kind, extra_r=outline)
        _draw_sculpted_paw(draw, lb["pts"][-1], coat, lb.get("show_pads", False), outline, lb.get("paw_rx", 15.5), lb.get("paw_ry", 11.5), lb.get("paw_angle", 0.0), pass_mode="outline")

    # --- PASS 2: NATURAL FUR TORSO FILL (3-tone cel-shading + spots/stripes + fluffy chest ruff!) ---
    draw.ellipse([(tcx - trx) * SS, (tcy - try_) * SS, (tcx + trx) * SS, (tcy + try_) * SS], fill=_rgba(coat.shadow))
    if pose_kind in ("sit", "desk"):
        draw.ellipse([(tcx - trx * 1.07) * SS, (tcy - try_ * 0.24) * SS, (tcx + trx * 1.07) * SS, (tcy + try_ * 1.02) * SS], fill=_rgba(coat.shadow))
        draw.ellipse([(tcx - trx * 1.02) * SS, (tcy - try_ * 0.28) * SS, (tcx + trx * 1.02) * SS, (tcy + try_ * 0.80) * SS], fill=_rgba(coat.main))
    draw.ellipse([(tcx - trx * 0.96) * SS, (tcy - try_ * 0.96) * SS, (tcx + trx * 0.96) * SS, (tcy + try_ * 0.72) * SS], fill=_rgba(coat.main))

    # Soft sunlit back rim highlight
    draw.ellipse([(tcx - trx * 0.78) * SS, (tcy - try_ * 0.88) * SS, (tcx + trx * 0.60) * SS, (tcy - try_ * 0.14) * SS], fill=_rgba(coat.highlight))

    # Pattern accents on bare torso (spotted patches or tabby back stripes)
    if coat.pattern == "spotted":
        draw.ellipse([(tcx + trx * 0.14) * SS, (tcy - try_ * 0.45) * SS, (tcx + trx * 0.84) * SS, (tcy + try_ * 0.28) * SS], fill=_rgba(coat.accent))
    elif coat.pattern == "tabby" and pose_kind in ("walk", "sploot", "curl"):
        for dx in (-trx * 0.36, 0.0, trx * 0.34):
            draw.rounded_rectangle([(tcx + dx - 5.5) * SS, (tcy - try_ * 0.92) * SS, (tcx + dx + 5.5) * SS, (tcy - try_ * 0.18) * SS], radius=int(5 * SS), fill=_rgba(coat.accent))

    # Creamy chest / belly fur patch + scalloped chest fluff tufts!
    draw.ellipse(
        [
            (tcx + belly_shift_x - trx * 0.56) * SS,
            (tcy - try_ * 0.72) * SS,
            (tcx + belly_shift_x + trx * 0.56) * SS,
            (tcy + try_ * 0.74) * SS,
        ],
        fill=_rgba(coat.belly),
    )
    if outfit_id in ("none", "scarf") and pose_kind in ("sit", "struggle", "desk"):
        # Fluffy 3-tuft soft chest mane under chin!
        for dx, dy, sz in ((-14, -try_ * 0.42, 9.0), (0, -try_ * 0.34, 11.0), (14, -try_ * 0.42, 9.0)):
            _draw_fur_tuft(draw, tcx + belly_shift_x + dx, tcy + dy, math.pi * 0.5, sz, _rgba(coat.belly), draw_outline=False)

    # --- TAILORED OUTFIT TORSO LAYER (drawn OVER torso, UNDER front arms & head!) ---
    _draw_outfit_torso(draw, torso, outfit_id, pose_kind=pose_kind)

    # --- FRONT LIMBS (sculpted with thighs/elbows/socks/sleeves & 3-toe scalloped paws!) ---
    for lb in front_limbs:
        w = lb.get("w", 24.0)
        kind = lb.get("kind", "front")
        pts = lb["pts"]
        is_sleeved = bool(sleeve_col is not None and lb.get("sleeve", kind == "front"))
        if is_sleeved and sleeve_col is not None:
            col = sleeve_col
            shd = _rgba(_tint(sleeve_col[:3], 0.84))
            hi = _rgba(_blend(sleeve_col[:3], (255, 255, 255), 0.22))
        else:
            col = _rgba(coat.main)
            shd = _rgba(coat.shadow)
            hi = _rgba(coat.highlight)

        # Clean inner limb separation ONLY along mid-to-lower forearm so shoulders blend organically into torso/outfit!
        if lb.get("crease", True):
            _draw_sculpted_tube(draw, pts, w, INK, kind=kind, extra_r=outline * 0.68, t_start=0.38, t_end=1.0)
        _paint_limb_details(draw, lb, coat, col, shd, hi, is_sleeved, outline)
        _draw_sculpted_paw(draw, pts[-1], coat, lb.get("show_pads", False), outline, lb.get("paw_rx", 15.5), lb.get("paw_ry", 11.5), lb.get("paw_angle", 0.0), pass_mode="fill")

    # --- OUTFIT COLLAR / SCARF / BOW (sits cleanly right above shoulders & front arms!) ---
    if outfit_id != "none":
        npos = neck_pos if neck_pos is not None else (tcx, tcy - try_ * 0.76)
        _draw_outfit_collar(draw, npos, min(trx * 0.90, 48.0), outfit_id)


def draw_tail(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    coat: PetCoat,
    species: str = "cat",
    puffed: bool = False,
) -> None:
    """Lush tapered fluffy tail with highlight, fur tuft tip, and tabby rings / cream brush tip!"""
    w = (28.0 if puffed else 23.0) if species == "dog" else (26.0 if puffed else 19.0)
    if coat.fluffy:
        w += 3.5
    _draw_sculpted_tube(draw, pts, w, INK, kind="tail", extra_r=3.2)
    _draw_sculpted_tube(draw, pts, w, _rgba(coat.shadow), kind="tail")
    _draw_sculpted_tube(draw, pts, w * 0.84, _rgba(coat.main), kind="tail", offset_normal=-w * 0.08)
    _draw_sculpted_tube(draw, pts, w * 0.34, _rgba(coat.highlight), kind="tail", t_start=0.14, t_end=0.76, offset_normal=-w * 0.22)

    samples = _sample_curve_with_tangents(pts, steps=22)
    if species == "cat" and coat.pattern in ("tabby", "pointed", "solid"):
        for idx in (6, 11, 16):
            x, y, nx, ny = samples[idx]
            rs = _limb_radius_profile(idx / 22.0, w, "tail") * 0.80
            draw.line([_p(x - nx * rs, y - ny * rs), _p(x + nx * rs, y + ny * rs)], fill=_rgba(coat.accent), width=int(4.2 * SS))
    else:
        # Fluffy cream brush tip!
        _draw_sculpted_tube(draw, pts, w * 0.90, _rgba(coat.belly), kind="tail", t_start=0.74, t_end=1.0)
    # Cute fluffy tail tip tuft
    tx, ty, tnx, tny = samples[-1]
    prev = samples[-3]
    ang = math.atan2(ty - prev[1], tx - prev[0])
    tip_col = _rgba(coat.belly if species == "dog" or coat.has_socks else coat.main)
    _draw_fur_tuft(draw, tx, ty, ang, 8.5, tip_col, draw_outline=True)


def _draw_ear(
    draw: ImageDraw.ImageDraw,
    base_l: tuple[float, float],
    tip: tuple[float, float],
    base_r: tuple[float, float],
    coat: PetCoat,
    species: str = "cat",
) -> None:
    if species == "dog":
        p_bl, p_tip, p_br = base_l, tip, base_r
        l_mid = (p_bl[0] * 0.40 + p_tip[0] * 0.60 - (p_br[0] - p_bl[0]) * 0.16, p_bl[1] * 0.40 + p_tip[1] * 0.60)
        r_mid = (p_br[0] * 0.40 + p_tip[0] * 0.60 + (p_br[0] - p_bl[0]) * 0.16, p_br[1] * 0.40 + p_tip[1] * 0.60)
        pts = [_p(*p_bl), _p(*l_mid), _p(*p_tip), _p(*r_mid), _p(*p_br)]
    else:
        pts = [_p(*base_l), _p(*tip), _p(*base_r)]

    ear_fill = _rgba(coat.accent if coat.pattern == "pointed" else coat.main)
    draw.polygon(pts, fill=ear_fill)

    cx = (base_l[0] + tip[0] + base_r[0]) / 3.0
    cy = (base_l[1] + tip[1] + base_r[1]) / 3.0
    inner = [
        _p(base_l[0] * 0.56 + cx * 0.44, base_l[1] * 0.56 + cy * 0.44),
        _p(tip[0] * 0.66 + cx * 0.34, tip[1] * 0.66 + cy * 0.34),
        _p(base_r[0] * 0.56 + cx * 0.44, base_r[1] * 0.56 + cy * 0.44),
    ]
    draw.polygon(inner, fill=_rgba(coat.ear_inner))
    # Fluffy inner-ear fur tuft!
    draw.ellipse([(cx - 6.5) * SS, (cy + 3) * SS, (cx + 6.5) * SS, (cy + 13) * SS], fill=_rgba(coat.belly))
    draw.line(pts, fill=INK, width=int(3.4 * SS), joint="curve")
    rt = int(2.4 * SS)
    draw.ellipse([_p(*tip)[0] - rt, _p(*tip)[1] - rt, _p(*tip)[0] + rt, _p(*tip)[1] + rt], fill=INK)


def draw_expressive_head(
    canvas: Image.Image,
    coat: PetCoat,
    cx: float,
    cy: float,
    rx: float = 62.0,
    ry: float = 52.0,
    species: str = "cat",
    ear_mode: str = "up",
    expression: str = "normal",
    tilt_deg: float = 0.0,
    outfit_id: str = "none",
) -> None:
    """Storybook chibi head with fluffy multi-tuft cheeks, volumetric shading, expressive face & headwear!"""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")

    # 1. Ears
    ear_h = 54.0 if species == "dog" else 44.0
    if ear_mode == "airplane":
        _draw_ear(d, (cx - rx * 0.78, cy - ry * 0.14), (cx - rx * 1.48, cy - ry * 0.30), (cx - rx * 0.34, cy - ry * 0.74), coat, species)
        _draw_ear(d, (cx + rx * 0.34, cy - ry * 0.74), (cx + rx * 1.48, cy - ry * 0.30), (cx + rx * 0.78, cy - ry * 0.14), coat, species)
    elif ear_mode == "sleep":
        _draw_ear(d, (cx - rx * 0.78, cy - ry * 0.30), (cx - rx * 1.12, cy - ry * 0.98), (cx - rx * 0.26, cy - ry * 0.76), coat, species)
        _draw_ear(d, (cx + rx * 0.26, cy - ry * 0.76), (cx + rx * 1.12, cy - ry * 0.98), (cx + rx * 0.78, cy - ry * 0.30), coat, species)
    else:
        _draw_ear(d, (cx - rx * 0.80, cy - ry * 0.24), (cx - rx * 0.92, cy - ry - ear_h * 0.66), (cx - rx * 0.20, cy - ry * 0.84), coat, species)
        _draw_ear(d, (cx + rx * 0.20, cy - ry * 0.84), (cx + rx * 0.92, cy - ry - ear_h * 0.66), (cx + rx * 0.80, cy - ry * 0.24), coat, species)

    # 2. Plump head base + layered fluffy cheek tufts (2-pass outline-then-fill)
    out = 3.4
    d.ellipse([(cx - rx - out) * SS, (cy - ry - out) * SS, (cx + rx + out) * SS, (cy + ry + out) * SS], fill=INK)
    for side in (-1, 1):
        px = cx + side * rx * 0.66
        py = cy + ry * 0.26
        d.ellipse([(px - 24 - out) * SS, (py - 18 - out) * SS, (px + 24 + out) * SS, (py + 18 + out) * SS], fill=INK)
        # Cute layered cheek fur tufts!
        for dy, ang, sz in ((-2, 0.08, 10.5), (10, 0.34, 9.5)):
            _draw_fur_tuft(d, px + side * 20, py + dy, (0.0 if side == 1 else math.pi) + side * ang, sz, _rgba(coat.main), draw_outline=True)

    # Base volumetric shadow + main fill + crown highlight
    d.ellipse([(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS], fill=_rgba(coat.shadow))
    for side in (-1, 1):
        px = cx + side * rx * 0.66
        py = cy + ry * 0.26
        d.ellipse([(px - 24) * SS, (py - 18) * SS, (px + 24) * SS, (py + 18) * SS], fill=_rgba(coat.shadow))
    d.ellipse([(cx - rx * 0.98) * SS, (cy - ry * 0.98) * SS, (cx + rx * 0.98) * SS, (cy + ry * 0.84) * SS], fill=_rgba(coat.main))
    for side in (-1, 1):
        px = cx + side * rx * 0.66
        py = cy + ry * 0.22
        d.ellipse([(px - 24) * SS, (py - 18) * SS, (px + 24) * SS, (py + 16) * SS], fill=_rgba(coat.main))
    # Soft sunlit crown highlight + tiny top hair tuft
    d.ellipse([(cx - rx * 0.56) * SS, (cy - ry * 0.88) * SS, (cx + rx * 0.42) * SS, (cy - ry * 0.38) * SS], fill=_rgba(coat.highlight))
    if outfit_id not in ("frog_cape", "sailor"):
        _draw_fur_tuft(d, cx - 2, cy - ry * 0.96, -math.pi * 0.56, 8.5, _rgba(coat.main), draw_outline=True)

    # 3. Coat markings
    if coat.has_blaze or species == "dog":
        d.ellipse([(cx - rx * 0.64) * SS, (cy + ry * 0.02) * SS, (cx + rx * 0.64) * SS, (cy + ry * 0.95) * SS], fill=_rgba(coat.belly))
        blaze = [
            _p(cx - 10, cy - ry * 0.84),
            _p(cx + 10, cy - ry * 0.84),
            _p(cx + 15, cy + ry * 0.18),
            _p(cx - 15, cy + ry * 0.18),
        ]
        d.polygon(blaze, fill=_rgba(coat.belly))
        for side in (-1, 1):
            ex = cx + side * rx * 0.38
            ey = cy - ry * 0.36
            d.ellipse([(ex - 7) * SS, (ey - 4.5) * SS, (ex + 7) * SS, (ey + 4.5) * SS], fill=_rgba(coat.belly))
    else:
        d.ellipse([(cx - rx * 0.50) * SS, (cy + ry * 0.10) * SS, (cx + rx * 0.50) * SS, (cy + ry * 0.92) * SS], fill=_rgba(coat.belly))
        if coat.has_tabby_m:
            w_m = int(3.2 * SS)
            d.line([_p(cx, cy - ry * 0.86), _p(cx, cy - ry * 0.42)], fill=_rgba(coat.accent), width=w_m)
            for side in (-1, 1):
                d.line([_p(cx + side * 12, cy - ry * 0.80), _p(cx + side * 9, cy - ry * 0.46)], fill=_rgba(coat.accent), width=w_m)
                d.line([_p(cx + side * 23, cy - ry * 0.68), _p(cx + side * 18, cy - ry * 0.42)], fill=_rgba(coat.accent), width=int(2.6 * SS))

    # 4. Expressive Eyes
    eye_y = cy - ry * 0.06
    for side in (-1, 1):
        ex = cx + side * rx * 0.39
        if expression == "happy":
            box = [(ex - 13) * SS, (eye_y - 9) * SS, (ex + 13) * SS, (eye_y + 11) * SS]
            d.arc(box, start=195, end=345, fill=INK, width=int(3.8 * SS))
        elif expression == "sleep":
            box = [(ex - 12) * SS, (eye_y - 8) * SS, (ex + 12) * SS, (eye_y + 10) * SS]
            d.arc(box, start=20, end=160, fill=INK, width=int(3.4 * SS))
        else:
            er = 13.8 if expression in ("excited", "peek") else 12.6
            d.ellipse([(ex - er) * SS, (eye_y - er) * SS, (ex + er) * SS, (eye_y + er) * SS], fill=_rgba(coat.eye), outline=INK, width=int(2.6 * SS))
            pr = er * (0.70 if expression in ("excited", "peek") else 0.60)
            d.ellipse([(ex - pr) * SS, (eye_y - pr) * SS, (ex + pr) * SS, (eye_y + pr) * SS], fill=(32, 24, 24, 255))
            # Warm lower iris crescent glow
            d.arc([(ex - er * 0.78) * SS, (eye_y - er * 0.78) * SS, (ex + er * 0.78) * SS, (eye_y + er * 0.78) * SS], start=35, end=145, fill=_rgba(_blend(coat.eye, (255, 255, 255), 0.42)), width=int(2.4 * SS))
            # Crisp catchlights
            d.ellipse([(ex - er * 0.48) * SS, (eye_y - er * 0.56) * SS, (ex - er * 0.02) * SS, (eye_y - er * 0.10) * SS], fill=(255, 255, 255, 255))
            d.ellipse([(ex + er * 0.16) * SS, (eye_y + er * 0.18) * SS, (ex + er * 0.44) * SS, (eye_y + er * 0.46) * SS], fill=(255, 255, 255, 235))

            if expression == "angry":
                eyelid = [
                    _p(ex - er - 4, eye_y - er - 4),
                    _p(ex + er + 4, eye_y - er - 4),
                    _p(ex + er + 4, eye_y - (2 if side == -1 else 9)),
                    _p(ex - er - 4, eye_y - (9 if side == -1 else 2)),
                ]
                d.polygon(eyelid, fill=_rgba(coat.main))
                d.line([eyelid[3], eyelid[2]], fill=INK, width=int(3.4 * SS))
            elif expression == "sploot":
                d.rectangle([(ex - er - 2) * SS, (eye_y - er - 2) * SS, (ex + er + 2) * SS, (eye_y - 1) * SS], fill=_rgba(coat.main))
                d.line([_p(ex - er - 2, eye_y - 1), _p(ex + er + 2, eye_y - 1)], fill=INK, width=int(3.0 * SS))
            elif expression == "nibble":
                d.ellipse([(ex - er - 1) * SS, (eye_y + 4) * SS, (ex + er + 1) * SS, (eye_y + er + 6) * SS], fill=_rgba(coat.belly if coat.has_blaze else coat.main))
                box = [(ex - er) * SS, (eye_y + 2) * SS, (ex + er) * SS, (eye_y + 14) * SS]
                d.arc(box, start=190, end=350, fill=INK, width=int(2.6 * SS))

    # 5. Soft rosy cheek blush (true RGBA alpha!)
    if expression in ("happy", "excited", "nibble", "normal"):
        blush_a = 148 if expression in ("happy", "excited") else 95
        for side in (-1, 1):
            bx = cx + side * rx * 0.58
            by = cy + ry * 0.22
            d.ellipse([(bx - 11.5) * SS, (by - 6.2) * SS, (bx + 11.5) * SS, (by + 6.2) * SS], fill=(255, 138, 152, blush_a))

    # 6. Nose & Mouth
    ny = cy + ry * 0.18
    if species == "dog":
        d.ellipse([(cx - 9.5) * SS, (ny - 6.5) * SS, (cx + 9.5) * SS, (ny + 6.5) * SS], fill=_rgba(coat.nose), outline=INK, width=int(2.4 * SS))
        d.ellipse([(cx - 4) * SS, (ny - 4) * SS, (cx + 1) * SS, (ny - 1) * SS], fill=(255, 255, 255, 185))
    else:
        nose_pts = [_p(cx - 8, ny - 4), _p(cx + 8, ny - 4), _p(cx, ny + 6)]
        d.polygon(nose_pts, fill=_rgba(coat.nose))
        d.line([nose_pts[0], nose_pts[1], nose_pts[2], nose_pts[0]], fill=INK, width=int(2.4 * SS), joint="curve")

    my = ny + 6
    if expression == "angry":
        d.arc([(cx - 12) * SS, (my + 2) * SS, (cx + 12) * SS, (my + 16) * SS], start=200, end=340, fill=INK, width=int(3.0 * SS))
    elif expression == "nibble":
        d.chord([(cx - 14) * SS, (my - 3) * SS, (cx + 14) * SS, (my + 19) * SS], start=0, end=180, fill=(238, 118, 128, 255), outline=INK, width=int(2.8 * SS))
        for side in (-1, 1):
            fx = cx + side * 7.5
            d.polygon([_p(fx - 3, my + 7), _p(fx + 3, my + 7), _p(fx, my + 13)], fill=(255, 255, 255, 255))
    elif expression in ("excited", "happy") or (species == "dog" and expression == "normal"):
        d.line([_p(cx, my - 1), _p(cx, my + 6)], fill=INK, width=int(2.6 * SS))
        d.arc([(cx - 16) * SS, (my - 4) * SS, (cx) * SS, (my + 12) * SS], start=15, end=165, fill=INK, width=int(2.8 * SS))
        d.arc([(cx) * SS, (my - 4) * SS, (cx + 16) * SS, (my + 12) * SS], start=15, end=165, fill=INK, width=int(2.8 * SS))
        d.chord([(cx - 8) * SS, (my + 2) * SS, (cx + 8) * SS, (my + 19) * SS], start=0, end=180, fill=(246, 134, 152, 255), outline=INK, width=int(2.4 * SS))
    else:
        d.line([_p(cx, my - 1), _p(cx, my + 6)], fill=INK, width=int(2.6 * SS))
        d.arc([(cx - 15) * SS, (my - 4) * SS, (cx) * SS, (my + 11) * SS], start=15, end=165, fill=INK, width=int(2.8 * SS))
        d.arc([(cx) * SS, (my - 4) * SS, (cx + 15) * SS, (my + 11) * SS], start=15, end=165, fill=INK, width=int(2.8 * SS))

    if species == "cat":
        for side in (-1, 1):
            for dy, ang in ((-2, -0.14), (4, 0.0), (10, 0.14)):
                x0 = cx + side * 26
                y0 = my + dy
                x1 = x0 + side * 34
                y1 = y0 + math.tan(ang) * 34
                d.line([_p(x0, y0), _p(x1, y1)], fill=(255, 255, 255, 240), width=int(2.2 * SS))

    # 7. Outfit headwear (bee antennae, frog hood eyes, sailor cap, strawberry hairclip!)
    _draw_outfit_head_accessory(d, cx, cy, rx, ry, outfit_id)

    if abs(tilt_deg) > 0.2:
        layer = layer.rotate(tilt_deg, resample=Image.Resampling.BICUBIC, center=(cx * SS, cy * SS))
    canvas.alpha_composite(layer, (0, 0))


def draw_desk_keyboard_and_pad(draw: ImageDraw.ImageDraw, draw_mouse: bool = True, mouse_x: float = 232.0, mouse_y: float = 287.0) -> None:
    kb = [22 * SS, 258 * SS, 190 * SS, 298 * SS]
    draw.rounded_rectangle(kb, radius=int(10 * SS), fill=(252, 246, 234, 255), outline=INK, width=int(3.2 * SS))
    for r in range(3):
        for c in range(8):
            kx = 31 + c * 19
            ky = 264 + r * 10
            draw.rounded_rectangle(
                [kx * SS, ky * SS, (kx + 14) * SS, (ky + 7) * SS],
                radius=int(2.2 * SS),
                fill=(232, 218, 198, 255),
                outline=(140, 116, 98, 255),
                width=int(1.2 * SS),
            )
    draw.ellipse([(232 - 44) * SS, (290 - 14.5) * SS, (232 + 44) * SS, (290 + 14.5) * SS], fill=(152, 198, 228, 255), outline=INK, width=int(3.0 * SS))
    if draw_mouse:
        draw_wireless_mouse(draw, mouse_x, mouse_y)


def draw_wireless_mouse(draw: ImageDraw.ImageDraw, mx: float = 232.0, my: float = 287.0) -> None:
    draw.ellipse([(mx - 20) * SS, (my - 11) * SS, (mx + 20) * SS, (my + 11) * SS], fill=(255, 255, 255, 255), outline=INK, width=int(2.8 * SS))
    draw.line([(mx * SS, (my - 10) * SS), (mx * SS, (my - 1) * SS)], fill=INK, width=int(2.0 * SS))


def draw_anger_vein(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    col = (232, 78, 68, 255)
    w = int(3.4 * SS)
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        draw.line([_p(cx + sx * 12, cy + sy * 3), _p(cx + sx * 3, cy + sy * 3), _p(cx + sx * 3, cy + sy * 12)], fill=col, width=w, joint="curve")


def draw_heart(draw: ImageDraw.ImageDraw, cx: float, cy: float, sz: float = 12.0) -> None:
    pts = []
    for i in range(24):
        t = (i / 24.0) * math.pi * 2.0
        x = 16 * (math.sin(t) ** 3)
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append(((cx + x * sz / 16.0) * SS, (cy + y * sz / 16.0) * SS))
    draw.polygon(pts, fill=(255, 132, 158, 255), outline=INK)


def draw_sweat(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    pts = [_p(cx, cy - 12), _p(cx + 8, cy + 2), _p(cx + 6, cy + 10), _p(cx, cy + 13), _p(cx - 6, cy + 10), _p(cx - 8, cy + 2)]
    draw.polygon(pts, fill=(116, 196, 245, 255), outline=(60, 118, 165, 255))


def _finalize(canvas: Image.Image) -> Image.Image:
    return canvas.resize((OUT_SIZE, OUT_SIZE), Image.Resampling.LANCZOS)


def generate_full_sprite_set_from_coat(
    coat: PetCoat,
    sp: str,
    out_dir: Path,
    outfit_id: str = "none",
) -> dict[str, Path]:
    """Generate ALL 20 illustrated 320x320 transparent PNG sprites for a given PetCoat + outfit!"""
    out_dir.mkdir(parents=True, exist_ok=True)
    oid = outfit_id if outfit_id in VALID_OUTFIT_IDS else "none"
    saved: dict[str, Path] = {}

    # Chunkier slightly wider limbs for Corgi/short-legged breeds
    leg_boost = 2.0 if coat.short_legs else 0.0

    def save_canvas(name: str, canvas: Image.Image) -> None:
        dst = out_dir / f"{name}.png"
        _finalize(canvas).save(dst, format="PNG")
        saved[name] = dst

    # 1. idle_sit (front paws gracefully spaced so chest fluff & outfit emblems/ties shine clearly!)
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(206, 266), (258, 262), (260, 216 if sp == "cat" else 234)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (158, 228, 56, 58),
        [
            {"pts": [(198, 244), (218, 270), (208, 294)], "w": 24 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(118, 214), (114, 256), (118, 294)], "w": 22 + leg_boost, "kind": "front"},
            {"pts": [(182, 214), (184, 256), (180, 296)], "w": 22 + leg_boost, "kind": "front"},
        ],
        coat, belly_shift_x=-4, outfit_id=oid, pose_kind="sit", neck_pos=(154, 178),
    )
    draw_expressive_head(c, coat, 152, 128, rx=62, ry=52, species=sp, expression="normal", outfit_id=oid)
    save_canvas("idle_sit", c)

    # 2. walk_1 — Full 4-leg stride A with sculpted thigh haunches & bent hocks!
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(78, 204), (48, 164), (62, 126 if sp == "cat" else 154)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (148, 218, 66, 40),
        [
            {"pts": [(108, 228), (88, 262), (76, 294)], "w": 23 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(194, 226), (218, 256), (236, 292)], "w": 21 + leg_boost, "kind": "front", "layer": "back"},
            {"pts": [(118, 232), (132, 266), (140, 295)], "w": 24 + leg_boost, "kind": "hind", "sleeve": False},
            {"pts": [(182, 228), (170, 262), (164, 295)], "w": 22 + leg_boost, "kind": "front"},
        ],
        coat, belly_shift_x=16, outfit_id=oid, pose_kind="walk", neck_pos=(200, 186),
    )
    draw_expressive_head(c, coat, 214, 142, rx=54, ry=46, species=sp, expression="excited", tilt_deg=-4, outfit_id=oid)
    save_canvas("walk_1", c)

    # 3. walk_2 — Opposite diagonal 4-leg stride B!
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(78, 200), (54, 154), (48, 124 if sp == "cat" else 152)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (148, 212, 66, 40),
        [
            {"pts": [(114, 228), (128, 262), (140, 294)], "w": 23 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(190, 226), (180, 260), (174, 294)], "w": 21 + leg_boost, "kind": "front", "layer": "back"},
            {"pts": [(114, 230), (90, 262), (78, 294)], "w": 24 + leg_boost, "kind": "hind", "sleeve": False},
            {"pts": [(188, 224), (216, 248), (236, 280)], "w": 22 + leg_boost, "kind": "front", "paw_angle": -18},
        ],
        coat, belly_shift_x=16, outfit_id=oid, pose_kind="walk", neck_pos=(202, 180),
    )
    draw_expressive_head(c, coat, 216, 136, rx=54, ry=46, species=sp, expression="normal", tilt_deg=3, outfit_id=oid)
    save_canvas("walk_2", c)

    # 4. play_pounce — Plump hind haunch launching + front paw batting high with toe beans!
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(86, 218), (56, 172), (72, 130 if sp == "cat" else 158)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (148, 226, 58, 46),
        [
            {"pts": [(110, 236), (98, 268), (92, 295)], "w": 24 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(132, 240), (146, 272), (156, 295)], "w": 24 + leg_boost, "kind": "hind", "sleeve": False},
            {"pts": [(188, 212), (224, 194), (254, 170)], "w": 22 + leg_boost, "kind": "front", "show_pads": True, "crease": False, "paw_angle": -26},
        ],
        coat, belly_shift_x=12, outfit_id=oid, pose_kind="walk", neck_pos=(176, 182),
    )
    draw_expressive_head(c, coat, 180, 134, rx=58, ry=49, species=sp, expression="excited", tilt_deg=-6, outfit_id=oid)
    save_canvas("play_pounce", c)

    # 5. sleep_curl
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_seamless_body_and_limbs(
        d, (172, 244, 74, 50),
        [{"pts": [(112, 264), (102, 286), (120, 296)], "w": 21, "kind": "front"}],
        coat, belly_shift_x=-14, outfit_id=oid, pose_kind="curl", neck_pos=(134, 246),
    )
    draw_tail(d, [(236, 258), (212, 296), (148, 294)], coat, sp)
    draw_expressive_head(c, coat, 120, 224, rx=52, ry=44, species=sp, ear_mode="sleep", expression="sleep", tilt_deg=14, outfit_id=oid)
    save_canvas("sleep_curl", c)

    # 6. happy_pet
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(204, 268), (258, 250), (266, 202 if sp == "cat" else 222)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (158, 228, 56, 58),
        [
            {"pts": [(198, 244), (216, 270), (206, 294)], "w": 24 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(118, 214), (114, 256), (118, 294)], "w": 22 + leg_boost, "kind": "front"},
            {"pts": [(182, 214), (202, 232), (214, 250)], "w": 21 + leg_boost, "kind": "front", "show_pads": True, "paw_angle": 24},
        ],
        coat, belly_shift_x=-4, outfit_id=oid, pose_kind="sit", neck_pos=(154, 178),
    )
    draw_expressive_head(c, coat, 152, 128, rx=62, ry=52, species=sp, expression="happy", tilt_deg=5, outfit_id=oid)
    draw_heart(d, 234, 82, 13)
    save_canvas("happy_pet", c)

    # 7. angry_airplane
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(206, 262), (262, 234), (274, 178)], coat, sp, puffed=True)
    draw_seamless_body_and_limbs(
        d, (158, 228, 56, 58),
        [
            {"pts": [(198, 244), (216, 270), (206, 294)], "w": 24 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(118, 214), (114, 256), (118, 294)], "w": 22 + leg_boost, "kind": "front"},
            {"pts": [(180, 214), (182, 256), (178, 296)], "w": 22 + leg_boost, "kind": "front"},
        ],
        coat, belly_shift_x=-4, outfit_id=oid, pose_kind="sit", neck_pos=(154, 178),
    )
    draw_expressive_head(c, coat, 152, 130, rx=62, ry=52, species=sp, ear_mode="airplane", expression="angry", outfit_id=oid)
    draw_anger_vein(d, 230, 72)
    save_canvas("angry_airplane", c)

    # 8. nibble_bite
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(210, 258), (264, 228), (268, 176)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (166, 228, 56, 56),
        [
            {"pts": [(202, 244), (218, 270), (210, 294)], "w": 24 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(128, 214), (96, 228), (70, 250)], "w": 22 + leg_boost, "kind": "front", "show_pads": True, "crease": False, "paw_angle": -22},
            {"pts": [(166, 222), (156, 262), (146, 295)], "w": 23 + leg_boost, "kind": "front"},
        ],
        coat, belly_shift_x=-10, outfit_id=oid, pose_kind="sit", neck_pos=(152, 180),
    )
    draw_expressive_head(c, coat, 144, 132, rx=60, ry=51, species=sp, expression="nibble", tilt_deg=8, outfit_id=oid)
    save_canvas("nibble_bite", c)

    # 9. summer_sploot
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(244, 272), (274, 278), (298, 286)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (176, 266, 76, 30),
        [
            {"pts": [(222, 268), (254, 284), (280, 295)], "w": 22 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False},
            {"pts": [(108, 274), (70, 284), (38, 295)], "w": 20 + leg_boost, "kind": "front", "crease": False},
            {"pts": [(138, 276), (112, 288), (90, 297)], "w": 20 + leg_boost, "kind": "front", "crease": False},
        ],
        coat, belly_shift_x=-10, outfit_id=oid, pose_kind="sploot", neck_pos=(126, 264),
    )
    draw_expressive_head(c, coat, 108, 240, rx=50, ry=40, species=sp, ear_mode="sleep", expression="sploot", outfit_id=oid)
    draw_sweat(d, 170, 198)
    save_canvas("summer_sploot", c)

    # 10. summer_struggle
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(164, 248), (120, 278), (82, 266)], coat, sp, puffed=True)
    draw_seamless_body_and_limbs(
        d, (162, 196, 48, 54),
        [
            {"pts": [(122, 176), (88, 180), (66, 204)], "w": 21 + leg_boost, "kind": "front", "show_pads": True, "crease": False, "paw_angle": -30},
            {"pts": [(202, 176), (236, 180), (256, 202)], "w": 21 + leg_boost, "kind": "front", "show_pads": True, "crease": False, "paw_angle": 30},
            {"pts": [(136, 230), (106, 254), (92, 280)], "w": 23 + leg_boost, "kind": "hind", "show_pads": True, "crease": False, "sleeve": False, "paw_angle": -22},
            {"pts": [(188, 230), (220, 252), (236, 278)], "w": 23 + leg_boost, "kind": "hind", "show_pads": True, "crease": False, "sleeve": False, "paw_angle": 22},
        ],
        coat, outfit_id=oid, pose_kind="struggle", neck_pos=(162, 156),
    )
    draw_expressive_head(c, coat, 162, 114, rx=56, ry=48, species=sp, ear_mode="airplane", expression="angry", tilt_deg=-4, outfit_id=oid)
    draw_anger_vein(d, 228, 60)
    save_canvas("summer_struggle", c)

    # 11. winter_clingy
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(204, 268), (242, 286), (186, 298)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (158, 228, 56, 58),
        [
            {"pts": [(120, 214), (118, 256), (122, 295)], "w": 22 + leg_boost, "kind": "front"},
            {"pts": [(180, 214), (182, 256), (178, 295)], "w": 22 + leg_boost, "kind": "front"},
        ],
        coat, belly_shift_x=-4, outfit_id=oid, pose_kind="sit", neck_pos=(156, 178),
    )
    draw_expressive_head(c, coat, 154, 128, rx=62, ry=52, species=sp, expression="happy", tilt_deg=7, outfit_id=oid)
    draw_heart(d, 230, 82, 13)
    save_canvas("winter_clingy", c)

    # 12. winter_sweater — When outfit is 'none', shows classic cozy bear hoodie; otherwise wears user's chosen outfit!
    sweater_oid = "bear_hoodie" if oid == "none" else oid
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_tail(d, [(204, 268), (256, 264), (258, 220)], coat, sp)
    draw_seamless_body_and_limbs(
        d, (158, 226, 56, 56),
        [
            {"pts": [(118, 218), (114, 258), (118, 295)], "w": 22 + leg_boost, "kind": "front", "sleeve": True},
            {"pts": [(182, 218), (184, 258), (180, 295)], "w": 22 + leg_boost, "kind": "front", "sleeve": True},
        ],
        coat, outfit_id=sweater_oid, pose_kind="sit", neck_pos=(156, 174),
    )
    draw_expressive_head(c, coat, 154, 124, rx=62, ry=52, species=sp, expression="normal", outfit_id=sweater_oid)
    save_canvas("winter_sweater", c)

    # 13. peek_work
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c, "RGBA")
    draw_seamless_body_and_limbs(d, (160, 294, 72, 58), [], coat, outfit_id=oid, pose_kind="sit", neck_pos=(160, 250))
    draw_expressive_head(c, coat, 160, 198, rx=72, ry=62, species=sp, expression="peek", outfit_id=oid)
    _draw_sculpted_paw(d, (108, 304), coat, False, outline=3.2, rx=22, ry=14, pass_mode="both")
    _draw_sculpted_paw(d, (212, 304), coat, False, outline=3.2, rx=22, ry=14, pass_mode="both")
    save_canvas("peek_work", c)

    # --- FULL-BODY DESK WORKER SERIES (pixel-locked to keyboard + mousepad + live gliding rig!) ---
    sleeve_col = _outfit_sleeve_color(oid)

    def make_desk_canvas(limbs: list[dict], draw_mouse: bool, head_tilt: float = 0.0, head_dx: float = 0.0, expr: str = "normal") -> Image.Image:
        img_c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        img_d = ImageDraw.Draw(img_c, "RGBA")
        draw_tail(img_d, [(216, 246), (266, 232), (274, 174 if sp == "cat" else 198)], coat, sp)
        draw_seamless_body_and_limbs(
            img_d, (158, 214, 56, 54),
            [{"pts": [(200, 236), (214, 260), (206, 280)], "w": 23 + leg_boost, "kind": "hind", "layer": "back", "sleeve": False}],
            coat, belly_shift_x=-4, outfit_id=oid, pose_kind="desk", neck_pos=(156, 168),
        )
        draw_desk_keyboard_and_pad(img_d, draw_mouse=draw_mouse)
        # Front working arms drawn ON TOP of keyboard/mousepad seamlessly (with matching outfit sleeves!)
        for lb in limbs:
            w = lb.get("w", 22.0) + leg_boost * 0.6
            is_slv = sleeve_col is not None
            col = sleeve_col if is_slv and sleeve_col else _rgba(coat.main)
            shd = _rgba(_tint(col[:3], 0.84))
            hi = _rgba(_blend(col[:3], (255, 255, 255), 0.22))
            _draw_sculpted_tube(img_d, lb["pts"], w, INK, kind="front", extra_r=3.2)
            _draw_sculpted_paw(img_d, lb["pts"][-1], coat, lb.get("show_pads", False), 3.0, 15.0, 11.0, pass_mode="outline")
            _paint_limb_details(img_d, lb, coat, col, shd, hi, is_slv, 3.0)
            _draw_sculpted_paw(img_d, lb["pts"][-1], coat, lb.get("show_pads", False), 3.0, 15.0, 11.0, pass_mode="fill")

        # Re-paint outfit collar on top of arm shoulder roots so collars/ties/scarves stay super crisp!
        if oid != "none":
            _draw_outfit_collar(img_d, (156, 168), 46.0, oid)
        draw_expressive_head(img_c, coat, 154 + head_dx, 120, rx=58, ry=49, species=sp, expression=expr, tilt_deg=head_tilt, outfit_id=oid)
        return img_c

    save_canvas(
        "work_desk_idle",
        make_desk_canvas(
            [
                {"pts": [(126, 204), (110, 234), (96, 264)], "w": 21},
                {"pts": [(178, 204), (168, 236), (156, 266)], "w": 21},
            ],
            draw_mouse=True,
        ),
    )

    save_canvas(
        "work_desk_type_l",
        make_desk_canvas(
            [
                {"pts": [(122, 204), (104, 238), (88, 266)], "w": 21},
                {"pts": [(176, 204), (166, 212), (154, 222)], "w": 20, "show_pads": True},
            ],
            draw_mouse=True, head_tilt=3.0, head_dx=-3.0, expr="excited",
        ),
    )

    save_canvas(
        "work_desk_type_r",
        make_desk_canvas(
            [
                {"pts": [(122, 204), (102, 214), (84, 224)], "w": 20, "show_pads": True},
                {"pts": [(178, 204), (164, 240), (152, 268)], "w": 21},
            ],
            draw_mouse=True, head_tilt=-3.0, head_dx=3.0, expr="excited",
        ),
    )

    # 17–20. work_desk_mouse + 3-layer live gliding mouse rig!
    c_base = make_desk_canvas(
        [{"pts": [(126, 204), (108, 236), (94, 264)], "w": 21}],
        draw_mouse=False, head_tilt=-2.5, head_dx=5.0, expr="normal",
    )
    save_canvas("work_desk_mouse_base", c_base)

    # Shearable right forearm (matches outfit sleeve color!)
    c_arm = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d_arm = ImageDraw.Draw(c_arm, "RGBA")
    arm_pts = [(200, 204), (216, 236), (230, 268)]
    is_slv = sleeve_col is not None
    col = sleeve_col if is_slv and sleeve_col else _rgba(coat.main)
    shd = _rgba(_tint(col[:3], 0.84))
    hi = _rgba(_blend(col[:3], (255, 255, 255), 0.22))
    _draw_sculpted_tube(d_arm, arm_pts, 21.0 + leg_boost * 0.6, INK, kind="front", extra_r=3.2)
    _paint_limb_details(d_arm, {"pts": arm_pts, "w": 21.0 + leg_boost * 0.6, "kind": "front"}, coat, col, shd, hi, is_slv, 3.0)
    save_canvas("work_desk_mouse_arm", c_arm)

    c_paw = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d_paw = ImageDraw.Draw(c_paw, "RGBA")
    draw_wireless_mouse(d_paw, 232.0, 287.0)
    _draw_sculpted_paw(d_paw, (230.0, 275.0), coat, False, outline=3.0, rx=15.0, ry=11.0, pass_mode="both")
    save_canvas("work_desk_mouse_paw", c_paw)

    c_full_mouse = c_base.copy()
    c_full_mouse.alpha_composite(c_arm, (0, 0))
    c_full_mouse.alpha_composite(c_paw, (0, 0))
    save_canvas("work_desk_mouse", c_full_mouse)

    return saved


def generate_full_sprite_set(
    photo_path: Path | list[Path],
    out_dir: Path,
    style_id: str = "sticker",
    species: str = "auto",
    outfit_id: str = "none",
) -> dict[str, Path]:
    """Generate ALL 20 sprites from 1 or more photos + style + species + outfit!"""
    paths = [photo_path] if isinstance(photo_path, (str, Path)) else list(photo_path)
    coat, sp, _ = extract_pet_coat_multi(paths, style_id=style_id, species=species)
    return generate_full_sprite_set_from_coat(coat, sp, out_dir, outfit_id=outfit_id)


def make_popo_coat() -> PetCoat:
    """Signature Lynx-Point Popo coat palette so even the sample cat can try on all 8 outfits!"""
    return PetCoat(
        main=(196, 180, 162),
        belly=(246, 240, 230),
        paw_fur=(244, 238, 228),
        shadow=(160, 144, 128),
        highlight=(228, 218, 204),
        accent=(118, 102, 92),
        ear_inner=(236, 184, 178),
        eye=(102, 158, 204),
        nose=(206, 134, 124),
        pad=(198, 132, 134),
        pattern="tabby",
        has_blaze=False,
        has_tabby_m=True,
        has_socks=True,
        fluffy=True,
        short_legs=False,
    )
