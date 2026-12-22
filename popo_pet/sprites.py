"""Sprite loading, horizontal mirroring, HiDPI caching, and app icon helper."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap, QTransform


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
]


class SpriteBank:
    """Loads Popo's transparent PNG sprites and caches HiDPI scaled/flipped QPixmaps."""

    def __init__(self, sprites_dir: Path) -> None:
        self._dir = sprites_dir
        self._base: dict[str, QImage] = {}
        self._cache: dict[tuple[str, int, bool, int], QPixmap] = {}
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

    def clear_scale_cache(self) -> None:
        self._cache.clear()
