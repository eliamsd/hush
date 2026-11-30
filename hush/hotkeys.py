"""Global hotkey handling.

HotkeyMachine is pure logic (fed key names + timestamps) so it is unit-testable.
Listener wires it to pynput.

Gestures
  hold <dictate>                 -> push-to-talk dictation
  double-tap <dictate>           -> hands-free dictation, tap again to finish
  hold <dictate> + <command mod> -> command mode (edit selected text by voice)
  <cancel> while recording       -> discard
"""

from __future__ import annotations

import time
from typing import Callable

# names that a generic token should match
ALIASES = {
    "shift": {"shift", "shift_l", "shift_r"},
    "ctrl": {"ctrl", "ctrl_l", "ctrl_r"},
    "alt": {"alt", "alt_l", "alt_r", "alt_gr"},
    "cmd": {"cmd", "cmd_l", "cmd_r"},
    "win": {"cmd", "cmd_l", "cmd_r"},
    "option": {"alt", "alt_l", "alt_r"},
}


def token_matches(token: str, key: str) -> bool:
    token = token.strip().lower()
    return key == token or key in ALIASES.get(token, set())


def combo_held(combo: str, pressed: set[str]) -> bool:
    return all(any(token_matches(t, k) for k in pressed) for t in combo.split("+") if t)


class HotkeyMachine:
    IDLE, HOLD, HANDS_FREE = "idle", "hold", "hands_free"

    def __init__(
        self,
        dictate: str,
        command_modifier: str,
        cancel: str,
        on_start: Callable[[str], None],
        on_stop: Callable[[], None],
        on_cancel: Callable[[str], None],
        on_mode: Callable[[str], None] = lambda m: None,
        double_tap_ms: int = 350,
    ):
        self.dictate, self.cmd_mod, self.cancel_key = dictate, command_modifier, cancel
        self.on_start, self.on_stop, self.on_cancel, self.on_mode = on_start, on_stop, on_cancel, on_mode
        self.double_tap = double_tap_ms / 1000
        self.pressed: set[str] = set()
        self.state = self.IDLE
        self.mode = "dictate"
        self._down_at = 0.0
        self._last_tap_end = -10.0

    # ------------------------------------------------------------------
    def _dictate_held(self) -> bool:
        return combo_held(self.dictate, self.pressed)

    def _cmd_held(self) -> bool:
        return combo_held(self.cmd_mod, self.pressed)

    def press(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        was_held = self._dictate_held()
        self.pressed.add(key)

        if self.state != self.IDLE and token_matches(self.cancel_key, key):
            self.state = self.IDLE
            self.on_cancel("esc")
            return

        if self.state == self.IDLE and not was_held and self._dictate_held():
            self._down_at = now
            self.mode = "command" if self._cmd_held() else "dictate"
            # second tap of a double-tap -> hands-free
            if now - self._last_tap_end <= self.double_tap:
                self.state = self.HANDS_FREE
                self._last_tap_end = -10.0
            else:
                self.state = self.HOLD
            self.on_start(self.mode)
            return

        if self.state == self.HANDS_FREE and not was_held and self._dictate_held():
            # tap again to finish hands-free
            self.state = self.IDLE
            self.on_stop()
            return

        if self.state in (self.HOLD, self.HANDS_FREE) and self.mode == "dictate" and self._cmd_held():
            self.mode = "command"
            self.on_mode("command")

    def release(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        was_held = self._dictate_held()
        self.pressed.discard(key)

        if self.state == self.HOLD and was_held and not self._dictate_held():
            held_for = now - self._down_at
            if held_for < self.double_tap:
                # quick tap: might be the first half of a double-tap
                self._last_tap_end = now
                self.state = self.IDLE
                self.on_cancel("tap")
            else:
                self.state = self.IDLE
                self.on_stop()


def key_name(key) -> str:
    """pynput key -> stable lowercase name."""
    name = getattr(key, "name", None)
    if name:
        return name.lower()
    char = getattr(key, "char", None)
    if char:
        return char.lower()
    vk = getattr(key, "vk", None)
    return f"vk{vk}" if vk is not None else str(key)


class Listener:
    def __init__(self, machine: HotkeyMachine):
        self.machine = machine
        self._listener = None

    def start(self) -> None:
        from pynput import keyboard

        def on_press(k):
            try:
                self.machine.press(key_name(k))
            except Exception as e:
                print(f"[hush] hotkey error: {e}")

        def on_release(k):
            try:
                self.machine.release(key_name(k))
            except Exception as e:
                print(f"[hush] hotkey error: {e}")

        self._listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
