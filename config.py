"""Configuration management for GrammaFlow."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple

from security import decrypt_secret, encrypt_secret

APP_NAME = "GrammaFlow"
APP_VERSION = "1.7.0"

CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
CONFIG_PATH = CONFIG_DIR / "config.json"

VALID_MODES = ("fix", "formal", "concise", "academic", "th_en")
VALID_APPEARANCES = ("system", "light", "dark")

DEFAULT_EXCLUDED_APPS = [
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "WindowsTerminal.exe",
    "Code.exe",
    "KeePass.exe",
    "KeePassXC.exe",
    "1Password.exe",
    "Bitwarden.exe",
    "mstsc.exe",
]

DEFAULT_CUSTOM_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "shorter",
        "label": "Shorter",
        "instruction": "Make this noticeably shorter and punchier without losing meaning.",
        "show_in_card": True,
    },
    {
        "id": "warmer",
        "label": "Warmer",
        "instruction": "Make the tone warmer, friendlier, and more polite.",
        "show_in_card": True,
    },
    {
        "id": "plain",
        "label": "Plain",
        "instruction": "Rewrite into simple, clear, patient-friendly plain English.",
        "show_in_card": True,
    },
    {
        "id": "bullets",
        "label": "Bullets",
        "instruction": "Convert the key points into crisp bullet points.",
        "show_in_card": True,
    },
]

STARTER_PRESET_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "en_th",
        "label": "EN→TH",
        "instruction": "Translate into natural, polite Thai while keeping technical terms and numbers accurate.",
        "show_in_card": True,
    },
    {
        "id": "polite_reply",
        "label": "Polite Reply",
        "instruction": "Rewrite as a concise, courteous customer-support reply confirming next steps.",
        "show_in_card": True,
    },
    {
        "id": "git_commit",
        "label": "Commit Msg",
        "instruction": "Rewrite as a concise imperative Conventional Commits message (e.g., fix: ...).",
        "show_in_card": False,
    },
]

STARTER_APP_MODES: List[Tuple[str, str]] = [
    ("OUTLOOK.EXE", "formal"),
    ("WINWORD.EXE", "formal"),
    ("Slack.exe", "concise"),
    ("Discord.exe", "concise"),
]

PROVIDER_DEFAULTS: Dict[str, Dict[str, str]] = {
    "languagetool": {
        "label": "LanguageTool Free (No API Key)",
        "model": "auto",
        "base_url": "https://api.languagetool.org/v2/check",
        "docs": "Free public API — zero setup, spelling & grammar fixes.",
    },
    "gemini": {
        "label": "Google Gemini API (Free Tier)",
        "model": "gemini-3.5-flash-lite",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "docs": "Get a free API key at aistudio.google.com/apikey",
    },
    "deepseek": {
        "label": "DeepSeek API (Fast, High Limits, Ultra-Cheap)",
        "model": "deepseek-chat",
        "base_url": "https://api.deepseek.com/v1/chat/completions",
        "docs": "Get an API key at platform.deepseek.com/api_keys",
    },
    "groq": {
        "label": "Groq Cloud (Free Tier — Ultra Fast)",
        "model": "llama-3.3-70b-versatile",
        "base_url": "https://api.groq.com/openai/v1/chat/completions",
        "docs": "Get a free API key at console.groq.com/keys",
    },
    "openrouter": {
        "label": "OpenRouter (Free Models)",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "base_url": "https://openrouter.ai/api/v1/chat/completions",
        "docs": "Get a free API key at openrouter.ai/keys",
    },
    "ollama": {
        "label": "Local Ollama (100% Free & Offline)",
        "model": "qwen2.5:3b",
        "base_url": "http://localhost:11434/api/chat",
        "docs": "Requires Ollama running locally (ollama.com) — zero token cost.",
    },
    "opencode_go": {
        "label": "OpenCode Go (Subscription)",
        "model": "deepseek-v4.1-flash",
        "base_url": "https://opencode.ai/inference/go/openai/v1/chat/completions",
        "docs": "OpenCode Go OpenAI-compatible API (auto-sends x-opencode-session).",
    },
    "custom": {
        "label": "Custom OpenAI-Compatible API",
        "model": "deepseek-chat",
        "base_url": "https://api.deepseek.com/v1/chat/completions",
        "docs": "Works with DeepSeek, OpenCode Go, LM Studio, vLLM, or any OpenAI-compatible base URL.",
    },
}


def _normalize_presets(raw_list: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_list, list):
        return [dict(p) for p in DEFAULT_CUSTOM_PRESETS]
    cleaned: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for i, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip()
        instr = str(item.get("instruction", "")).strip()
        if not label or not instr:
            continue
        pid = str(item.get("id", "")).strip() or f"preset_{i + 1}"
        if pid in seen:
            pid = f"{pid}_{i + 1}"
        seen.add(pid)
        cleaned.append(
            {
                "id": pid,
                "label": label[:24],
                "instruction": instr,
                "show_in_card": bool(item.get("show_in_card", True)),
            }
        )
    return cleaned


@dataclass
class AppConfig:
    provider: str = "languagetool"
    api_keys: Dict[str, str] = field(
        default_factory=lambda: {
            "gemini": "",
            "deepseek": "",
            "groq": "",
            "openrouter": "",
            "opencode_go": "",
            "custom": "",
        }
    )
    models: Dict[str, str] = field(
        default_factory=lambda: {
            k: v["model"] for k, v in PROVIDER_DEFAULTS.items()
        }
    )
    base_urls: Dict[str, str] = field(
        default_factory=lambda: {
            k: v["base_url"] for k, v in PROVIDER_DEFAULTS.items()
        }
    )
    custom_headers: Dict[str, Dict[str, str]] = field(default_factory=dict)
    default_mode: str = "fix"  # fix | formal | concise | academic | th_en
    realtime_enabled: bool = True
    auto_expand_card: bool = True
    notification_mode: str = "balanced"  # silent | balanced | verbose
    smart_debounce: bool = True
    debounce_ms: int = 1200
    min_words: int = 3
    popup_position: str = "caret"  # caret | bottom_right
    appearance: str = "system"  # system | light | dark
    excluded_apps: List[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED_APPS))
    protected_terms: List[str] = field(default_factory=list)
    app_modes: Dict[str, str] = field(default_factory=dict)
    fallback_providers: List[str] = field(default_factory=list)
    retry_count: int = 1
    retry_backoff_ms: int = 600
    custom_presets: List[Dict[str, Any]] = field(
        default_factory=lambda: [dict(p) for p in DEFAULT_CUSTOM_PRESETS]
    )
    save_history: bool = True
    history_max_entries: int = 500
    hotkey_check: str = "Ctrl+Shift+G"
    hotkey_quickfix: str = "Ctrl+Alt+G"
    hotkey_accept: str = "Ctrl+Alt+Enter"
    hotkey_undo: str = "Ctrl+Alt+Z"
    language: str = "en-US"

    def get_api_key(self, provider: str | None = None) -> str:
        p = provider or self.provider
        key = self.api_keys.get(p, "").strip()
        if key:
            return key
        # Also allow environment variables as convenient fallback
        env_map = {
            "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
            "deepseek": ["DEEPSEEK_API_KEY"],
            "groq": ["GROQ_API_KEY"],
            "openrouter": ["OPENROUTER_API_KEY"],
            "opencode_go": ["OPENCODE_API_KEY", "OPEN_CODE_API_KEY"],
            "custom": ["OPENAI_API_KEY", "DEEPSEEK_API_KEY"],
        }
        for env_name in env_map.get(p, []):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def has_usable_credentials(self, provider: str) -> bool:
        """Return True if a provider can be attempted as a fallback without missing-key failure."""
        if provider in ("languagetool", "ollama"):
            return True
        if provider == "custom":
            return bool(self.get_base_url("custom").strip())
        return bool(self.get_api_key(provider))

    def get_model(self, provider: str | None = None) -> str:
        p = provider or self.provider
        return self.models.get(p, PROVIDER_DEFAULTS.get(p, {}).get("model", ""))

    def get_base_url(self, provider: str | None = None) -> str:
        p = provider or self.provider
        return self.base_urls.get(p, PROVIDER_DEFAULTS.get(p, {}).get("base_url", ""))

    def get_custom_headers(self, provider: str | None = None) -> Dict[str, str]:
        p = provider or self.provider
        raw = self.custom_headers.get(p, {})
        if not isinstance(raw, dict):
            return {}
        return {str(k).strip(): str(v).strip() for k, v in raw.items() if str(k).strip()}

    def get_mode_for_app(self, process_name: str) -> Tuple[str, bool]:
        """Return (mode, matched_rule) for a foreground process name."""
        fallback = self.default_mode if self.default_mode in VALID_MODES else "fix"
        proc = os.path.basename((process_name or "").strip()).lower()
        if not proc:
            return fallback, False
        for app_name, mode_val in (self.app_modes or {}).items():
            target = os.path.basename(str(app_name).strip()).lower()
            mode_clean = str(mode_val).strip().lower()
            if target and target == proc and mode_clean in VALID_MODES:
                return mode_clean, True
        return fallback, False

    def get_card_presets(self) -> List[Dict[str, Any]]:
        """Return active custom rewrite presets shown on the FloatingCard and Playground."""
        return [
            dict(p)
            for p in (self.custom_presets or [])
            if isinstance(p, dict)
            and p.get("show_in_card", True)
            and str(p.get("label", "")).strip()
            and str(p.get("instruction", "")).strip()
        ]


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """Load config from disk, decrypting DPAPI secrets and merging missing defaults."""
    cfg = AppConfig()
    if not path.exists():
        # Auto-select Gemini if GEMINI_API_KEY is already in environment
        if cfg.get_api_key("gemini"):
            cfg.provider = "gemini"
        elif cfg.get_api_key("groq"):
            cfg.provider = "groq"
        return cfg

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return cfg

    if not isinstance(raw, dict):
        return cfg

    for field_name in (
        "provider",
        "default_mode",
        "realtime_enabled",
        "auto_expand_card",
        "notification_mode",
        "smart_debounce",
        "debounce_ms",
        "min_words",
        "popup_position",
        "appearance",
        "excluded_apps",
        "protected_terms",
        "fallback_providers",
        "retry_count",
        "retry_backoff_ms",
        "save_history",
        "history_max_entries",
        "hotkey_check",
        "hotkey_quickfix",
        "hotkey_accept",
        "hotkey_undo",
        "language",
    ):
        if field_name in raw:
            setattr(cfg, field_name, raw[field_name])

    if cfg.appearance not in VALID_APPEARANCES:
        cfg.appearance = "system"
    if cfg.default_mode not in VALID_MODES:
        cfg.default_mode = "fix"
    try:
        cfg.retry_count = max(0, min(3, int(cfg.retry_count)))
    except (TypeError, ValueError):
        cfg.retry_count = 1
    try:
        cfg.retry_backoff_ms = max(200, min(3000, int(cfg.retry_backoff_ms)))
    except (TypeError, ValueError):
        cfg.retry_backoff_ms = 600
    try:
        cfg.history_max_entries = max(50, min(5000, int(cfg.history_max_entries)))
    except (TypeError, ValueError):
        cfg.history_max_entries = 500

    if isinstance(raw.get("fallback_providers"), list):
        cfg.fallback_providers = [
            str(p).strip()
            for p in raw["fallback_providers"]
            if str(p).strip() in PROVIDER_DEFAULTS
        ]
    else:
        cfg.fallback_providers = []

    if isinstance(raw.get("app_modes"), dict):
        cfg.app_modes = {
            str(k).strip(): str(v).strip().lower()
            for k, v in raw["app_modes"].items()
            if str(k).strip() and str(v).strip().lower() in VALID_MODES
        }

    if "custom_presets" in raw:
        cfg.custom_presets = _normalize_presets(raw.get("custom_presets"))

    for dict_field in ("models", "base_urls"):
        if isinstance(raw.get(dict_field), dict):
            merged = getattr(cfg, dict_field)
            merged.update(raw[dict_field])

    if isinstance(raw.get("api_keys"), dict):
        for p_id, stored_val in raw["api_keys"].items():
            cfg.api_keys[str(p_id)] = decrypt_secret(str(stored_val or ""))

    if isinstance(raw.get("custom_headers"), dict):
        for p_id, hdrs in raw["custom_headers"].items():
            if isinstance(hdrs, dict):
                cfg.custom_headers[str(p_id)] = {
                    str(k).strip(): str(v).strip() for k, v in hdrs.items() if str(k).strip()
                }

    # Auto-migrate deprecated Gemini default model
    if cfg.models.get("gemini") in ("gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-2.0-flash-lite"):
        cfg.models["gemini"] = PROVIDER_DEFAULTS["gemini"]["model"]

    return cfg


def save_config(cfg: AppConfig, path: Path = CONFIG_PATH) -> None:
    """Persist config to disk with API keys encrypted via Windows DPAPI."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = copy.deepcopy(asdict(cfg))
    keys = payload.get("api_keys")
    if isinstance(keys, dict):
        payload["api_keys"] = {
            str(p_id): encrypt_secret(str(val or "").strip()) if str(val or "").strip() else ""
            for p_id, val in keys.items()
        }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
