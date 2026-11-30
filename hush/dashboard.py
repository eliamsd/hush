"""Local dashboard at http://127.0.0.1:<port>/ — stats, history, dictionary,
snippets, styles and settings. Only listens on localhost and every request
needs a per-session token, so other websites can't poke it."""

from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlparse

from .config import Config
from .history import History

EDITABLE = {
    "transcription_provider", "cleanup_provider", "api_keys", "models", "ollama_url", "language",
    "hotkeys", "double_tap_ms", "smart_formatting", "whisper_mode", "voice_enter",
    "restore_clipboard", "show_overlay", "sounds", "dictionary", "snippets", "styles", "style_apps",
}


class Dashboard:
    def __init__(self, cfg: Config, history: History, on_change=lambda: None):
        self.cfg, self.history, self.on_change = cfg, history, on_change
        self.token = secrets.token_urlsafe(16)
        self.port = cfg["dashboard_port"]
        self.server: ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def start(self) -> None:
        dash = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # quiet
                pass

            def _ok_host(self) -> bool:
                host = (self.headers.get("Host") or "").split(":")[0]
                return host in ("127.0.0.1", "localhost")

            def _authed(self) -> bool:
                q = parse_qs(urlparse(self.path).query)
                tok = self.headers.get("X-Hush-Token") or (q.get("t") or [""])[0]
                return self._ok_host() and secrets.compare_digest(tok, dash.token)

            def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Options", "DENY")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, obj, code: int = 200) -> None:
                self._send(code, json.dumps(obj).encode())

            def do_GET(self):
                if not self._authed():
                    return self._send(403, b"forbidden", "text/plain")
                path = urlparse(self.path).path
                if path == "/":
                    html = resources.files("hush").joinpath("dashboard.html").read_text("utf-8")
                    return self._send(200, html.encode(), "text/html; charset=utf-8")
                if path == "/api/state":
                    q = parse_qs(urlparse(self.path).query).get("q", [""])[0]
                    return self._json({
                        "config": dash.cfg.public(),
                        "stats": dash.history.stats(),
                        "history": dash.history.list(q=q),
                    })
                self._send(404, b"not found", "text/plain")

            def do_POST(self):
                if not self._authed():
                    return self._send(403, b"forbidden", "text/plain")
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except json.JSONDecodeError:
                    return self._json({"error": "bad json"}, 400)
                path = urlparse(self.path).path
                if path == "/api/config":
                    patch = {k: v for k, v in body.items() if k in EDITABLE}
                    if "api_keys" in patch:  # masked values mean "unchanged"
                        patch["api_keys"] = {
                            k: v for k, v in patch["api_keys"].items() if not str(v).startswith("•")
                        }
                    dash.cfg.update(patch)
                    dash.on_change()
                    return self._json({"ok": True, "config": dash.cfg.public()})
                if path == "/api/history/delete":
                    dash.history.delete(int(body.get("id", 0)))
                    return self._json({"ok": True})
                if path == "/api/history/clear":
                    dash.history.clear()
                    return self._json({"ok": True})
                self._send(404, b"not found", "text/plain")

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
