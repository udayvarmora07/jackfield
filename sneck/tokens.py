"""Token and context-size estimation for SKILL.md.

Optional tiktoken gives exact counts. The fallback blends chars/4 and words*1.3
(chars/4 alone: 27.8% avg error vs tiktoken 0.2%, Markaicode benchmark).

Context windows updated 2026-08-15 from vendor docs: Claude 1M (Opus 5 /
Sonnet 5 / Fable 5; Haiku 200k), GPT-5.6 1.05M (ChatGPT GPT-5 400k; GPT-4o 128k
legacy), Gemini 1M / 2M.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict

#: Bounded process-local token counts keyed by document content hash. Entries
#: hold only a hash and an int/method pair, so the bound costs little memory.
MAX_TOKEN_CACHE = 8192
_token_cache: "OrderedDict[tuple[str, bool], tuple[int, str]]" = OrderedDict()
_token_cache_lock = threading.Lock()


def clear_token_cache() -> None:
    """Drop cached counts; tests use this between fixtures."""
    with _token_cache_lock:
        _token_cache.clear()

WINDOWS: dict[str, int] = {
    "claude": 1_000_000,
    "claude-haiku": 200_000,
    "gpt-4o": 128_000,
    "gpt-5": 400_000,
    "gpt-5.6": 1_050_000,
    "gemini": 1_000_000,
    "gemini-2m": 2_000_000,
}

DEFAULT_WINDOW = "claude"

try:
    import tiktoken as _tiktoken  # type: ignore

    _ENC = _tiktoken.get_encoding("cl100k_base")
except Exception:
    _ENC = None


def _exact_tokens(text: str) -> int | None:
    if _ENC is None:
        return None
    try:
        return len(_ENC.encode(text))
    except Exception:
        return None


def window_name(window: str | None) -> str:
    """A known context window name (blank means the default), else ``ValueError``."""
    name = (window or "").strip() or DEFAULT_WINDOW
    if name not in WINDOWS:
        raise ValueError(f"unknown context window {name!r}; choose one of: {', '.join(sorted(WINDOWS))}")
    return name


def count_tokens(text: str, *, content_hash: str | None = None) -> tuple[int, str]:
    if not text:
        return 0, "heuristic"
    if content_hash is None:
        content_hash = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
    key = (content_hash, _ENC is not None)
    with _token_cache_lock:
        cached = _token_cache.get(key)
        if cached is not None:
            _token_cache.move_to_end(key)
            return cached
    exact = _exact_tokens(text)
    if exact is not None:
        result = (exact, "tiktoken")
    else:
        chars = len(text)
        words = len(text.split())
        h1 = chars / 4.0
        h2 = words * 1.3
        # Weighted blend reduces error on code-heavy bodies.
        heuristic = int(round((h1 * 0.7) + (h2 * 0.3)))
        result = (max(1, heuristic), "heuristic")
    with _token_cache_lock:
        _token_cache[key] = result
        _token_cache.move_to_end(key)
        while len(_token_cache) > MAX_TOKEN_CACHE:
            _token_cache.popitem(last=False)
    return result


def estimate(text: str, window: str = DEFAULT_WINDOW, *, content_hash: str | None = None) -> dict:
    tokens, method = count_tokens(text, content_hash=content_hash)
    chars = len(text)
    lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0) if text else 0
    win = WINDOWS.get(window, WINDOWS[DEFAULT_WINDOW])
    pct = (tokens / win * 100) if win else 0
    return {
        "tokens": tokens,
        "chars": chars,
        "lines": lines,
        "method": method,
        "window": window,
        "window_tokens": win,
        "pct_window": round(pct, 2),
        "has_tiktoken": _ENC is not None,
    }


def aggregate(skills: list[dict], window: str = DEFAULT_WINDOW) -> dict:
    window_tokens = WINDOWS[window]
    total = sum(s.get("tokens", 0) for s in skills)
    largest = sorted(skills, key=lambda s: s.get("tokens", 0), reverse=True)[:5]
    return {
        "total_tokens": total,
        "avg_tokens": total // len(skills) if skills else 0,
        "max_tokens": max((s.get("tokens", 0) for s in skills), default=0),
        "count": len(skills),
        "largest": [{"name": s.get("name"), "tokens": s.get("tokens", 0), "scope": s.get("scope")} for s in largest],
        "has_tiktoken": _ENC is not None,
        "window": window,
        "window_tokens": window_tokens,
        "pct_window": round(total / window_tokens * 100, 1),
    }


def format_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)
