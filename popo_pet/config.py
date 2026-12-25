"""Configuration, persistence, and seasonal logic for Popo Desktop Pet."""

from __future__ import annotations

import datetime
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

SeasonMode = Literal["auto", "winter", "summer", "mild"]
ActualSeason = Literal["winter", "summer", "mild"]
OutfitMode = Literal["auto", "always", "never"]

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    # Bundled Windows executable (PyInstaller --onefile or --onedir)
    BUNDLE_ROOT = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    APP_ROOT = Path(sys.executable).resolve().parent
    DATA_DIR = Path(os.environ.get("APPDATA", str(APP_ROOT))) / "TablePopo"
else:
    BUNDLE_ROOT = Path(__file__).resolve().parent.parent
    APP_ROOT = BUNDLE_ROOT
    DATA_DIR = APP_ROOT / "data"

ASSETS_DIR = BUNDLE_ROOT / "assets" / "sprites"
SETTINGS_FILE = DATA_DIR / "settings.json"


@dataclass
class PetSettings:
    """User-configurable settings persisted across launches."""

    season_mode: SeasonMode = "auto"
    scale: float = 1.0  # 0.75 (小), 1.0 (中), 1.25 (大)
    wear_sweater_in_winter: bool = True
    force_sweater: bool = False
    always_on_top: bool = True
    show_bubbles: bool = True
    work_sync_mode: bool = True  # Full-body keyboard & mouse sync mode!
    work_peek_mode: bool = False
    follow_cursor_gaze: bool = True  # Smooth Live2D-style head & eye tracking toward cursor
    click_through: bool = False
    quiet_companion: bool = False  # Fewer random zoomies during deep work
    work_reminder_minutes: int = 45  # 0 disables gentle break/water reminders
    last_x: int | None = None
    last_y: int | None = None
    pet_outfits: dict[str, str] = field(default_factory=dict)

    def effective_season(self, today: datetime.date | None = None) -> ActualSeason:
        if self.season_mode != "auto":
            return self.season_mode
        now = today or datetime.date.today()
        month = now.month
        # Northern hemisphere (China): Nov-Feb winter, Jun-Sep summer, else mild
        if month in (11, 12, 1, 2):
            return "winter"
        if month in (6, 7, 8, 9):
            return "summer"
        return "mild"

    def should_wear_sweater(self, today: datetime.date | None = None) -> bool:
        if self.force_sweater:
            return True
        return self.effective_season(today) == "winter" and self.wear_sweater_in_winter

    @property
    def outfit_mode(self) -> OutfitMode:
        if self.force_sweater:
            return "always"
        if self.wear_sweater_in_winter:
            return "auto"
        return "never"

    def set_outfit_mode(self, mode: OutfitMode) -> None:
        if mode == "always":
            self.wear_sweater_in_winter = True
            self.force_sweater = True
        elif mode == "auto":
            self.wear_sweater_in_winter = True
            self.force_sweater = False
        else:
            self.wear_sweater_in_winter = False
            self.force_sweater = False

    def set_wearing_sweater_now(self, wear: bool, today: datetime.date | None = None) -> bool:
        """Immediately put on or take off Popo's sweater regardless of season; returns whether state changed."""
        before = self.should_wear_sweater(today)
        if wear:
            if self.effective_season(today) == "winter":
                self.wear_sweater_in_winter = True
            else:
                self.force_sweater = True
        else:
            self.force_sweater = False
            if self.effective_season(today) == "winter":
                self.wear_sweater_in_winter = False
        return self.should_wear_sweater(today) != before

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        try:
            SETTINGS_FILE.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    @classmethod
    def load(cls) -> "PetSettings":
        if not SETTINGS_FILE.exists():
            return cls()
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in raw.items() if k in valid_keys}
            return cls(**filtered)
        except Exception:
            return cls()


def season_label_cn(season: ActualSeason) -> str:
    return {
        "winter": "❄️ 冬天（粘人模式）",
        "summer": "☀️ 夏天（趴地拒抱模式）",
        "mild": "🌤️ 春秋（活泼日常）",
    }[season]


def is_autostart_enabled() -> bool:
    """Check if Popo is registered in Windows current-user startup."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        ) as key:
            winreg.QueryValueEx(key, "PopoDesktopPet")
            return True
    except OSError:
        return False


def set_autostart_enabled(enabled: bool) -> bool:
    """Enable or disable Windows startup for Popo Desktop Pet."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        vbs_launcher = APP_ROOT / "启动Popo.vbs"
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{Path(sys.executable).resolve()}"'
                else:
                    cmd = f'wscript.exe "{vbs_launcher}"'
                winreg.SetValueEx(key, "PopoDesktopPet", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, "PopoDesktopPet")
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def get_preferred_font_family() -> str:
    if os.name == "nt":
        return "Microsoft YaHei UI"
    return "PingFang SC"
