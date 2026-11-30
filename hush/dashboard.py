"""Local server behind the hush app window.

Listens on 127.0.0.1 only. The window is opened with a one-time token in the
URL; the server answers with a SameSite=Strict cookie, and every later request
must carry that cookie or the X-Hush-Token header, so other websites can't
read or change your settings."""

from __future__ import annotations

import json
import mimetypes
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .config import IS_MAC, IS_WIN, Config
from .history import History

UI_DIR = Path(__file__).parent / "ui"

EDITABLE = {
    "transcription_provider", "cleanup_provider", "api_keys", "models", "ollama_url", "language",
    "hotkeys", "double_tap_ms", "smart_formatting", "whisper_mode", "voice_enter",
    "restore_clipboard", "show_overlay", "sounds", "dictionary", "snippets", "styles", "style_apps",
    "name", "theme", "input_device", "history_days", "onboarded",
}
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")


class Dashboard:
    def __init__(self, cfg: Config, history: History, engine=None, on_change=lambda: None):
        self.cfg, self.history, self.engine, self.on_change = cfg, history, engine, on_change
        self.token = secrets.token_urlsafe(16)
        self.port = cfg["dashboard_port"]
        self.server: ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    # ------------------------------------------------------------------ api
    def state(self, q: str = "") -> dict:
        return {
            "config": self.cfg.public(),
            "stats": self.history.stats(),
            "history": self.history.list(q=q),
            "notes": self.history.notes(),
            "platform": "mac" if IS_MAC else "win" if IS_WIN else "linux",
            "version": __version__,
        }

    def status(self) -> dict:
        e = self.engine
        if not e:
            return {"state": "idle", "mode": "dictate", "level": 0, "last": None}
        last = self.history.last()
        return {
            "state": e.state, "mode": e.mode, "level": round(e.recorder.level, 3),
            "error": e.last_error, "paused": e.paused,
            "last": {"id": last["id"], "final": last["final"], "ts": last["ts"]} if last else None,
        }

    def post(self, path: str, body: dict):
        cfg, h, e = self.cfg, self.history, self.engine
        if path == "/api/config":
            patch = {k: v for k, v in body.items() if k in EDITABLE}
            if "api_keys" in patch:  # masked values mean "unchanged"
                patch["api_keys"] = {k: v for k, v in patch["api_keys"].items() if not str(v).startswith("•")}
            cfg.update(patch)
            self.on_change()
            return {"ok": True, "config": cfg.public()}
        if path == "/api/history/delete":
            h.delete(int(body.get("id", 0)))
            return {"ok": True}
        if path == "/api/history/clear":
            h.clear()
            return {"ok": True}
        if path == "/api/notes/save":
            return {"ok": True, "note": h.save_note(str(body.get("text", "")), body.get("id"))}
        if path == "/api/notes/delete":
            h.delete_note(int(body.get("id", 0)))
            return {"ok": True}
        if path == "/api/check-key":
            from .providers import check_key

            prov = body.get("provider", "")
            key = body.get("key") or ""
            if not key or key.startswith("•"):
                key = cfg.api_key(prov)
            if prov != "ollama" and not key:
                return {"ok": False, "message": "Paste a key first"}
            ok, msg = check_key(prov, key, cfg["ollama_url"])
            return {"ok": ok, "message": msg}
        if e is None:
            return {"ok": False, "error": "Engine not running"}
        if path == "/api/mic/monitor":
            e.monitor(bool(body.get("on")))
            return {"ok": True}
        if path == "/api/note/record":
            return e.record_note(body.get("action", "stop"))
        if path == "/api/hotkeys/pause":
            e.paused = bool(body.get("paused"))
            return {"ok": True}
        return None

    # --------------------------------------------------------------- server
    def start(self) -> None:
        dash = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _query(self):
                return parse_qs(urlparse(self.path).query)

            def _cookie_token(self) -> str:
                for part in (self.headers.get("Cookie") or "").split(";"):
                    k, _, v = part.strip().partition("=")
                    if k == "hush_token":
                        return v
                return ""

            def _authed(self) -> bool:
                host = (self.headers.get("Host") or "").split(":")[0]
                if host not in ("127.0.0.1", "localhost"):
                    return False
                for tok in (self.headers.get("X-Hush-Token"), self._cookie_token(), (self._query().get("t") or [""])[0]):
                    if tok and secrets.compare_digest(tok, dash.token):
                        return True
                return False

            def _send(self, code: int, body: bytes, ctype: str = "application/json", extra=None) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("X-Content-Type-Options", "nosniff")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, obj, code: int = 200) -> None:
                self._send(code, json.dumps(obj).encode())

            def do_GET(self):
                if not self._authed():
                    return self._send(403, b"forbidden", "text/plain")
                path = urlparse(self.path).path
                if path == "/api/state":
                    return self._json(dash.state(self._query().get("q", [""])[0]))
                if path == "/api/status":
                    return self._json(dash.status())
                if path == "/api/devices":
                    from .audio import input_devices

                    return self._json({"devices": input_devices()})
                if path == "/api/history/export":
                    body = json.dumps(dash.history.list(limit=100000), indent=2).encode()
                    name = time.strftime("hush-history-%Y-%m-%d.json")
                    return self._send(200, body, "application/json",
                                      {"Content-Disposition": f'attachment; filename="{name}"'})
                # static files
                rel = "index.html" if path in ("/", "") else path.lstrip("/")
                f = (UI_DIR / rel).resolve()
                if UI_DIR.resolve() not in f.parents or not f.is_file():
                    return self._send(404, b"not found", "text/plain")
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                extra = {}
                if rel == "index.html":
                    extra["Set-Cookie"] = f"hush_token={dash.token}; Path=/; HttpOnly; SameSite=Strict"
                self._send(200, f.read_bytes(), ctype, extra)

            def do_POST(self):
                if not self._authed():
                    return self._send(403, b"forbidden", "text/plain")
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except json.JSONDecodeError:
                    return self._json({"error": "bad json"}, 400)
                try:
                    out = dash.post(urlparse(self.path).path, body)
                except Exception as e:  # never kill the server thread
                    return self._json({"ok": False, "error": str(e)}, 500)
                if out is None:
                    return self._send(404, b"not found", "text/plain")
                self._json(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
