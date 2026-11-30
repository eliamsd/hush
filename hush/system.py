"""OS glue: which app is focused, putting text into it, reading the selection."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass

import pyperclip

from .config import IS_MAC, IS_WIN


@dataclass
class Target:
    app: str = ""
    title: str = ""
    handle: object = None  # pid on mac, hwnd on windows


# ------------------------------------------------------------ focused app
def focused() -> Target:
    try:
        if IS_MAC:
            from AppKit import NSWorkspace

            a = NSWorkspace.sharedWorkspace().frontmostApplication()
            return Target(app=str(a.localizedName() or ""), handle=int(a.processIdentifier()))
        if IS_WIN:
            import ctypes

            import psutil

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            name = psutil.Process(pid.value).name().removesuffix(".exe")
            return Target(app=name, title=buf.value, handle=hwnd)
        # linux / X11
        title = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname"], capture_output=True, text=True, timeout=1
        ).stdout.strip()
        return Target(app=title.split(" - ")[-1], title=title)
    except Exception:
        return Target()


def refocus(t: Target) -> None:
    """Bring the original app back to the front before pasting."""
    if t.handle is None:
        return
    try:
        if IS_MAC:
            from AppKit import NSRunningApplication

            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(t.handle)
            if app is not None and not app.isActive():
                app.activateWithOptions_(0)
                time.sleep(0.08)
        elif IS_WIN:
            import ctypes

            user32 = ctypes.windll.user32
            if user32.GetForegroundWindow() != t.handle:
                user32.SetForegroundWindow(t.handle)
                time.sleep(0.05)
    except Exception:
        pass


# --------------------------------------------------------------- keyboard
_kb = None


def _keyboard():
    global _kb
    if _kb is None:
        from pynput.keyboard import Controller

        _kb = Controller()
    return _kb


def _chord(char: str) -> None:
    from pynput.keyboard import Key

    kb = _keyboard()
    mod = Key.cmd if IS_MAC else Key.ctrl
    with kb.pressed(mod):
        kb.press(char)
        kb.release(char)


def press_enter() -> None:
    from pynput.keyboard import Key

    kb = _keyboard()
    kb.press(Key.enter)
    kb.release(Key.enter)


def release_modifiers() -> None:
    """The user may still be holding the hotkey; make sure it doesn't combine with our paste."""
    from pynput.keyboard import Key

    kb = _keyboard()
    for k in (Key.alt, Key.alt_r, Key.ctrl, Key.ctrl_r, Key.shift, Key.shift_r, Key.cmd, Key.cmd_r):
        try:
            kb.release(k)
        except Exception:
            pass


# -------------------------------------------------------------- clipboard
def _safe_paste() -> str:
    try:
        return pyperclip.paste() or ""
    except Exception:
        return ""


def insert_text(text: str, target: Target, restore: bool = True) -> None:
    """Paste text into the target app via the clipboard (works everywhere,
    handles emoji/unicode and long text instantly)."""
    old = _safe_paste() if restore else None
    pyperclip.copy(text)
    refocus(target)
    release_modifiers()
    time.sleep(0.03)
    _chord("v")
    if restore:
        time.sleep(0.25)  # give the app time to read the clipboard
        try:
            if _safe_paste() == text:
                pyperclip.copy(old or "")
        except Exception:
            pass


def get_selection(target: Target) -> tuple[str, str]:
    """Copy the current selection. Returns (selected_text, previous_clipboard)."""
    old = _safe_paste()
    sentinel = f"__hush_{time.time_ns()}__"
    pyperclip.copy(sentinel)
    refocus(target)
    release_modifiers()
    time.sleep(0.03)
    _chord("c")
    selected = ""
    for _ in range(15):
        time.sleep(0.03)
        now = _safe_paste()
        if now != sentinel:
            selected = now
            break
    pyperclip.copy(old)
    return selected, old
