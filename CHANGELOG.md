# Changelog

All notable changes to **GrammaFlow** are documented in this file.

## [1.7.0] — Per-App Auto Mode, Fallback Chain, Presets, SQLite History, DPAPI & Modular UI

### Added
- **Per-App Auto Mode (`config.py`, `app.py`, `ui/settings_pages.py`):** Automatically select a writing mode (`fix`, `formal`, `concise`, `academic`, `th_en`) by foreground Windows process name (e.g., `OUTLOOK.EXE → formal`, `Slack.exe → concise`), with 1-click starter chips and rule badge on `FloatingCard`.
- **Provider Fallback Chain & Auto-Retry (`ai_engine.py`):** Retries transient errors (`408`/`429`/`5xx`/timeouts/connection errors) with exponential backoff and `Retry-After` support, then automatically falls back across configured providers (skipping unconfigured API-key providers) while surfacing `fallback from <provider>`.
- **Custom Rewrite Presets (`config.py`, `ui/settings_pages.py`, `ui/floating.py`):** Create, delete, reset, and toggle visibility (`Card`) for custom Refine chips across both the Playground and `FloatingCard`, with starter templates (`EN→TH`, `Polite Reply`, `Commit Msg`).
- **Persistent SQLite History (`history_store.py`, `ui/history_page.py`):** WAL-backed local database (`%APPDATA%\GrammaFlow\history.db`) with instant debounced search, mode filtering, inline diff/clean preview, glossary term promotion, retention pruning, privacy toggle, JSON/CSV export, and confirmed Clear All.
- **Windows DPAPI Key Protection (`security.py`, `config.py`):** API keys are transparently encrypted on disk with current-user `CryptProtectData` (`dpapi:` prefix), keeping seamless migration from legacy plaintext configs.
- **Live Appearance Selector (`ui/theme.py`, `ui/settings_pages.py`, `app.py`):** Added `System | Light | Dark` theme switching in **Behavior → Appearance** with automatic 5-second OS theme sync when set to `System`.
- **GitHub Actions CI/CD (`.github/workflows/ci.yml`):** Automated Windows test matrix (Python `3.10`/`3.12`), byte-compile check, and PyInstaller `.exe` build/release workflow.

### Changed
- **Modular `ui/` Package:** Split monolithic `ui.py` into `ui/theme.py`, `ui/widgets.py`, `ui/floating.py`, `ui/dashboard.py`, `ui/settings_pages.py`, and `ui/history_page.py` with smooth `ScrollableFrame` containers and 5 focused sidebar items.
- **Clean Vector UI Status:** Removed remaining raw emoji characters from floating pill messages and number-safety warnings (vector icon renders alongside warning text).

## [1.6.0] — Anti-Aliased Rounded Studio UI & Unified Playground

### Changed
- **True Anti-Aliased Apple Surfaces (Pillow 4x Supersampling):** Replaced sharp Tkinter rectangles and polygons with crisp rounded `RoundedCard`, `AppleButton`, `AppleSwitch`, `AppleSegmentedControl`, `SidebarNavItem`, and `KeycapBadge` widgets across Dashboard, `FloatingCard`, and `FloatingPill`.
- **Unified Writing Tools Playground:** Consolidated duplicate stacked boxes into a two-card studio layout (Input card with live word count, integrated mode control, and Check Now; unified Result card with `Changes | Clean` toggle, working `Shorter / Warmer / Plain / Bullets` Refine chips, copy button, and calm metadata footer), plus rounded keyboard shortcut keycaps at the bottom.
- **Refined Graphite & Prose Diff Palette:** Softened dark-mode surfaces (`#111113` canvas, `#1D1D20` cards) and diff highlight colors for comfortable long-form reading while keeping WCAG contrast `>= 4.5:1`.

## [1.5.1] — Playground Layout Polish & Visual README

### Fixed & Changed
- Tightened the Dashboard default size (`980x710`) and Playground spacing so the hotkey strip and multi-line Clean Text box render cleanly with zero clipping at default window dimensions.
- Revamped `README.md` with an Apple-inspired product layout, centered brand hero, real `v1.5.1` UI screenshots (`assets/`), scannable tables, and collapsible architecture details.

## [1.5.0] — Refined Apple-HIG 4-Point Sparkle Brand Mark

### Changed
- **Redesigned Logo & App Icon (Preserving Signature Sparkle):** Refined GrammaFlow's original 4-point sparkle silhouette into a layered Apple-HIG-style continuous squircle mark with smooth quadratic Bezier curves, soft radial depth, subtle glass rim, and an optically balanced companion micro-sparkle (`make_icon.py`).
- **Multi-Variant & Small-Size Optical Tuning:** Added `default`, `dark`, `tinted`, `glyph`, and paused gray variants, with a bold centered single star at `<= 18 px` for sharp taskbar/tray legibility and dual sparkle at `>= 20 px`.
- Regenerated multi-resolution `grammaflow.ico` and updated tray icon docstring and unit tests.

## [1.4.0] — New Fountain-Pen Nib Squircle Brand Mark

### Changed
- **Unified Brand Logo & App Icons:** Replaced the generic sparkle glyph and old emerald circle with a custom Apple-style continuous squircle fountain-pen nib mark (`make_icon.py` as single source of truth).
- **Consistent Across Every Surface:** Applied the new logo to the Dashboard sidebar, `FloatingCard` header, Dashboard window titlebar/taskbar (`iconphoto`), Windows System Tray (blue active / gray paused), and multi-resolution `grammaflow.ico`.
- Added `make_icon` to `pyproject.toml` `py-modules` for complete packaging.

## [1.3.0] — Apple HIG Desktop UI Redesign

### Changed
- **Complete Dashboard & Floating Card Redesign:** Replaced raised `ttk.Notebook` tabs and slate/neon styling with a macOS System Settings-style sidebar split view, grouped inset cards with hairline dividers, and OS-aware Light/Dark semantic tokens (`>= 4.5:1` contrast).
- **Custom Controls & Crisp Vector Icons:** Added rounded `AppleButton`, pill `AppleSwitch` toggles, `AppleSegmentedControl` bars, and 4x supersampled Pillow line icons (zero emoji in UI).
- **Elevated Floating Pill & Card:** Updated the non-activating popup card and status pill to match the new neutral semantic palette with clear primary/secondary action hierarchy.

## [1.2.0] — agy-kit Custom Endpoint Workflow & Model Discovery

### Added & Hardened
- **Universal Model Discovery (`Detect Models`):** Works across Ollama, Gemini, OpenCode Go, and any OpenAI-compatible endpoint (`/v1/models`), filtering out non-chat models (embeddings, image, audio, rerank, moderation).
- **Strict URL & Endpoint Resolution (adapted from `agy-kit`):** Validates HTTP(S) URLs (rejects embedded credentials), strips fragments/known API suffixes, preserves provider prefixes (`/inference/go/openai/v1`), auto-appends `/v1` when missing, and disables credential-forwarding redirects.
- **Strict OpenCode Detection & Access Errors:** Auto-detection matches only exact `https://opencode.ai` `/inference` or `/zen` paths (or explicit `opencode_go` preset), sends `User-Agent: GrammaFlow/<version>` and SHA-256 `x-opencode-session`, and classifies HTTP 401/403 without echoing credentials.
- **Optional Custom Headers (JSON):** Added per-provider `custom_headers` support with validation rejecting reserved/CRLF headers.

## [1.1.0] — OpenCode Go & Custom Base URL Support

### Added & Fixed
- **OpenAI-Compatible Base URL Normalization:** Custom endpoints now accept base URLs (e.g., `https://opencode.ai/inference/go/openai/v1/`, `http://localhost:1234/v1`) and automatically append `/chat/completions`, preventing HTTP 404 errors when testing connections.
- **OpenCode Go Support:** Added built-in `opencode_go` provider preset (`deepseek-v4.1-flash`, `hy4-flash`) and automatic `x-opencode-session` header injection for `opencode.ai/inference/` endpoints (works under both `opencode_go` and `custom`).
- Improved non-200 HTTP error messages to include the resolved request URL for faster endpoint debugging.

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
