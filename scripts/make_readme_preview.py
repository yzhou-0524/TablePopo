"""Generate a clean cartoon-only showcase banner (docs/preview.png) for the GitHub README."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu

from popo_pet.brain import PopoBrain
from popo_pet.config import ASSETS_DIR, PetSettings, get_preferred_font_family
from popo_pet.pet_window import PopoPetWindow
from popo_pet.sprites import SpriteBank


def main() -> None:
    _app = QApplication.instance() or QApplication([])
    sprites = SpriteBank(ASSETS_DIR)
    font_family = get_preferred_font_family()

    cards = [
        ("一起办公 · 敲键盘", "work_desk_type_l", "winter", False, False, 0.0, 0.0, 0.0, "哒哒哒！左爪敲键盘~", "tap", "kb_left"),
        ("一起办公 · 动鼠标", "work_desk_mouse", "winter", False, False, 0.9, 0.25, 1.0, "你动鼠标我也滑~", "click", "mousepad"),
        ("冬天 · 粘人小棉袄", "idle", "winter", True, False, 0.0, 0.0, 0.0, "穿上小棉袄贴贴上班~", "heart", "head"),
        ("夏天 · 趴地拒抱", "summer_sploot", "summer", False, False, 0.0, 0.0, 0.0, "地板好凉快…别抱我!", "sweat", "head"),
        ("三岁脾气 · 温柔轻咬", "nibble", "mild", False, False, 0.0, 0.0, 0.0, "啊呜~（轻轻咬了一口）", "bite", "head"),
        ("专注工作 · 监工模式", "peek_work", "winter", False, True, 0.0, 0.0, 0.0, "盯——你在认真工作吗？", "heart", "head"),
    ]

    shots: list[tuple[str, QPixmap]] = []
    for title, state, season, sweater, peek, mx, my, click_p, line, particle, anchor in cards:
        cfg = PetSettings(
            season_mode=season,  # type: ignore[arg-type]
            wear_sweater_in_winter=sweater,
            work_sync_mode=state.startswith("work_desk"),
            work_peek_mode=peek,
            show_bubbles=True,
        )
        brain = PopoBrain(cfg)
        win = PopoPetWindow(sprites, brain, cfg, lambda: QMenu())
        win._timer.stop()
        brain.enter_state(state, 5.0)  # type: ignore[arg-type]
        brain.type_bounce = 0.85 if "type" in state else 0.0
        brain.mouse_pad_x = mx
        brain.mouse_pad_y = my
        brain.mouse_click_press = click_p
        win.say(line, 3.0)
        win._speech_timer = 2.0
        win.spawn_particle(particle, 1 if particle in ("bite", "tap", "click") else 2, anchor=anchor)
        win.particles.update(0.10)
        shots.append((title, win.grab()))
        win.close()

    cw = shots[0][1].width()
    ch = shots[0][1].height()
    cols, rows = 3, 2
    pad = 18
    label_h = 30
    header_h = 64

    total_w = cols * cw + (cols + 1) * pad
    total_h = header_h + rows * (ch + label_h) + (rows + 1) * pad

    canvas = QPixmap(total_w, total_h)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, total_w, total_h)
    grad.setColorAt(0.0, QColor(32, 37, 48))
    grad.setColorAt(1.0, QColor(44, 42, 54))
    p.fillRect(0, 0, total_w, total_h, grad)

    p.setPen(QColor(255, 247, 236))
    p.setFont(QFont(font_family, 18, QFont.Weight.Bold))
    p.drawText(QRectF(0, 12, total_w, 34), Qt.AlignmentFlag.AlignCenter, "TablePopo · 卡通山猫纹小猫 Popo 桌面宠物")
    p.setPen(QColor(196, 190, 184))
    p.setFont(QFont(font_family, 10))
    p.drawText(
        QRectF(0, 44, total_w, 22),
        Qt.AlignmentFlag.AlignCenter,
        "全身敲键盘动鼠标同步 · 冬粘人小棉袄 · 夏趴地拒抱 · 有脾气温柔轻咬 · 抛冻干互动",
    )

    for idx, (title, pm) in enumerate(shots):
        r, c = divmod(idx, cols)
        x = pad + c * (cw + pad)
        y = header_h + pad + r * (ch + label_h + pad)
        bg = QColor(246, 244, 239) if (r + c) % 2 == 0 else QColor(48, 55, 70)
        p.setPen(QPen(QColor(255, 255, 255, 35), 1.2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(x, y, cw, ch), 14, 14)
        # Simulated taskbar strip
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(26, 30, 38, 200))
        p.drawRoundedRect(QRectF(x + 2, y + ch - 11, cw - 4, 10), 4, 4)

        p.drawPixmap(x, y, pm)
        p.setPen(QColor(242, 236, 228))
        p.setFont(QFont(font_family, 10, QFont.Weight.DemiBold))
        p.drawText(QRectF(x, y + ch + 4, cw, label_h - 4), Qt.AlignmentFlag.AlignCenter, title)

    p.end()
    out = ROOT / "docs" / "preview.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out))
    print(f"[OK] Saved README preview showcase -> {out}")


if __name__ == "__main__":
    main()
