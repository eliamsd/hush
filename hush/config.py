"""Settings storage. Everything lives in ~/.hush/ so nothing leaves your machine
except the audio/text you send to the providers you pick."""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
from pathlib import Path

HOME = Path(os.environ.get("HUSH_HOME", Path.home() / ".hush"))
CONFIG_PATH = HOME / "config.json"

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")

DEFAULTS: dict = {
    # --- providers -------------------------------------------------------
    "transcription_provider": "groq",  # groq | openai | local
    "cleanup_provider": "groq",  # groq | openai | anthropic | ollama | none
    "api_keys": {"groq": "", "openai": "", "anthropic": ""},
    "models": {
        "groq_transcribe": "whisper-large-v3-turbo",
        "groq_chat": "llama-3.3-70b-versatile",
        "openai_transcribe": "gpt-4o-mini-transcribe",
        "openai_chat": "gpt-4o-mini",
        "anthropic_chat": "claude-haiku-5-5",
        "ollama_chat": "llama3.2",
        "local_whisper": "small",  # tiny | base | small | medium | large-v3
    },
    "ollama_url": "http://localhost:11434",
    "language": "auto",  # "auto" or an ISO code like "en", "es", "ja"
    # --- hotkeys ---------------------------------------------------------
    # Hold the dictation key to talk. Double-tap it for hands-free mode.
    # Hold dictation key + command modifier to edit selected text by voice.
    "hotkeys": {
        "dictate": "alt_r" if IS_MAC else "ctrl_r",
        "command_modifier": "shift",
        "cancel": "esc",
        # pynput GlobalHotKeys format
        "paste_last": "<cmd>+<alt>+v" if IS_MAC else "<ctrl>+<alt>+v",
        "open_dashboard": "<cmd>+<alt>+u" if IS_MAC else "<ctrl>+<alt>+u",
    },
    "double_tap_ms": 350,
    # --- behaviour -------------------------------------------------------
    "smart_formatting": True,  # LLM cleanup (fillers, grammar, lists, self-corrections)
    "whisper_mode": True,  # boost quiet speech before transcribing
    "voice_enter": True,  # ending with "press enter" hits Enter after pasting
    "restore_clipboard": True,
    "show_overlay": True,
    "sounds": True,
    "min_recording_ms": 250,
    "dashboard_port": 5757,
    # --- app ---------------------------------------------------------------
    "name": "",  # used for the greeting on Home
    "theme": "system",  # system | dark | light
    "input_device": None,  # None = system default microphone
    "history_days": 0,  # 0 = keep forever
    "onboarded": False,
    # --- personalisation -------------------------------------------------
    "dictionary": {
        "words": [],  # names/jargon to spell correctly, e.g. "Nebbia", "Supabase"
        "replacements": {},  # "heard as" -> "write as"
    },
    "snippets": {},  # trigger phrase -> expansion
    "styles": {
        # category -> formal | casual | very_casual | excited
        "personal": "casual",
        "work": "formal",
        "email": "formal",
        "other": "formal",
    },
    "style_apps": {
        "personal": ["messages", "whatsapp", "discord", "telegram", "signal", "instagram", "messenger"],
        "work": ["slack", "teams", "linear", "notion", "jira"],
        "email": ["mail", "outlook", "gmail", "superhuman", "spark"],
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            # dictionaries the user fully owns are replaced, structural ones merged
            if k in ("replacements", "snippets"):
                out[k] = dict(v)
            else:
                out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path: Path = CONFIG_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    self.data = _merge(DEFAULTS, json.loads(self.path.read_text("utf-8")))
                except (json.JSONDecodeError, OSError) as e:
                    print(f"[hush] could not read config ({e}); using defaults")
            else:
                self.save()

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), "utf-8")
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)  # holds API keys
            except OSError:
                pass

    def update(self, patch: dict) -> None:
        with self._lock:
            self.data = _merge(self.data, patch)
            self.save()

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    def api_key(self, provider: str) -> str:
        env = os.environ.get(f"{provider.upper()}_API_KEY", "")
        return self.data.get("api_keys", {}).get(provider) or env

    def public(self) -> dict:
        """Config with API keys masked, for the dashboard."""
        d = copy.deepcopy(self.data)
        for k, v in d.get("api_keys", {}).items():
            real = self.api_key(k)
            d["api_keys"][k] = ("•" * 8 + real[-4:]) if real else ""
        return d
