"""Speech-to-text and LLM providers. All plain HTTPS calls, no SDKs needed."""

from __future__ import annotations

import requests

from .config import Config

TIMEOUT = 30


class ProviderError(RuntimeError):
    pass


def _check(r: requests.Response) -> dict:
    if r.status_code >= 400:
        raise ProviderError(f"{r.url.split('?')[0]} -> {r.status_code}: {r.text[:300]}")
    return r.json()


# ===================================================================== STT
_local_model = None


def transcribe(cfg: Config, wav: bytes, hint: str = "") -> str:
    provider = cfg["transcription_provider"]
    lang = None if cfg["language"] == "auto" else cfg["language"]

    if provider in ("groq", "openai"):
        key = cfg.api_key(provider)
        if not key:
            raise ProviderError(f"No {provider} API key set. Open the dashboard -> Settings.")
        base = "https://api.groq.com/openai/v1" if provider == "groq" else "https://api.openai.com/v1"
        data = {"model": cfg["models"][f"{provider}_transcribe"], "response_format": "json", "temperature": "0"}
        if lang:
            data["language"] = lang
        if hint:
            data["prompt"] = hint
        r = requests.post(
            f"{base}/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            files={"file": ("audio.wav", wav, "audio/wav")},
            data=data,
            timeout=TIMEOUT,
        )
        return _check(r).get("text", "").strip()

    if provider == "local":
        global _local_model
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise ProviderError("Local mode needs: pip install faster-whisper") from e
        import io

        if _local_model is None:
            print("[hush] loading local whisper model (first time downloads it)…")
            _local_model = WhisperModel(cfg["models"]["local_whisper"], device="auto", compute_type="int8")
        segments, _ = _local_model.transcribe(
            io.BytesIO(wav), language=lang, initial_prompt=hint or None, vad_filter=True
        )
        return " ".join(s.text.strip() for s in segments).strip()

    raise ProviderError(f"Unknown transcription provider: {provider}")


# ===================================================================== LLM
def chat(cfg: Config, system: str, user: str) -> str:
    provider = cfg["cleanup_provider"]
    m = cfg["models"]

    if provider in ("groq", "openai"):
        key = cfg.api_key(provider)
        if not key:
            raise ProviderError(f"No {provider} API key set.")
        base = "https://api.groq.com/openai/v1" if provider == "groq" else "https://api.openai.com/v1"
        r = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": m[f"{provider}_chat"],
                "temperature": 0.1,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=TIMEOUT,
        )
        return _check(r)["choices"][0]["message"]["content"].strip()

    if provider == "anthropic":
        key = cfg.api_key("anthropic")
        if not key:
            raise ProviderError("No anthropic API key set.")
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json={
                "model": m["anthropic_chat"],
                "max_tokens": 2048,
                "temperature": 0.1,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=TIMEOUT,
        )
        return "".join(b.get("text", "") for b in _check(r)["content"]).strip()

    if provider == "ollama":
        r = requests.post(
            f"{cfg['ollama_url'].rstrip('/')}/api/chat",
            json={
                "model": m["ollama_chat"],
                "stream": False,
                "options": {"temperature": 0.1},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=60,
        )
        return _check(r)["message"]["content"].strip()

    raise ProviderError(f"Unknown cleanup provider: {provider}")


def strip_wrapping(text: str) -> str:
    """LLMs sometimes wrap output in quotes or code fences."""
    t = text.strip()
    if t.startswith("```") and t.endswith("```"):
        t = t.strip("`")
        t = t.split("\n", 1)[1] if "\n" in t else t
    if len(t) > 1 and t[0] == t[-1] and t[0] in "\"'“”":
        t = t[1:-1]
    return t.strip()


def check_key(provider: str, key: str, ollama_url: str = "") -> tuple[bool, str]:
    """Cheap request that proves a key works. Returns (ok, message)."""
    try:
        if provider == "groq":
            r = requests.get("https://api.groq.com/openai/v1/models",
                             headers={"Authorization": f"Bearer {key}"}, timeout=10)
        elif provider == "openai":
            r = requests.get("https://api.openai.com/v1/models",
                             headers={"Authorization": f"Bearer {key}"}, timeout=10)
        elif provider == "anthropic":
            r = requests.get("https://api.anthropic.com/v1/models",
                             headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout=10)
        elif provider == "ollama":
            r = requests.get(f"{ollama_url.rstrip('/')}/api/tags", timeout=5)
        else:
            return False, "Unknown provider"
    except requests.RequestException as e:
        return False, f"Couldn't reach {provider}: {e.__class__.__name__}"
    if r.status_code in (401, 403):
        return False, "That key was rejected"
    if r.status_code >= 400:
        return False, f"{provider} answered {r.status_code}"
    return True, "Connected"
