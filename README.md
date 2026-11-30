# hush

**Hold a key, talk, and polished text appears wherever your cursor is.**

hush is an open-source, cross-platform voice dictation app in the spirit of Wispr Flow. It works in every app: Slack, Gmail, Cursor, Notion, iMessage, your terminal. It's free, runs on your own API keys (or fully offline), and has no word limits.

![Hush home](docs/home.png)

```
you say:  "um so lets meet at 2, actually no, 3, and uh bring the deck press enter"
it types: "Let's meet at 3 and bring the deck."   ⏎
```

## Features

| | |
|---|---|
| **Works everywhere** | Pastes into whatever app is focused on macOS, Windows and Linux (X11). |
| **Smart formatting** | Removes filler words, applies self-corrections ("2, actually 3" → "3"), fixes grammar and punctuation, and turns spoken lists into real lists. |
| **Command mode** | Select text, hold the hotkey + Shift and say "make this more professional", "translate to Spanish", "turn into bullet points". It replaces the selection. With nothing selected it writes what you ask for. |
| **Hands-free mode** | Double-tap the hotkey to keep listening without holding anything. Tap again to finish. |
| **Personal dictionary** | Teach it names and jargon, plus "heard as → write as" replacements. |
| **Snippets** | Say "my calendly link" and get the full URL. Works alone or mid-sentence. |
| **Styles per app** | Formal in email, casual in Slack, all-lowercase texting in iMessage/Discord. Fully configurable. |
| **Whisper mode** | Boosts quiet speech so you can dictate softly in a library or open office. |
| **"Press enter"** | End with "press enter" to send the message. |
| **100+ languages** | Auto-detect or pin a language. |
| **Desktop app** | A native window with Home (history and stats), Notes, Dictionary, Snippets, Style and Settings, plus a first-run setup that checks your mic and key. |
| **Notes** | Dictate into a scratchpad instead of the focused app. Autosaves. |
| **History & stats** | Searchable history, words dictated, WPM, time saved and streak. Export to JSON, auto-delete after a set time. Stored locally in SQLite. |
| **Paste last** | Missed the text box? `Ctrl+Alt+V` (`Cmd+Option+V` on Mac) pastes your last dictation again. |
| **Your choice of AI** | Groq (default, fastest), OpenAI, Anthropic, Ollama, or local Whisper with no internet at all. |
| **Private by default** | No account, no telemetry. Audio only goes to the provider you pick, or nowhere in local mode. |

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/eliamsd/hush.git
cd hush
pip install -e .            # add [local] for offline Whisper: pip install -e ".[local]"
hush setup                 # pick providers and paste your API key
hush                       # start it
```

The quickest setup is a free [Groq API key](https://console.groq.com/keys). It handles both transcription (Whisper Large v3 Turbo) and formatting (Llama 3.3 70B), and a full day of dictation costs a few cents at most.

The first time it starts, the Hush window opens and walks you through picking a microphone, adding a key and trying your shortcut. Open it again any time with `hush app`, the tray icon, or the shortcut below.

| | |
|---|---|
| ![Style](docs/style.png) | ![Settings](docs/settings.png) |

Check that everything works with:

```bash
hush doctor    # tests your mic and runs a real transcription
```

### macOS permissions

The first time you run it, give your terminal (or the Python app) these permissions in **System Settings → Privacy & Security**:

- **Microphone**, to hear you
- **Accessibility**, to paste into other apps
- **Input Monitoring**, to detect the hotkey

### Linux

Install `xdotool` and `xclip` (or `xsel`). Wayland isn't supported yet.

## Usage

| Action | macOS | Windows / Linux |
|---|---|---|
| Dictate | hold **Right Option** | hold **Right Ctrl** |
| Hands-free | double-tap it, tap again to stop | same |
| Command mode | hold it + **Shift** | same |
| Cancel | **Esc** | **Esc** |
| Paste last | `Cmd+Option+V` | `Ctrl+Alt+V` |
| Open the app | `Cmd+Option+U` | `Ctrl+Alt+U` or the tray icon |
| Settings (in the app) | `Cmd+,` | `Ctrl+,` |

Everything is configurable in the app's Settings or in `~/.hush/config.json`.

## How it works

```
hotkey ──► mic (16 kHz) ──► whisper mode boost ──► Whisper (Groq / OpenAI / local)
                                                       │
                     dictionary hint ──────────────────┘
                                                       ▼
          snippets ◄── replacements ◄── LLM cleanup (style for the focused app)
              │
              ▼
   clipboard paste into the focused app ──► clipboard restored ──► history
```

| File | What it does |
|---|---|
| `hush/hotkeys.py` | Hold, double-tap and command-mode gesture state machine |
| `hush/audio.py` | Mic capture, quiet-speech boost, WAV encoding, chimes |
| `hush/providers.py` | Groq, OpenAI, Anthropic, Ollama and local Whisper over plain HTTPS |
| `hush/text.py` | Prompts, dictionary, snippets, styles, voice commands |
| `hush/engine.py` | The pipeline |
| `hush/system.py` | Focused-app detection, paste, selection capture per OS |
| `hush/overlay.py` | Floating waveform pill |
| `hush/dashboard.py` | Local API behind the app window, localhost only and token-protected |
| `hush/window.py` | Native app window (pywebview: WebKit on macOS, WebView2 on Windows) |
| `hush/ui/` | The app interface: plain HTML, CSS and JS, fonts and icons bundled for offline use |

## Development

```bash
pip install -e ".[dev]"
pytest
```

## Roadmap

- [ ] Streaming transcription while you talk
- [ ] Auto-learn dictionary words from your corrections
- [ ] Packaged `.app` / `.exe` builds
- [ ] Wayland support

PRs welcome.

## Credits

Instrument Sans and DM Mono under the SIL Open Font License. Icons from [Lucide](https://lucide.dev) (ISC).

## License

MIT © Eliam Udani

*Not affiliated with Wispr. "Wispr Flow" is a trademark of its owner.*
