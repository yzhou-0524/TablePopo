"""Privacy-safe, zero-hook global keyboard and mouse activity monitor for Windows.

Uses Win32 GetAsyncKeyState polling (no WH_KEYBOARD_LL hooks, never records characters
or text) to map user typing and mouse movement into Popo's real-time paw animations.
"""

from __future__ import annotations

import ctypes
import math
import sys
from dataclasses import dataclass
from typing import Literal

PawSide = Literal["none", "left", "right"]

# Left-hand keyboard virtual key codes (mapped to Popo's viewer-left paw)
LEFT_VK_CODES: tuple[int, ...] = (
    # Top row & numbers 1-5
    0xC0, 0x31, 0x32, 0x33, 0x34, 0x35,
    # Q W E R T
    0x51, 0x57, 0x45, 0x52, 0x54,
    # A S D F G
    0x41, 0x53, 0x44, 0x46, 0x47,
    # Z X C V B
    0x5A, 0x58, 0x43, 0x56, 0x42,
    # Left modifiers / Esc / Tab / Caps
    0x1B, 0x09, 0x14, 0xA0, 0xA2, 0xA4,
    # F1-F6
    0x70, 0x71, 0x72, 0x73, 0x74, 0x75,
)

# Right-hand keyboard virtual key codes (mapped to Popo's viewer-right paw)
RIGHT_VK_CODES: tuple[int, ...] = (
    # Numbers 6-0, -, =, Backspace
    0x36, 0x37, 0x38, 0x39, 0x30, 0xBD, 0xBB, 0x08,
    # Y U I O P [ ] \
    0x59, 0x55, 0x49, 0x4F, 0x50, 0xDB, 0xDD, 0xDC,
    # H J K L ; ' Enter
    0x48, 0x4A, 0x4B, 0x4C, 0xBA, 0xDE, 0x0D,
    # N M , . /
    0x4E, 0x4D, 0xBC, 0xBE, 0xBF,
    # Right modifiers, arrows, delete/nav, numpad
    0xA1, 0xA3, 0xA5, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x24, 0x23, 0x21, 0x22,
    # F7-F12
    0x76, 0x77, 0x78, 0x79, 0x7A, 0x7B,
)

# Center key (Spacebar) alternates cleanly between paws
CENTER_VK_CODES: tuple[int, ...] = (0x20,)

VK_LBUTTON = 0x01
VK_RBUTTON = 0x02


@dataclass
class InputSnapshot:
    """Abstracted per-frame keyboard and mouse activity signal (zero keylogging)."""

    left_tap: bool = False
    right_tap: bool = False
    any_key_down: bool = False
    held_side: PawSide = "none"
    mouse_moved: bool = False
    mouse_dx: float = 0.0
    mouse_dy: float = 0.0
    mouse_pad_x: float = 0.0  # Smoothed [-1, 1] mousepad horizontal target
    mouse_pad_y: float = 0.0  # Smoothed [-1, 1] mousepad vertical target
    mouse_left_down: bool = False
    mouse_right_down: bool = False
    mouse_clicked: bool = False


class GlobalInputMonitor:
    """Polls global keyboard & mouse motion cleanly at ~50-60 Hz on Windows."""

    def __init__(self) -> None:
        self._is_win = sys.platform == "win32"
        self._get_key_state = ctypes.windll.user32.GetAsyncKeyState if self._is_win else None
        self._prev_down: dict[int, bool] = {}
        self._prev_mouse_l: bool = False
        self._prev_mouse_r: bool = False
        self._space_toggle: bool = False

        # Mouse tracking state
        self._last_cx: float | None = None
        self._last_cy: float | None = None
        self._impulse_x: float = 0.0
        self._impulse_y: float = 0.0
        self._pad_x: float = 0.0
        self._pad_y: float = 0.0

        # Prime Win32 latch bits so old keypresses before launch don't trigger a ghost tap
        if self._is_win and self._get_key_state is not None:
            for vk in (*LEFT_VK_CODES, *RIGHT_VK_CODES, *CENTER_VK_CODES, VK_LBUTTON, VK_RBUTTON):
                state = int(self._get_key_state(vk))
                self._prev_down[vk] = bool(state & 0x8000)

    def poll(
        self,
        dt: float,
        cursor_x: float,
        cursor_y: float,
        screen_left: float,
        screen_top: float,
        screen_width: float,
        screen_height: float,
    ) -> InputSnapshot:
        snap = InputSnapshot()

        # 1. Mouse movement & responsive hybrid mousepad target
        if self._last_cx is None or self._last_cy is None:
            self._last_cx, self._last_cy = cursor_x, cursor_y
        dx = cursor_x - self._last_cx
        dy = cursor_y - self._last_cy
        self._last_cx, self._last_cy = cursor_x, cursor_y

        move_mag = math.hypot(dx, dy)
        snap.mouse_dx = dx
        snap.mouse_dy = dy
        snap.mouse_moved = move_mag >= 1.5

        # Normalize cursor position to [-1, 1] across active screen
        norm_x = ((cursor_x - screen_left) / max(1.0, screen_width)) * 2.0 - 1.0
        norm_y = ((cursor_y - screen_top) / max(1.0, screen_height)) * 2.0 - 1.0
        norm_x = max(-1.0, min(1.0, norm_x))
        norm_y = max(-1.0, min(1.0, norm_y))

        # Directional spring impulse makes even small mouse gestures clearly visible on Popo's pad!
        decay = math.exp(-dt * 7.5)
        self._impulse_x = max(-1.0, min(1.0, self._impulse_x * decay + dx * 0.016))
        self._impulse_y = max(-1.0, min(1.0, self._impulse_y * decay + dy * 0.016))

        target_x = max(-1.0, min(1.0, norm_x * 0.62 + self._impulse_x * 0.65))
        target_y = max(-1.0, min(1.0, norm_y * 0.62 + self._impulse_y * 0.65))

        # Smooth spring-lerp toward target
        follow = 1.0 - math.exp(-dt * 24.0)
        self._pad_x += (target_x - self._pad_x) * follow
        self._pad_y += (target_y - self._pad_y) * follow
        snap.mouse_pad_x = self._pad_x
        snap.mouse_pad_y = self._pad_y

        if not self._is_win or self._get_key_state is None:
            return snap

        # 2. Mouse buttons (left/right click)
        ml_state = int(self._get_key_state(VK_LBUTTON))
        mr_state = int(self._get_key_state(VK_RBUTTON))
        ml_down = bool(ml_state & 0x8000)
        mr_down = bool(mr_state & 0x8000)
        snap.mouse_left_down = ml_down
        snap.mouse_right_down = mr_down
        snap.mouse_clicked = (ml_down and not self._prev_mouse_l) or (mr_down and not self._prev_mouse_r)
        self._prev_mouse_l = ml_down
        self._prev_mouse_r = mr_down

        # 3. Keyboard activity (abstracted to left/right paw taps only)
        left_held = False
        right_held = False

        for vk in LEFT_VK_CODES:
            raw = int(self._get_key_state(vk))
            is_down = bool(raw & 0x8000)
            latched = bool(raw & 0x0001)
            was_down = self._prev_down.get(vk, False)
            if (is_down and not was_down) or (latched and not was_down):
                snap.left_tap = True
            if is_down:
                left_held = True
            self._prev_down[vk] = is_down

        for vk in RIGHT_VK_CODES:
            raw = int(self._get_key_state(vk))
            is_down = bool(raw & 0x8000)
            latched = bool(raw & 0x0001)
            was_down = self._prev_down.get(vk, False)
            if (is_down and not was_down) or (latched and not was_down):
                snap.right_tap = True
            if is_down:
                right_held = True
            self._prev_down[vk] = is_down

        for vk in CENTER_VK_CODES:
            raw = int(self._get_key_state(vk))
            is_down = bool(raw & 0x8000)
            latched = bool(raw & 0x0001)
            was_down = self._prev_down.get(vk, False)
            if (is_down and not was_down) or (latched and not was_down):
                self._space_toggle = not self._space_toggle
                if self._space_toggle:
                    snap.left_tap = True
                else:
                    snap.right_tap = True
            if is_down:
                if self._space_toggle:
                    left_held = True
                else:
                    right_held = True
            self._prev_down[vk] = is_down

        snap.any_key_down = left_held or right_held
        if left_held and not right_held:
            snap.held_side = "left"
        elif right_held and not left_held:
            snap.held_side = "right"
        elif left_held and right_held:
            snap.held_side = "left" if snap.left_tap else "right"

        return snap
