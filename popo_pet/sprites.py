"""Sprite loading, horizontal mirroring, HiDPI caching, and app icon helper."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap, QTransform

from .face_rig import SpriteFaceRig, build_sprite_face_rig


REQUIRED_SPRITES = [
    "idle_sit",
    "walk_1",
    "walk_2",
    "play_pounce",
    "sleep_curl",
    "angry_airplane",
    "nibble_bite",
    "peek_work",
    "happy_pet",
    "summer_sploot",
    "summer_struggle",
    "winter_clingy",
    "winter_sweater",
    "work_desk_idle",
    "work_desk_type_l",
    "work_desk_type_r",
    "work_desk_mouse",
    "work_desk_mouse_base",
    "work_desk_mouse_arm",
    "work_desk_mouse_paw",
    "work_desk_idle_sweater",
    "work_desk_type_l_sweater",
    "work_desk_type_r_sweater",
    "work_desk_mouse_sweater",
    "work_desk_mouse_sweater_base",
    "work_desk_mouse_sweater_arm",
    "work_desk_mouse_sweater_paw",
    "peek_work_sweater",
    "happy_pet_sweater",
    "winter_clingy_sweater",
    "angry_airplane_sweater",
    "nibble_bite_sweater",
    "sleep_curl_sweater",
    "walk_1_sweater",
    "walk_2_sweater",
    "play_pounce_sweater",
    "summer_sploot_sweater",
    "summer_struggle_sweater",
]


class SpriteBank:
    """Loads Popo's transparent PNG sprites and caches HiDPI scaled/flipped QPixmaps."""

    def __init__(self, sprites_dir: Path) -> None:
        self._dir = sprites_dir
        self._base: dict[str, QImage] = {}
        self._cache: dict[tuple[str, int, bool, int], QPixmap] = {}
        self._face_rigs: dict[str, SpriteFaceRig] = {}
        self._face_pm_cache: dict[tuple[str, str, int, int], QPixmap] = {}
        self._load_all()

    def _load_all(self) -> None:
        for path in sorted(self._dir.glob("*.png")):
            img = QImage(str(path))
            if not img.isNull():
                self._base[path.stem] = img

    @property
    def available(self) -> list[str]:
        return sorted(self._base.keys())

    def _resolve_name(self, name: str) -> str:
        if name in self._base:
            return name
        if name.endswith("_sweater"):
            bare = name[: -len("_sweater")]
            if bare in self._base:
                return bare
        return "idle_sit" if "idle_sit" in self._base else next(iter(self._base))

    def get(
        self,
        name: str,
        logical_size: int,
        flip_x: bool = False,
        dpr: float = 1.0,
    ) -> QPixmap:
        resolved = self._resolve_name(name)
        dpr_bucket = max(100, int(round(dpr * 100)))
        key = (resolved, logical_size, flip_x, dpr_bucket)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        img = self._base[resolved]
        if flip_x:
            img = img.transformed(QTransform().scale(-1.0, 1.0))

        phys_size = max(16, int(round(logical_size * (dpr_bucket / 100.0))))
        scaled = img.scaled(
            phys_size,
            phys_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pm = QPixmap.fromImage(scaled)
        pm.setDevicePixelRatio(dpr_bucket / 100.0)
        self._cache[key] = pm
        return pm

    def hit_alpha(
        self,
        name: str,
        logical_size: int,
        flip_x: bool,
        x: int,
        y: int,
    ) -> int:
        """Zero-allocation alpha hit-test directly against base QImage."""
        if x < 0 or y < 0 or x >= logical_size or y >= logical_size:
            return 0
        img = self._base[self._resolve_name(name)]
        bx = int(x * img.width() / logical_size)
        by = int(y * img.height() / logical_size)
        if flip_x:
            bx = img.width() - 1 - bx
        bx = max(0, min(img.width() - 1, bx))
        by = max(0, min(img.height() - 1, by))
        return img.pixelColor(bx, by).alpha()

    def make_tray_icon(self) -> QIcon:
        """Create a crisp square icon from Popo's face for the Windows system tray."""
        src = self._base.get("idle_sit") or self._base.get("peek_work")
        if src is None:
            return QIcon()
        w, h = src.width(), src.height()
        crop = src.copy(int(w * 0.14), int(h * 0.04), int(w * 0.72), int(h * 0.72))
        icon = QIcon()
        for sz in (16, 24, 32, 48, 64, 128):
            pm = QPixmap.fromImage(
                crop.scaled(
                    sz,
                    sz,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            icon.addPixmap(pm)
        return icon

    def _scale_qimage(self, img: QImage, logical_size: int, dpr_bucket: int) -> QPixmap:
        phys_size = max(16, int(round(logical_size * (dpr_bucket / 100.0))))
        scaled = img.scaled(
            phys_size,
            phys_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pm = QPixmap.fromImage(scaled)
        pm.setDevicePixelRatio(dpr_bucket / 100.0)
        return pm

    def get_face_rig(self, name: str) -> SpriteFaceRig:
        """Lazily build and cache Live2D-style body/head/eye rig for `name`."""
        resolved = self._resolve_name(name)
        rig = self._face_rigs.get(resolved)
        if rig is None:
            rig = build_sprite_face_rig(resolved, self._base[resolved])
            self._face_rigs[resolved] = rig
        return rig

    def get_face_pixmaps(
        self,
        name: str,
        logical_size: int,
        dpr: float = 1.0,
    ) -> tuple[SpriteFaceRig, QPixmap, QPixmap | None, QPixmap | None]:
        """Return (rig, body_pixmap, head_pixmap_or_None, pupils_pixmap_or_None) at HiDPI resolution."""
        resolved = self._resolve_name(name)
        rig = self.get_face_rig(resolved)
        dpr_bucket = max(100, int(round(dpr * 100)))

        body_key = (resolved, "body", logical_size, dpr_bucket)
        pm_body = self._face_pm_cache.get(body_key)
        if pm_body is None:
            pm_body = self._scale_qimage(rig.body_img, logical_size, dpr_bucket)
            self._face_pm_cache[body_key] = pm_body

        pm_head: QPixmap | None = None
        if rig.head_img is not None:
            head_key = (resolved, "head", logical_size, dpr_bucket)
            pm_head = self._face_pm_cache.get(head_key)
            if pm_head is None:
                pm_head = self._scale_qimage(rig.head_img, logical_size, dpr_bucket)
                self._face_pm_cache[head_key] = pm_head

        pm_pupils: QPixmap | None = None
        if rig.pupils_img is not None:
            pupils_key = (resolved, "pupils", logical_size, dpr_bucket)
            pm_pupils = self._face_pm_cache.get(pupils_key)
            if pm_pupils is None:
                pm_pupils = self._scale_qimage(rig.pupils_img, logical_size, dpr_bucket)
                self._face_pm_cache[pupils_key] = pm_pupils

        return rig, pm_body, pm_head, pm_pupils

    def clear_scale_cache(self) -> None:
        self._cache.clear()
        self._face_pm_cache.clear()
