<div align="center">

<img src="assets/logo.png" alt="GrammaFlow" width="96" height="96" />

# GrammaFlow

**Write clearly, everywhere.**

A quiet, system-wide AI grammar and rewriting assistant for Windows 10 and 11.<br />
Works natively in Word, Chrome, Edge, Outlook, Slack, Notion, Discord, and Notepad — with no browser extensions.

<p>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0071EC?style=flat-square&labelColor=1C1C1E" alt="Windows 10 and 11" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-3A3A3C?style=flat-square&labelColor=1C1C1E" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Release-v1.6.0-0071EC?style=flat-square&labelColor=1C1C1E" alt="Release v1.6.0" />
  <img src="https://img.shields.io/badge/License-MIT-30D158?style=flat-square&labelColor=1C1C1E" alt="MIT License" />
</p>

<p>
  <a href="#preview">Preview</a> &nbsp;&middot;&nbsp;
  <a href="#features">Features</a> &nbsp;&middot;&nbsp;
  <a href="#ai-backends">AI Backends</a> &nbsp;&middot;&nbsp;
  <a href="#quick-start">Quick Start</a> &nbsp;&middot;&nbsp;
  <a href="#shortcuts">Shortcuts</a> &nbsp;&middot;&nbsp;
  <a href="#privacy">Privacy</a>
</p>

</div>

---

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>System-wide. Zero extensions.</strong><br /><br />
      Reads and updates your active text box through Windows UI Automation (<code>IUIAutomation</code>) across desktop apps and browsers.
    </td>
    <td width="33%" valign="top">
      <strong>Calm, keyboard-first UX.</strong><br /><br />
      Smart sentence-aware debounce, quiet writing modes, inline diff cards, and instant one-hotkey Undo (<code>Ctrl+Alt+Z</code>).
    </td>
    <td width="33%" valign="top">
      <strong>Your AI. Your data.</strong><br /><br />
      Start free with LanguageTool, run 100% offline with Ollama, or connect Gemini, DeepSeek, Groq, OpenRouter, OpenCode Go, or any OpenAI-compatible server.
    </td>
  </tr>
</table>

---

## Preview

<div align="center">
  <img src="assets/floating-card.png" alt="GrammaFlow Floating Suggestion Card" width="660" /><br />
  <sub>Non-focus-stealing suggestion card with inline word diff, tone switcher, refinement chips, and quick mute controls.</sub>
</div>

<br />

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/dashboard-playground.png" alt="GrammaFlow Playground" width="100%" /><br />
      <sub><strong>Playground</strong> — Test prompts, inspect diffs, and copy clean text.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/dashboard-provider.png" alt="GrammaFlow AI Provider Settings" width="100%" /><br />
      <sub><strong>AI Provider</strong> — Configure endpoints, headers, and auto-detect models.</sub>
    </td>
  </tr>
</table>

---

## Features

- **Smart Sentence-Aware Debounce** — Checks quickly (~650 ms) after `.` `?` `!`, waits longer mid-sentence, and automatically skips URLs, emails, and raw numbers.
- **Quiet Writing Mode** — Choose **Silent**, **Balanced** *(default — no "Looks good" noise, 450 ms delayed spinner)*, or **Verbose**.
- **Safe Transactional Replace + Undo** — Confirms the target text has not changed before writing, protects long paragraphs (>1,200 chars) from truncation, and restores the original text with `Ctrl+Alt+Z`.
- **Numerical & Dosage Safety Guard** — Flags a clear warning if a rewrite alters any number, unit, or dose (for example, `0.05 mg → 0.5 mg`).
- **Protected Glossary & Dismiss Memory** — Preserves exact spelling and casing for your saved terms (e.g., `HbA1c`, `SGLT2i`) and stops re-checking dismissed sentences.
- **Universal Model Discovery** — Click **Detect Models** to fetch available chat models from Ollama, Gemini, OpenCode Go, or any OpenAI-compatible `/models` endpoint.
- **OS-Aware Light & Dark Appearance** — Follows Windows theme preference automatically with high-contrast Apple semantic tokens and crisp vector-style icons.
- **Session History & Clipboard Check** — Review and copy past corrections from **History**, or check read-only text (such as PDFs) from the System Tray.

### Writing Modes & Refinements

| Mode | Purpose |
| :--- | :--- |
| **Fix** | Minimal surgical grammar, spelling, and punctuation fixes. |
| **Formal** | Clear, polite, professional tone without changing meaning. |
| **Concise** | Tighter, sharper sentences with all key facts intact. |
| **Academic** | Publication-ready precision while preserving citations and values. |
| **TH → EN** | Natural English from Thai or mixed Thai-English input. |

> **One-tap Refine chips** right inside the floating card: `Shorter` &nbsp;&middot;&nbsp; `Warmer` &nbsp;&middot;&nbsp; `Plain` &nbsp;&middot;&nbsp; `Bullets`

---

## AI Backends

Eight built-in backends — switch anytime without restarting.

| Provider | Default Model | Setup & Notes | Env Variable |
| :--- | :--- | :--- | :--- |
| **LanguageTool Free** | `auto` | Zero setup, no API key required. | — |
| **Local Ollama** | `qwen2.5:3b` | 100% offline & free (`keep_alive: 30m`, `num_ctx: 1024`). | — |
| **Google Gemini** | `gemini-3.5-flash-lite` | Free tier via AI Studio. | `GEMINI_API_KEY` |
| **DeepSeek** | `deepseek-chat` | Fast, high limits, low cost. | `DEEPSEEK_API_KEY` |
| **Groq Cloud** | `llama-3.3-70b-versatile` | Free tier, ultra-low latency. | `GROQ_API_KEY` |
| **OpenRouter** | `llama-3.3-70b-instruct:free` | Access free and hosted models. | `OPENROUTER_API_KEY` |
| **OpenCode Go** | `deepseek-v4.1-flash` | Auto-sends `x-opencode-session` and `User-Agent`. | `OPENCODE_API_KEY` |
| **Custom OpenAI API** | *(configurable)* | Auto-resolves `/v1/chat/completions`, supports JSON headers & **Detect Models**. | `OPENAI_API_KEY` |

---

## Quick Start

### Option 1 — One-Click Installer *(Windows 10/11, Python 3.10+)*

```powershell
git clone https://github.com/Fantom-git/grammaflow.git
cd grammaflow
```

Double-click **`install.bat`**. It creates an isolated `.venv`, installs `requests` and `Pillow`, generates `grammaflow.ico`, runs a self-test, and adds **Desktop** and **Start Menu** shortcuts.

Launch **GrammaFlow** from your shortcut (or `start_grammaflow.vbs`). Run **`uninstall.bat`** anytime to remove shortcuts and startup entries.

### Option 2 — Standalone Portable `.exe` *(No Python Required on Target PC)*

1. Double-click **`build_exe.bat`**.
2. Distribute **`dist\GrammaFlow.exe`** directly (or upload to GitHub Releases).

---

## Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Shift + G` | Check selected text or active paragraph |
| `Ctrl + Alt + Enter` | Accept and replace suggestion |
| `Ctrl + Alt + Z` | Undo last replacement |
| `Ctrl + Alt + G` | Instant quick-fix in place |
| `Esc` | Dismiss floating card or pill |

---

## Privacy

- Never reads password fields.
- Auto-excludes terminals, VS Code, remote desktop, and password managers by default.
- Stores settings and API keys locally in `%APPDATA%\GrammaFlow\config.json` — never inside the repository.
- Validates custom HTTP(S) endpoints, rejects embedded credentials and reserved/CRLF headers, and disables credential-forwarding redirects.
- Diagnostic logs live at `%APPDATA%\GrammaFlow\grammaflow.log`.

<details>
<summary><strong>Project Structure & Development</strong></summary>

<br />

```text
grammaflow/
├── app.py                  # Main controller, UI queue, Undo/Snooze/Mute state
├── ai_engine.py            # Multi-provider AI engine, URL resolution & model discovery
├── uia_watcher.py          # Windows UI Automation reader & safe transactional replacer
├── win32_bridge.py         # Global hotkeys, hooks, multi-monitor, clipboard & System Tray
├── text_utils.py           # Smart sentence-aware debounce, Thai support & number guard
├── ui.py                   # Apple HIG-inspired sidebar Dashboard, FloatingCard & Pill
├── make_icon.py            # Single source of truth for logo, .ico & tray variants
├── config.py               # %APPDATA%\GrammaFlow\config.json persistence
├── assets/                 # README logo & live UI screenshots
├── tests/                  # Automated unittest suite
├── install.bat             # One-click Windows installer
├── uninstall.bat           # Shortcut & startup remover
├── build_exe.bat           # PyInstaller standalone .exe builder
├── start_grammaflow.vbs    # Windowless launcher
└── .github/workflows/ci.yml
```

Run tests locally:

```powershell
python -m unittest discover -s tests -v
python app.py --self-test
```

</details>

---

<div align="center">

[Changelog (v1.6.0)](CHANGELOG.md) &nbsp;&middot;&nbsp; [Contributing](CONTRIBUTING.md) &nbsp;&middot;&nbsp; [MIT License](LICENSE)

</div>
