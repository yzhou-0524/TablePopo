"""Frameless transparent desktop window for Popo and floating freeze-dried treat widget."""

from __future__ import annotations

import math
import random
from typing import Callable, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QTransform,
)
from PySide6.QtWidgets import QMenu, QWidget

from .brain import BrainEvent, PopoBrain
from .config import PetSettings, get_preferred_font_family
from .effects import ParticleSystem, Treat
from .face_rig import apply_head_transform, paint_tracking_pupils
from .input_monitor import GlobalInputMonitor, InputSnapshot
from .sprites import SpriteBank

BASE_SPRITE_PX = 186  # Crisp full-body desktop size so keyboard & gliding mouse are super clear!
BUBBLE_HEADROOM = 82
SIDE_PAD = 56
BOTTOM_MARGIN = 6

# Mouse-gliding rig anchor coordinates in normalized 320px sprite space
RIG_SHOULDER_Y = 206.0
RIG_WRIST_Y = 266.0
RIG_ARM_LEN = RIG_WRIST_Y - RIG_SHOULDER_Y


class TreatOverlay(QWidget):
    """Tiny transparent click-through window rendering a thrown freeze-dried treat (冻干)."""

    SIZE = 44

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._phase: float = 0.0

    def sync_treat(self, treat: Optional[Treat], dt: float) -> None:
        if treat is None or treat.eaten:
            if self.isVisible():
                self.hide()
            return
        self._phase += dt * 6.0
        tx = int(round(treat.x - self.SIZE * 0.5))
        ty = int(round(treat.y - self.SIZE * 0.65))
        self.move(tx, ty)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)

        cx, cy = self.SIZE * 0.5, self.SIZE * 0.56
        # Little soft ground shadow
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(40, 32, 28, 55))
        painter.drawEllipse(QPointF(cx, cy + 10), 11, 3.5)

        # Cute freeze-dried chicken cube (冻干块) with warm dark-brown outline
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(math.sin(self._phase) * 4.0)
        rect = QRectF(-10, -9, 20, 18)
        painter.setPen(QPen(QColor(72, 52, 42), 2.2))
        painter.setBrush(QBrush(QColor(246, 224, 186)))
        painter.drawRoundedRect(rect, 4.5, 4.5)

        # Little crispy freeze-dried texture dots
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(218, 186, 138))
        for dx, dy in ((-4, -3), (3, -2), (-2, 3), (4, 3)):
            painter.drawEllipse(QPointF(dx, dy), 1.6, 1.6)
        painter.restore()


class PopoPetWindow(QWidget):
    """Main transparent desktop pet window for Popo."""

    def __init__(
        self,
        sprites: SpriteBank,
        brain: PopoBrain,
        settings: PetSettings,
        menu_builder: Callable[[], QMenu],
        start_offset_x: int = 0,
    ) -> None:
        super().__init__(None)
        self.sprites = sprites
        self.brain = brain
        self.settings = settings
        self.menu_builder = menu_builder
        self.particles = ParticleSystem()
        self.treat_overlay = TreatOverlay()
        self.input_monitor = GlobalInputMonitor()
        self.font_family = get_preferred_font_family()

        # Speech bubble state
        self._speech_text: str = ""
        self._speech_timer: float = 0.0
        self._speech_max: float = 3.0

        # Mouse / drag state
        self._press_global: Optional[QPointF] = None
        self._last_drag_global: Optional[QPointF] = None
        self._drag_offset: QPointF = QPointF()
        self._dragging: bool = False
        self._last_hover_pos: Optional[QPointF] = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self._apply_window_flags(initial=True)
        self._update_geometry_size()

        # Position Popo nicely on primary screen bottom-right work corner (above taskbar)
        avail = self._current_available_rect()
        floor_y = self._floor_y_for_rect(avail)
        if settings.last_x is not None and start_offset_x == 0:
            start_x = float(max(avail.left(), min(avail.right() - self.sprite_px, settings.last_x)))
        else:
            start_x = float(max(avail.left() + 20, avail.right() - self.sprite_px - 80 - start_offset_x))

        ev = self.brain.init_for_season(start_x, floor_y)
        self._sync_window_pos()
        self._handle_event(ev)

        # Smooth 50 FPS update loop (~20ms) — silky animations with tiny CPU usage
        self._dt = 0.020
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(20)

    # --- Sizing & Screen Coordinates ---

    @property
    def sprite_px(self) -> int:
        return max(96, int(round(BASE_SPRITE_PX * self.settings.scale)))

    def _update_geometry_size(self) -> None:
        w = self.sprite_px + SIDE_PAD * 2
        h = self.sprite_px + BUBBLE_HEADROOM + BOTTOM_MARGIN
        self.setFixedSize(w, h)

    def _current_available_rect(self) -> QRect:
        center = QPoint(
            int(self.brain.x + self.sprite_px * 0.5),
            int(self.brain.y + self.sprite_px * 0.5),
        )
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _floor_y_for_rect(self, avail: QRect) -> float:
        # In peek_work mode, sprite is flush to bottom pixel so Popo rests right on top of taskbar!
        if self.settings.work_peek_mode:
            return float(avail.bottom() + 1 - self.sprite_px)
        # Normal standing/splooting sprites have a small bottom margin inside 320x320 PNG
        bottom_pad_scaled = self.sprite_px * (12.0 / 320.0)
        return float(avail.bottom() + 1 - self.sprite_px + bottom_pad_scaled)

    def _sync_window_pos(self) -> None:
        win_x = int(round(self.brain.x - SIDE_PAD))
        win_y = int(round(self.brain.y - BUBBLE_HEADROOM))
        self.move(win_x, win_y)

    # --- Window Flags & Public Controls ---

    def _apply_window_flags(self, initial: bool = False) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        if self.settings.click_through:
            flags |= Qt.WindowType.WindowTransparentForInput

        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        self.setWindowOpacity(0.84 if self.settings.click_through else 1.0)
        if was_visible or not initial:
            self._sync_window_pos()
            self.show()

    def refresh_settings(self, reposition_floor: bool = False) -> None:
        self._update_geometry_size()
        self._apply_window_flags(initial=False)
        avail = self._current_available_rect()
        floor_y = self._floor_y_for_rect(avail)
        self.brain.x = float(max(avail.left(), min(avail.right() - self.sprite_px, self.brain.x)))
        if reposition_floor or self.settings.work_peek_mode:
            self.brain.y = floor_y
        else:
            self.brain.y = min(self.brain.y, floor_y)
        self._sync_window_pos()
        self.update()

    def reset_to_corner(self) -> None:
        avail = QGuiApplication.primaryScreen().availableGeometry()
        self.brain.x = float(avail.right() - self.sprite_px - 72)
        self.brain.y = self._floor_y_for_rect(avail)
        self.brain.vx = 0.0
        self.brain.vy = 0.0
        self.brain.target_x = None
        self._sync_window_pos()
        self.say("回位啦！我就在这里陪你~", 2.6)

    def say(self, text: str, duration: float = 3.2) -> None:
        if not text or not self.settings.show_bubbles:
            return
        self._speech_text = text
        self._speech_timer = duration
        self._speech_max = max(0.5, duration)
        self.update()

    def _head_top_y(self) -> float:
        """Return visual top-of-head Y inside window coordinates for snug bubble/particle placement."""
        sprite = self.brain.current_sprite_name()
        if sprite.startswith("summer_sploot"):
            frac = 0.50
        elif sprite.startswith("sleep_curl"):
            frac = 0.34
        elif sprite.startswith("peek_work"):
            frac = 0.14
        elif sprite.startswith(("walk_1", "walk_2")):
            frac = 0.16
        else:
            frac = 0.08
        return BUBBLE_HEADROOM + self.sprite_px * frac

    def spawn_particle(self, kind: str, count: int = 1, anchor: str = "head") -> None:
        if anchor == "kb_left":
            cx = SIDE_PAD + self.sprite_px * (88.0 / 320.0)
            cy = BUBBLE_HEADROOM + self.sprite_px * (258.0 / 320.0)
            self.particles.spawn(kind, cx, cy, count=count, spread=10.0)  # type: ignore[arg-type]
            return
        if anchor == "kb_right":
            cx = SIDE_PAD + self.sprite_px * (148.0 / 320.0)
            cy = BUBBLE_HEADROOM + self.sprite_px * (264.0 / 320.0)
            self.particles.spawn(kind, cx, cy, count=count, spread=10.0)  # type: ignore[arg-type]
            return
        if anchor == "mousepad":
            scale = self.sprite_px / 320.0
            mdx = self.brain.mouse_pad_x * 14.5
            mdy = self.brain.mouse_pad_y * 4.0
            cx = SIDE_PAD + (232.0 + mdx) * scale
            cy = BUBBLE_HEADROOM + (286.0 + mdy) * scale
            self.particles.spawn(kind, cx, cy, count=count, spread=2.0)  # type: ignore[arg-type]
            return

        head_y = self._head_top_y()
        if kind == "bite":
            side = -1.0 if self.brain.facing_left else 1.0
            cx = SIDE_PAD + self.sprite_px * (0.5 + side * 0.28)
            cy = head_y + self.sprite_px * 0.18
            self.particles.spawn(kind, cx, cy, count=count, spread=6.0)  # type: ignore[arg-type]
            return
        cx = SIDE_PAD + self.sprite_px * 0.52
        cy = max(24.0, head_y - 6.0)
        self.particles.spawn(kind, cx, cy, count=count, spread=20.0)  # type: ignore[arg-type]

    def toss_treat_near_popo(self) -> None:
        avail = self._current_available_rect()
        pet_cx = self.brain.x + self.sprite_px * 0.5
        # Toss to whichever side has more desktop room so Popo gets a fun sprint!
        room_left = pet_cx - avail.left()
        room_right = avail.right() - pet_cx
        if room_left > room_right:
            dist = random.uniform(130.0, min(320.0, max(150.0, room_left - 60.0)))
            tx = max(avail.left() + 45.0, pet_cx - dist)
        else:
            dist = random.uniform(130.0, min(320.0, max(150.0, room_right - 60.0)))
            tx = min(avail.right() - 45.0, pet_cx + dist)

        ev = self.brain.toss_treat(tx, float(avail.bottom() - 4))
        self._handle_event(ev)

    def trigger_pet(self) -> None:
        self.brain.enter_state("petting", 2.8)
        self.brain.mood = min(100.0, self.brain.mood + 10.0)
        self.brain.affection = min(100.0, self.brain.affection + 6.0)
        from .dialogue import pick_line

        self.say(pick_line(f"pet_{self.brain.season}"), 2.8)
        self.spawn_particle("heart", 3)

    def trigger_gentle_bite(self) -> None:
        self.brain.enter_state("nibble", 1.8)
        from .dialogue import pick_line

        self.say(self.brain.custom_dialogues.get("nibble") or pick_line("nibble").replace("Popo", self.brain.pet_name), 3.4)
        self.spawn_particle("bite", 1)
        self.spawn_particle("heart", 1)

    def trigger_custom_behavior(self, pose_key: str, speech: str) -> None:
        pose_map = {
            "happy_pet": "petting",
            "nibble_bite": "nibble",
            "work_desk_type_l": "work_desk_type_l",
            "angry_airplane": "angry",
            "summer_sploot": "summer_sploot",
            "winter_sweater": "winter_clingy",
        }
        state = pose_map.get(pose_key, "petting")
        self.brain.enter_state(state, 3.0)  # type: ignore[arg-type]
        if speech:
            self.say(speech, 3.8)
        self.spawn_particle("sparkle", 2)

    def apply_event(self, ev: Optional[BrainEvent]) -> None:
        self._handle_event(ev)

    # --- Internal Loop ---

    def _handle_event(self, ev: Optional[BrainEvent]) -> None:
        if ev is None:
            return
        if ev.speech:
            self.say(ev.speech, ev.speech_duration)
        if ev.particle:
            self.spawn_particle(ev.particle[0], ev.particle[1], anchor=ev.particle_anchor)
        if ev.force_release_drag and self._dragging:
            self._dragging = False
            self._press_global = None
            self._last_drag_global = None
            self.unsetCursor()

    def _on_tick(self) -> None:
        avail = self._current_available_rect()
        floor_y = self._floor_y_for_rect(avail)
        cursor_pos = QCursor.pos()

        # Poll global keyboard & mouse only when full-body work-sync mode is enabled
        input_snap: Optional[InputSnapshot] = None
        if self.settings.work_sync_mode and not self.settings.work_peek_mode:
            cursor_screen = QGuiApplication.screenAt(cursor_pos) or QGuiApplication.primaryScreen()
            sgeo = cursor_screen.geometry()
            input_snap = self.input_monitor.poll(
                dt=self._dt,
                cursor_x=float(cursor_pos.x()),
                cursor_y=float(cursor_pos.y()),
                screen_left=float(sgeo.left()),
                screen_top=float(sgeo.top()),
                screen_width=float(max(1, sgeo.width())),
                screen_height=float(max(1, sgeo.height())),
            )

        events = self.brain.tick(
            dt=self._dt,
            screen_left=float(avail.left()),
            screen_right=float(avail.right()),
            floor_y=floor_y,
            pet_width=float(self.sprite_px),
            cursor_x=float(cursor_pos.x()),
            cursor_y=float(cursor_pos.y()),
            input_snap=input_snap,
        )
        for ev in events:
            self._handle_event(ev)

        if self._speech_timer > 0.0:
            self._speech_timer = max(0.0, self._speech_timer - self._dt)
            if self._speech_timer <= 0.0:
                self._speech_text = ""

        self.particles.update(self._dt)
        self.treat_overlay.sync_treat(self.brain.treat, self._dt)

        if not self._dragging:
            self._sync_window_pos()

        self.update()

    # --- Mouse Events ---

    def _point_in_popo(self, local_pos: QPointF) -> bool:
        sx = int(round(local_pos.x() - SIDE_PAD))
        sy = int(round(local_pos.y() - BUBBLE_HEADROOM))
        if sx < 0 or sy < 0 or sx >= self.sprite_px or sy >= self.sprite_px:
            return False
        sprite_name = self.brain.current_sprite_name()
        return self.sprites.hit_alpha(sprite_name, self.sprite_px, self.brain.facing_left, sx, sy) > 25

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            menu = self.menu_builder()
            menu.exec(event.globalPosition().toPoint())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if not self._point_in_popo(event.position()):
                event.ignore()
                return
            self._press_global = event.globalPosition()
            self._last_drag_global = event.globalPosition()
            self._drag_offset = event.globalPosition() - QPointF(self.brain.x, self.brain.y)
            self._dragging = False
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()

        # Left-button drag handling
        if self._press_global is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            gpos = event.globalPosition()
            if not self._dragging:
                if math.hypot(gpos.x() - self._press_global.x(), gpos.y() - self._press_global.y()) >= 7.0:
                    self._dragging = True
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    ev = self.brain.on_drag_start()
                    self._handle_event(ev)

            if self._dragging and self._last_drag_global is not None:
                dx = gpos.x() - self._last_drag_global.x()
                dy = gpos.y() - self._last_drag_global.y()
                self._last_drag_global = gpos

                self.brain.x = gpos.x() - self._drag_offset.x()
                self.brain.y = gpos.y() - self._drag_offset.y()
                self._sync_window_pos()

                ev = self.brain.on_drag_move(dx, dy, self._dt)
                self._handle_event(ev)
            event.accept()
            return

        # Hover petting detection (gentle cursor rubbing over Popo!)
        if self._point_in_popo(pos):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            if self._last_hover_pos is not None:
                dist = math.hypot(pos.x() - self._last_hover_pos.x(), pos.y() - self._last_hover_pos.y())
                if 1.5 < dist < 80.0:
                    ev = self.brain.on_pet_motion(dist)
                    self._handle_event(ev)
            self._last_hover_pos = pos
        else:
            self.unsetCursor()
            self._last_hover_pos = None

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._dragging:
            self._dragging = False
            self.unsetCursor()
            avail = self._current_available_rect()
            ev = self.brain.on_drag_end(self._floor_y_for_rect(avail))
            self._handle_event(ev)
            self.settings.last_x = int(round(self.brain.x))
            self.settings.last_y = int(round(self.brain.y))
            self.settings.save()
        elif self._press_global is not None:
            # Clean click without drag
            ev = self.brain.on_click()
            self._handle_event(ev)

        self._press_global = None
        self._last_drag_global = None
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._point_in_popo(event.position()):
            self.toss_treat_near_popo()
            event.accept()

    # --- Painting ---

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)

        # 1. Draw Popo with organic 50fps transform (and live gliding paw+mouse rig in work_desk_mouse!)
        sprite_name = self.brain.current_sprite_name()
        dpr = self.devicePixelRatioF()
        sx, sy, oy, rot = self.brain.animation_transform()

        pivot_x = SIDE_PAD + self.sprite_px * 0.5
        pivot_y = BUBBLE_HEADROOM + self.sprite_px * (
            0.5 if self.brain.state in ("summer_struggle", "held_happy") else 0.94
        )

        painter.save()
        painter.translate(pivot_x, pivot_y + oy)
        if abs(rot) > 0.01:
            painter.rotate(rot)
        painter.scale(sx, sy)
        draw_x = -self.sprite_px * 0.5
        draw_y = -(pivot_y - BUBBLE_HEADROOM)

        if sprite_name in ("work_desk_mouse", "work_desk_mouse_sweater") and f"{sprite_name}_base" in self.sprites.available:
            self._draw_live_mouse_rig(painter, sprite_name, draw_x, draw_y, dpr)
        else:
            self._draw_tracked_sprite(painter, sprite_name, draw_x, draw_y, dpr)
        painter.restore()

        # 2. Draw cute floating particles (hearts, Zzz, bite badge, tap sparks, click rings)
        self.particles.paint(painter, self.font_family)

        # 3. Draw warm cozy speech bubble above Popo
        if self._speech_text and self._speech_timer > 0.0 and self.settings.show_bubbles:
            self._draw_speech_bubble(painter)

    def _use_face_rig(self) -> bool:
        """Only activate head/eye rig while gaze is actively deflected; at rest render 100% untouched original sprite!"""
        if self.brain.state == "sleep":
            return False
        return (
            abs(self.brain.head_look_x) > 0.012
            or abs(self.brain.head_look_y) > 0.012
            or abs(self.brain.eye_look_x) > 0.012
            or abs(self.brain.eye_look_y) > 0.012
        )

    def _draw_tracked_sprite(
        self,
        painter: QPainter,
        sprite_name: str,
        draw_x: float,
        draw_y: float,
        dpr: float,
    ) -> None:
        """Render Popo with live neck-pivoted head turning & hand-drawn eye tracking (supports flip_x)."""
        flip_x = self.brain.facing_left
        if not self._use_face_rig():
            pm = self.sprites.get(sprite_name, self.sprite_px, flip_x=flip_x, dpr=dpr)
            painter.drawPixmap(int(round(draw_x)), int(round(draw_y)), pm)
            return

        rig, pm_body, pm_head, pm_pupils = self.sprites.get_face_pixmaps(sprite_name, self.sprite_px, dpr=dpr)
        if not rig.has_head_split and not rig.has_eyes:
            pm = self.sprites.get(sprite_name, self.sprite_px, flip_x=flip_x, dpr=dpr)
            painter.drawPixmap(int(round(draw_x)), int(round(draw_y)), pm)
            return

        scale = self.sprite_px / 320.0
        ix, iy = int(round(draw_x)), int(round(draw_y))
        sign_x = -1.0 if flip_x else 1.0
        head_x = self.brain.head_look_x * sign_x
        head_y = self.brain.head_look_y
        eye_x = self.brain.eye_look_x * sign_x
        eye_y = self.brain.eye_look_y

        painter.save()
        if flip_x:
            # Mirror symmetrically around sprite center (x=0 because draw_x == -sprite_px/2)
            painter.scale(-1.0, 1.0)

        painter.drawPixmap(ix, iy, pm_body)

        if rig.has_head_split and rig.spec is not None and pm_head is not None:
            painter.save()
            apply_head_transform(painter, rig.spec, draw_x, draw_y, scale, head_x, head_y)
            painter.drawPixmap(ix, iy, pm_head)
            if rig.has_eyes:
                paint_tracking_pupils(painter, rig, pm_pupils, draw_x, draw_y, scale, eye_x, eye_y)
            painter.restore()
        elif rig.has_eyes:
            paint_tracking_pupils(painter, rig, pm_pupils, draw_x, draw_y, scale, eye_x, eye_y)

        painter.restore()

    def _draw_live_mouse_rig(
        self,
        painter: QPainter,
        rig_prefix: str,
        draw_x: float,
        draw_y: float,
        dpr: float,
    ) -> None:
        """Composite full-body Popo + sheared forearm + gliding paw & wireless mouse + live head/eye tracking."""
        scale = self.sprite_px / 320.0
        # Clamp within pastel-blue mousepad bounds so white mouse never spills off the pad!
        mdx = max(-14.5, min(14.5, self.brain.mouse_pad_x * 14.5)) * scale
        mdy_raw = max(-4.5, min(3.5, self.brain.mouse_pad_y * 4.0))
        mdy = (mdy_raw + self.brain.mouse_click_press * 2.2) * scale

        base_name = f"{rig_prefix}_base"
        pm_arm = self.sprites.get(f"{rig_prefix}_arm", self.sprite_px, flip_x=False, dpr=dpr)
        pm_paw = self.sprites.get(f"{rig_prefix}_paw", self.sprite_px, flip_x=False, dpr=dpr)

        ix, iy = int(round(draw_x)), int(round(draw_y))
        use_gaze = self._use_face_rig()
        rig = None
        pm_head = None
        pm_pupils = None
        if use_gaze:
            rig, pm_body, pm_head, pm_pupils = self.sprites.get_face_pixmaps(base_name, self.sprite_px, dpr=dpr)
            painter.drawPixmap(ix, iy, pm_body)
        else:
            pm_base = self.sprites.get(base_name, self.sprite_px, flip_x=False, dpr=dpr)
            painter.drawPixmap(ix, iy, pm_base)

        # Sheared forearm anchored seamlessly at Popo's right shoulder -> wrist
        shoulder_y_local = draw_y + RIG_SHOULDER_Y * scale
        arm_len_local = max(1.0, RIG_ARM_LEN * scale)
        painter.save()
        painter.translate(0.0, shoulder_y_local)
        sh_x = mdx / arm_len_local
        sy_arm = (arm_len_local + mdy) / arm_len_local
        painter.setTransform(QTransform(1.0, 0.0, sh_x, sy_arm, 0.0, 0.0), combine=True)
        painter.translate(0.0, -shoulder_y_local)
        painter.drawPixmap(ix, iy, pm_arm)
        painter.restore()

        # Rigidly translated taupe paw + white wireless mouse gliding smoothly over the pad
        painter.drawPixmap(QPointF(draw_x + mdx, draw_y + mdy), pm_paw)

        # Live neck-pivoted head + synchronized hand-drawn tracking pupils on top!
        if use_gaze and rig is not None:
            if rig.has_head_split and rig.spec is not None and pm_head is not None:
                painter.save()
                apply_head_transform(
                    painter,
                    rig.spec,
                    draw_x,
                    draw_y,
                    scale,
                    self.brain.head_look_x,
                    self.brain.head_look_y,
                )
                painter.drawPixmap(ix, iy, pm_head)
                if rig.has_eyes:
                    paint_tracking_pupils(
                        painter,
                        rig,
                        pm_pupils,
                        draw_x,
                        draw_y,
                        scale,
                        self.brain.eye_look_x,
                        self.brain.eye_look_y,
                    )
                painter.restore()
            elif rig.has_eyes:
                paint_tracking_pupils(
                    painter,
                    rig,
                    pm_pupils,
                    draw_x,
                    draw_y,
                    scale,
                    self.brain.eye_look_x,
                    self.brain.eye_look_y,
                )

    def _draw_speech_bubble(self, painter: QPainter) -> None:
        # Smooth fade in/out
        alpha_f = 1.0
        elapsed = self._speech_max - self._speech_timer
        if elapsed < 0.16:
            alpha_f = elapsed / 0.16
        elif self._speech_timer < 0.35:
            alpha_f = self._speech_timer / 0.35
        alpha_f = max(0.0, min(1.0, alpha_f))
        if alpha_f <= 0.02:
            return

        font = QFont(self.font_family, 9, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetrics(font)

        max_text_w = self.width() - 32
        text_rect = fm.boundingRect(
            QRect(0, 0, max_text_w, 60),
            Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter,
            self._speech_text,
        )
        pad_x, pad_y = 12, 7
        bw = min(self.width() - 10, text_rect.width() + pad_x * 2)
        bh = min(BUBBLE_HEADROOM - 14, text_rect.height() + pad_y * 2)

        bx = (self.width() - bw) * 0.5
        # Keep bubble strictly inside screen edges even when Popo stands near screen corners
        avail = self._current_available_rect()
        min_bx = float(avail.left() + 6 - self.x())
        max_bx = float(avail.right() - 6 - self.x() - bw)
        if min_bx <= max_bx:
            bx = max(min_bx, min(max_bx, bx))
        by = max(4.0, self._head_top_y() - bh - 12.0)

        # Soft shadow
        a_shadow = int(38 * alpha_f)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(52, 38, 30, a_shadow))
        painter.drawRoundedRect(QRectF(bx + 1.5, by + 2.5, bw, bh), 11, 11)

        # Bubble body + tiny pointer tail aimed toward Popo's head
        path = QPainterPath()
        path.addRoundedRect(QRectF(bx, by, bw, bh), 11, 11)
        tail_x = max(bx + 16.0, min(bx + bw - 16.0, self.width() * 0.5))
        tail_y = by + bh
        tail = QPainterPath()
        tail.moveTo(tail_x - 6, tail_y - 1)
        tail.lineTo(tail_x, tail_y + 7)
        tail.lineTo(tail_x + 6, tail_y - 1)
        tail.closeSubpath()
        path = path.united(tail)

        painter.setPen(QPen(QColor(138, 114, 98, int(235 * alpha_f)), 1.5))
        painter.setBrush(QBrush(QColor(255, 251, 244, int(244 * alpha_f))))
        painter.drawPath(path)

        painter.setPen(QColor(68, 52, 44, int(255 * alpha_f)))
        painter.drawText(
            QRectF(bx + pad_x * 0.6, by + pad_y * 0.5, bw - pad_x * 1.2, bh - pad_y),
            Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter,
            self._speech_text,
        )

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.settings.last_x = int(round(self.brain.x))
        self.settings.last_y = int(round(self.brain.y))
        self.settings.save()
        self.treat_overlay.close()
        super().closeEvent(event)
