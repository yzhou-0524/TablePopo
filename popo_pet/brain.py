"""Popo's personality state machine + real-time full-body keyboard & mouse work-sync."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Literal, Optional

from .config import ActualSeason, PetSettings
from .dialogue import pick_line
from .effects import ParticleKind, Treat
from .input_monitor import InputSnapshot

PetState = Literal[
    "idle",
    "walk",
    "play",
    "sleep",
    "petting",
    "angry",
    "nibble",
    "summer_sploot",
    "summer_struggle",
    "winter_clingy",
    "held_happy",
    "peek_work",
    "chase_treat",
    "eat_treat",
    "work_desk_idle",
    "work_desk_type_l",
    "work_desk_type_r",
    "work_desk_mouse",
]

DESK_STATES = ("work_desk_idle", "work_desk_type_l", "work_desk_type_r", "work_desk_mouse")


@dataclass
class BrainEvent:
    """Visual/UI event emitted by Popo's brain to the window."""

    speech: Optional[str] = None
    speech_duration: float = 3.2
    particle: Optional[tuple[ParticleKind, int]] = None
    particle_anchor: str = "head"  # 'head' | 'kb_left' | 'kb_right' | 'mousepad'
    force_release_drag: bool = False


class PopoBrain:
    """Drives Popo's autonomous seasonal behavior, interactions, and live keyboard/mouse sync."""

    def __init__(
        self,
        settings: PetSettings,
        pet_name: str = "Popo",
        custom_dialogues: Optional[dict[str, str]] = None,
    ) -> None:
        self.settings = settings
        self.pet_name = pet_name
        self.custom_dialogues = custom_dialogues or {}
        self.state: PetState = "idle"
        self.state_timer: float = 4.0
        self.elapsed: float = 0.0
        self.facing_left: bool = False

        # Personality & emotional state (0..100)
        self.mood: float = 78.0
        self.patience: float = 85.0
        self.affection: float = 75.0
        self.energy: float = 80.0

        # Movement & physics in screen space
        self.x: float = 400.0
        self.y: float = 400.0
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.target_x: Optional[float] = None
        self.walk_frame_timer: float = 0.0
        self.walk_frame_idx: int = 0

        # Interaction tracking
        self.is_dragged: bool = False
        self.drag_duration: float = 0.0
        self.drag_shake_accum: float = 0.0
        self.pet_rub_accum: float = 0.0
        self.continuous_pet_time: float = 0.0
        self.rapid_clicks: int = 0
        self.last_click_time: float = -10.0
        self.nibble_cooldown: float = 0.0
        self.particle_tick: float = 0.0
        self.work_timer: float = 0.0

        # Full-body keyboard & mouse real-time sync state
        self.type_hold_timer: float = 0.0
        self.mouse_hold_timer: float = 0.0
        self.last_type_paw: Literal["left", "right"] = "left"
        self.type_bounce: float = 0.0  # Snappy 0..1 tap impulse per keystroke
        self.mouse_pad_x: float = 0.0  # [-1, 1] live mousepad glide X
        self.mouse_pad_y: float = 0.0  # [-1, 1] live mousepad glide Y
        self.mouse_click_press: float = 0.0  # 0..1 mouse button press depth
        self.typing_streak: int = 0
        self.typing_cheer_cooldown: float = 45.0

        # Synchronized mouse-motion-triggered head & eye gaze in screen space ([-1, 1] x [-1, 1])
        self.eye_look_x: float = 0.0
        self.eye_look_y: float = 0.0
        self.head_look_x: float = 0.0
        self.head_look_y: float = 0.0
        self._last_gaze_cx: Optional[float] = None
        self._last_gaze_cy: Optional[float] = None
        self._gaze_active_timer: float = 0.0
        self._gaze_vel_x: float = 0.0
        self._gaze_vel_y: float = 0.0
        self._gaze_target_x: float = 0.0
        self._gaze_target_y: float = 0.0

        # Optional active treat on screen
        self.treat: Optional[Treat] = None

    @property
    def season(self) -> ActualSeason:
        return self.settings.effective_season()

    @property
    def is_in_desk_pose(self) -> bool:
        return self.state in DESK_STATES

    def _line(self, category: str, custom_key: Optional[str] = None) -> str:
        if custom_key and self.custom_dialogues.get(custom_key):
            return self.custom_dialogues[custom_key]
        raw = pick_line(category)
        if self.pet_name and self.pet_name != "Popo":
            raw = raw.replace("Popo", self.pet_name)
        return raw

    def init_for_season(self, start_x: float, floor_y: float) -> BrainEvent:
        self.x = start_x
        self.y = floor_y
        if self.settings.work_peek_mode:
            self.enter_state("peek_work", 9999.0)
            return BrainEvent(speech=self._line("peek_work"), speech_duration=3.5)
        if self.settings.work_sync_mode:
            self.facing_left = False
            self.enter_state("work_desk_idle", 9999.0)
            return BrainEvent(
                speech=self._line("work_sync_on", "greet"),
                speech_duration=3.8,
                particle=("sparkle", 2),
            )

        s = self.season
        if s == "summer":
            self.enter_state("summer_sploot", random.uniform(10.0, 18.0))
            return BrainEvent(speech=self._line("greet_summer", "summer_sploot"), speech_duration=3.8)
        if s == "winter":
            self.enter_state("winter_clingy", random.uniform(6.0, 10.0))
            return BrainEvent(
                speech=self._line("greet_winter", "greet"),
                speech_duration=3.8,
                particle=("heart", 2),
            )
        self.enter_state("idle", random.uniform(5.0, 9.0))
        return BrainEvent(speech=self._line("greet_mild", "greet"), speech_duration=3.5)

    def enter_state(self, new_state: PetState, duration: float) -> None:
        self.state = new_state
        self.state_timer = duration
        if new_state in DESK_STATES:
            self.facing_left = False
        if new_state not in ("walk", "chase_treat"):
            self.target_x = None
            self.vx = 0.0
        if new_state != "petting":
            self.continuous_pet_time = 0.0

    def _base_sprite_name(self) -> str:
        """Select the bare Popo sprite for the current behavioral state."""
        s = self.state
        if s in DESK_STATES:
            return s
        if s == "idle":
            return "idle_sit"
        if s in ("walk", "chase_treat"):
            return "walk_1" if self.walk_frame_idx == 0 else "walk_2"
        if s == "play":
            return "play_pounce"
        if s == "sleep":
            return "sleep_curl"
        if s == "petting":
            return "happy_pet"
        if s == "angry":
            return "angry_airplane"
        if s == "nibble":
            return "nibble_bite"
        if s == "summer_sploot":
            return "summer_sploot"
        if s == "summer_struggle":
            return "summer_struggle"
        if s == "winter_clingy":
            return "winter_clingy"
        if s == "held_happy":
            return "winter_clingy" if self.season == "winter" else "idle_sit"
        if s == "peek_work":
            return "peek_work"
        if s == "eat_treat":
            return "happy_pet" if (int(self.elapsed * 4) % 2 == 0) else "nibble_bite"
        return "idle_sit"

    def current_sprite_name(self) -> str:
        """Select the exact Popo sprite for the current state & seasonal outfit."""
        base = self._base_sprite_name()
        if not self.settings.should_wear_sweater():
            return base
        if base == "idle_sit":
            return "winter_sweater"
        return f"{base}_sweater"

    def animation_transform(self) -> tuple[float, float, float, float]:
        """Return procedural (scale_x, scale_y, offset_y, rotation_deg) for 50fps organic motion."""
        t = self.elapsed
        s = self.state

        if s in ("work_desk_type_l", "work_desk_type_r"):
            # Crisp Bongo-Cat style typing bounce on every keystroke while keeping desk rock-solid!
            b = self.type_bounce
            sx = 1.0 + b * 0.024
            sy = 1.0 - b * 0.026
            rot = (-1.1 if s == "work_desk_type_l" else 1.1) * b
            return sx, sy, b * 1.4, rot

        if s == "work_desk_mouse":
            # Subtle living breath (head & eyes turn smoothly on neck while mousepad stays rock-solid!)
            breath = math.sin(t * 2.5) * 0.008
            return 1.0 + breath, 1.0 - breath, 0.0, 0.0

        if s == "work_desk_idle":
            breath = math.sin(t * 2.4) * 0.012
            return 1.0 + breath, 1.0 - breath, 0.0, 0.0

        if s == "summer_struggle":
            rot = math.sin(t * 28.0) * 11.0
            sx = 1.0 + math.sin(t * 22.0) * 0.045
            sy = 1.0 - math.sin(t * 22.0) * 0.045
            oy = math.sin(t * 24.0) * 4.0
            return sx, sy, oy, rot

        if s == "held_happy":
            rot = math.sin(t * 3.0) * 3.2
            sx = 1.0 + math.sin(t * 4.0) * 0.015
            sy = 1.0 - math.sin(t * 4.0) * 0.012
            return sx, sy, 0.0, rot

        if s in ("walk", "chase_treat"):
            speed_mul = 1.45 if s == "chase_treat" else 1.0
            hop = abs(math.sin(t * 9.5 * speed_mul))
            oy = -hop * 7.0
            sx = 1.0 + (0.5 - hop) * 0.05
            sy = 1.0 + (hop - 0.5) * 0.05
            rot = math.sin(t * 9.5 * speed_mul) * 2.5
            return sx, sy, oy, rot

        if s == "nibble":
            chomp = max(0.0, math.sin(t * 14.0))
            sx = 1.0 + chomp * 0.06
            sy = 1.0 - chomp * 0.045
            rot = (-1 if self.facing_left else 1) * chomp * 5.0
            return sx, sy, -chomp * 2.5, rot

        if s == "play":
            bounce = abs(math.sin(t * 8.0))
            return 1.0 + (0.5 - bounce) * 0.06, 1.0 + (bounce - 0.5) * 0.07, -bounce * 9.0, math.sin(t * 8.0) * 4.0

        if s == "angry":
            jitter = math.sin(t * 18.0) * 1.4 if (int(t * 2) % 3 == 0) else 0.0
            breath = math.sin(t * 5.0) * 0.02
            return 1.0 + breath, 1.0 - breath, 0.0, jitter

        if s == "summer_sploot":
            breath = math.sin(t * 1.8) * 0.022
            return 1.0 + breath, 1.0 - breath * 1.2, 0.0, 0.0

        if s == "sleep":
            breath = math.sin(t * 1.6) * 0.028
            return 1.0 + breath, 1.0 - breath, 0.0, 0.0

        if s == "petting":
            purr = math.sin(t * 7.0) * 0.025
            return 1.0 + purr, 1.0 - purr * 0.8, 0.0, math.sin(t * 3.5) * 2.5

        if s == "peek_work":
            breath = math.sin(t * 2.2) * 0.015
            bob = math.sin(t * 1.1) * 1.8
            return 1.0 + breath, 1.0 - breath, bob, 0.0

        breath = math.sin(t * 2.6) * 0.018
        return 1.0 + breath, 1.0 - breath, 0.0, 0.0

    # --- User Interactions ---

    def on_drag_start(self) -> BrainEvent:
        self.is_dragged = True
        self.drag_duration = 0.0
        self.drag_shake_accum = 0.0
        self.vy = 0.0
        self.vx = 0.0
        if self.settings.work_peek_mode:
            self.settings.work_peek_mode = False

        s = self.season
        if s == "summer":
            self.patience = max(0.0, self.patience - 28.0)
            self.enter_state("summer_struggle", 2.0)
            return BrainEvent(
                speech=pick_line("summer_refuse_hold"),
                speech_duration=2.8,
                particle=("sweat", 3),
            )
        if s == "winter":
            self.affection = min(100.0, self.affection + 8.0)
            self.mood = min(100.0, self.mood + 6.0)
            self.enter_state("held_happy", 10.0)
            return BrainEvent(
                speech=pick_line("winter_hold"),
                speech_duration=3.0,
                particle=("heart", 2),
            )
        if self.patience < 35.0:
            self.enter_state("summer_struggle", 2.0)
            return BrainEvent(
                speech="哼，现在不想被抱！",
                speech_duration=2.4,
                particle=("anger", 1),
            )
        self.enter_state("held_happy", 10.0)
        return BrainEvent(speech=pick_line("mild_hold"), speech_duration=2.4)

    def on_drag_move(self, dx: float, dy: float, dt: float) -> Optional[BrainEvent]:
        self.drag_duration += dt
        speed = math.hypot(dx, dy)
        self.drag_shake_accum += speed

        if dx < -2.0:
            self.facing_left = True
        elif dx > 2.0:
            self.facing_left = False

        if self.season == "summer" and self.drag_duration >= 1.15:
            self.is_dragged = False
            self.vy = 40.0
            self.enter_state("nibble", 0.95)
            return BrainEvent(
                speech=pick_line("summer_escaped"),
                speech_duration=3.0,
                particle=("bite", 1),
                force_release_drag=True,
            )

        if self.season != "winter" and self.drag_shake_accum > 650.0 and self.state != "summer_struggle":
            self.patience = max(0.0, self.patience - 22.0)
            self.enter_state("summer_struggle", 2.5)
            return BrainEvent(
                speech="晃晕啦！放我下来，要轻咬你了哦！",
                speech_duration=2.6,
                particle=("anger", 1),
            )
        return None

    def on_drag_end(self, floor_y: float) -> Optional[BrainEvent]:
        if not self.is_dragged:
            return None
        self.is_dragged = False

        if self.season == "summer":
            self.enter_state("summer_sploot", random.uniform(6.0, 10.0) if self.settings.work_sync_mode else random.uniform(12.0, 20.0))
            return BrainEvent(speech=pick_line("summer_escaped"), speech_duration=2.6)
        if self.settings.work_sync_mode:
            self.enter_state("work_desk_idle", 9999.0)
            if self.season == "winter":
                return BrainEvent(speech="放回工位啦，继续陪你敲键盘~", speech_duration=2.4, particle=("heart", 2))
            return None
        if self.season == "winter":
            self.enter_state("winter_clingy", random.uniform(6.0, 10.0))
            return BrainEvent(particle=("heart", 2))
        if self.state == "summer_struggle":
            self.enter_state("angry", 3.2)
            return BrainEvent(speech=pick_line("angry"), speech_duration=2.6, particle=("anger", 1))
        self.enter_state("idle", random.uniform(4.0, 8.0))
        return None

    def on_pet_motion(self, move_dist: float) -> Optional[BrainEvent]:
        """Called when cursor gently strokes back and forth across Popo."""
        if self.is_dragged or self.state in ("walk", "chase_treat", "eat_treat", "summer_struggle"):
            return None
        self.pet_rub_accum += move_dist
        if self.pet_rub_accum < 110.0:
            return None
        self.pet_rub_accum = 0.0

        if self.state == "angry":
            self.enter_state("nibble", 1.55)
            self.nibble_cooldown = 4.0
            self.patience = min(100.0, self.patience + 25.0)
            return BrainEvent(
                speech=pick_line("nibble"),
                speech_duration=3.2,
                particle=("bite", 1),
            )

        bite_threshold = 7.5 if self.season == "winter" else (2.8 if self.season == "summer" else 4.5)
        if (
            self.state == "petting"
            and self.continuous_pet_time >= bite_threshold
            and self.nibble_cooldown <= 0.0
            and random.random() < 0.65
        ):
            self.enter_state("nibble", 1.7)
            self.nibble_cooldown = 6.0
            self.patience = max(25.0, self.patience - 18.0)
            return BrainEvent(
                speech=pick_line("nibble"),
                speech_duration=3.4,
                particle=("bite", 1),
            )

        if self.state != "petting":
            self.enter_state("petting", 2.0)
            self.mood = min(100.0, self.mood + 6.0)
            self.affection = min(100.0, self.affection + 4.0)
            return BrainEvent(
                speech=pick_line(f"pet_{self.season}"),
                speech_duration=2.6,
                particle=("heart", 2),
            )
        else:
            self.state_timer = max(self.state_timer, 1.4)
            if random.random() < 0.55:
                return BrainEvent(particle=("heart", 1))
        return None

    def on_click(self) -> BrainEvent:
        """Single click = gentle poke / greet (rapid poking triggers sassy temper & gentle bite!)."""
        if self.elapsed - self.last_click_time < 1.3:
            self.rapid_clicks += 1
        else:
            self.rapid_clicks = 1
        self.last_click_time = self.elapsed

        if self.state == "sleep":
            self.enter_state("work_desk_idle" if self.settings.work_sync_mode else "idle", 5.0)
            return BrainEvent(speech="唔…吵醒本喵啦，有冻干吗？", speech_duration=2.8)

        poke_limit = 5 if self.season == "winter" else (2 if self.season == "summer" else 3)
        if self.rapid_clicks >= poke_limit + 1:
            self.rapid_clicks = 0
            self.patience = max(10.0, self.patience - 15.0)
            self.enter_state("nibble", 1.7)
            self.nibble_cooldown = 4.0
            return BrainEvent(
                speech=pick_line("nibble"),
                speech_duration=3.3,
                particle=("bite", 1),
            )
        if self.rapid_clicks == poke_limit:
            self.patience = max(15.0, self.patience - 20.0)
            self.enter_state("angry", 3.0)
            return BrainEvent(
                speech=pick_line("angry"),
                speech_duration=2.8,
                particle=("anger", 1),
            )

        if self.settings.work_peek_mode:
            return BrainEvent(speech=pick_line("peek_work"), speech_duration=2.8, particle=("heart", 1))
        if self.settings.work_sync_mode and self.state in DESK_STATES:
            return BrainEvent(speech=pick_line("typing_cheer"), speech_duration=2.6, particle=("heart", 1))
        if self.season == "summer" and self.state == "summer_sploot":
            return BrainEvent(speech=pick_line("summer_sploot"), speech_duration=2.6, particle=("sweat", 1))
        if self.season == "winter":
            self.enter_state("petting", 2.4)
            return BrainEvent(speech=pick_line("pet_winter"), speech_duration=2.8, particle=("heart", 2))
        if random.random() < 0.28 and self.nibble_cooldown <= 0.0:
            self.enter_state("nibble", 1.6)
            self.nibble_cooldown = 5.0
            return BrainEvent(speech=pick_line("nibble"), speech_duration=3.2, particle=("bite", 1))
        self.enter_state("play", 2.2)
        return BrainEvent(speech=pick_line("playful"), speech_duration=2.6, particle=("sparkle", 2))

    def toss_treat(self, screen_x: float, floor_y: float) -> BrainEvent:
        """Spawn a freeze-dried snack on the desktop floor for lively Popo to pounce on!"""
        self.treat = Treat(
            x=screen_x,
            y=max(40.0, floor_y - 110.0),
            vx=random.uniform(-35.0, 35.0),
            vy=-60.0,
            floor_y=floor_y,
        )
        if self.settings.work_peek_mode:
            self.settings.work_peek_mode = False
        self.enter_state("chase_treat", 12.0)
        return BrainEvent(
            speech=pick_line("treat_spotted"),
            speech_duration=2.6,
            particle=("sparkle", 2),
        )

    # --- Global Keyboard & Mouse Sync Update ---

    def _update_work_sync(self, dt: float, snap: InputSnapshot) -> list[BrainEvent]:
        events: list[BrainEvent] = []
        self.type_bounce = max(0.0, self.type_bounce - dt * 8.5)
        self.typing_cheer_cooldown = max(0.0, self.typing_cheer_cooldown - dt)

        # Always smoothly update mousepad coordinates & click press depth
        self.mouse_pad_x = snap.mouse_pad_x
        self.mouse_pad_y = snap.mouse_pad_y
        target_click = 1.0 if (snap.mouse_left_down or snap.mouse_right_down) else 0.0
        self.mouse_click_press += (target_click - self.mouse_click_press) * min(1.0, dt * 32.0)

        # Let temporary playful/emotional reactions finish naturally before returning to desk
        if self.state in ("petting", "angry", "nibble", "chase_treat", "eat_treat", "summer_struggle", "held_happy"):
            return events

        # In summer, if Popo just escaped to sploot on the floor, stay splooting until timer expires or user types!
        if self.state == "summer_sploot" and not (snap.left_tap or snap.right_tap or snap.mouse_moved):
            return events

        # 1. Keyboard tap detection -> instant alternating full-body paw taps!
        if snap.left_tap or snap.right_tap:
            if snap.left_tap and snap.right_tap:
                paw: Literal["left", "right"] = "right" if self.last_type_paw == "left" else "left"
            elif snap.left_tap:
                # If repeating same side quickly while still holding previous frame, alternate for lively feel!
                if self.type_hold_timer > 0.14 and self.last_type_paw == "left" and self.type_bounce > 0.35:
                    paw = "right"
                else:
                    paw = "left"
            else:
                if self.type_hold_timer > 0.14 and self.last_type_paw == "right" and self.type_bounce > 0.35:
                    paw = "left"
                else:
                    paw = "right"

            self.last_type_paw = paw
            self.type_hold_timer = 0.34
            self.type_bounce = 1.0
            self.typing_streak += 1
            self.enter_state("work_desk_type_l" if paw == "left" else "work_desk_type_r", 9999.0)

            events.append(
                BrainEvent(
                    particle=("tap", 1),
                    particle_anchor="kb_left" if paw == "left" else "kb_right",
                )
            )

            # Occasional encouraging work cheer after a solid typing burst (never spammy!)
            if self.typing_streak >= 48 and self.typing_cheer_cooldown <= 0.0:
                self.typing_streak = 0
                self.typing_cheer_cooldown = 210.0
                events.append(
                    BrainEvent(
                        speech=pick_line("typing_cheer"),
                        speech_duration=3.0,
                        particle=("sparkle", 1),
                    )
                )
            return events

        # 2. Mouse movement or click detection -> instant real-time mouse glide!
        if snap.mouse_moved or snap.mouse_clicked:
            self.mouse_hold_timer = 0.65
            # If user isn't mid-keystroke tap, switch immediately to mouse-moving pose
            if self.type_hold_timer <= 0.08:
                self.enter_state("work_desk_mouse", 9999.0)
            if snap.mouse_clicked:
                events.append(
                    BrainEvent(
                        particle=("click", 1),
                        particle_anchor="mousepad",
                    )
                )

        # 3. Decay typing & mouse active timers gracefully
        if snap.any_key_down:
            self.type_hold_timer = max(self.type_hold_timer, 0.14)
        else:
            self.type_hold_timer = max(0.0, self.type_hold_timer - dt)

        self.mouse_hold_timer = max(0.0, self.mouse_hold_timer - dt)

        if self.type_hold_timer > 0.0:
            desired: PetState = "work_desk_type_l" if self.last_type_paw == "left" else "work_desk_type_r"
            if self.state != desired:
                self.enter_state(desired, 9999.0)
        elif self.mouse_hold_timer > 0.0:
            if self.state != "work_desk_mouse":
                self.enter_state("work_desk_mouse", 9999.0)
        else:
            self.typing_streak = max(0, self.typing_streak - 1) if int(self.elapsed * 2) % 6 == 0 else self.typing_streak
            if self.state not in ("work_desk_idle", "sleep", "summer_sploot"):
                self.enter_state("work_desk_idle", 9999.0)

        return events

    def _update_gaze(
        self,
        dt: float,
        screen_left: float,
        screen_right: float,
        floor_y: float,
        pet_width: float,
        cursor_x: float,
        cursor_y: float,
        input_snap: Optional[InputSnapshot] = None,
    ) -> None:
        """Move head & eyes TOGETHER only while the mouse is moving; smoothly return to original rest when still."""
        if self._last_gaze_cx is None or self._last_gaze_cy is None:
            self._last_gaze_cx = cursor_x
            self._last_gaze_cy = cursor_y
        move_dx = cursor_x - self._last_gaze_cx
        move_dy = cursor_y - self._last_gaze_cy
        self._last_gaze_cx = cursor_x
        self._last_gaze_cy = cursor_y

        mouse_moving = math.hypot(move_dx, move_dy) >= 2.0 or bool(input_snap and input_snap.mouse_moved)

        # Decay mouse-sweep velocity impulse smoothly
        imp_decay = math.exp(-dt * 4.8)
        self._gaze_vel_x = max(-1.0, min(1.0, self._gaze_vel_x * imp_decay + move_dx * 0.018))
        self._gaze_vel_y = max(-1.0, min(1.0, self._gaze_vel_y * imp_decay + move_dy * 0.018))

        if not self.settings.follow_cursor_gaze or self.state == "sleep":
            self._gaze_active_timer = 0.0
            self._gaze_target_x = 0.0
            self._gaze_target_y = 0.0
        elif self.state == "chase_treat" and self.treat is not None and not self.treat.eaten:
            face_cx = self.x + pet_width * 0.5
            face_cy = self.y + pet_width * 0.42
            self._gaze_active_timer = 0.35
            self._gaze_target_x = math.tanh((self.treat.x - face_cx) / 260.0)
            self._gaze_target_y = math.tanh((self.treat.y - face_cy) / 220.0)
        else:
            if mouse_moving:
                self._gaze_active_timer = 0.75
                if self.state == "summer_sploot":
                    face_y_frac = 0.76
                elif self.state == "peek_work":
                    face_y_frac = 0.50
                elif self.state in ("walk", "chase_treat"):
                    face_y_frac = 0.46
                else:
                    face_y_frac = 0.34

                face_cx = self.x + pet_width * 0.5
                face_cy = self.y + pet_width * face_y_frac
                rel_dx = cursor_x - face_cx
                rel_dy = cursor_y - face_cy
                rel_dist = math.hypot(rel_dx, rel_dy)

                # When cursor is near Popo, look directly toward cursor; across the wider screen,
                # blend screen position + sweep direction so corner-parked Popo turns naturally both left & right!
                screen_w = max(1.0, screen_right - screen_left)
                screen_h = max(1.0, floor_y + pet_width)
                norm_x = max(-1.0, min(1.0, ((cursor_x - screen_left) / screen_w) * 2.0 - 1.0))
                norm_y = max(-1.0, min(1.0, (cursor_y / screen_h) * 2.0 - 1.0))
                wide_tx = max(-1.0, min(1.0, norm_x * 0.52 + self._gaze_vel_x * 0.72))
                wide_ty = max(-1.0, min(1.0, norm_y * 0.45 + self._gaze_vel_y * 0.65))

                near_tx = math.tanh(rel_dx / 240.0)
                near_ty = math.tanh(rel_dy / 200.0)
                near_w = max(0.0, min(1.0, 1.0 - (rel_dist - 160.0) / 260.0))

                self._gaze_target_x = max(-1.0, min(1.0, near_tx * near_w + wide_tx * (1.0 - near_w)))
                self._gaze_target_y = max(-1.0, min(1.0, near_ty * near_w + wide_ty * (1.0 - near_w)))
            else:
                self._gaze_active_timer = max(0.0, self._gaze_active_timer - dt)
                if self._gaze_active_timer <= 0.0:
                    self._gaze_target_x = 0.0
                    self._gaze_target_y = 0.0

        # Head and eyes move TOGETHER in exact synchronized unison!
        returning = self._gaze_active_timer <= 0.0
        follow = 1.0 - math.exp(-dt * (6.8 if returning else 11.5))
        self.head_look_x += (self._gaze_target_x - self.head_look_x) * follow
        self.head_look_y += (self._gaze_target_y - self.head_look_y) * follow
        if returning and math.hypot(self.head_look_x, self.head_look_y) < 0.012:
            self.head_look_x = 0.0
            self.head_look_y = 0.0
        self.eye_look_x = self.head_look_x
        self.eye_look_y = self.head_look_y

    # --- Main Fixed-Timestep Update ---

    def tick(
        self,
        dt: float,
        screen_left: float,
        screen_right: float,
        floor_y: float,
        pet_width: float,
        cursor_x: float,
        cursor_y: float,
        input_snap: Optional[InputSnapshot] = None,
    ) -> list[BrainEvent]:
        events: list[BrainEvent] = []
        self.elapsed += dt
        self.nibble_cooldown = max(0.0, self.nibble_cooldown - dt)
        self.patience = min(100.0, self.patience + dt * 2.8)
        self.particle_tick += dt
        self._update_gaze(dt, screen_left, screen_right, floor_y, pet_width, cursor_x, cursor_y, input_snap)

        # Gentle work break reminder (optional)
        if self.settings.work_reminder_minutes > 0:
            self.work_timer += dt
            if self.work_timer >= self.settings.work_reminder_minutes * 60.0:
                self.work_timer = 0.0
                events.append(
                    BrainEvent(
                        speech=pick_line("work_break"),
                        speech_duration=5.0,
                        particle=("heart", 1),
                    )
                )

        # Update active treat physics
        if self.treat is not None and not self.treat.eaten:
            tr = self.treat
            tr.age += dt
            if not tr.landed:
                tr.vy += 680.0 * dt
                tr.x = max(screen_left + 30.0, min(screen_right - 30.0, tr.x + tr.vx * dt))
                tr.y += tr.vy * dt
                if tr.y >= tr.floor_y:
                    tr.y = tr.floor_y
                    if abs(tr.vy) > 95.0:
                        tr.vy = -tr.vy * 0.35
                        tr.vx *= 0.6
                    else:
                        tr.vy = 0.0
                        tr.vx = 0.0
                        tr.landed = True

        # While being dragged by user, skip gravity/autonomous transitions
        if self.is_dragged:
            if self.state == "summer_struggle" and self.particle_tick >= 0.45:
                self.particle_tick = 0.0
                events.append(BrainEvent(particle=("sweat", 1)))
            elif self.state == "held_happy" and self.season == "winter" and self.particle_tick >= 0.9:
                self.particle_tick = 0.0
                events.append(BrainEvent(particle=("heart", 1)))
            return events

        # Gravity back down to floor
        if not self.settings.work_peek_mode and self.y < floor_y:
            self.vy += 980.0 * dt
            self.y += self.vy * dt
            if self.y >= floor_y:
                self.y = floor_y
                self.vy = 0.0
        elif self.settings.work_peek_mode:
            self.y = floor_y
            self.vy = 0.0

        if self.state == "petting":
            self.continuous_pet_time += dt

        # Periodic ambient particles
        if self.state == "sleep" and self.particle_tick >= 1.65:
            self.particle_tick = 0.0
            events.append(BrainEvent(particle=("zzz", 1)))
        elif self.state == "winter_clingy" and self.particle_tick >= 3.2:
            self.particle_tick = 0.0
            if random.random() < 0.5:
                events.append(BrainEvent(particle=("note", 1)))
        elif self.state == "angry" and self.particle_tick >= 1.1:
            self.particle_tick = 0.0
            events.append(BrainEvent(particle=("anger", 1)))

        # Peek mode stays calmly on the bottom taskbar edge
        if self.settings.work_peek_mode:
            if self.state not in ("peek_work", "petting", "nibble", "angry"):
                self.enter_state("peek_work", 9999.0)
            elif self.state != "peek_work":
                self.state_timer -= dt
                if self.state_timer <= 0:
                    self.enter_state("peek_work", 9999.0)
            return events

        # Chasing a thrown freeze-dried treat always takes fun priority!
        if self.state == "chase_treat":
            if self.treat is None or self.treat.eaten:
                self.enter_state("work_desk_idle" if self.settings.work_sync_mode else "idle", 4.0)
            else:
                pet_cx = self.x + pet_width * 0.5
                dx = self.treat.x - pet_cx
                if abs(dx) <= 22.0 and self.treat.landed:
                    self.treat.eaten = True
                    self.treat = None
                    self.mood = min(100.0, self.mood + 18.0)
                    self.patience = 100.0
                    self.affection = min(100.0, self.affection + 10.0)
                    self.enter_state("eat_treat", 2.4)
                    events.append(
                        BrainEvent(
                            speech=pick_line("treat_eaten"),
                            speech_duration=3.2,
                            particle=("heart", 3),
                        )
                    )
                else:
                    speed = 195.0
                    direction = 1.0 if dx > 0 else -1.0
                    self.facing_left = direction < 0
                    step = min(abs(dx), speed * dt)
                    self.x = max(
                        screen_left,
                        min(screen_right - pet_width, self.x + direction * step),
                    )
                    self._advance_walk_frame(dt, 0.14)
            return events

        # Full-body Keyboard & Mouse Sync Mode!
        if self.settings.work_sync_mode:
            if input_snap is not None:
                events.extend(self._update_work_sync(dt, input_snap))
            if self.state not in DESK_STATES:
                self.state_timer -= dt
                if self.state_timer <= 0.0:
                    self.enter_state("work_desk_idle", 9999.0)
            return events

        # Walking toward target_x (free-roam mode)
        if self.state == "walk":
            self._advance_walk_frame(dt, 0.20)
            if self.target_x is None:
                self.enter_state("idle", 4.0)
            else:
                dx = self.target_x - self.x
                speed = 92.0 if self.season != "summer" else 52.0
                if abs(dx) <= 6.0:
                    self.x = self.target_x
                    ev = self._on_arrived_walk(cursor_x, pet_width)
                    if ev:
                        events.append(ev)
                else:
                    direction = 1.0 if dx > 0 else -1.0
                    self.facing_left = direction < 0
                    self.x = max(
                        screen_left,
                        min(screen_right - pet_width, self.x + direction * min(abs(dx), speed * dt)),
                    )
            return events

        # Count down current state timer and choose next seasonal autonomous action
        self.state_timer -= dt
        if self.state_timer <= 0.0:
            ev = self._pick_next_state(screen_left, screen_right, pet_width, cursor_x, cursor_y)
            if ev:
                events.append(ev)

        return events

    def _advance_walk_frame(self, dt: float, interval: float) -> None:
        self.walk_frame_timer += dt
        if self.walk_frame_timer >= interval:
            self.walk_frame_timer = 0.0
            self.walk_frame_idx = 1 - self.walk_frame_idx

    def _on_arrived_walk(self, cursor_x: float, pet_width: float) -> Optional[BrainEvent]:
        s = self.season
        pet_cx = self.x + pet_width * 0.5
        if s == "winter" and abs(cursor_x - pet_cx) < 220.0:
            self.facing_left = cursor_x < pet_cx
            self.enter_state("winter_clingy", random.uniform(7.0, 12.0))
            if random.random() < 0.45:
                return BrainEvent(
                    speech=pick_line("winter_clingy"),
                    speech_duration=3.2,
                    particle=("heart", 1),
                )
            return None
        if s == "summer":
            self.enter_state("summer_sploot", random.uniform(12.0, 22.0))
            if random.random() < 0.35:
                return BrainEvent(speech=pick_line("summer_sploot"), speech_duration=2.8)
            return None
        if random.random() < 0.32 and not self.settings.quiet_companion:
            self.enter_state("play", random.uniform(2.0, 3.2))
            return BrainEvent(particle=("sparkle", 1))
        self.enter_state("idle", random.uniform(5.0, 10.0))
        return None

    def _pick_next_state(
        self,
        screen_left: float,
        screen_right: float,
        pet_width: float,
        cursor_x: float,
        cursor_y: float,
    ) -> Optional[BrainEvent]:
        s = self.season
        quiet = self.settings.quiet_companion
        roll = random.random()

        if quiet:
            if s == "summer":
                self.enter_state("summer_sploot", random.uniform(14.0, 24.0))
            elif roll < 0.45:
                self.enter_state("sleep", random.uniform(14.0, 24.0))
            elif s == "winter":
                self.enter_state("winter_clingy", random.uniform(10.0, 16.0))
            else:
                self.enter_state("idle", random.uniform(10.0, 16.0))
            return None

        if s == "winter":
            if roll < 0.42:
                side = -1.0 if self.x + pet_width * 0.5 < cursor_x else 1.0
                desired = cursor_x + side * 125.0 - pet_width * 0.5
                desired = max(screen_left + 12.0, min(screen_right - pet_width - 12.0, desired))
                if abs(desired - self.x) > 45.0:
                    self.target_x = desired
                    self.enter_state("walk", 15.0)
                    return None
                self.enter_state("winter_clingy", random.uniform(7.0, 12.0))
                return None
            if roll < 0.68:
                self.enter_state("winter_clingy", random.uniform(7.0, 13.0))
                return None
            if roll < 0.84:
                self.enter_state("sleep", random.uniform(10.0, 18.0))
                if random.random() < 0.35:
                    return BrainEvent(speech=pick_line("sleep"), speech_duration=2.8)
                return None
            self.enter_state("play", random.uniform(2.2, 3.4))
            return BrainEvent(particle=("sparkle", 1))

        if s == "summer":
            if roll < 0.68:
                self.enter_state("summer_sploot", random.uniform(12.0, 22.0))
                if random.random() < 0.22:
                    return BrainEvent(speech=pick_line("summer_sploot"), speech_duration=2.8)
                return None
            if roll < 0.84:
                self.enter_state("sleep", random.uniform(10.0, 18.0))
                return None
            span = max(80.0, screen_right - screen_left - pet_width - 24.0)
            self.target_x = screen_left + 12.0 + random.random() * span
            self.enter_state("walk", 12.0)
            return None

        if roll < 0.38:
            span = max(80.0, screen_right - screen_left - pet_width - 24.0)
            self.target_x = screen_left + 12.0 + random.random() * span
            self.enter_state("walk", 14.0)
            return None
        if roll < 0.56:
            self.enter_state("play", random.uniform(2.2, 3.4))
            if random.random() < 0.35:
                return BrainEvent(speech=pick_line("playful"), speech_duration=2.6, particle=("sparkle", 2))
            return None
        if roll < 0.78:
            self.enter_state("idle", random.uniform(5.0, 10.0))
            return None
        self.enter_state("sleep", random.uniform(10.0, 18.0))
        return None
