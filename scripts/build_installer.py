"""Build helper: generates Popo .ico, installer wizard art, and PyInstaller bundle."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SPRITES_DIR = ROOT / "assets" / "sprites"
INSTALLER_DIR = ROOT / "installer"
BUILD_ASSETS = ROOT / "build" / "installer_assets"


def generate_icon_and_wizard_art() -> tuple[Path, Path, Path]:
    """Generate crisp multi-res popo.ico and adorable Inno Setup wizard BMP graphics."""
    BUILD_ASSETS.mkdir(parents=True, exist_ok=True)

    # 1. Multi-resolution Windows .ico from Popo's face
    src = Image.open(SPRITES_DIR / "idle_sit.png").convert("RGBA")
    w, h = src.size
    face_crop = src.crop((int(w * 0.14), int(h * 0.04), int(w * 0.86), int(h * 0.76)))
    ico_path = BUILD_ASSETS / "popo.ico"
    face_crop.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    # 2. Inno Setup small top-right header graphic (55x55 BMP)
    small = Image.new("RGBA", (55, 55), (255, 251, 244, 255))
    face_55 = face_crop.resize((51, 51), Image.Resampling.LANCZOS)
    small.alpha_composite(face_55, (2, 2))
    small_bmp = BUILD_ASSETS / "wizard_small.bmp"
    small.convert("RGB").save(small_bmp, format="BMP")

    # 3. Inno Setup left sidebar graphic (164x314 BMP) featuring cozy full-body Popo
    side = Image.new("RGBA", (164, 314), (252, 245, 234, 255))
    draw = ImageDraw.Draw(side)
    # Soft warm gradient stripes & decorative bottom accent
    for y in range(314):
        t = y / 313.0
        r = int(253 - 14 * t)
        g = int(246 - 18 * t)
        b = int(235 - 20 * t)
        draw.line([(0, y), (163, y)], fill=(r, g, b, 255))
    draw.rectangle([0, 294, 163, 313], fill=(224, 196, 168, 255))

    desk_popo = Image.open(SPRITES_DIR / "work_desk_idle.png").convert("RGBA")
    desk_resized = desk_popo.resize((152, 152), Image.Resampling.LANCZOS)
    side.alpha_composite(desk_resized, (6, 126))

    sweater_popo = Image.open(SPRITES_DIR / "winter_sweater.png").convert("RGBA")
    sw_resized = sweater_popo.resize((96, 96), Image.Resampling.LANCZOS)
    side.alpha_composite(sw_resized, (34, 18))

    side_bmp = BUILD_ASSETS / "wizard_side.bmp"
    side.convert("RGB").save(side_bmp, format="BMP")

    return ico_path, small_bmp, side_bmp


def run_pyinstaller(ico_path: Path, onefile: bool = False) -> Path:
    """Package TablePopo via PyInstaller cleanly (excluding unused bulky Qt modules)."""
    py_exe = sys.executable
    mode_flag = "--onefile" if onefile else "--onedir"
    cmd = [
        py_exe,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        mode_flag,
        "--windowed",
        "--name",
        "PopoDesktopPet",
        "--icon",
        str(ico_path),
        "--add-data",
        f"{SPRITES_DIR};assets/sprites",
        "--exclude-module",
        "PySide6.QtWebEngine",
        "--exclude-module",
        "PySide6.QtWebEngineCore",
        "--exclude-module",
        "PySide6.QtWebEngineWidgets",
        "--exclude-module",
        "PySide6.QtPdf",
        "--exclude-module",
        "PySide6.Qt3DCore",
        "--exclude-module",
        "PySide6.QtMultimedia",
        "--exclude-module",
        "PySide6.QtQml",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.QtSql",
        "--exclude-module",
        "PySide6.QtCharts",
        "--exclude-module",
        "PySide6.QtBluetooth",
        "--exclude-module",
        "PySide6.QtDesigner",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "unittest",
        "--exclude-module",
        "numpy.testing",
        str(ROOT / "main.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    return ROOT / "dist" / ("PopoDesktopPet.exe" if onefile else "PopoDesktopPet")


def find_iscc() -> Path | None:
    """Locate Inno Setup compiler (ISCC.exe) via PATH, default dirs, or Windows Registry."""
    which = shutil.which("iscc") or shutil.which("ISCC")
    if which:
        return Path(which)
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    if sys.platform == "win32":
        import winreg

        reg_paths = [
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for root_key, sub_path in reg_paths:
            try:
                with winreg.OpenKey(root_key, sub_path) as key:
                    i = 0
                    while True:
                        try:
                            sub_name = winreg.EnumKey(key, i)
                            i += 1
                            with winreg.OpenKey(key, sub_name) as item:
                                name, _ = winreg.QueryValueEx(item, "DisplayName")
                                if "Inno Setup" in str(name):
                                    loc, _ = winreg.QueryValueEx(item, "InstallLocation")
                                    exe = Path(str(loc)) / "ISCC.exe"
                                    if exe.exists():
                                        return exe
                        except OSError:
                            break
            except OSError:
                continue
    return None


def main() -> None:
    ico_path, _, _ = generate_icon_and_wizard_art()
    print(f"[OK] Generated icon & wizard art in {BUILD_ASSETS}")

    # Build fast-startup --onedir bundle for the Setup installer
    bundle_dir = run_pyinstaller(ico_path, onefile=False)
    print(f"[OK] Built PyInstaller app bundle -> {bundle_dir}")

    iscc = find_iscc()
    iss_file = INSTALLER_DIR / "TablePopo.iss"
    if iscc and iss_file.exists():
        print(f"Compiling one-click installer with {iscc}...")
        subprocess.run([str(iscc), str(iss_file)], cwd=str(ROOT), check=True)
        out_exe = ROOT / "dist" / "PopoDesktopPet_Setup.exe"
        print(f"[OK] Built one-click installer -> {out_exe} ({out_exe.stat().st_size / (1024*1024):.1f} MB)")
    else:
        print("[WARN] Inno Setup (ISCC.exe) not found; skipped Setup compilation.")


if __name__ == "__main__":
    main()
