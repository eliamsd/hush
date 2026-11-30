"""Entry point: `hush` (run), `hush setup`, `hush doctor`, `hush dashboard`."""

from __future__ import annotations

import argparse
import getpass
import signal
import sys
import threading
import time
from . import __version__
from .config import CONFIG_PATH, IS_MAC, Config


def _tray(cfg: Config, dash, engine, quit_fn, open_window):
    """System tray icon on Windows/Linux. (On macOS Tk owns the main thread,
    so use the dashboard shortcut instead.)"""
    if IS_MAC:
        return None
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, 60, 60), 16, fill=(17, 17, 17, 255))
    for i, h in enumerate((14, 28, 40, 28, 14)):
        x = 14 + i * 9
        d.line((x, 32 - h / 2, x, 32 + h / 2), fill=(200, 255, 90, 255), width=5)

    def toggle(key):
        def _f(icon, item):
            cfg.update({key: not cfg[key]})
        return _f

    menu = pystray.Menu(
        pystray.MenuItem("Open Hush", lambda *_: open_window(dash.url), default=True),
        pystray.MenuItem("Paste last dictation", lambda *_: engine.repaste_last()),
        pystray.MenuItem("Smart formatting", toggle("smart_formatting"), checked=lambda _: cfg["smart_formatting"]),
        pystray.MenuItem("Sounds", toggle("sounds"), checked=lambda _: cfg["sounds"]),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Hush", lambda *_: quit_fn()),
    )
    icon = pystray.Icon("hush", img, "Hush", menu)
    icon.run_detached()
    return icon


def run(open_dash: bool = False) -> None:
    from .window import open_window
    from .dashboard import Dashboard
    from .engine import Engine
    from .history import History
    from .hotkeys import HotkeyMachine, Listener
    from .overlay import Overlay

    cfg = Config()
    history = History()
    history.prune(int(cfg["history_days"] or 0))
    overlay = Overlay(enabled=cfg["show_overlay"])
    engine = Engine(cfg, history, ui=overlay)
    overlay.level_fn = lambda: engine.recorder.level

    machine = None

    def on_config_change():
        overlay.enabled = cfg["show_overlay"]
        if machine is not None:  # new shortcuts apply right away
            hk = cfg["hotkeys"]
            machine.dictate, machine.cmd_mod = hk["dictate"], hk["command_modifier"]
            machine.double_tap = cfg["double_tap_ms"] / 1000

    dash = Dashboard(cfg, history, engine=engine, on_change=on_config_change)
    try:
        dash.start()
    except OSError as e:
        print(f"[hush] dashboard port {cfg['dashboard_port']} busy ({e}). Is Hush already running?")
        sys.exit(1)

    hk = cfg["hotkeys"]
    machine = HotkeyMachine(
        dictate=hk["dictate"], command_modifier=hk["command_modifier"], cancel=hk["cancel"],
        on_start=engine.start, on_stop=engine.stop, on_cancel=engine.cancel,
        on_mode=engine.set_mode, double_tap_ms=cfg["double_tap_ms"],
    )
    listener = Listener(machine)
    listener.start()

    from pynput import keyboard

    shortcuts = keyboard.GlobalHotKeys({
        hk["paste_last"]: lambda: threading.Thread(target=engine.repaste_last, daemon=True).start(),
        hk["open_dashboard"]: lambda: open_window(dash.url),
    })
    shortcuts.daemon = True
    shortcuts.start()

    stopping = threading.Event()

    def quit_app(*_):
        if stopping.is_set():
            return
        stopping.set()
        listener.stop()
        shortcuts.stop()
        dash.stop()
        if tray:
            tray.stop()
        overlay.quit()

    tray = _tray(cfg, dash, engine, quit_app, open_window)
    signal.signal(signal.SIGINT, quit_app)

    print(f"""
  hush {__version__} is running.

  Hold   {hk['dictate']:<10} talk, release to paste
  Tap x2 {hk['dictate']:<10} hands-free (tap again to stop)
  Hold   {hk['dictate']} + {hk['command_modifier']}   command mode: edit selected text by voice
  Esc               cancel
  {hk['paste_last']:<17} paste last dictation
  {hk['open_dashboard']:<17} open the Hush app

  App:    {dash.url}
  Config:    {CONFIG_PATH}
  Ctrl+C to quit.
""")
    if not cfg["onboarded"]:
        open_dash = True  # first run: the app walks through setup
    if open_dash:
        open_window(dash.url)

    if cfg["show_overlay"] or IS_MAC:
        # Tk must own the main thread; also keeps Ctrl+C responsive via polling
        def poll():
            if not stopping.is_set():
                overlay.root.after(200, poll)
        try:
            overlay.run(on_ready=poll)
        except Exception as e:  # no display, etc.
            print(f"[hush] overlay disabled: {e}")
            overlay.enabled = False
            while not stopping.is_set():
                time.sleep(0.2)
    else:
        overlay.enabled = False
        while not stopping.is_set():
            time.sleep(0.2)
    quit_app()


def setup() -> None:
    cfg = Config()
    print("Hush setup. Press Enter to keep the current value.\n")
    print("Transcription: groq (fast + cheap, recommended), openai, or local (offline).")
    p = input(f"  transcription provider [{cfg['transcription_provider']}]: ").strip() or cfg["transcription_provider"]
    print("Formatting AI: groq, openai, anthropic, ollama, or none.")
    c = input(f"  cleanup provider [{cfg['cleanup_provider']}]: ").strip() or cfg["cleanup_provider"]
    keys = {}
    for prov in sorted({p, c} & {"groq", "openai", "anthropic"}):
        have = " (set)" if cfg.api_key(prov) else ""
        k = getpass.getpass(f"  {prov} API key{have}: ").strip()
        if k:
            keys[prov] = k
    cfg.update({"transcription_provider": p, "cleanup_provider": c, "api_keys": keys})
    print(f"\nSaved to {CONFIG_PATH}. Run `hush` to start.")
    if IS_MAC:
        print("macOS: grant your terminal Microphone, Accessibility and Input Monitoring access "
              "in System Settings -> Privacy & Security.")


def doctor() -> None:
    cfg = Config()
    ok = lambda b: "ok " if b else "!! "
    print(f"config: {CONFIG_PATH}")
    for prov in ("groq", "openai", "anthropic"):
        print(f"  {ok(bool(cfg.api_key(prov)))}{prov} key")
    try:
        import sounddevice as sd

        dev = sd.query_devices(kind="input")
        print(f"  ok input device: {dev['name']}")
        from . import audio

        print("  recording 2s… say something")
        r = audio.Recorder()
        r.start()
        time.sleep(2)
        a = r.stop()
        print(f"  {ok(not audio.is_silent(a))}heard audio (peak {float(abs(a).max()) if a.size else 0:.3f})")
        if not audio.is_silent(a):
            from . import providers

            t0 = time.time()
            txt = providers.transcribe(cfg, audio.to_wav(audio.boost_quiet(a)))
            print(f"  ok transcribed in {time.time() - t0:.2f}s: {txt!r}")
    except Exception as e:
        print(f"  !! {e}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="hush", description="Voice dictation that types for you, anywhere.")
    ap.add_argument("command", nargs="?", default="run", choices=["run", "app", "setup", "doctor", "dashboard"])
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args()
    if a.command == "setup":
        setup()
    elif a.command == "doctor":
        doctor()
    else:
        run(open_dash=a.command in ("app", "dashboard"))


if __name__ == "__main__":
    main()
