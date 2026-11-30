"""The dictation pipeline: record -> transcribe -> clean up -> paste."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from . import audio, providers, system, text
from .config import Config
from .history import History


def build_final_text(cfg: Config, raw: str, app: str, title: str,
                     chat: Callable[[Config, str, str], str] = providers.chat) -> tuple[str, bool]:
    """Turn a raw transcript into what gets typed. Returns (text, press_enter)."""
    d = cfg["dictionary"]
    snippets = cfg["snippets"]

    whole = text.match_whole_snippet(raw, snippets)
    if whole is not None:
        return whole, False

    spoken, enter = text.split_voice_enter(raw) if cfg["voice_enter"] else (raw, False)
    if not spoken.strip():
        return "", enter

    _, style = text.pick_style(app, title, cfg["styles"], cfg["style_apps"])
    out = spoken
    if cfg["smart_formatting"] and cfg["cleanup_provider"] != "none":
        try:
            out = providers.strip_wrapping(chat(cfg, text.dictation_prompt(style, d["words"], app), spoken))
        except Exception as e:
            print(f"[hush] cleanup failed, using basic cleanup: {e}")
            out = text.basic_cleanup(spoken)
    else:
        out = text.basic_cleanup(spoken)

    if style == "very_casual":
        out = out.rstrip(".")

    out = text.apply_replacements(out, d["replacements"])
    out = text.expand_snippets(out, snippets)
    # LLMs occasionally re-add the trigger; enforce
    out, enter2 = text.split_voice_enter(out) if cfg["voice_enter"] else (out, False)
    return out, enter or enter2


def build_command_text(cfg: Config, instruction: str, selection: str,
                       chat: Callable[[Config, str, str], str] = providers.chat) -> str:
    user = f"SELECTED TEXT:\n{selection or '(none)'}\n\nINSTRUCTION:\n{instruction}"
    return providers.strip_wrapping(chat(cfg, text.COMMAND_PROMPT, user))


class Engine:
    """Owns the recorder and runs the pipeline off the hotkey thread."""

    def __init__(self, cfg: Config, history: History, ui=None):
        self.cfg, self.history, self.ui = cfg, history, ui
        self.recorder = audio.Recorder()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.mode = "dictate"
        self.target = system.Target()
        self._lock = threading.Lock()
        self.state = "idle"  # idle | listening | processing | error
        self.paused = False  # hotkeys ignored (e.g. while the app records a new shortcut)
        self.last_error = ""
        self._monitor_until = 0.0

    def _ui(self, state: str) -> None:
        self.state = {"hidden": "idle"}.get(state, state)
        if self.ui:
            self.ui.set_state(state, self.mode)

    def _device(self):
        return self.cfg.get("input_device") or None

    # ------------------------------------------------------- app-side helpers
    def monitor(self, on: bool) -> None:
        """Open the mic without dictating so the app can show a live level."""
        with self._lock:
            if on and not self.recorder.recording:
                self.recorder.start(self._device())
                self.mode = "monitor"
            elif not on and self.mode == "monitor" and self.recorder.recording:
                self.recorder.stop()
                self.mode = "dictate"

    def record_note(self, action: str) -> dict:
        """Start/stop a dictation that becomes a note instead of being pasted."""
        if action == "start":
            with self._lock:
                if self.recorder.recording:
                    if self.mode != "monitor":
                        return {"ok": False, "error": "Already listening"}
                    self.recorder.stop()
                self.mode = "note"
                self.recorder.start(self._device())
            self.state = "listening"
            return {"ok": True}
        with self._lock:
            if not self.recorder.recording or self.mode != "note":
                return {"ok": False, "error": "Not recording"}
            seconds = time.time() - self.recorder.started_at
            samples = self.recorder.stop()
        self.state = "processing"
        try:
            if audio.is_silent(samples):
                return {"ok": False, "error": "Didn't catch anything. Check your microphone."}
            if self.cfg["whisper_mode"]:
                samples = audio.boost_quiet(samples)
            d = self.cfg["dictionary"]
            raw = providers.transcribe(self.cfg, audio.to_wav(samples), text.transcription_hint(d["words"], d["replacements"]))
            final, _ = build_final_text(self.cfg, raw, "Notes", "")
            self.history.add(app="Notes", mode="note", raw=raw, final=final, seconds=seconds, latency_ms=0)
            return {"ok": True, "text": final}
        except Exception as e:
            return {"ok": False, "error": str(e)}
        finally:
            self.state = "idle"
            self.mode = "dictate"

    def _sound(self, name: str) -> None:
        if self.cfg["sounds"]:
            audio.play(name)

    # ---------------------------------------------------------- hotkey hooks
    def start(self, mode: str) -> None:
        if self.paused:
            return
        with self._lock:
            if self.recorder.recording:
                if self.mode != "monitor":
                    return
                self.recorder.stop()
            self.mode = mode
            self.target = system.focused()
            try:
                self.recorder.start(self._device())
            except Exception as e:
                print(f"[hush] microphone error: {e}")
                self._sound("error")
                return
        self._sound("start")
        self._ui("listening")

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._ui("listening")

    def cancel(self, reason: str = "esc") -> None:
        with self._lock:
            if self.recorder.recording and self.mode not in ("note", "monitor"):
                self.recorder.stop()
        self._ui("hidden")
        if reason == "esc":
            self._sound("error")

    def stop(self) -> None:
        with self._lock:
            if not self.recorder.recording or self.mode in ("note", "monitor"):
                return
            seconds = time.time() - self.recorder.started_at
            samples = self.recorder.stop()
        self._sound("stop")
        if seconds * 1000 < self.cfg["min_recording_ms"] or audio.is_silent(samples):
            self._ui("hidden")
            return
        self._ui("processing")
        self.pool.submit(self._process, samples, seconds, self.mode, self.target)

    # -------------------------------------------------------------- pipeline
    def _process(self, samples, seconds: float, mode: str, target: system.Target) -> None:
        t0 = time.time()
        raw = final = err = ""
        try:
            if self.cfg["whisper_mode"]:
                samples = audio.boost_quiet(samples)
            d = self.cfg["dictionary"]
            hint = text.transcription_hint(d["words"], d["replacements"])
            raw = providers.transcribe(self.cfg, audio.to_wav(samples), hint)
            if not raw:
                self._ui("hidden")
                return

            if mode == "command":
                selection, _ = system.get_selection(target)
                final = build_command_text(self.cfg, raw, selection)
                enter = False
            else:
                final, enter = build_final_text(self.cfg, raw, target.app, target.title)

            if final:
                system.insert_text(final, target, self.cfg["restore_clipboard"])
            if enter:
                time.sleep(0.05)
                system.press_enter()
            self._ui("hidden")
        except Exception as e:
            err = self.last_error = str(e)
            print(f"[hush] {e}")
            self._sound("error")
            self._ui("error")
        finally:
            self.history.add(
                app=target.app, mode=mode, raw=raw, final=final, seconds=seconds,
                latency_ms=int((time.time() - t0) * 1000), error=err,
            )

    def repaste_last(self) -> None:
        last = self.history.last()
        if last and last["final"]:
            system.insert_text(last["final"], system.focused(), self.cfg["restore_clipboard"])
