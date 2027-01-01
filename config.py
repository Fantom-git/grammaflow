"""Configuration management for GrammaFlow."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List

APP_NAME = "GrammaFlow"
APP_VERSION = "1.6.0"

CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
CONFIG_PATH = CONFIG_DIR / "config.json"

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
    default_mode: str = "fix"  # fix | formal | concise
    realtime_enabled: bool = True
    auto_expand_card: bool = True
    notification_mode: str = "balanced"  # silent | balanced | verbose
    smart_debounce: bool = True
    debounce_ms: int = 1200
    min_words: int = 3
    popup_position: str = "caret"  # caret | bottom_right
    excluded_apps: List[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED_APPS))
    protected_terms: List[str] = field(default_factory=list)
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


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """Load config from disk, merging missing fields with defaults."""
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
        "excluded_apps",
        "protected_terms",
        "hotkey_check",
        "hotkey_quickfix",
        "hotkey_accept",
        "hotkey_undo",
        "language",
    ):
        if field_name in raw:
            setattr(cfg, field_name, raw[field_name])

    for dict_field in ("api_keys", "models", "base_urls"):
        if isinstance(raw.get(dict_field), dict):
            merged = getattr(cfg, dict_field)
            merged.update(raw[dict_field])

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
    """Persist config to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
