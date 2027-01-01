"""Multi-provider AI grammar, rewriting, and Thai→English engine for GrammaFlow."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

import requests

from config import APP_NAME, APP_VERSION, PROVIDER_DEFAULTS, AppConfig
from text_utils import detect_number_changes

GRAMMAFLOW_USER_AGENT = f"{APP_NAME}/{APP_VERSION}"
_OPENCODE_PROVIDER_IDS = frozenset({"opencode", "zen", "opencode-go", "opencode_go"})
_RESERVED_HEADERS = frozenset({"host", "content-length", "connection", "transfer-encoding"})
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_NON_CHAT_MODEL_TYPES = frozenset({"embedding", "embeddings", "image", "audio", "rerank", "moderation"})
_API_SUFFIX_RE = re.compile(r"/(?:chat/completions|completions|responses|messages)$", re.IGNORECASE)
_MODELS_SUFFIX_RE = re.compile(r"/models(?:/.*)?$", re.IGNORECASE)
_VERSION_SEG_RE = re.compile(r"(?:^|/)v\d+(?:beta\d*)?(?:/|$)", re.IGNORECASE)
_TRANSIENT_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})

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


class _ProviderRequestError(RuntimeError):
    """Structured provider error carrying retry/fallback classification."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        transient: bool = False,
        retry_after_s: Optional[float] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.transient = transient
        self.retry_after_s = retry_after_s


def _parse_retry_after(headers: Any) -> Optional[float]:
    if not headers:
        return None
    raw = headers.get("Retry-After") if hasattr(headers, "get") else None
    if not raw:
        return None
    try:
        val = float(str(raw).strip())
        return max(0.0, min(val, 5.0))
    except ValueError:
        return None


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
    fallback_from: str = ""
    attempts: int = 1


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

    matched_terms = [
        t.strip()
        for t in (cfg.protected_terms or [])
        if t.strip() and t.strip().lower() in text.lower()
    ]
    if matched_terms:
        header += "\nProtected terms (keep exact spelling/casing): " + ", ".join(matched_terms[:20])

    return f"{header}\n\nText:\n{text}"


def checked_http_url(raw_url: str) -> Any:
    """Validate an HTTP(S) URL without embedded credentials and strip fragments."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("API endpoint URL is empty.")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Use an HTTP(S) API endpoint URL.")
    if parsed.username or parsed.password:
        raise ValueError("Use an HTTP(S) URL without embedded credentials.")
    return parsed._replace(fragment="")


def resolve_openai_endpoint(raw_url: str, endpoint: str = "chat/completions") -> str:
    """Normalize an OpenAI-compatible URL, preserving provider prefixes and ensuring /v1."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parsed = checked_http_url(cleaned)
    path = parsed.path.rstrip("/")
    path = _API_SUFFIX_RE.sub("", path)
    path = _MODELS_SUFFIX_RE.sub("", path)
    if not _VERSION_SEG_RE.search(path):
        path = f"{path}/v1"
    new_path = f"{path}/{endpoint.lstrip('/')}"
    query = "" if endpoint == "models" else parsed.query
    return urlunsplit((parsed.scheme, parsed.netloc, new_path, query, ""))


def resolve_openai_chat_url(raw_url: str) -> str:
    """Normalize an OpenAI-compatible base URL or full URL to its /chat/completions endpoint."""
    return resolve_openai_endpoint(raw_url, "chat/completions")


def is_opencode_endpoint(api_url: str, provider: str = "") -> bool:
    """Explicit OpenCode presets may use a gateway; auto-detection requires exact official origin."""
    if (provider or "").lower() in _OPENCODE_PROVIDER_IDS:
        return True
    try:
        parsed = checked_http_url(api_url)
    except ValueError:
        return False
    origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    return origin == "https://opencode.ai" and bool(re.match(r"^/(?:inference|zen)(?:/|$)", parsed.path, re.IGNORECASE))


def resolve_model_list_url(api_url: str, provider: str = "") -> str:
    """Derive the model discovery URL for Ollama, Gemini, OpenAI-compatible, and OpenCode endpoints."""
    p = (provider or "").strip().lower()
    cleaned = (api_url or "").strip()
    if p == "ollama":
        parsed = checked_http_url(cleaned or "http://localhost:11434/api/chat")
        base_path = re.sub(r"/api(?:/.*)?$", "", parsed.path.rstrip("/"))
        return urlunsplit((parsed.scheme, parsed.netloc, f"{base_path}/api/tags", "", ""))
    if p == "gemini":
        parsed = checked_http_url(cleaned or "https://generativelanguage.googleapis.com/v1beta")
        path = re.sub(r"/models(?:/.*)?$", "", parsed.path.rstrip("/"))
        return urlunsplit((parsed.scheme, parsed.netloc, f"{path}/models", "", ""))
    parsed = checked_http_url(cleaned)
    if is_opencode_endpoint(cleaned, p):
        origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
        if origin == "https://opencode.ai":
            legacy = bool(re.match(r"^/zen(?:/|$)", parsed.path, re.IGNORECASE))
            is_go = bool(re.match(r"^/(?:zen|inference)/go(?:/|$)", parsed.path, re.IGNORECASE)) or (
                p in ("opencode-go", "opencode_go")
            )
            new_path = f"/{'zen' if legacy else 'inference'}{'/go' if is_go else ''}/v1/models"
            return urlunsplit((parsed.scheme, parsed.netloc, new_path, "", ""))
    return resolve_openai_endpoint(cleaned, "models")


def describe_opencode_access_error(status: int, body: str = "") -> str:
    """Classify OpenCode auth/access errors without echoing credentials or full bodies."""
    if status == 403 and re.search(r"free tier can only be used from within opencode", body or "", re.IGNORECASE):
        return (
            "OpenCode restricts this free model to its own client (HTTP 403). "
            "Choose a model available to external clients through the OpenCode API."
        )
    if status == 401:
        return (
            "OpenCode authentication rejected (HTTP 401). Add a valid OpenCode API key "
            "for paid/Go models."
        )
    return (
        f"OpenCode denied access (HTTP {status}). Check the model name, API key, "
        "or Go subscription."
    )


def validate_custom_headers(headers: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Validate optional custom HTTP headers, rejecting reserved or malformed entries."""
    clean: Dict[str, str] = {}
    if not headers:
        return clean
    for raw_key, raw_val in headers.items():
        key = str(raw_key).strip()
        val = str(raw_val).strip()
        if not key or not _HEADER_NAME_RE.match(key):
            raise ValueError(f"Invalid HTTP header name: {key!r}")
        if key.lower() in _RESERVED_HEADERS:
            raise ValueError(f"Reserved HTTP header is not allowed: {key}")
        if "\r" in val or "\n" in val or "\x00" in val:
            raise ValueError(f"Invalid control character in header value: {key}")
        clean[key] = val
    return clean


def parse_discovered_models(data: Any) -> List[str]:
    """Parse model IDs from OpenAI-style /models payloads, excluding non-chat models."""
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("data")
        if not isinstance(items, list):
            items = data.get("models")
        if not isinstance(items, list) and isinstance(data.get("output"), dict):
            items = data["output"].get("models")
    else:
        raise ValueError("Provider did not return a JSON model list.")
    if not isinstance(items, list):
        raise ValueError("Provider response has no model list.")

    seen = set()
    result: List[str] = []
    for item in items:
        if isinstance(item, str):
            model_id = re.sub(r"^models/", "", item.strip())
        elif isinstance(item, dict):
            item_type = str(item.get("type", "")).lower()
            if item_type in _NON_CHAT_MODEL_TYPES:
                continue
            arch = item.get("architecture")
            if isinstance(arch, dict):
                out_mods = arch.get("output_modalities")
                if isinstance(out_mods, list) and "text" not in out_mods:
                    continue
            methods = item.get("supportedGenerationMethods")
            if isinstance(methods, list) and "generateContent" not in methods:
                continue
            model_id = str(item.get("id") or item.get("model") or item.get("name") or "").strip()
            model_id = re.sub(r"^models/", "", model_id)
        else:
            continue
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        result.append(model_id)
    return result


def list_ollama_models(base_url: str = "http://localhost:11434/api/chat", timeout_s: float = 3.0) -> List[str]:
    """Query a local Ollama server for installed models."""
    tags_url = resolve_model_list_url(base_url, "ollama")
    resp = requests.get(tags_url, timeout=timeout_s)
    if resp.status_code != 200:
        raise RuntimeError(f"Ollama HTTP {resp.status_code}")
    return parse_discovered_models(resp.json())


def discover_provider_models(
    cfg: AppConfig,
    provider: Optional[str] = None,
    timeout_s: float = 8.0,
) -> List[str]:
    """Discover available chat models across Ollama, Gemini, OpenCode Go, and OpenAI-compat APIs."""
    p = (provider or cfg.provider).strip().lower()
    base_url = cfg.get_base_url(p)
    if p == "languagetool":
        return ["auto"]
    if p == "ollama":
        return list_ollama_models(base_url or "http://localhost:11434/api/chat", timeout_s=min(timeout_s, 5.0))

    list_url = resolve_model_list_url(base_url, p)
    headers: Dict[str, str] = {"Accept": "application/json"}
    api_key = cfg.get_api_key(p)
    if p == "gemini":
        if not api_key:
            raise ValueError("Add your Gemini API key before detecting models.")
        sep = "&" if "?" in list_url else "?"
        list_url = f"{list_url}{sep}key={api_key}"
    else:
        if api_key and api_key.lower() != "none":
            headers["Authorization"] = f"Bearer {api_key}"
        if is_opencode_endpoint(base_url, p):
            headers["User-Agent"] = GRAMMAFLOW_USER_AGENT
            headers["x-opencode-session"] = hashlib.sha256(
                f"grammaflow-discover-{uuid.uuid4().hex}".encode("utf-8")
            ).hexdigest()
        headers.update(validate_custom_headers(cfg.get_custom_headers(p)))

    resp = requests.get(list_url, headers=headers, timeout=timeout_s, allow_redirects=False)
    if 300 <= resp.status_code < 400:
        raise RuntimeError(f"Endpoint redirected ({resp.status_code}); check the API URL.")
    if resp.status_code != 200:
        if is_opencode_endpoint(base_url, p) and resp.status_code in (401, 403):
            raise RuntimeError(describe_opencode_access_error(resp.status_code, resp.text))
        raise RuntimeError(f"Model list HTTP {resp.status_code} ({list_url})")
    return parse_discovered_models(resp.json())


class GrammarEngine:
    """Thread-safe multi-provider grammar & rewriting engine with LRU cache, retry & fallback."""

    def __init__(
        self,
        max_cache: int = 256,
        timeout_s: float = 20.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._cache: OrderedDict[Tuple[str, ...], GrammarResult] = OrderedDict()
        self._max_cache = max_cache
        self._timeout_s = timeout_s
        self._sleep_fn = sleep_fn
        self._lock = threading.Lock()
        self.stats = UsageStats()
        self._session = requests.Session()
        self._opencode_session_id = hashlib.sha256(f"grammaflow-{uuid.uuid4().hex}".encode("utf-8")).hexdigest()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _build_provider_chain(self, cfg: AppConfig) -> List[str]:
        primary = cfg.provider
        chain = [primary]
        for fb in cfg.fallback_providers or []:
            fb_id = str(fb).strip()
            if not fb_id or fb_id == primary or fb_id not in PROVIDER_DEFAULTS:
                continue
            if fb_id in chain:
                continue
            if cfg.has_usable_credentials(fb_id):
                chain.append(fb_id)
        return chain

    def _call_single_provider(
        self,
        provider: str,
        cleaned: str,
        cfg: AppConfig,
        active_mode: str,
        custom_clean: str,
    ) -> GrammarResult:
        if provider == "languagetool":
            return self._check_languagetool(cleaned, cfg, active_mode, custom_clean)
        if provider == "gemini":
            return self._check_gemini(cleaned, cfg, active_mode, custom_clean)
        if provider == "ollama":
            return self._check_ollama(cleaned, cfg, active_mode, custom_clean)
        if provider in ("deepseek", "groq", "openrouter", "opencode_go", "custom"):
            return self._check_openai_compat(provider, cleaned, cfg, active_mode, custom_clean)
        raise ValueError(f"Unknown provider: {provider}")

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

        primary_provider = cfg.provider
        primary_model = cfg.get_model(primary_provider)
        primary_url = cfg.get_base_url(primary_provider)

        if not cleaned:
            return GrammarResult(
                original=text,
                corrected=text,
                has_issues=False,
                summary="Nothing to check.",
                provider=primary_provider,
                model=primary_model,
                mode=active_mode,
                custom_instruction=custom_clean,
            )

        glossary_sig = ",".join(sorted(t.strip().lower() for t in (cfg.protected_terms or []) if t.strip()))
        hdr_items = sorted(cfg.get_custom_headers(primary_provider).items())
        hdr_sig = hashlib.sha256(json.dumps(hdr_items).encode("utf-8")).hexdigest()[:16] if hdr_items else ""
        fb_sig = ",".join(cfg.fallback_providers or [])
        cache_key = (
            primary_provider,
            primary_model,
            primary_url,
            hdr_sig,
            fb_sig,
            active_mode,
            custom_clean,
            glossary_sig,
            cleaned,
        )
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
                        fallback_from=hit.fallback_from,
                        attempts=1,
                    )

        t0 = time.perf_counter()
        chain = self._build_provider_chain(cfg)
        max_retries = max(0, min(3, int(getattr(cfg, "retry_count", 1) or 0)))
        base_backoff_s = max(0.2, min(3.0, int(getattr(cfg, "retry_backoff_ms", 600) or 600) / 1000.0))

        res: Optional[GrammarResult] = None
        active_provider = primary_provider
        total_attempts = 0
        last_error = ""

        for p_idx, candidate in enumerate(chain):
            max_tries = 1 + max_retries
            for attempt in range(max_tries):
                total_attempts += 1
                try:
                    res = self._call_single_provider(candidate, cleaned, cfg, active_mode, custom_clean)
                    active_provider = candidate
                    break
                except requests.Timeout:
                    last_error = f"Request timed out after {int(self._timeout_s)}s."
                    if attempt < max_tries - 1:
                        self._sleep_fn(min(base_backoff_s * (2 ** attempt), 3.0))
                        continue
                except requests.ConnectionError as exc:
                    last_error = f"{candidate} connection error: {exc}"
                    if attempt < max_tries - 1:
                        self._sleep_fn(min(base_backoff_s * (2 ** attempt), 3.0))
                        continue
                except _ProviderRequestError as exc:
                    last_error = str(exc)
                    if exc.transient and attempt < max_tries - 1:
                        wait_s = exc.retry_after_s if exc.retry_after_s is not None else base_backoff_s * (2 ** attempt)
                        self._sleep_fn(min(max(wait_s, 0.0), 3.0))
                        continue
                    break
                except Exception as exc:
                    last_error = str(exc)
                    break
            if res is not None:
                break

        latency_ms = int((time.perf_counter() - t0) * 1000)
        if res is None:
            return GrammarResult(
                original=cleaned,
                corrected=cleaned,
                has_issues=False,
                provider=chain[-1] if chain else primary_provider,
                model=cfg.get_model(chain[-1] if chain else primary_provider),
                mode=active_mode,
                latency_ms=latency_ms,
                error=last_error or "Grammar check failed.",
                custom_instruction=custom_clean,
                attempts=max(1, total_attempts),
            )

        res.latency_ms = latency_ms
        res.provider = active_provider
        res.model = cfg.get_model(active_provider)
        res.mode = active_mode
        res.custom_instruction = custom_clean
        res.attempts = max(1, total_attempts)
        res.fallback_from = primary_provider if active_provider != primary_provider else ""

        if res.corrected.strip() == cleaned or not res.corrected.strip():
            res.has_issues = False
            res.corrected = cleaned

        # Deterministic numerical/dosage safety check (plain text — vector icon lives in UI)
        if res.has_issues and not res.error:
            mismatches = detect_number_changes(cleaned, res.corrected)
            if mismatches:
                preview = ", ".join(f"{a} → {b}" for a, b in mismatches[:3])
                res.warning = f"Number/dose changed ({preview}) — verify before accepting."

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
            raise _ProviderRequestError(
                "LanguageTool rate limit (429) — wait a moment or switch to Ollama/DeepSeek.",
                status_code=429,
                transient=True,
                retry_after_s=_parse_retry_after(getattr(resp, "headers", None)),
            )
        if resp.status_code != 200:
            raise _ProviderRequestError(
                f"LanguageTool HTTP {resp.status_code}: {resp.text[:160]}",
                status_code=resp.status_code,
                transient=resp.status_code in _TRANSIENT_HTTP_STATUSES,
            )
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
            raise _ProviderRequestError(
                "Gemini rate limit (429) — try DeepSeek or local Ollama for unlimited pings.",
                status_code=429,
                transient=True,
                retry_after_s=_parse_retry_after(getattr(resp, "headers", None)),
            )
        if resp.status_code != 200:
            raise _ProviderRequestError(
                f"Gemini HTTP {resp.status_code}: {resp.text[:220]}",
                status_code=resp.status_code,
                transient=resp.status_code in _TRANSIENT_HTTP_STATUSES,
            )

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
            raise _ProviderRequestError(
                f"Ollama model '{model}' not found. Click 'Detect Models' or run 'ollama pull {model}'.",
                status_code=404,
                transient=False,
            )
        if resp.status_code != 200:
            raise _ProviderRequestError(
                f"Ollama HTTP {resp.status_code}: {resp.text[:200]}",
                status_code=resp.status_code,
                transient=resp.status_code in _TRANSIENT_HTTP_STATUSES,
            )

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

    # --- Providers 4/5/6/7/8: DeepSeek, Groq, OpenRouter, OpenCode Go, Custom OpenAI-Compatible ---
    def _check_openai_compat(
        self, provider: str, text: str, cfg: AppConfig, mode: str, custom_instruction: str
    ) -> GrammarResult:
        api_key = cfg.get_api_key(provider)
        if not api_key and provider in ("deepseek", "groq", "openrouter", "opencode_go"):
            raise ValueError(f"Missing {provider.title()} API key. Add it in Settings.")

        url = resolve_openai_chat_url(cfg.get_base_url(provider))
        if not url:
            raise ValueError(f"Missing {provider.title()} API endpoint URL.")
        model = cfg.get_model(provider)
        opencode = is_opencode_endpoint(url, provider)
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if api_key and api_key.lower() != "none":
            headers["Authorization"] = f"Bearer {api_key}"
        if provider == "openrouter":
            headers["HTTP-Referer"] = "https://grammaflow.local"
            headers["X-Title"] = "GrammaFlow"
        if opencode:
            headers["User-Agent"] = GRAMMAFLOW_USER_AGENT
            headers["x-opencode-session"] = self._opencode_session_id
        headers.update(validate_custom_headers(cfg.get_custom_headers(provider)))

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

        resp = self._session.post(url, headers=headers, json=payload, timeout=self._timeout_s, allow_redirects=False)
        if 300 <= resp.status_code < 400:
            raise _ProviderRequestError(
                f"{provider.title()} redirected ({resp.status_code}) — check the API URL.",
                status_code=resp.status_code,
                transient=False,
            )
        if resp.status_code == 429:
            raise _ProviderRequestError(
                f"{provider.title()} rate limit (429) — wait briefly or switch provider.",
                status_code=429,
                transient=True,
                retry_after_s=_parse_retry_after(getattr(resp, "headers", None)),
            )
        if resp.status_code != 200:
            if opencode and resp.status_code in (401, 403):
                raise _ProviderRequestError(
                    describe_opencode_access_error(resp.status_code, resp.text),
                    status_code=resp.status_code,
                    transient=False,
                )
            raise _ProviderRequestError(
                f"{provider.title()} HTTP {resp.status_code} ({url}): {resp.text[:200]}",
                status_code=resp.status_code,
                transient=resp.status_code in _TRANSIENT_HTTP_STATUSES,
            )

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
