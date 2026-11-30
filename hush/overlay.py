"""The little floating pill at the bottom of the screen.

Runs on the main thread (Tk requirement). Other threads call set_state(),
which is queued and picked up by a timer, so it's thread-safe."""

from __future__ import annotations

import math
import queue
import time

from .config import IS_MAC

W, H = 132, 34
BARS = 9

COLORS = {
    "dictate": "#f5f5f5",
    "command": "#8b9cff",
    "processing": "#9a9a9a",
    "error": "#ff6b6b",
}


class Overlay:
    def __init__(self, level_fn=lambda: 0.0, enabled: bool = True):
        self.level_fn = level_fn
        self.enabled = enabled
        self.q: queue.Queue = queue.Queue()
        self.state, self.mode = "hidden", "dictate"
        self.levels = [0.0] * BARS
        self.root = None

    # called from any thread
    def set_state(self, state: str, mode: str = "dictate") -> None:
        self.q.put((state, mode))

    # ------------------------------------------------------------- main thread
    def run(self, on_ready=None) -> None:
        import tkinter as tk

        self.root = root = tk.Tk()
        root.withdraw()
        if IS_MAC:
            self._mac_accessory()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        bg = "#111111"
        root.configure(bg=bg)
        self.canvas = tk.Canvas(root, width=W, height=H, bg=bg, highlightthickness=0)
        self.canvas.pack()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{W}x{H}+{(sw - W) // 2}+{sh - H - 90}")
        if on_ready:
            root.after(50, on_ready)
        root.after(30, self._tick)
        root.mainloop()

    def quit(self) -> None:
        if self.root:
            self.root.after(0, self.root.destroy)

    def _mac_accessory(self) -> None:
        """Stop the overlay from stealing focus / showing a Dock icon on macOS."""
        try:
            from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

            NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        except Exception:
            pass

    def _tick(self) -> None:
        try:
            while True:
                self.state, self.mode = self.q.get_nowait()
                self._apply_visibility()
        except queue.Empty:
            pass
        if self.state != "hidden" and self.enabled:
            self._draw()
        self.root.after(33, self._tick)

    def _apply_visibility(self) -> None:
        if not self.enabled or self.state == "hidden":
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            if self.state == "error":
                self.root.after(1500, lambda: self.set_state("hidden"))

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        _pill(c, 1, 1, W - 1, H - 1, "#111111", "#333333")
        t = time.time()
        if self.state == "listening":
            lvl = self.level_fn()
            self.levels = self.levels[1:] + [lvl]
            color = COLORS["command" if self.mode == "command" else "dictate"]
            gap = (W - 40) / BARS
            for i, v in enumerate(self.levels):
                bh = 3 + v * (H - 14)
                x = 20 + i * gap + gap / 2
                c.create_line(x, H / 2 - bh / 2, x, H / 2 + bh / 2, fill=color, width=3, capstyle="round")
        elif self.state == "processing":
            for i in range(3):
                a = 0.5 + 0.5 * math.sin(t * 6 - i * 0.8)
                r = 2.5 + a * 1.5
                x = W / 2 + (i - 1) * 14
                c.create_oval(x - r, H / 2 - r, x + r, H / 2 + r, fill=COLORS["processing"], outline="")
        elif self.state == "error":
            c.create_text(W / 2, H / 2, text="couldn't transcribe", fill=COLORS["error"], font=("Helvetica", 11))


def _pill(c, x1, y1, x2, y2, fill, outline):
    r = (y2 - y1) / 2
    c.create_oval(x1, y1, x1 + 2 * r, y2, fill=fill, outline=outline)
    c.create_oval(x2 - 2 * r, y1, x2, y2, fill=fill, outline=outline)
    c.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline="")
    c.create_line(x1 + r, y1, x2 - r, y1, fill=outline)
    c.create_line(x1 + r, y2, x2 - r, y2, fill=outline)
