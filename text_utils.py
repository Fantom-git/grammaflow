"""Smart sentence-aware debounce, script detection, and numerical safety guards for GrammaFlow."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

_URL_OR_EMAIL_RE = re.compile(
    r"^(?:https?://\S+|www\.\S+|\S+@\S+\.\S+|[A-Za-z]:\\[^\s]+|/\S+)$",
    re.IGNORECASE,
)
_ABBREV_END_RE = re.compile(
    r"(?:\b(?:dr|mr|mrs|ms|prof|fig|eq|ref|vs|etc|approx|dept|no|vol|pp|st|jr|sr)\.|"
    r"\b(?:e\.g|i\.e|et\s+al)\.|"
    r"\d+\.\d*)$",
    re.IGNORECASE,
)
_THAI_CHAR_RE = re.compile(r"[\u0E00-\u0E7F]")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])\d+(?:[.,]\d+)?(?:\s?(?:%|mg|mcg|ug|g|kg|ml|mL|L|mmHg|mmol|mEq|IU|cm|mm|hr|h|min|s|ms))?(?![A-Za-z])")

_CONTINUATION_WORDS = {
    "and",
    "or",
    "but",
    "because",
    "which",
    "that",
    "who",
    "whom",
    "whose",
    "when",
    "while",
    "if",
    "although",
    "though",
    "since",
    "the",
    "a",
    "an",
    "to",
    "of",
    "in",
    "for",
    "with",
    "from",
    "into",
    "about",
    "as",
}


def has_thai_script(text: str) -> bool:
    """Return True if text contains Thai characters."""
    return bool(_THAI_CHAR_RE.search(text))


def meets_min_length(text: str, min_words: int = 3) -> bool:
    """Script-aware minimum length check (Thai has no spaces between words)."""
    cleaned = text.strip()
    if not cleaned:
        return False
    if has_thai_script(cleaned):
        # Count non-space chars for Thai/mixed text (~10 Thai chars ≈ 3 words)
        thai_chars = len(_THAI_CHAR_RE.findall(cleaned))
        en_words = len([w for w in cleaned.split() if not has_thai_script(w)])
        return (thai_chars >= 10) or (en_words >= max(2, min_words))
    return len(cleaned.split()) >= max(2, min_words)


def should_skip_auto_check(text: str) -> bool:
    """Return True if text is a URL, email, file path, or non-prose token."""
    cleaned = text.strip()
    if not cleaned:
        return True
    if _URL_OR_EMAIL_RE.match(cleaned):
        return True
    if not any(ch.isalpha() for ch in cleaned):
        return True
    return False


def compute_adaptive_debounce_ms(
    text: str,
    base_ms: int,
    smart_enabled: bool = True,
) -> Optional[int]:
    """Compute adaptive debounce delay (ms), or None if auto-check should be skipped."""
    cleaned = text.strip()
    if should_skip_auto_check(cleaned):
        return None

    base = max(400, int(base_ms))
    if not smart_enabled:
        return base

    if cleaned[-1] in ".?!" and not _ABBREV_END_RE.search(cleaned):
        return max(450, min(900, int(base * 0.55)))

    if cleaned[-1] in ",;:(-—":
        return min(3000, max(base, int(base * 1.65)))

    last_word = cleaned.split()[-1].strip("\"'()[]").lower()
    if last_word in _CONTINUATION_WORDS:
        return min(3200, max(base + 500, int(base * 1.8)))

    return min(2600, max(base, int(base * 1.35)))


def detect_number_changes(original: str, corrected: str) -> List[Tuple[str, str]]:
    """Detect if any numeric value/dosage/percentage changed between original and corrected text.

    Returns a list of (removed_or_orig, added_or_new) mismatches when numbers don't match.
    """
    orig_nums = [m.group(0).strip() for m in _NUMBER_RE.finditer(original)]
    corr_nums = [m.group(0).strip() for m in _NUMBER_RE.finditer(corrected)]
    if orig_nums == corr_nums:
        return []

    # Compare multiset differences so reordering alone doesn't false-alarm unless values changed
    orig_copy = list(orig_nums)
    corr_copy = list(corr_nums)
    for num in list(orig_copy):
        if num in corr_copy:
            orig_copy.remove(num)
            corr_copy.remove(num)

    if not orig_copy and not corr_copy:
        return []

    mismatches: List[Tuple[str, str]] = []
    max_len = max(len(orig_copy), len(corr_copy))
    for i in range(max_len):
        a = orig_copy[i] if i < len(orig_copy) else "(none)"
        b = corr_copy[i] if i < len(corr_copy) else "(removed)"
        mismatches.append((a, b))
    return mismatches
