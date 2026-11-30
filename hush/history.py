"""Local history + stats in SQLite (~/.hush/history.db)."""

from __future__ import annotations

import datetime as dt
import sqlite3
import threading
import time
from pathlib import Path

from .config import HOME


class History:
    def __init__(self, path: Path = HOME / "history.db"):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    app TEXT, mode TEXT, raw TEXT, final TEXT,
                    seconds REAL, words INTEGER, latency_ms INTEGER, error TEXT
                )"""
            )
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created REAL NOT NULL, updated REAL NOT NULL, text TEXT NOT NULL
                )"""
            )
            self._db.commit()

    # ------------------------------------------------------------------ notes
    def notes(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute("SELECT * FROM notes ORDER BY updated DESC")]

    def save_note(self, text: str, note_id: int | None = None) -> dict:
        now = time.time()
        with self._lock:
            if note_id:
                self._db.execute("UPDATE notes SET text=?, updated=? WHERE id=?", (text, now, note_id))
            else:
                note_id = self._db.execute(
                    "INSERT INTO notes (created, updated, text) VALUES (?,?,?)", (now, now, text)
                ).lastrowid
            self._db.commit()
            return dict(self._db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone())

    def delete_note(self, note_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM notes WHERE id=?", (note_id,))
            self._db.commit()

    def prune(self, days: int) -> int:
        """Delete history older than `days` (0 keeps everything)."""
        if days <= 0:
            return 0
        with self._lock:
            n = self._db.execute("DELETE FROM entries WHERE ts < ?", (time.time() - days * 86400,)).rowcount
            self._db.commit()
            return n

    def add(self, *, app: str, mode: str, raw: str, final: str, seconds: float,
            latency_ms: int, error: str = "", ts: float | None = None) -> int:
        words = len(final.split()) if final else 0
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO entries (ts, app, mode, raw, final, seconds, words, latency_ms, error)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (ts or time.time(), app, mode, raw, final, seconds, words, latency_ms, error),
            )
            self._db.commit()
            return cur.lastrowid

    def list(self, q: str = "", limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM entries"
        args: list = []
        if q:
            sql += " WHERE final LIKE ? OR raw LIKE ? OR app LIKE ?"
            args = [f"%{q}%"] * 3
        sql += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args)]

    def last(self) -> dict | None:
        rows = self.list(limit=1)
        return rows[0] if rows else None

    def delete(self, entry_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
            self._db.commit()

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM entries")
            self._db.commit()

    def stats(self, today: dt.date | None = None) -> dict:
        with self._lock:
            row = self._db.execute(
                "SELECT COALESCE(SUM(words),0) w, COALESCE(SUM(seconds),0) s, COUNT(*) n,"
                " COALESCE(AVG(latency_ms),0) lat FROM entries WHERE error='' OR error IS NULL"
            ).fetchone()
            days = {
                dt.date.fromtimestamp(r[0])
                for r in self._db.execute("SELECT ts FROM entries WHERE words > 0")
            }
        words, secs = int(row["w"]), float(row["s"])
        wpm = round(words / secs * 60) if secs > 5 else 0
        # streak = consecutive days (ending today or yesterday) with dictation
        today = today or dt.date.today()
        day = today if today in days else today - dt.timedelta(days=1)
        streak = 0
        while day in days:
            streak += 1
            day -= dt.timedelta(days=1)
        return {
            "words": words,
            "sessions": int(row["n"]),
            "wpm": wpm,
            "minutes_saved": round(max(0, words / 40 - secs / 60)),  # vs ~40 wpm typing
            "avg_latency_ms": int(row["lat"]),
            "streak_days": streak,
        }
