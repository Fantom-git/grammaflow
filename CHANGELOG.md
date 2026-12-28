# Changelog

All notable changes to **GrammaFlow** are documented in this file.

## [1.0.0] — Initial Public Release

### Highlights
- **System-Wide Realtime Grammar Checking (Windows 10/11):** Native Windows UI Automation (`IUIAutomation`) engine that works across Microsoft Word, Chrome, Edge, Firefox, Outlook, Slack, Discord, Notion, Notepad, and other desktop apps without browser extensions.
- **7 Built-in AI Backends:**
  - **LanguageTool Free** (works out of the box with zero API key)
  - **Local Ollama** (100% free & offline, tuned with `keep_alive: "30m"`, `num_ctx: 1024`, `temperature: 0.0`, plus **Detect Ollama Models**)
  - **DeepSeek API** (`deepseek-chat`)
  - **Google Gemini API (Free Tier)** (`gemini-3.5-flash-lite`)
  - **Groq Cloud (Free Tier)** (`llama-3.3-70b-versatile`)
  - **OpenRouter (Free Models)**
  - **Custom OpenAI-Compatible API** (LM Studio, vLLM, OpenAI, etc.)
- **Trust & Effortless Editing:**
  - Transactional in-place replacement that verifies target text hasn't changed before writing and protects long paragraphs (>1,200 chars) from truncation
  - **Undo Last Fix** (`Ctrl+Alt+Z` or clickable toast/tray action)
  - **Quiet Writing Mode** (`Silent` / `Balanced` / `Verbose`) with 450 ms delayed spinner in Balanced mode
  - **Smart Sentence-Aware Debounce** (faster after `. ? !`, patient mid-sentence, skips URLs/emails/numbers)
  - **Numerical & Dosage Safety Guard** (warns if a rewrite alters any number, unit, or dose)
  - **Personal Protected Glossary** & session **Dismissed-Text Memory**
- **Grammarly + RewriteBar Floating Card:**
  - Non-focus-stealing topmost floating card with **Changes / Clean text** toggle
  - 5 Modes: **Fix**, **Formal**, **Concise**, **Academic**, and **TH→EN** (Thai / mixed Thai-English → natural English)
  - 1-tap **Refine** chips: **Shorter**, **Warmer**, **Plain**, **Bullets**
  - Quick controls right on the popup: **`Mute <App>`** (1h), **`Snooze 30m`**, **`Off`**, and **`Esc`** to dismiss
- **Dashboard & Packaging:**
  - Live Playground, Provider Setup, Behavior/Glossary settings, and session **History** tab
  - System Tray menu including **Check Clipboard Text** and optional Windows Startup toggle
  - One-click Windows **`install.bat`**, **`uninstall.bat`**, and standalone **`build_exe.bat`** (PyInstaller)
