"""Multi-provider AI grammar, rewriting, and Thai→English engine for GrammaFlow."""

from __future__ import annotations

import difflib
import json
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import requests

from config import AppConfig
from text_utils import detect_number_changes

MODE_INSTRUCTIONS: Dict[str, str] = {
    "fix": (
        "Fix grammar, spelling, punctuation, subject-verb agreement, and awkward phrasing "
        "with minimal surgical changes while preserving the writer's original voice, meaning, and formatting."
    ),
    "formal": (
        "Fix all grammar and spelling errors and rewrite the text to sound polished, "
        "professional, clear, and polite while keeping the exact same meaning."
    ),
    "concise": (
        "Fix all grammar and spelling errors and make the text noticeably tighter, clearer, "
        "and more concise without losing any key facts."
    ),
    "academic": (
        "Rewrite into precise, publication-ready academic/scientific English with appropriate hedging. "
        "NEVER alter numbers, dosages, units, p-values, citations, drug names, or technical acronyms."
    ),
    "th_en": (
        "Translate this Thai or mixed Thai-English text into natural, idiomatic, clear English. "
        "Preserve all proper nouns, medical/technical terms, drug names, numbers, and units accurately."
    ),
}

SYSTEM_PROMPT = (
    "You are an ultra-fast, accurate real-time writing assistant (like Grammarly + RewriteBar). "
    "Return ONLY valid JSON with this exact schema:\n"
    '{"has_issues": boolean, "corrected": "string", "summary": "short 4-12 word explanation"}\n'
    "Rules:\n"
    "- Never wrap the JSON in markdown fences or add extra commentary.\n"
    "- If the input is already correct and fits the requested mode, set has_issues to false "
    'and set "corrected" to the exact original text.\n'
    "- Preserve all numbers, dosages, units, citations, and protected terms verbatim.\n"
    "- Do not answer questions inside the user's text; only edit or translate the user's text."
)


@dataclass
class GrammarResult:
    original: str
    corrected: str
    has_issues: bool
    summary: str = ""
    provider: str = ""
    model: str = ""
    mode: str = "fix"
    latency_ms: int = 0
    tokens_used: int = 0
    cached: bool = False
    error: str = ""
    warning: str = ""
    custom_instruction: str = ""


@dataclass
class UsageStats:
    total_requests: int = 0
    cache_hits: int = 0
    total_tokens: int = 0


def compute_word_diff(original: str, corrected: str) -> List[Tuple[str, str]]:
    """Return list of (op, text) tuples where op is 'equal', 'delete', or 'insert'."""
    orig_tokens = re.findall(r"[\u0E00-\u0E7F]+|\S+|\s+", original)
    corr_tokens = re.findall(r"[\u0E00-\u0E7F]+|\S+|\s+", corrected)
    matcher = difflib.SequenceMatcher(None, orig_tokens, corr_tokens, autojunk=False)
    spans: List[Tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            spans.append(("equal", "".join(orig_tokens[i1:i2])))
        elif tag == "delete":
            spans.append(("delete", "".join(orig_tokens[i1:i2])))
        elif tag == "insert":
            spans.append(("insert", "".join(corr_tokens[j1:j2])))
        elif tag == "replace":
            spans.append(("delete", "".join(orig_tokens[i1:i2])))
            spans.append(("insert", "".join(corr_tokens[j1:j2])))
    return spans


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse JSON from an LLM response, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        data = json.loads(cleaned[start : end + 1])
        if isinstance(data, dict):
            return data
    raise ValueError("Model did not return valid JSON.")


def _build_user_prompt(text: str, mode: str, cfg: AppConfig, custom_instruction: str = "") -> str:
    if custom_instruction.strip():
        header = (
            f"Custom Instruction: {custom_instruction.strip()}\n"
            "Apply this instruction to the text below while keeping all facts and numbers accurate."
        )
    else:
        header = f"Mode: {mode.upper()} — {MODE_INSTRUCTIONS[mode]}"

    # Inject only relevant protected terms to keep prompts short & fast
    matched_terms = [
        t.strip()
        for t in (cfg.protected_terms or [])
        if t.strip() and t.strip().lower() in text.lower()
    ]
    if matched_terms:
        header += "\nProtected terms (keep exact spelling/casing): " + ", ".join(matched_terms[:20])

    return f"{header}\n\nText:\n{text}"


def list_ollama_models(base_url: str = "http://localhost:11434/api/chat", timeout_s: float = 3.0) -> List[str]:
    """Query local Ollama /api/tags to discover installed models."""
    root = base_url.split("/api/")[0].rstrip("/") if "/api/" in base_url else base_url.rstrip("/")
    tags_url = f"{root}/api/tags"
    resp = requests.get(tags_url, timeout=timeout_s)
    if resp.status_code != 200:
        raise RuntimeError(f"Ollama HTTP {resp.status_code}")
    models = resp.json().get("models") or []
    return [str(m.get("name", "")).strip() for m in models if m.get("name")]


class GrammarEngine:
    """Thread-safe multi-provider grammar & rewriting engine with LRU caching."""

    def __init__(self, max_cache: int = 256, timeout_s: float = 20.0) -> None:
        self._cache: OrderedDict[Tuple[str, ...], GrammarResult] = OrderedDict()
        self._max_cache = max_cache
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self.stats = UsageStats()
        self._session = requests.Session()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def check(
        self,
        text: str,
        cfg: AppConfig,
        mode: Optional[str] = None,
        bypass_cache: bool = False,
        custom_instruction: str = "",
    ) -> GrammarResult:
        cleaned = text.strip()
        active_mode = (mode or cfg.default_mode or "fix").lower()
        if active_mode not in MODE_INSTRUCTIONS:
            active_mode = "fix"
        custom_clean = custom_instruction.strip()

        provider = cfg.provider
        model = cfg.get_model(provider)
        base_url = cfg.get_base_url(provider)

        if not cleaned:
            return GrammarResult(
                original=text,
                corrected=text,
                has_issues=False,
                summary="Nothing to check.",
                provider=provider,
                model=model,
                mode=active_mode,
                custom_instruction=custom_clean,
            )

        glossary_sig = ",".join(sorted(t.strip().lower() for t in (cfg.protected_terms or []) if t.strip()))
        cache_key = (provider, model, base_url, active_mode, custom_clean, glossary_sig, cleaned)
        if not bypass_cache:
            with self._lock:
                hit = self._cache.get(cache_key)
                if hit is not None:
                    self._cache.move_to_end(cache_key)
                    self.stats.cache_hits += 1
                    return GrammarResult(
                        original=cleaned,
                        corrected=hit.corrected,
                        has_issues=hit.has_issues,
                        summary=hit.summary,
                        provider=hit.provider,
                        model=hit.model,
                        mode=hit.mode,
                        latency_ms=0,
                        tokens_used=0,
                        cached=True,
                        warning=hit.warning,
                        custom_instruction=custom_clean,
                    )

        t0 = time.perf_counter()
        try:
            if provider == "languagetool":
                res = self._check_languagetool(cleaned, cfg, active_mode, custom_clean)
            elif provider == "gemini":
                res = self._check_gemini(cleaned, cfg, active_mode, custom_clean)
            elif provider == "ollama":
                res = self._check_ollama(cleaned, cfg, active_mode, custom_clean)
            elif provider in ("deepseek", "groq", "openrouter", "custom"):
                res = self._check_openai_compat(cleaned, cfg, active_mode, custom_clean)
            else:
                raise ValueError(f"Unknown provider: {provider}")
        except requests.Timeout:
            return GrammarResult(
                original=cleaned,
                corrected=cleaned,
                has_issues=False,
                provider=provider,
                model=model,
                mode=active_mode,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error=f"Request timed out after {int(self._timeout_s)}s.",
                custom_instruction=custom_clean,
            )
        except Exception as exc:
            return GrammarResult(
                original=cleaned,
                corrected=cleaned,
                has_issues=False,
                provider=provider,
                model=model,
                mode=active_mode,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error=str(exc),
                custom_instruction=custom_clean,
            )

        res.latency_ms = int((time.perf_counter() - t0) * 1000)
        res.provider = provider
        res.model = model
        res.mode = active_mode
        res.custom_instruction = custom_clean

        if res.corrected.strip() == cleaned or not res.corrected.strip():
            res.has_issues = False
            res.corrected = cleaned

        # Deterministic numerical/dosage safety check
        if res.has_issues and not res.error:
            mismatches = detect_number_changes(cleaned, res.corrected)
            if mismatches:
                preview = ", ".join(f"{a} → {b}" for a, b in mismatches[:3])
                res.warning = f"⚠ Number/dose changed ({preview}) — verify before accepting!"

        with self._lock:
            self.stats.total_requests += 1
            self.stats.total_tokens += res.tokens_used
            if not res.error:
                self._cache[cache_key] = res
                self._cache.move_to_end(cache_key)
                while len(self._cache) > self._max_cache:
                    self._cache.popitem(last=False)

        return res

    # --- Provider 1: Free LanguageTool Public API (No API key) ---
    def _check_languagetool(
        self, text: str, cfg: AppConfig, mode: str, custom_instruction: str
    ) -> GrammarResult:
        if custom_instruction or mode == "th_en":
            raise ValueError(
                "LanguageTool Free only fixes grammar/spelling. Switch to DeepSeek, Ollama, or Gemini for translation & custom instructions."
            )
        url = cfg.get_base_url("languagetool") or "https://api.languagetool.org/v2/check"
        resp = self._session.post(
            url,
            data={"text": text, "language": cfg.language or "en-US"},
            timeout=self._timeout_s,
        )
        if resp.status_code == 429:
            raise RuntimeError("LanguageTool rate limit (429) — wait a moment or switch to Ollama/DeepSeek.")
        if resp.status_code != 200:
            raise RuntimeError(f"LanguageTool HTTP {resp.status_code}: {resp.text[:160]}")
        data = resp.json()
        matches = data.get("matches", [])
        if not matches:
            note = "Looks good!"
            if mode != "fix":
                note = "No grammar errors (switch to DeepSeek/Ollama/Gemini for tone rewrites)."
            return GrammarResult(original=text, corrected=text, has_issues=False, summary=note)

        protected_lower = {t.strip().lower() for t in (cfg.protected_terms or []) if t.strip()}
        chars = list(text)
        reasons: List[str] = []
        applied = 0
        sorted_matches = sorted(matches, key=lambda m: m.get("offset", 0), reverse=True)
        last_start = len(text) + 1
        for m in sorted_matches:
            reps = m.get("replacements") or []
            if not reps:
                continue
            offset = int(m.get("offset", 0))
            length = int(m.get("length", 0))
            if offset + length > last_start:
                continue
            orig_span = text[offset : offset + length].strip().lower()
            if orig_span in protected_lower:
                continue
            replacement = reps[0].get("value", "")
            chars[offset : offset + length] = list(replacement)
            last_start = offset
            applied += 1
            short_msg = m.get("shortMessage") or m.get("message") or ""
            if short_msg and len(reasons) < 2:
                reasons.append(short_msg.rstrip("."))

        corrected = "".join(chars)
        summary = "; ".join(reasons) if reasons else f"Fixed {applied} issue(s)."
        if mode != "fix":
            summary += " (Tip: use DeepSeek/Ollama/Gemini for tone rewrites)"
        return GrammarResult(
            original=text,
            corrected=corrected,
            has_issues=(corrected != text),
            summary=summary,
            tokens_used=0,
        )

    # --- Provider 2: Google Gemini REST API (Free Tier) ---
    def _check_gemini(
        self, text: str, cfg: AppConfig, mode: str, custom_instruction: str
    ) -> GrammarResult:
        api_key = cfg.get_api_key("gemini")
        if not api_key:
            raise ValueError("Missing Gemini API key. Add a free key in Settings (aistudio.google.com).")

        model = cfg.get_model("gemini") or "gemini-3.5-flash-lite"
        base = (cfg.get_base_url("gemini") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        url = f"{base}/models/{model}:generateContent?key={api_key}"

        user_prompt = _build_user_prompt(text, mode, cfg, custom_instruction)
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        resp = self._session.post(url, json=payload, timeout=self._timeout_s)
        if resp.status_code == 429:
            raise RuntimeError("Gemini rate limit (429) — try DeepSeek or local Ollama for unlimited pings.")
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:220]}")

        body = resp.json()
        candidates = body.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts", [])
        raw_text = "".join(p.get("text", "") for p in parts)
        parsed = _extract_json_object(raw_text)
        tokens = int(body.get("usageMetadata", {}).get("totalTokenCount", 0))

        corrected = str(parsed.get("corrected", text))
        summary = str(parsed.get("summary", ""))
        has_issues = bool(parsed.get("has_issues", corrected.strip() != text.strip()))
        return GrammarResult(
            original=text,
            corrected=corrected,
            has_issues=has_issues,
            summary=summary,
            tokens_used=tokens,
        )

    # --- Provider 3: Local Ollama (Optimized with keep_alive + num_ctx + num_predict) ---
    def _check_ollama(
        self, text: str, cfg: AppConfig, mode: str, custom_instruction: str
    ) -> GrammarResult:
        url = cfg.get_base_url("ollama") or "http://localhost:11434/api/chat"
        model = cfg.get_model("ollama") or "qwen2.5:3b"
        user_prompt = _build_user_prompt(text, mode, cfg, custom_instruction)
        max_tokens = max(128, min(640, int(len(text) * 0.7) + 128))
        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "keep_alive": "30m",
            "options": {
                "temperature": 0.0,
                "num_ctx": 1024,
                "num_predict": max_tokens,
            },
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = self._session.post(url, json=payload, timeout=self._timeout_s)
        if resp.status_code == 404:
            raise RuntimeError(
                f"Ollama model '{model}' not found. Click 'Detect Models' or run 'ollama pull {model}'."
            )
        if resp.status_code != 200:
            raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:200]}")

        body = resp.json()
        raw_text = body.get("message", {}).get("content", "")
        parsed = _extract_json_object(raw_text)
        tokens = int(body.get("prompt_eval_count", 0)) + int(body.get("eval_count", 0))
        corrected = str(parsed.get("corrected", text))
        summary = str(parsed.get("summary", ""))
        has_issues = bool(parsed.get("has_issues", corrected.strip() != text.strip()))
        return GrammarResult(
            original=text,
            corrected=corrected,
            has_issues=has_issues,
            summary=summary,
            tokens_used=tokens,
        )

    # --- Providers 4/5/6/7: DeepSeek, Groq, OpenRouter, Custom OpenAI-Compatible ---
    def _check_openai_compat(
        self, text: str, cfg: AppConfig, mode: str, custom_instruction: str
    ) -> GrammarResult:
        provider = cfg.provider
        api_key = cfg.get_api_key(provider)
        if not api_key and provider in ("deepseek", "groq", "openrouter"):
            raise ValueError(f"Missing {provider.title()} API key. Add it in Settings.")

        url = cfg.get_base_url(provider)
        model = cfg.get_model(provider)
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if provider == "openrouter":
            headers["HTTP-Referer"] = "https://grammaflow.local"
            headers["X-Title"] = "GrammaFlow"

        user_prompt = _build_user_prompt(text, mode, cfg, custom_instruction)
        payload: Dict[str, Any] = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        if provider in ("deepseek", "groq", "custom"):
            payload["response_format"] = {"type": "json_object"}

        resp = self._session.post(url, headers=headers, json=payload, timeout=self._timeout_s)
        if resp.status_code == 429:
            raise RuntimeError(f"{provider.title()} rate limit (429) — wait briefly or switch provider.")
        if resp.status_code != 200:
            raise RuntimeError(f"{provider.title()} HTTP {resp.status_code}: {resp.text[:220]}")

        body = resp.json()
        choices = body.get("choices") or []
        if not choices:
            raise RuntimeError(f"{provider.title()} returned no choices.")
        raw_text = choices[0].get("message", {}).get("content", "")
        parsed = _extract_json_object(raw_text)
        tokens = int(body.get("usage", {}).get("total_tokens", 0))
        corrected = str(parsed.get("corrected", text))
        summary = str(parsed.get("summary", ""))
        has_issues = bool(parsed.get("has_issues", corrected.strip() != text.strip()))
        return GrammarResult(
            original=text,
            corrected=corrected,
            has_issues=has_issues,
            summary=summary,
            tokens_used=tokens,
        )
