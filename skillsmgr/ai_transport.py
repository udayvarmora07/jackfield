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
import time
import urllib.error
import urllib.request

from .ai_errors import AiError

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
_EFFORT_MODEL_RE = re.compile(
    r"^claude-(?:(?:fable|mythos)-|(?:opus|sonnet|haiku)-[5-9]|opus-4-[5-9]|sonnet-4-6)")
_REASONING_MODEL_RE = re.compile(r"^(?:gpt-5|o[1-9])(?!.*chat)")
_OBSERVED_REASONING_MODELS = frozenset({"deepseek/deepseek-v4.1-flash", "meta/muse-ember"})

#: Called before each retry; ``AiRun`` sets it to notice a disconnected client.
retry_hook = contextvars.ContextVar("ai_retry_hook", default=None)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise AiError(f"the provider redirected the request (HTTP {code}); "
                      "redirects are refused so the key cannot leak", "ai-provider", 502)


_OPENER = urllib.request.build_opener(_NoRedirect)


class _Transient(Exception):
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
    """POST with bounded retries for transient failures (429/5xx/529, network)."""
    for attempt in range(MAX_RETRIES + 1):
        try:
            return _post_once(url, headers, body, timeout)
        except _Transient as exc:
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


def _http_failure(exc: urllib.error.HTTPError) -> AiError | _Transient:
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
        return _Transient(error, _retry_after(exc.headers))
    return error


def _post_once(url: str, headers: dict, body: dict, timeout: float) -> dict:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST",
                                     headers={**headers, "Content-Type": "application/json",
                                              "User-Agent": "jackfield-ai/1"})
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
        raise _Transient(AiError(f"could not reach the provider: {reason}",
                                 "ai-provider", 502)) from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise AiError("the provider's answer was too large", "ai-provider", 502)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise AiError("the provider's answer was not JSON", "ai-provider", 502) from None


def _error_codes(err) -> set:
    if not isinstance(err, dict):
        return set()
    details = err.get("details") if isinstance(err.get("details"), dict) else {}
    return {v for v in (err.get("type"), err.get("code"), details.get("error_code"))
            if isinstance(v, str)}


def _error_info(raw: bytes) -> tuple[str, set]:
    """A safe, short provider message plus the machine codes it carried."""
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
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


def _thinks(config: dict) -> bool:
    """Models whose thinking shares the output allowance with the answer."""
    if config["provider"] == "anthropic":
        return bool(_EFFORT_MODEL_RE.match(config["model"]))
    return config["provider"] == "openai" and (
        bool(_REASONING_MODEL_RE.match(config["model"])) or config["model"] in _OBSERVED_REASONING_MODELS)


def output_allowance(config: dict, max_output: int) -> int:
    return max_output + (THINKING_HEADROOM if _thinks(config) else 0)


def positive_int(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _anthropic_content(user: str, prefix: str):
    """A stable ``prefix`` becomes its own cached block; the rest follows it."""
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
    if _thinks(config):
        body["output_config"] = {"effort": "low"}
        body["max_tokens"] = output_allowance(config, max_output)
    return body


def _anthropic_text(data: dict) -> tuple[str, bool, bool]:
    if data.get("stop_reason") == "refusal":
        raise AiError("the model refused this request", "ai-refused", 502)
    blocks = [b for b in (data.get("content") if isinstance(data.get("content"), list) else [])
              if isinstance(b, dict)]
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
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


def _openai_usage(usage: dict) -> dict:
    details = usage.get("prompt_tokens_details")
    cached = positive_int(details.get("cached_tokens")) if isinstance(details, dict) else 0
    return {"input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"), "cached_input_tokens": cached}


def _openai_user(config: dict, user: str, prefix: str):
    """The user message; OpenRouter caches Claude only behind an explicit breakpoint."""
    if prefix and config["provider"] == "openrouter" and config["model"].startswith("anthropic/"):
        return _anthropic_content(user, prefix)
    # Automatic prefix caching needs the stable part first; it already is.
    return prefix + user


def _openai_body(config: dict, system: str, user: str, max_output: int, prefix: str) -> dict:
    body = {"model": config["model"],
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": _openai_user(config, user, prefix)}],
            config["max_tokens_field"]: max_output}
    if _thinks(config):
        if _REASONING_MODEL_RE.match(config["model"]):
            body["reasoning_effort"] = "low"
        body[config["max_tokens_field"]] = output_allowance(config, max_output)
    if config["json_mode"]:
        body["response_format"] = {"type": "json_object"}
    return body


def _openai_text(data: dict, config: dict) -> tuple[str, bool, bool]:
    choices = data.get("choices") if isinstance(data.get("choices"), list) else []
    first = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    text = message.get("content") if isinstance(message.get("content"), str) else ""
    if not text and message.get("refusal"):
        raise AiError("the model refused this request", "ai-refused", 502)
    truncated = first.get("finish_reason") == "length"
    return text, truncated, bool(truncated and not text.strip() and _thinks(config))


def _call_openai(config: dict, system: str, user: str, max_output: int,
                 prefix: str = "") -> tuple[str, dict]:
    headers = {"Authorization": "Bearer " + config["key"]} if config["key"] else {}
    data = _post(config["base_url"] + "/chat/completions", headers,
                 _openai_body(config, system, user, max_output, prefix), REQUEST_TIMEOUT)
    text, truncated, thought_out = _openai_text(data, config)
    return text, {**_openai_usage(data.get("usage") or {}), "truncated": truncated,
                  "thought_out": thought_out}


def call(config: dict, system: str, user: str, max_output: int,
         prefix: str = "") -> tuple[str, dict]:
    caller = _call_anthropic if config["kind"] == "anthropic" else _call_openai
    return caller(config, system, user, max_output, prefix)


def check_answer(usage: dict, json_output: bool) -> None:
    if usage.get("thought_out"):
        raise AiError(_THOUGHT_OUT, "ai-bad-output", 502)
    if usage.get("truncated") and json_output:
        raise AiError("the model's answer was cut off; try fewer items per run",
                      "ai-bad-output", 502)
