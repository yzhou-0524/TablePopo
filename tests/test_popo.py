"""Automated verification tests & visual live-window preview renderer for Popo Desktop Pet."""

from __future__ import annotations

import datetime
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from popo_pet.brain import PopoBrain
from popo_pet.config import ASSETS_DIR, PetSettings
from popo_pet.input_monitor import GlobalInputMonitor, InputSnapshot
from popo_pet.sprites import REQUIRED_SPRITES, SpriteBank


def test_sprites_quality() -> None:
    missing = [s for s in REQUIRED_SPRITES if not (ASSETS_DIR / f"{s}.png").exists()]
    assert not missing, f"Missing sprites: {missing}"

    small_rig_parts = {
        "work_desk_mouse_arm",
        "work_desk_mouse_paw",
        "work_desk_mouse_sweater_arm",
        "work_desk_mouse_sweater_paw",
    }
    for name in REQUIRED_SPRITES:
        img = Image.open(ASSETS_DIR / f"{name}.png").convert("RGBA")
        arr = np.asarray(img)
        assert img.size == (320, 320), f"{name} bad size {img.size}"

        # Top corners must be fully transparent
        assert arr[0, 0, 3] == 0 and arr[0, -1, 3] == 0, f"{name} top corners not transparent"

        # Substantial solid area
        solid = arr[..., 3] > 200
        min_px = 500 if name in small_rig_parts else 8000
        assert solid.sum() > min_px, f"{name} too little opaque area: {solid.sum()}"

        # Verify ZERO neon-green chroma spill on visible pixels
        vis = arr[arr[..., 3] > 25]
        r = vis[:, 0].astype(np.int16)
        g = vis[:, 1].astype(np.int16)
        b = vis[:, 2].astype(np.int16)
        g_excess = g - np.maximum(r, b)
        assert int((g_excess > 45).sum()) == 0, f"{name} has green spill pixels!"

    print(f"[OK] All {len(REQUIRED_SPRITES)} sprites passed transparency & zero-green-spill checks.")


def test_seasonal_personality() -> None:
    s = PetSettings(season_mode="auto")
    assert s.effective_season(datetime.date(2026, 12, 22)) == "winter"
    assert s.effective_season(datetime.date(2026, 7, 15)) == "summer"
    assert s.effective_season(datetime.date(2026, 4, 10)) == "mild"
    assert s.should_wear_sweater(datetime.date(2026, 12, 22)) is True
    assert s.should_wear_sweater(datetime.date(2026, 7, 15)) is False

    # 1. Summer free-roam: starts splooting, refuses hold, escapes with gentle bite
    summer_cfg = PetSettings(season_mode="summer", work_sync_mode=False)
    brain = PopoBrain(summer_cfg)
    brain.init_for_season(500.0, 800.0)
    assert brain.state == "summer_sploot"

    ev = brain.on_drag_start()
    assert brain.state == "summer_struggle"
    assert ev.speech

    escaped = False
    for _ in range(70):
        ev2 = brain.on_drag_move(2.0, -1.0, 0.02)
        if ev2 and ev2.force_release_drag:
            escaped = True
            break
    assert escaped, "Summer Popo should wriggle free from being held!"
    assert brain.state == "nibble"

    # 2. Winter free-roam: starts clingy, loves being held
    winter_cfg = PetSettings(season_mode="winter", wear_sweater_in_winter=True, work_sync_mode=False)
    w_brain = PopoBrain(winter_cfg)
    w_brain.init_for_season(500.0, 800.0)
    assert w_brain.state == "winter_clingy"

    w_brain.on_drag_start()
    assert w_brain.state == "held_happy"
    for _ in range(100):
        ev_w = w_brain.on_drag_move(1.0, 0.0, 0.02)
        assert not (ev_w and ev_w.force_release_drag)
    w_brain.on_drag_end(800.0)
    assert w_brain.state == "winter_clingy"

    # 3. Temper & gentle bite from rapid poking
    mild_cfg = PetSettings(season_mode="mild", work_sync_mode=False)
    m_brain = PopoBrain(mild_cfg)
    m_brain.init_for_season(500.0, 800.0)
    states_seen = []
    for _ in range(5):
        m_brain.elapsed += 0.2
        m_brain.on_click()
        states_seen.append(m_brain.state)
    assert "angry" in states_seen and "nibble" in states_seen

    # 4. Freeze-dried treat chase & eat
    m_brain.toss_treat(700.0, 800.0)
    assert m_brain.state == "chase_treat"
    ate = False
    for _ in range(250):
        m_brain.tick(0.02, 0.0, 1920.0, 800.0, 186.0, 100.0, 100.0)
        if m_brain.state == "eat_treat":
            ate = True
            break
    assert ate and m_brain.patience == 100.0

    # 5. Work peek mode
    peek_cfg = PetSettings(work_peek_mode=True, work_sync_mode=False)
    p_brain = PopoBrain(peek_cfg)
    p_brain.init_for_season(500.0, 800.0)
    assert p_brain.state == "peek_work"
    assert p_brain.current_sprite_name() == ("peek_work_sweater" if peek_cfg.should_wear_sweater() else "peek_work")

    print("[OK] All seasonal personality, gentle-bite, temper, treat, and work-peek tests passed.")


def test_keyboard_and_mouse_work_sync() -> None:
    cfg = PetSettings(season_mode="winter", work_sync_mode=True)
    brain = PopoBrain(cfg)
    brain.init_for_season(1200.0, 800.0)
    assert brain.state == "work_desk_idle"

    # 1. Left-hand keyboard tap -> instant left paw down
    evs = brain.tick(
        0.02, 0.0, 1920.0, 800.0, 186.0, 500.0, 500.0,
        input_snap=InputSnapshot(left_tap=True, any_key_down=True, held_side="left"),
    )
    assert brain.state == "work_desk_type_l"
    assert any(e.particle_anchor == "kb_left" for e in evs)

    # 2. Right-hand keyboard tap -> instant right paw down
    evs = brain.tick(
        0.02, 0.0, 1920.0, 800.0, 186.0, 500.0, 500.0,
        input_snap=InputSnapshot(right_tap=True, any_key_down=True, held_side="right"),
    )
    assert brain.state == "work_desk_type_r"
    assert any(e.particle_anchor == "kb_right" for e in evs)

    # 3. Idle decay returns cleanly to work_desk_idle
    for _ in range(30):
        brain.tick(0.02, 0.0, 1920.0, 800.0, 186.0, 500.0, 500.0, input_snap=InputSnapshot())
    assert brain.state == "work_desk_idle"

    # 4. Moving mouse + clicking -> switches immediately to work_desk_mouse with live pad coords & click ripple
    evs = brain.tick(
        0.02, 0.0, 1920.0, 800.0, 186.0, 1500.0, 400.0,
        input_snap=InputSnapshot(
            mouse_moved=True,
            mouse_dx=24.0,
            mouse_dy=-6.0,
            mouse_pad_x=0.85,
            mouse_pad_y=-0.4,
            mouse_left_down=True,
            mouse_clicked=True,
        ),
    )
    assert brain.state == "work_desk_mouse"
    assert brain.mouse_pad_x > 0.8 and brain.mouse_pad_y < -0.3
    assert brain.mouse_click_press > 0.0
    assert any(e.particle_anchor == "mousepad" for e in evs)

    # 5. Live GlobalInputMonitor smoke test (verifies ctypes user32 polling works on Windows cleanly)
    mon = GlobalInputMonitor()
    s1 = mon.poll(0.02, 400.0, 400.0, 0.0, 0.0, 1920.0, 1080.0)
    s2 = mon.poll(0.02, 460.0, 380.0, 0.0, 0.0, 1920.0, 1080.0)
    assert s2.mouse_moved is True
    assert s2.mouse_pad_x > s1.mouse_pad_x

    print("[OK] Full-body keyboard typing, real-time mouse gliding, click ripple, and Win32 monitor tests passed.")


def test_sweater_outfits_all_modes() -> None:
    """Regression test: sweater works immediately and consistently across desk, peek, and free-roam modes."""
    # 1. Default winter desk mode wears sweater immediately and stays dressed while typing & moving mouse
    cfg = PetSettings(season_mode="winter", wear_sweater_in_winter=True, work_sync_mode=True)
    brain = PopoBrain(cfg)
    brain.init_for_season(1200.0, 800.0)
    assert brain.state == "work_desk_idle"
    assert brain.current_sprite_name() == "work_desk_idle_sweater"

    brain.tick(
        0.02, 0.0, 1920.0, 800.0, 186.0, 500.0, 500.0,
        input_snap=InputSnapshot(left_tap=True, any_key_down=True, held_side="left"),
    )
    assert brain.current_sprite_name() == "work_desk_type_l_sweater"

    brain.tick(
        0.02, 0.0, 1920.0, 800.0, 186.0, 500.0, 500.0,
        input_snap=InputSnapshot(right_tap=True, any_key_down=True, held_side="right"),
    )
    assert brain.current_sprite_name() == "work_desk_type_r_sweater"

    brain.type_hold_timer = 0.0
    brain.tick(
        0.02, 0.0, 1920.0, 800.0, 186.0, 620.0, 480.0,
        input_snap=InputSnapshot(mouse_moved=True, mouse_dx=20.0, mouse_pad_x=0.7),
    )
    assert brain.current_sprite_name() == "work_desk_mouse_sweater"

    # 2. Force-wearing sweater in mild/summer desk mode persists across ticks (no 20ms snap-back!)
    cfg_mild = PetSettings(season_mode="mild", work_sync_mode=True)
    b_mild = PopoBrain(cfg_mild)
    b_mild.init_for_season(1200.0, 800.0)
    assert b_mild.current_sprite_name() == "work_desk_idle"
    cfg_mild.set_wearing_sweater_now(True)
    assert cfg_mild.should_wear_sweater() is True
    for _ in range(10):
        b_mild.tick(0.02, 0.0, 1920.0, 800.0, 186.0, 500.0, 500.0, input_snap=InputSnapshot())
    assert b_mild.state == "work_desk_idle"
    assert b_mild.current_sprite_name() == "work_desk_idle_sweater"

    # Taking off sweater in winter actually takes it off cleanly
    cfg_win = PetSettings(season_mode="winter", wear_sweater_in_winter=True, force_sweater=True)
    changed = cfg_win.set_wearing_sweater_now(False)
    assert changed is True
    assert cfg_win.should_wear_sweater() is False
    assert cfg_win.outfit_mode == "never"

    # 3. Peek mode wears sweater
    cfg_peek = PetSettings(season_mode="mild", force_sweater=True, work_sync_mode=False, work_peek_mode=True)
    b_peek = PopoBrain(cfg_peek)
    b_peek.init_for_season(500.0, 800.0)
    assert b_peek.current_sprite_name() == "peek_work_sweater"

    # 4. Free-roam poses consistently wear sweater (no 7s flicker on winter_clingy, works in every state!)
    cfg_free = PetSettings(season_mode="winter", wear_sweater_in_winter=True, work_sync_mode=False)
    b_free = PopoBrain(cfg_free)
    expected_by_state = {
        "idle": "winter_sweater",
        "winter_clingy": "winter_clingy_sweater",
        "held_happy": "winter_clingy_sweater",
        "petting": "happy_pet_sweater",
        "angry": "angry_airplane_sweater",
        "nibble": "nibble_bite_sweater",
        "sleep": "sleep_curl_sweater",
        "play": "play_pounce_sweater",
        "walk": "walk_1_sweater",
        "summer_sploot": "summer_sploot_sweater",
        "summer_struggle": "summer_struggle_sweater",
    }
    b_free.walk_frame_idx = 0
    for st, expected_sprite in expected_by_state.items():
        b_free.enter_state(st, 10.0)  # type: ignore[arg-type]
        for sec in (0.0, 4.0, 8.0, 12.0):
            b_free.elapsed = sec
            assert b_free.current_sprite_name() == expected_sprite, (
                f"state={st} t={sec}: got {b_free.current_sprite_name()}, expected {expected_sprite}"
            )

    print("[OK] Sweater outfits work seamlessly across desk, peek, free-roam, and toggle semantics.")


def test_live_qt_sweater_toggle_rendering() -> None:
    """Verify real PopoPetWindow rendering & menu outfit toggles change rendered pixels cleanly."""
    from PySide6.QtWidgets import QApplication, QMenu

    from popo_pet.pet_window import PopoPetWindow

    _app = QApplication.instance() or QApplication([])
    sprites = SpriteBank(ASSETS_DIR)

    for state, work_sync, work_peek in (
        ("work_desk_idle", True, False),
        ("work_desk_mouse", True, False),
        ("peek_work", False, True),
    ):
        cfg = PetSettings(
            season_mode="mild",
            work_sync_mode=work_sync,
            work_peek_mode=work_peek,
            show_bubbles=False,
        )
        brain = PopoBrain(cfg)
        win = PopoPetWindow(sprites, brain, cfg, lambda: QMenu())
        win._timer.stop()
        brain.enter_state(state, 5.0)  # type: ignore[arg-type]
        brain.mouse_pad_x = 0.75
        brain.mouse_pad_y = 0.2
        bare_img = win.grab().toImage()

        cfg.set_wearing_sweater_now(True)
        win.update()
        sweater_img = win.grab().toImage()
        assert bare_img != sweater_img, f"Rendered pixels did not change when putting on sweater in {state}!"

        cfg.set_wearing_sweater_now(False)
        win.update()
        bare_again = win.grab().toImage()
        assert bare_again == bare_img, f"Rendered pixels did not revert cleanly when taking off sweater in {state}!"
        win.close()

    print("[OK] Live Qt pixel-diff tests confirmed instant sweater dress/undress in desk, mouse-rig, and peek modes.")


def test_cursor_head_and_eye_tracking() -> None:
    """Verify motion-only synchronized head+eye tracking, return-to-rest, all-sprite rigs, and Qt rendering."""
    from PySide6.QtWidgets import QApplication, QMenu

    from popo_pet.pet_window import PopoPetWindow

    # 1. Stationary mouse (even parked far away!) keeps Popo at exact (0, 0) original rest pose
    cfg = PetSettings(season_mode="winter", work_sync_mode=True, follow_cursor_gaze=True)
    brain = PopoBrain(cfg)
    brain.init_for_season(1600.0, 820.0)
    for _ in range(25):
        brain.tick(0.02, 0.0, 1920.0, 820.0, 186.0, 200.0, 150.0, input_snap=InputSnapshot())
    assert brain.head_look_x == 0.0 and brain.head_look_y == 0.0
    assert brain.eye_look_x == 0.0 and brain.eye_look_y == 0.0

    # 2. Active mouse sweep right -> head & eyes move TOGETHER in lockstep toward right!
    cx = 900.0
    for _ in range(12):
        cx += 45.0
        brain.tick(
            0.02, 0.0, 1920.0, 820.0, 186.0, cx, 320.0,
            input_snap=InputSnapshot(mouse_moved=True, mouse_dx=45.0),
        )
    assert brain.head_look_x > 0.35
    assert brain.eye_look_x == brain.head_look_x and brain.eye_look_y == brain.head_look_y

    # 3. Active mouse sweep left -> head & eyes turn together to the left!
    for _ in range(16):
        cx -= 55.0
        brain.tick(
            0.02, 0.0, 1920.0, 820.0, 186.0, cx, 320.0,
            input_snap=InputSnapshot(mouse_moved=True, mouse_dx=-55.0),
        )
    assert brain.head_look_x < -0.4
    assert brain.eye_look_x == brain.head_look_x and brain.eye_look_y == brain.head_look_y

    # 4. Mouse stops moving -> smoothly returns back to exact (0, 0) original neutral look!
    for _ in range(110):
        brain.tick(0.02, 0.0, 1920.0, 820.0, 186.0, cx, 320.0, input_snap=InputSnapshot())
    assert brain.head_look_x == 0.0 and brain.head_look_y == 0.0
    assert brain.eye_look_x == 0.0 and brain.eye_look_y == 0.0

    # 5. SpriteBank face rig extraction across all sprites (hand-drawn pupils + parallel anti-strabismus bounds)
    _app = QApplication.instance() or QApplication([])
    sprites = SpriteBank(ASSETS_DIR)
    closed_eye_sprites = {"happy_pet", "happy_pet_sweater", "sleep_curl", "sleep_curl_sweater"}
    rig_parts = {
        "work_desk_mouse_arm",
        "work_desk_mouse_paw",
        "work_desk_mouse_sweater_arm",
        "work_desk_mouse_sweater_paw",
    }
    for name in REQUIRED_SPRITES:
        if name in rig_parts:
            continue
        rig = sprites.get_face_rig(name)
        if name in closed_eye_sprites:
            assert rig.eye_count == 0, f"Closed-eye sprite {name} should not detect open eyes!"
        else:
            assert rig.eye_count == 2, f"Open-eye sprite {name} expected 2 eyes, got {rig.eye_count}"
            assert rig.pupils_img is not None
            assert 0.0 < rig.eye_max_tx <= 3.1 and 0.0 < rig.eye_max_ty <= 2.3

    # 6. Real PopoPetWindow rendering: rest uses untouched original sprite; left vs right visibly tracks
    for state, work_sync, work_peek, flip_left in (
        ("work_desk_idle", True, False, False),
        ("work_desk_mouse", True, False, False),
        ("peek_work", False, True, False),
        ("idle", False, False, True),
    ):
        wcfg = PetSettings(
            season_mode="winter",
            wear_sweater_in_winter=True,
            work_sync_mode=work_sync,
            work_peek_mode=work_peek,
            follow_cursor_gaze=True,
            show_bubbles=False,
        )
        wb = PopoBrain(wcfg)
        win = PopoPetWindow(sprites, wb, wcfg, lambda: QMenu())
        win._timer.stop()
        wb.enter_state(state, 5.0)  # type: ignore[arg-type]
        wb.facing_left = flip_left

        # At neutral rest (0, 0), face rig is inactive -> renders 100% untouched original sprite!
        wb.head_look_x = wb.eye_look_x = 0.0
        wb.head_look_y = wb.eye_look_y = 0.0
        assert win._use_face_rig() is False

        wb.head_look_x = wb.eye_look_x = -0.95
        wb.head_look_y = wb.eye_look_y = -0.35
        assert win._use_face_rig() is True
        img_left = win.grab().toImage()

        wb.head_look_x = wb.eye_look_x = 0.95
        wb.head_look_y = wb.eye_look_y = 0.35
        img_right = win.grab().toImage()
        assert img_left != img_right, f"Gaze did not visually change rendered frame for {state} (flip={flip_left})"
        win.close()

    print("[OK] Motion-triggered synchronized head+eye tracking, return-to-rest, and Qt render tests passed.")


def render_live_window_preview(out_path: Path) -> None:
    """Render 4 live full-body keyboard & mouse sync states directly out of PopoPetWindow."""
    from PySide6.QtGui import QColor, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QMenu

    from popo_pet.pet_window import PopoPetWindow

    _app = QApplication.instance() or QApplication([])
    sprites = SpriteBank(ASSETS_DIR)
    assert len(sprites.available) == len(REQUIRED_SPRITES)
    assert not sprites.make_tray_icon().isNull()

    scenarios = [
        ("work_desk_type_l", False, 0.0, 0.0, 0.0, "哒哒哒！左爪敲键盘~", "tap", "kb_left"),
        ("work_desk_type_r", True, 0.0, 0.0, 0.0, "穿上小棉袄右爪敲键盘~", "tap", "kb_right"),
        ("work_desk_mouse", False, -0.95, -0.3, 0.0, "鼠标往左滑~", None, "mousepad"),
        ("work_desk_mouse", True, 0.95, 0.4, 1.0, "穿小棉袄滑鼠标点一下！", "click", "mousepad"),
    ]

    shots: list[QPixmap] = []
    for state, sweater, mx, my, click_p, line, particle, anchor in scenarios:
        cfg = PetSettings(
            season_mode="winter",
            wear_sweater_in_winter=sweater,
            work_sync_mode=True,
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
        if particle:
            win.spawn_particle(particle, 1, anchor=anchor)
            win.particles.update(0.08)

        shots.append(win.grab())
        win.close()

    w = shots[0].width()
    h = shots[0].height()
    pad = 16
    canvas = QPixmap(w * 2 + pad * 3, h * 2 + pad * 3)
    canvas.fill(QColor(28, 32, 42))
    p = QPainter(canvas)
    for idx, pm in enumerate(shots):
        r, c = divmod(idx, 2)
        x = pad + c * (w + pad)
        y = pad + r * (h + pad)
        bg = QColor(238, 241, 246) if idx % 2 == 0 else QColor(42, 48, 62)
        p.fillRect(x, y, w, h, bg)
        p.fillRect(x, y + h - 10, w, 10, QColor(24, 28, 36, 210))
        p.drawPixmap(x, y, pm)
    p.end()

    canvas.save(str(out_path))
    print(f"[OK] Saved live Qt full-body desk sync preview -> {out_path}")


if __name__ == "__main__":
    test_sprites_quality()
    test_seasonal_personality()
    test_keyboard_and_mouse_work_sync()
    test_sweater_outfits_all_modes()
    test_live_qt_sweater_toggle_rendering()
    test_cursor_head_and_eye_tracking()
    preview = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "preview_check.png"
    preview.parent.mkdir(parents=True, exist_ok=True)
    render_live_window_preview(preview)
