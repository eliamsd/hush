"""Microphone capture + tiny UI sounds."""

from __future__ import annotations

import io
import threading
import time
import wave

import numpy as np

SAMPLE_RATE = 16_000


class Recorder:
    def __init__(self):
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self._lock = threading.Lock()
        self.level = 0.0  # 0..1, live mic level for the overlay
        self.started_at = 0.0

    def start(self, device=None) -> None:
        import sounddevice as sd

        with self._lock:
            self._chunks = []
            self.level = 0.0
            self.started_at = time.time()
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._on_audio,
                device=device,
            )
            self._stream.start()

    def _on_audio(self, indata, frames, t, status) -> None:
        chunk = indata[:, 0].copy()
        self._chunks.append(chunk)
        rms = float(np.sqrt(np.mean(chunk**2))) if len(chunk) else 0.0
        self.level = min(1.0, rms * 12)

    def stop(self) -> np.ndarray:
        with self._lock:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
                self._stream = None
            self.level = 0.0
            if not self._chunks:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(self._chunks)

    @property
    def recording(self) -> bool:
        return self._stream is not None


def input_devices() -> list[dict]:
    try:
        import sounddevice as sd

        default = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else None
        out = []
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) > 0:
                out.append({"id": d["name"], "name": d["name"], "default": i == default})
        return out
    except Exception:
        return []


def boost_quiet(audio: np.ndarray) -> np.ndarray:
    """'Whisper mode': normalise quiet recordings so soft speech still transcribes."""
    if audio.size == 0:
        return audio
    peak = float(np.max(np.abs(audio)))
    if 0 < peak < 0.5:
        audio = audio * min(0.9 / peak, 20.0)
    return np.clip(audio, -1.0, 1.0)


def is_silent(audio: np.ndarray, threshold: float = 0.004) -> bool:
    return audio.size == 0 or float(np.sqrt(np.mean(audio**2))) < threshold


def to_wav(audio: np.ndarray) -> bytes:
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def _tone(freqs: list[float], dur: float = 0.06, vol: float = 0.12) -> np.ndarray:
    sr = 44_100
    out = []
    for f in freqs:
        t = np.linspace(0, dur, int(sr * dur), False)
        env = np.minimum(1, np.minimum(t, dur - t) * 60)
        out.append(np.sin(2 * np.pi * f * t) * env * vol)
    return np.concatenate(out).astype(np.float32)


_SOUNDS = {}


def play(name: str) -> None:
    """start / stop / error chimes. Non-blocking, never raises."""
    try:
        import sounddevice as sd

        if not _SOUNDS:
            _SOUNDS.update(
                start=_tone([660, 880]), stop=_tone([880, 660]), error=_tone([300, 220], 0.1)
            )
        sd.play(_SOUNDS[name], 44_100, blocking=False)
    except Exception:
        pass
