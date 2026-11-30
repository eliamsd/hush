"""The hush app window: a native window (WebKit on macOS, WebView2 on Windows)
around the local UI. Runs in its own process because the dictation overlay
owns the main thread of the background process."""

from __future__ import annotations

import subprocess
import sys
import webbrowser

_proc: subprocess.Popen | None = None


def open_window(url: str) -> None:
    """Open (or re-focus) the app window. Falls back to the browser."""
    global _proc
    try:
        import webview  # noqa: F401  (pywebview)
    except ImportError:
        webbrowser.open(url)
        return
    if _proc is not None and _proc.poll() is None:
        return  # already open
    _proc = subprocess.Popen([sys.executable, "-m", "hush.window", url])


def _main(url: str) -> None:
    import webview

    webview.create_window(
        "Hush", url, width=1120, height=740, min_size=(880, 600),
        background_color="#0a0d14", text_select=True,
    )
    webview.start(private_mode=False)


if __name__ == "__main__":
    _main(sys.argv[1])
