"""The provider call: request shapes, retries and answer checks.

Speaks Anthropic Messages and OpenAI-compatible chat completions with the
standard library.  Redirects are refused so a key cannot leak to another
host; transient failures are retried a bounded number of times; spend-limit
errors are final.  Nothing here knows about budgets or settings: it takes the
resolved ``config`` dict and returns ``(text, usage)``.
"""
from __future__ import annotations

import contextvars
import json
import re
import threading
import time
import urllib.error
import urllib.request
from typing import TypeGuard

from .ai_errors import AiError
from .ai_settings import quirk

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT = 120.0
#: Transient provider failures are retried this many times (as the official
#: SDKs do), waiting ``retry-after`` when sent, never longer than the cap.
MAX_RETRIES = 2
MAX_RETRY_WAIT = 20.0
_RETRY_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504, 529})
#: Error codes that mean "out of money or over a spend limit": retrying them
#: cannot succeed, so they are final even on a 429.
_FINAL_ERROR_CODES = frozenset({
    "insufficient_quota", "enforced_spend_limit_reached", "credit_balance_exhausted",
    "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
    "organization_usage_limit_exceeded", "billing_hard_limit_reached"})
#: Extra output allowance for models that think before answering; their
#: thinking counts against the same ``max_tokens`` as the JSON answer.
THINKING_HEADROOM = 4_096

#: Called before each retry; ``AiRun`` sets it to notice a disconnected client.
retry_hook: contextvars.ContextVar = contextvars.ContextVar("ai_retry_hook", default=None)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise AiError(f"the provider redirected the request (HTTP {code}); "
                      "redirects are refused so the key cannot leak", "ai-provider", 502)


class _LazyOpener:
    """The redirect-refusing opener, built on the first request.

    ``build_opener`` creates a TLS context and loads the system CA store (about
    15 ms), which every ``sneck webui`` start and AI-free command used to pay
    at import time.
    """

    def __init__(self) -> None:
        self._opener: urllib.request.OpenerDirector | None = None
        self._lock = threading.Lock()

    def open(self, request, timeout=None):
        opener = self._opener
        if opener is None:
            with self._lock:
                if self._opener is None:
                    self._opener = urllib.request.build_opener(_NoRedirect)
                opener = self._opener
        return opener.open(request, timeout=timeout)


_OPENER = _LazyOpener()


class Transient(Exception):
    """A provider failure worth retrying; ``error`` is what to raise if it persists."""

    def __init__(self, error: AiError, retry_after: float | None = None):
        super().__init__(str(error))
        self.error = error
        self.retry_after = retry_after


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _retry_wait(retry_after: float | None, attempt: int) -> float:
    wait = retry_after if retry_after is not None else float(2 ** attempt)
    return max(0.0, min(wait, MAX_RETRY_WAIT))


def _post(url: str, headers: dict, body: dict, timeout: float) -> dict:
    for attempt in range(MAX_RETRIES + 1):
        try:
            return post_once(url, headers, body, timeout)
        except Transient as exc:
            if attempt == MAX_RETRIES:
                raise exc.error from None
            hook = retry_hook.get()
            if hook is not None:
                hook()
            _sleep(_retry_wait(exc.retry_after, attempt))
    raise AssertionError("unreachable")  # pragma: no cover


def _retry_after(headers) -> float | None:
    try:
        value = float(headers.get("retry-after", ""))
    except (TypeError, ValueError, AttributeError):
        return None
    return value if value >= 0 else None


def _http_failure(exc: urllib.error.HTTPError) -> AiError | Transient:
    try:
        detail, codes = _error_info(exc.read(64_000))
    except Exception:  # noqa: BLE001 - the status alone is still a clean answer
        detail, codes = "", set()
    final = bool(codes & _FINAL_ERROR_CODES)
    hint = {401: "the key was rejected", 403: "the key is not allowed to use this model",
            404: "the model or endpoint was not found",
            429: "out of credit or over a spend limit (not retried)" if final
            else "rate limited"}.get(exc.code, "the provider returned an error")
    error = AiError(f"{hint} (HTTP {exc.code}){': ' + detail if detail else ''}",
                    "ai-provider", 502)
    if exc.code in _RETRY_STATUSES and not final:
        return Transient(error, _retry_after(exc.headers))
    return error


def _check_header_values(headers: dict) -> None:
    """Refuse a header value http.client would reject, without echoing any of it.

    ``post_once`` takes its headers from the caller, so a bad key reaching it
    by a future path must fail here, before a request or connection is built.
    """
    for value in headers.values():
        if not isinstance(value, str) or not value.isascii() or "\r" in value or "\n" in value:
            raise AiError("a provider request header value is invalid", "ai-provider", 502)


def post_once(url: str, headers: dict, body: dict, timeout: float) -> dict:
    _check_header_values(headers)
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST",
                                     headers={**headers, "Content-Type": "application/json",
                                              "User-Agent": "sneck-ai/1"})
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        with exc:
            failure = _http_failure(exc)
        raise failure from None
    except AiError:
        raise
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        reason = getattr(exc, "reason", exc)
        raise Transient(AiError(f"could not reach the provider: {reason}",
                                 "ai-provider", 502)) from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise AiError("the provider's answer was too large", "ai-provider", 502)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise AiError("the provider's answer was not JSON", "ai-provider", 502) from None


def _error_codes(err) -> set:
    if not isinstance(err, dict):
        return set()
    details = err.get("details")
    details = details if isinstance(details, dict) else {}
    return {v for v in (err.get("type"), err.get("code"), details.get("error_code"))
            if isinstance(v, str)}


def _error_info(raw: bytes) -> tuple[str, set]:
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return "", set()
    err = data.get("error") if isinstance(data, dict) else None
    message = err.get("message") if isinstance(err, dict) else err
    if not isinstance(message, str):
        return "", _error_codes(err)
    message = re.sub(r"[\x00-\x1f\x7f]", " ", message)
    # Never echo anything shaped like a key back to the UI.
    message = re.sub(r"(sk|key|AIza)[-_A-Za-z0-9]{12,}", "[redacted]", message)
    return message[:300], _error_codes(err)


_THOUGHT_OUT = ("the model spent its whole output allowance thinking and wrote no answer; "
                "try again, choose fewer items per run, or pick a faster model")


def output_allowance(config: dict, max_output: int) -> int:
    return max_output + (THINKING_HEADROOM if quirk(config, "thinks") else 0)


def positive_int(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _anthropic_content(user: str, prefix: str):
    if not prefix:
        return user
    return [{"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": user}]


def _anthropic_usage(usage: dict) -> dict:
    # ``input_tokens`` excludes cache reads and writes; the caps count all three.
    cached = positive_int(usage.get("cache_read_input_tokens"))
    total = (positive_int(usage.get("input_tokens")) + positive_int(usage.get("cache_creation_input_tokens"))
             + cached)
    return {"input_tokens": total if isinstance(usage.get("input_tokens"), int) else None,
            "output_tokens": usage.get("output_tokens"), "cached_input_tokens": cached}


def _anthropic_body(config: dict, system: str, user: str, max_output: int, prefix: str) -> dict:
    body = {"model": config["model"], "max_tokens": max_output, "system": system,
            "messages": [{"role": "user", "content": _anthropic_content(user, prefix)}]}
    if quirk(config, "thinks"):
        body["output_config"] = {"effort": "low"}
        body["max_tokens"] = output_allowance(config, max_output)
    return body


def _is_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str)


def _anthropic_text(data: dict) -> tuple[str, bool, bool]:
    if data.get("stop_reason") == "refusal":
        raise AiError("the model refused this request", "ai-refused", 502)
    content = data.get("content")
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    texts = [b.get("text") for b in blocks if b.get("type") == "text"]
    text = "".join(filter(_is_text, texts))
    truncated = data.get("stop_reason") == "max_tokens"
    thought_out = truncated and not text.strip() and any(b.get("type") == "thinking" for b in blocks)
    return text, truncated, thought_out


def _call_anthropic(config: dict, system: str, user: str, max_output: int,
                    prefix: str = "") -> tuple[str, dict]:
    headers = {"anthropic-version": "2023-06-01"}
    if config["key"]:
        headers["x-api-key"] = config["key"]
    data = _post(config["base_url"] + "/v1/messages", headers,
                 _anthropic_body(config, system, user, max_output, prefix), REQUEST_TIMEOUT)
    text, truncated, thought_out = _anthropic_text(data)
    return text, {**_anthropic_usage(data.get("usage") or {}), "truncated": truncated,
                  "thought_out": thought_out}


def openai_usage(usage: dict) -> dict:
    details = usage.get("prompt_tokens_details")
    cached = positive_int(details.get("cached_tokens")) if isinstance(details, dict) else 0
    return {"input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"), "cached_input_tokens": cached}


def _openai_user(config: dict, user: str, prefix: str):
    """The user message; OpenRouter caches Claude only behind an explicit breakpoint."""
    if prefix and quirk(config, "cache_breakpoint"):
        return _anthropic_content(user, prefix)
    # Automatic prefix caching needs the stable part first; it already is.
    return prefix + user


def openai_body(config: dict, system: str, user: str, max_output: int, prefix: str) -> dict:
    body = {"model": config["model"],
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": _openai_user(config, user, prefix)}],
            config["max_tokens_field"]: max_output}
    if quirk(config, "thinks"):
        if quirk(config, "reasoning_effort"):
            body["reasoning_effort"] = "low"
        body[config["max_tokens_field"]] = output_allowance(config, max_output)
    if config["json_mode"]:
        body["response_format"] = {"type": "json_object"}
    return body


def openai_text(data: dict, config: dict) -> tuple[str, bool, bool]:
    choices = data.get("choices") if isinstance(data.get("choices"), list) else []
    first = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = first.get("message")
    message = message if isinstance(message, dict) else {}
    text = message.get("content")
    text = text if isinstance(text, str) else ""
    if not text and message.get("refusal"):
        raise AiError("the model refused this request", "ai-refused", 502)
    truncated = first.get("finish_reason") == "length"
    return text, truncated, bool(truncated and not text.strip() and quirk(config, "thinks"))


def _call_openai(config: dict, system: str, user: str, max_output: int,
                 prefix: str = "") -> tuple[str, dict]:
    headers = {"Authorization": "Bearer " + config["key"]} if config["key"] else {}
    data = _post(config["base_url"] + "/chat/completions", headers,
                 openai_body(config, system, user, max_output, prefix), REQUEST_TIMEOUT)
    text, truncated, thought_out = openai_text(data, config)
    return text, {**openai_usage(data.get("usage") or {}), "truncated": truncated,
                  "thought_out": thought_out}


def call(config: dict, system: str, user: str, max_output: int,
         prefix: str = "") -> tuple[str, dict]:
    caller = _call_anthropic if config["kind"] == "anthropic" else _call_openai
    return caller(config, system, user, max_output, prefix)


def check_answer(usage: dict, json_output: bool) -> None:
    if usage.get("error"):
        raise usage["error"]
    if usage.get("thought_out"):
        raise AiError(_THOUGHT_OUT, "ai-bad-output", 502)
    if usage.get("truncated") and json_output:
        raise AiError("the model's answer was cut off; try fewer items per run",
                      "ai-bad-output", 502)
