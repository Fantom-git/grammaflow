<div align="center">

<img src="assets/logo.png" alt="GrammaFlow" width="96" height="96" />

# GrammaFlow

**Write clearly, everywhere.**

A quiet, system-wide AI grammar and rewriting assistant for Windows 10 and 11.<br />
Works natively inside Word, Chrome, Edge, Outlook, Slack, Notion, Discord, and Notepad — with no browser extensions.

<p>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0071EC?style=flat-square&labelColor=1C1C1E" alt="Windows 10 and 11" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-3A3A3C?style=flat-square&labelColor=1C1C1E" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Release-v1.7.0-0071EC?style=flat-square&labelColor=1C1C1E" alt="Release v1.7.0" />
  <img src="https://img.shields.io/badge/License-MIT-30D158?style=flat-square&labelColor=1C1C1E" alt="MIT License" />
</p>

<p>
  <a href="#preview">Preview</a> &nbsp;&middot;&nbsp;
  <a href="#how-it-works">How It Works</a> &nbsp;&middot;&nbsp;
  <a href="#highlights">Highlights</a> &nbsp;&middot;&nbsp;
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
      Reads and updates active text fields directly through Windows UI Automation (<code>IUIAutomation</code>) across desktop apps and browsers.
    </td>
    <td width="33%" valign="top">
      <strong>Calm, keyboard-first UX.</strong><br /><br />
      Smart sentence-aware debounce, quiet writing modes, inline diff popovers, and instant one-hotkey Undo (<kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Z</kbd>).
    </td>
    <td width="33%" valign="top">
      <strong>Your AI. Your data.</strong><br /><br />
      Start free with LanguageTool, go 100% offline with Ollama, or connect Gemini, DeepSeek, Groq, OpenRouter, OpenCode Go, or any OpenAI-compatible API.
    </td>
  </tr>
</table>

---

## Preview

<div align="center">
  <img src="assets/floating-card.png" alt="GrammaFlow Floating Suggestion Card" width="660" /><br />
  <sub>Non-focus-stealing suggestion popover with inline word diff, tone switcher, refinement chips, and quick mute controls.</sub>
</div>

<br />

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/dashboard-playground.png" alt="GrammaFlow Playground" width="100%" /><br />
      <sub><strong>Playground</strong> — Unified input and result cards with live word count, diff toggle, and one-tap refinements.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/dashboard-provider.png" alt="GrammaFlow AI Provider Settings" width="100%" /><br />
      <sub><strong>AI Provider</strong> — Configure backends, custom headers, endpoints, and auto-detect available models.</sub>
    </td>
  </tr>
</table>

---

## How It Works

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>1 &middot; Write normally</strong><br /><br />
      Type in Word, Outlook, Chrome, Slack, Notion, or Notepad. GrammaFlow stays out of your way until you need it.
    </td>
    <td width="33%" valign="top">
      <strong>2 &middot; Pause for a beat</strong><br /><br />
      Smart debounce checks quickly after a sentence ends (~650 ms), waits longer mid-sentence, and skips URLs, emails, and raw numbers.
    </td>
    <td width="33%" valign="top">
      <strong>3 &middot; Accept or undo</strong><br /><br />
      Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Enter</kbd> to replace safely — verifying the target text first — or <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Z</kbd> to revert instantly.
    </td>
  </tr>
</table>

---

## Highlights

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Per-App Auto Mode</strong><br />
      Assign a default writing mode per Windows process (for example, <code>OUTLOOK.EXE → formal</code> and <code>Slack.exe → concise</code>), with a live rule badge on the popup card.
    </td>
    <td width="50%" valign="top">
      <strong>Custom Rewrite Presets</strong><br />
      Create, toggle, and reset your own one-tap Refine chips across both the Playground and floating card — including starter templates like <code>EN→TH</code>, <code>Polite Reply</code>, and <code>Commit Msg</code>.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Fallback Chain &amp; Auto-Retry</strong><br />
      Retries transient errors (<code>408</code>, <code>429</code>, <code>5xx</code>, timeouts) with exponential backoff and <code>Retry-After</code>, then automatically fails over to your next configured provider.
    </td>
    <td width="50%" valign="top">
      <strong>Persistent SQLite History</strong><br />
      Local WAL-backed history (<code>history.db</code>) with instant search, mode filtering, inline diff preview, glossary promotion, retention pruning, and JSON/CSV export.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Numerical &amp; Dosage Safety Guard</strong><br />
      Flags a clear warning whenever a rewrite changes a number, unit, or dose (such as <code>0.05 mg → 0.5 mg</code>), paired with your personal Protected Glossary.
    </td>
    <td width="50%" valign="top">
      <strong>Quiet Writing Mode &amp; Quick Mute</strong><br />
      Choose <strong>Silent</strong>, <strong>Balanced</strong> <em>(default — no "Looks good" noise)</em>, or <strong>Verbose</strong>. Mute any app for 1 hour or snooze 30 minutes right from the card.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Universal Model Discovery</strong><br />
      Click <strong>Detect Models</strong> to fetch chat models from Ollama, Gemini, OpenCode Go, or any OpenAI-compatible <code>/models</code> endpoint — filtering out non-chat models automatically.
    </td>
    <td width="50%" valign="top">
      <strong>Live Light &amp; Dark Appearance</strong><br />
      Switch between <strong>System</strong>, <strong>Light</strong>, and <strong>Dark</strong> with automatic OS theme sync, high-contrast semantic tokens, and crisp vector-style icons.
    </td>
  </tr>
</table>

### Writing Modes

| Mode | Best For |
| :--- | :--- |
| **Fix** | Minimal surgical grammar, spelling, and punctuation fixes. |
| **Formal** | Clear, polite, professional tone without altering meaning. |
| **Concise** | Tighter, sharper sentences with every key fact intact. |
| **Academic** | Publication-ready precision while preserving citations and values. |
| **TH → EN** | Natural English from Thai or mixed Thai-English writing. |

> **Built-in Refine chips:** `Shorter` &nbsp;&middot;&nbsp; `Warmer` &nbsp;&middot;&nbsp; `Plain` &nbsp;&middot;&nbsp; `Bullets` &nbsp;&mdash;&nbsp; plus your own custom presets in **Rules &amp; Presets**.

---

## AI Backends

Eight built-in backends — switch anytime without restarting.

| Provider | Default Model | Setup &amp; Highlights | Env Variable |
| :--- | :--- | :--- | :--- |
| **LanguageTool Free** | `auto` | Zero setup, no API key required. | — |
| **Local Ollama** | `qwen2.5:3b` | 100% offline &amp; free (<code>keep_alive: 30m</code>, <code>num_ctx: 1024</code>). | — |
| **Google Gemini** | `gemini-3.5-flash-lite` | Free tier via Google AI Studio. | `GEMINI_API_KEY` |
| **DeepSeek** | `deepseek-chat` | Fast, high limits, low cost. | `DEEPSEEK_API_KEY` |
| **Groq Cloud** | `llama-3.3-70b-versatile` | Free tier, ultra-low latency. | `GROQ_API_KEY` |
| **OpenRouter** | `llama-3.3-70b-instruct:free` | Access free and hosted models. | `OPENROUTER_API_KEY` |
| **OpenCode Go** | `deepseek-v4.1-flash` | Auto-sends <code>x-opencode-session</code> and <code>User-Agent</code>. | `OPENCODE_API_KEY` |
| **Custom OpenAI API** | *(configurable)* | Auto-resolves <code>/v1/chat/completions</code>, JSON headers &amp; <strong>Detect Models</strong>. | `OPENAI_API_KEY` |

<details>
<summary><strong>Custom Endpoint Recipes</strong> (OpenCode Go, Ollama, LM Studio, vLLM)</summary>

<br />

Paste either a base URL or a full endpoint URL — GrammaFlow validates HTTP(S), preserves provider prefixes, and resolves <code>/v1/chat/completions</code> automatically.

| Service | Example Endpoint URL | Notes |
| :--- | :--- | :--- |
| **OpenCode Go** | `https://opencode.ai/inference/go/openai/v1/` | Auto-attaches `x-opencode-session` and `User-Agent`; pick `deepseek-v4.1-flash` or `hy4-flash` via **Detect Models**. |
| **Local Ollama** | `http://localhost:11434/api/chat` | Use the **Ollama** provider for tuned `keep_alive` and `num_ctx`. |
| **LM Studio** | `http://localhost:1234/v1` | Click **Detect Models** after starting the local server. |
| **vLLM / Proxy** | `https://your-host.example/openai/v1` | Add tenant or routing headers via **Custom Headers** as JSON (for example, `{"X-Workspace": "team-a"}`). |

</details>

---

## Quick Start

**Requirements:** Windows 10 or 11 &middot; Python 3.10+ *(not required for standalone `.exe`)* &middot; No admin rights needed.

### Option 1 — One-Click Installer

```powershell
git clone https://github.com/Fantom-git/grammaflow.git
cd grammaflow
```

Double-click **`install.bat`**. It creates an isolated `.venv`, installs `requests` and `Pillow`, generates `grammaflow.ico`, runs a self-test, and adds **Desktop** and **Start Menu** shortcuts.

Launch **GrammaFlow** from your shortcut (or `start_grammaflow.vbs`). Run **`uninstall.bat`** anytime to remove shortcuts and startup entries.

### Option 2 — Standalone Portable `.exe`

1. Double-click **`build_exe.bat`**.
2. Share **`dist\GrammaFlow.exe`** directly (or upload to GitHub Releases) — zero Python setup on target PCs.

---

## Shortcuts

| Shortcut | Action |
| :--- | :--- |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>G</kbd> | Check selected text or active paragraph |
| <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Enter</kbd> | Accept and replace suggestion |
| <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Z</kbd> | Undo last replacement |
| <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>G</kbd> | Instant quick-fix in place |
| <kbd>Esc</kbd> | Dismiss floating card or pill |

---

## Privacy

- **Zero password access** — Never reads password fields.
- **Safe defaults** — Auto-excludes terminals, VS Code, remote desktop, and password managers.
- **Encrypted keys at rest** — API keys in `%APPDATA%\GrammaFlow\config.json` are protected with current-user **Windows DPAPI** (`CryptProtectData`).
- **Local-only history** — Saved in `%APPDATA%\GrammaFlow\history.db` (SQLite WAL); disable saving, export, or clear everything anytime from **History**.
- **Hardened custom requests** — Validates HTTP(S) URLs, rejects embedded credentials and reserved/CRLF headers, and disables credential-forwarding redirects.
- **Diagnostics** — Local logs only at `%APPDATA%\GrammaFlow\grammaflow.log`.

<details>
<summary><strong>Project Structure &amp; Development</strong></summary>

<br />

```text
grammaflow/
├── app.py                  # Main controller, UI queue, Undo/Snooze/Mute & theme sync
├── ai_engine.py            # Multi-provider AI engine, retry/fallback & model discovery
├── config.py               # %APPDATA%\GrammaFlow\config.json + per-app rules & presets
├── security.py             # Windows DPAPI secret encryption (zero external deps)
├── history_store.py        # Persistent SQLite WAL history, search & JSON/CSV export
├── uia_watcher.py          # Windows UI Automation reader & safe transactional replacer
├── win32_bridge.py         # Global hotkeys, hooks, multi-monitor, clipboard & System Tray
├── text_utils.py           # Smart sentence-aware debounce, Thai support & number guard
├── ui/                     # Modular Apple HIG-inspired UI package
│   ├── theme.py            # Light/Dark semantic tokens, contrast math & Pillow helpers
│   ├── widgets.py          # Anti-aliased cards, buttons, switches & scrollable frames
│   ├── floating.py         # Non-activating FloatingPill & FloatingCard
│   ├── dashboard.py        # 5-page sidebar Dashboard & unified Playground
│   ├── settings_pages.py   # AI Provider, Rules & Presets, and Behavior pages
│   └── history_page.py     # Searchable persistent History view & export
├── make_icon.py            # Single source of truth for logo, .ico & tray variants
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

[Changelog (v1.7.0)](CHANGELOG.md) &nbsp;&middot;&nbsp; [Contributing](CONTRIBUTING.md) &nbsp;&middot;&nbsp; [MIT License](LICENSE)

</div>
