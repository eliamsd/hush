import datetime as dt
import json
import urllib.request

import numpy as np
import pytest

from hush import audio, text
from hush.config import Config
from hush.engine import build_command_text, build_final_text
from hush.history import History
from hush.hotkeys import HotkeyMachine, combo_held


@pytest.fixture
def cfg(tmp_path):
    c = Config(tmp_path / "config.json")
    c.update({"cleanup_provider": "none"})
    return c


# ------------------------------------------------------------------ text
def test_snippet_whole_and_inline():
    sn = {"my calendly": "https://cal.com/eliam", "my email": "eliam@example.com"}
    assert text.match_whole_snippet("My calendly.", sn) == "https://cal.com/eliam"
    assert text.match_whole_snippet("my calendly please", sn) is None
    assert text.expand_snippets("Send it to my email, thanks", sn) == "Send it to eliam@example.com, thanks"


def test_replacements_word_boundaries():
    reps = {"nebula labs": "Nebbia Labs", "supa base": "Supabase"}
    out = text.apply_replacements("I run Nebula Labs on supa base.", reps)
    assert out == "I run Nebbia Labs on Supabase."
    assert text.apply_replacements("nebulalabs", reps) == "nebulalabs"


def test_style_picker():
    styles = {"personal": "very_casual", "work": "formal", "email": "formal", "other": "casual"}
    apps = {"personal": ["messages", "discord"], "work": ["slack"], "email": ["gmail", "mail"]}
    assert text.pick_style("Discord", "", styles, apps) == ("personal", "very_casual")
    assert text.pick_style("chrome", "Inbox - Gmail", styles, apps) == ("email", "formal")
    assert text.pick_style("Code", "", styles, apps) == ("other", "casual")


def test_voice_enter():
    assert text.split_voice_enter("see you soon, press enter") == ("see you soon", True)
    assert text.split_voice_enter("hit enter to submit the form") == ("hit enter to submit the form", False)


def test_basic_cleanup():
    assert text.basic_cleanup("um so uh the the plan is good") == "So the plan is good"
    assert text.basic_cleanup("first line new line second") == "First line\nsecond"


# ---------------------------------------------------------------- engine
def test_final_text_without_llm(cfg):
    cfg.update({"dictionary": {"replacements": {"nebula": "Nebbia"}}, "snippets": {"sig": "— Eliam"}})
    out, enter = build_final_text(cfg, "um ship nebula today sig press enter", "Slack", "")
    assert out == "Ship Nebbia today — Eliam"
    assert enter is True


def test_final_text_whole_snippet_skips_llm(cfg):
    cfg.update({"cleanup_provider": "groq", "snippets": {"my link": "https://x.y"}})
    boom = lambda *a: (_ for _ in ()).throw(AssertionError("LLM should not run"))
    assert build_final_text(cfg, "My link.", "Messages", "", chat=boom) == ("https://x.y", False)


def test_final_text_with_llm_uses_style(cfg):
    cfg.update({"cleanup_provider": "groq"})
    seen = {}

    def fake_chat(c, system, user):
        seen["system"], seen["user"] = system, user
        return '"Let\'s meet at 3."'

    out, _ = build_final_text(cfg, "lets meet at 2 actually no 3", "Slack", "", chat=fake_chat)
    assert out == "Let's meet at 3."
    assert "Polished and professional" in seen["system"]


def test_llm_failure_falls_back(cfg):
    cfg.update({"cleanup_provider": "groq"})

    def broken(*a):
        raise RuntimeError("network down")

    out, _ = build_final_text(cfg, "uh hello there", "", "", chat=broken)
    assert out == "Hello there"


def test_command_mode(cfg):
    fake = lambda c, s, u: "```\nHOLA\n```" if "make it spanish" in u and "hello" in u else "?"
    assert build_command_text(cfg, "make it spanish", "hello", chat=fake) == "HOLA"


# --------------------------------------------------------------- hotkeys
class Rec:
    def __init__(self):
        self.events = []

    def machine(self, **kw):
        return HotkeyMachine(
            dictate="ctrl_r", command_modifier="shift", cancel="esc",
            on_start=lambda m: self.events.append(("start", m)),
            on_stop=lambda: self.events.append(("stop",)),
            on_cancel=lambda r: self.events.append(("cancel", r)),
            on_mode=lambda m: self.events.append(("mode", m)),
            **kw,
        )


def test_hold_to_talk():
    r = Rec(); m = r.machine()
    m.press("ctrl_r", 0); m.release("ctrl_r", 1.0)
    assert r.events == [("start", "dictate"), ("stop",)]


def test_double_tap_hands_free():
    r = Rec(); m = r.machine()
    m.press("ctrl_r", 0); m.release("ctrl_r", 0.1)        # quick tap
    m.press("ctrl_r", 0.25); m.release("ctrl_r", 0.3)     # second tap -> hands-free
    assert m.state == m.HANDS_FREE
    m.press("ctrl_r", 5.0)                                # tap again to finish
    assert r.events == [("start", "dictate"), ("cancel", "tap"), ("start", "dictate"), ("stop",)]


def test_command_mode_switch_and_cancel():
    r = Rec(); m = r.machine()
    m.press("ctrl_r", 0); m.press("shift_l", 0.2)
    assert ("mode", "command") in r.events
    m.press("esc", 0.5)
    assert r.events[-1] == ("cancel", "esc")
    assert m.state == m.IDLE


def test_combo_aliases():
    assert combo_held("ctrl+shift", {"ctrl_l", "shift_r"})
    assert not combo_held("alt_r", {"alt_l"})


# --------------------------------------------------------------- history
def test_history_stats(tmp_path):
    h = History(tmp_path / "h.db")
    today = dt.datetime(2026, 11, 30, 12)
    for d in range(3):
        h.add(app="Slack", mode="dictate", raw="x", final="one two three four five", seconds=2,
              latency_ms=400, ts=(today - dt.timedelta(days=d)).timestamp())
    s = h.stats(today=today.date())
    assert s["words"] == 15 and s["streak_days"] == 3 and s["sessions"] == 3
    assert h.list(q="three")[0]["app"] == "Slack"


# ----------------------------------------------------------------- audio
def test_wav_and_boost():
    a = np.sin(np.linspace(0, 100, 16000)).astype(np.float32) * 0.05
    assert not audio.is_silent(a)
    b = audio.boost_quiet(a)
    assert np.max(np.abs(b)) > 0.8
    wav = audio.to_wav(b)
    assert wav[:4] == b"RIFF" and len(wav) > 32000


# ------------------------------------------------------------- dashboard
def test_dashboard_auth_and_config(cfg, tmp_path):
    from hush.dashboard import Dashboard

    cfg.update({"dashboard_port": 57991, "api_keys": {"groq": "gsk_secret1234"}})
    d = Dashboard(cfg, History(tmp_path / "h.db"))
    d.start()
    try:
        base = f"http://127.0.0.1:{d.port}"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/api/state")
        req = urllib.request.Request(base + "/api/state", headers={"X-Hush-Token": d.token})
        state = json.load(urllib.request.urlopen(req))
        assert state["config"]["api_keys"]["groq"].endswith("1234")
        assert "secret" not in json.dumps(state)
        # masked key posted back must not overwrite the real one
        body = json.dumps({"api_keys": {"groq": state["config"]["api_keys"]["groq"]}, "sounds": False}).encode()
        req = urllib.request.Request(base + "/api/config", data=body,
                                     headers={"X-Hush-Token": d.token, "Content-Type": "application/json"})
        urllib.request.urlopen(req)
        assert cfg.api_key("groq") == "gsk_secret1234" and cfg["sounds"] is False
        html = urllib.request.urlopen(d.url).read().decode()
        assert "<title>Hush</title>" in html
    finally:
        d.stop()


def test_notes_and_retention(tmp_path):
    import time as _t

    h = History(tmp_path / "h.db")
    n = h.save_note("first")
    h.save_note("first, edited", n["id"])
    assert [x["text"] for x in h.notes()] == ["first, edited"]
    h.delete_note(n["id"])
    assert h.notes() == []
    h.add(app="a", mode="dictate", raw="old", final="old", seconds=1, latency_ms=1, ts=_t.time() - 40 * 86400)
    h.add(app="a", mode="dictate", raw="new", final="new", seconds=1, latency_ms=1)
    assert h.prune(30) == 1 and [e["final"] for e in h.list()] == ["new"]
