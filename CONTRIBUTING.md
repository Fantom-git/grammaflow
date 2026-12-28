# Contributing to GrammaFlow

Contributions, bug reports, and feature ideas are welcome!

## Local Development Setup (Windows 10 / 11)
1. Ensure **Python 3.10+** (with `tkinter` included in the standard Windows installer) is installed.
2. Create a virtual environment and install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. Launch GrammaFlow:
   ```powershell
   python app.py
   ```

## Running Tests
```powershell
python -m unittest discover -s tests -v
python app.py --self-test
```

## Architecture Overview
- `app.py` — Main controller, main-thread UI queue, Undo stack, Snooze/Mute state, and request lifecycle.
- `uia_watcher.py` — Pure-`ctypes` Windows UI Automation (`IUIAutomation`) reader and safe transactional replacer.
- `win32_bridge.py` — Pure-`ctypes` 64-bit Win32 helpers (global hotkeys, non-blocking low-level hooks, multi-monitor geometry, clipboard, System Tray, Startup registry).
- `ai_engine.py` — Multi-provider grammar/rewriting engine (Ollama, DeepSeek, Gemini, Groq, OpenRouter, LanguageTool, Custom) with LRU caching and number-change safety detection.
- `text_utils.py` — Smart sentence-aware debounce, Thai script detection, and numerical/dosage safety checker.
- `ui.py` — Tkinter 9 floating pill, draggable suggestion card, and Dashboard (Playground, Providers, Behavior, History).
- `config.py` — `%APPDATA%\GrammaFlow\config.json` persistence and provider defaults.

## Guidelines
- Keep runtime dependencies minimal (`requests` and `Pillow` only; Windows integration uses standard-library `ctypes`).
- Never commit API keys, personal logs, or hardcoded local paths.
- Add or update unit tests in `tests/test_grammaflow.py` for any logic changes.
