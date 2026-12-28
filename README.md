# GrammaFlow

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square)
![Version](https://img.shields.io/badge/release-v1.0.0-10B981?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)

**System-Wide Realtime AI Grammar & Writing Assistant for Windows** — an open-source, lightweight Grammar-checkup + RewriteBar alternative that works across **Microsoft Word, Chrome, Edge, Firefox, Outlook, Slack, Discord, Notion, Notepad**, and other Windows apps using Microsoft's native UI Automation API, powered by your choice of free-tier, low-cost, or 100% offline local AI.

---

## Features
- **Native Realtime Auto-Check (No Browser Extension Needed):** Reads the paragraph or text box you are actively editing via Windows UI Automation (`IUIAutomation`) and checks grammar automatically when you pause typing.
- **Smart Sentence-Aware Debounce:** Triggers quickly (~650 ms) after `.` `?` `!`, waits longer mid-sentence or after connectors (`and`, `because`), and automatically skips URLs, emails, and raw numbers to save API calls.
- **Quiet Writing Mode:** Choose **Silent**, **Balanced** *(default — no `"Looks good"` spam, 450 ms delayed spinner)*, or **Verbose**.
- **Safe Transactional Replace + Undo (`Ctrl+Alt+Z`):** Verifies the target text hasn't changed before replacing, protects very long paragraphs from truncation, and lets you undo the last replacement with one click or hotkey.
- **Keyboard-First Floating Card (Grammar-check + RewriteBar Style):**
  - Inline word-level diff **or** one-click **Clean text** view
  - 5 Tone & Domain Modes: **Fix**, **Formal**, **Concise**, **Academic**, and **TH→EN** (Thai / mixed Thai-English → natural English)
  - 1-Tap Refinement Chips: **Shorter**, **Warmer**, **Plain**, and **Bullets**
  - **Numerical & Dosage Safety Guard:** Flags a prominent warning if an AI rewrite ever alters a number, dose, or unit (e.g., `0.05 mg → 0.5 mg`)
  - **Personal Protected Glossary & Dismiss Memory:** Never alters your saved acronyms/terms (e.g., `HbA1c, SGLT2i`) and stops re-nagging about dismissed sentences
  - One-click **`Mute <App>`** (1 hour), **`Snooze 30m`**, and **`Off`** controls right on the popup
- **History Tab & Clipboard Check:** Review/copy past corrections in the Dashboard **History** tab, or check text copied from read-only PDFs via **Check Clipboard Text** in the System Tray.
- **Fast Local Ollama Support:** Auto-detect installed local models with **Detect Ollama Models**, plus `keep_alive: "30m"` + `num_ctx: 1024` speed tuning so models stay warm in RAM/VRAM.
- **7 Built-in AI Backends:**
  1. **LanguageTool Free** — Zero API key, works out of the box.
  2. **DeepSeek API** — `deepseek-chat`, high rate limits & ultra-low cost (`platform.deepseek.com/api_keys`).
  3. **Google Gemini API (Free Tier)** — `gemini-3.5-flash-lite` (`aistudio.google.com/apikey`).
  4. **Groq Cloud (Free Tier)** — Ultra-fast Llama 3.3 70B (`console.groq.com/keys`).
  5. **OpenRouter (Free Models)** — Free hosted LLMs (`openrouter.ai/keys`).
  6. **Local Ollama** — 100% offline, private, zero token cost (`ollama.com`).
  7. **Custom OpenAI-Compatible API** — LM Studio, vLLM, OpenAI, or any custom proxy.
- **Privacy First:** Never reads password fields; auto-excludes terminals, VS Code, and password managers; stores settings and API keys locally in `%APPDATA%\GrammaFlow\config.json` (never inside the repo folder).

---

## Global Hotkeys

| Shortcut | Action |
|---|---|
| `Ctrl + Shift + G` | Check highlighted text (or active paragraph) in the floating card |
| `Ctrl + Alt + Enter` | Accept & Replace the visible suggestion |
| `Ctrl + Alt + Z` | Undo the last replacement |
| `Ctrl + Alt + G` | Instant quick-fix in place |
| `Esc` | Dismiss the floating card or pill |

---

## Installation on Any Windows 10 / 11 PC

### Option 1 — Clone & Run One-Click Installer (Requires Python 3.10+)
1. Clone or download this repository:
   ```powershell
   git clone https://github.com/Fantom-git/grammaflow.git
   cd grammaflow
   ```
2. Double-click **`install.bat`**.
   - Automatically creates an isolated `.venv`, installs `requests` and `Pillow`, generates the app icon, runs a self-test, and adds **Desktop** & **Start Menu** shortcuts!
3. Launch **GrammaFlow** from your Desktop/Start Menu (or double-click `start_grammaflow.vbs`).

To remove shortcuts and startup entries later, run **`uninstall.bat`**.

### Option 2 — Build a Standalone Portable `.exe` (Zero Python Needed on Target PCs)
If you want to share GrammaFlow via **GitHub Releases** so others can run it without installing Python:
1. Double-click **`build_exe.bat`**.
2. Upload **`dist\GrammaFlow.exe`** to your GitHub Release.
3. Anyone on Windows 10/11 can download and run `GrammaFlow.exe` directly!

---

## Configuration & Logs
- Settings & API keys: `%APPDATA%\GrammaFlow\config.json`
- Diagnostic log: `%APPDATA%\GrammaFlow\grammaflow.log`
- You can also provide API keys via environment variables (`DEEPSEEK_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`).

---

## Project Structure
```text
grammaflow/
├── app.py                  # Main controller, UI queue, Undo/Snooze/Mute state
├── ai_engine.py            # Multi-provider AI engine (Ollama, DeepSeek, Gemini, Groq, etc.)
├── uia_watcher.py          # Pure-ctypes Windows UI Automation reader & safe replacer
├── win32_bridge.py         # Global hotkeys, hooks, multi-monitor, clipboard & System Tray
├── text_utils.py           # Smart sentence-aware debounce, Thai support & number safety guard
├── ui.py                   # Floating pill, suggestion card & Dashboard UI
├── config.py               # %APPDATA%\GrammaFlow\config.json persistence
├── install.bat             # One-click Windows installer (creates .venv & shortcuts)
├── uninstall.bat           # Clean shortcut & startup remover
├── build_exe.bat           # Optional PyInstaller standalone .exe builder
├── start_grammaflow.vbs    # Windowless launcher
├── tests/                  # Automated unittest suite
└── .github/workflows/ci.yml
```

## Running Tests
```powershell
python -m unittest discover -s tests -v
python app.py --self-test
```

## Changelog & Contributing
- See [CHANGELOG.md](CHANGELOG.md) for `v1.0.0` release notes.
- See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup.

## License
MIT License — see [LICENSE](LICENSE).
