"""AI provider presets, stored settings, API-key policy and base-URL rules.

Owns ``<data>/ai/settings.json`` and decides which key may go to which
endpoint.  The key is returned only by ``resolve_config``, for the transport;
nothing here logs or serializes it.
"""
from __future__ import annotations

import json
import os
import re
import threading
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

from . import key_support
from .ai_errors import AiError
from .ai_ledger import ai_dir, usage_summary
from .ai_parse import bounded_int
from .atomic_io import atomic_write_text, mutation_lock
from .path_safety import mkdir_private
from .report_text import is_printable_ascii_token


_EFFORT_MODEL_RE = re.compile(
    r"^claude-(?:(?:fable|mythos)-|(?:opus|sonnet|haiku)-[5-9]|opus-4-[5-9]|sonnet-4-6)")
_REASONING_MODEL_RE = re.compile(r"^(?:gpt-5|o[1-9])(?!.*chat)")
_OBSERVED_REASONING_MODELS = frozenset({"deepseek/deepseek-v4.1-flash", "meta/muse-ember"})


def _openai_reasoning(model: str) -> bool:
    return bool(_REASONING_MODEL_RE.match(model))


#: Provider presets.  ``kind`` picks the request shape; ``env`` is checked
#: before the stored key; ``key`` says whether a key is required.  The optional
#: predicates over a model id (see ``quirk``) are this table's description of
#: provider behaviour: ``thinks`` (thinking shares the output allowance with the
#: answer), ``reasoning_effort`` (sends ``reasoning_effort``) and
#: ``cache_breakpoint`` (OpenRouter caches Claude only behind an explicit breakpoint).
PROVIDERS: dict[str, dict] = {
    "anthropic": {
        "label": "Anthropic (Claude)", "kind": "anthropic",
        "base_url": "https://api.anthropic.com", "env": ("ANTHROPIC_API_KEY",),
        "key": True, "suggested_models": ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"),
        "thinks": lambda model: bool(_EFFORT_MODEL_RE.match(model)),
    },
    "openai": {
        "label": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1",
        "env": ("OPENAI_API_KEY",), "key": True, "suggested_models": (),
        "json_mode": True, "max_tokens_field": "max_completion_tokens",
        "thinks": lambda model: _openai_reasoning(model) or model in _OBSERVED_REASONING_MODELS,
        "reasoning_effort": _openai_reasoning,
    },
    "openrouter": {
        "label": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1",
        "env": ("OPENROUTER_API_KEY",), "key": True, "suggested_models": (),
        "cache_breakpoint": lambda model: model.startswith("anthropic/"),
    },
    "gemini": {
        "label": "Google Gemini", "kind": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "env": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "key": True, "suggested_models": (),
        "json_mode": True,
    },
    "ollama": {
        "label": "Ollama (local)", "kind": "openai", "base_url": "http://127.0.0.1:11434/v1",
        "env": (), "key": False, "local": True, "suggested_models": (), "json_mode": True,
    },
    "lmstudio": {
        "label": "LM Studio (local)", "kind": "openai", "base_url": "http://127.0.0.1:1234/v1",
        "env": (), "key": False, "local": True, "suggested_models": (),
    },
    "custom": {
        "label": "Other OpenAI-compatible endpoint", "kind": "openai", "base_url": "",
        "env": (), "key": False, "suggested_models": (),
    },
}

DEFAULT_RUN_TOKENS = 300_000
DEFAULT_DAY_TOKENS = 2_000_000
MAX_CAP_TOKENS = 50_000_000
MAX_KEY_CHARS = 512
MAX_MODEL_CHARS = 200
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$")
_SETTINGS_LOCK = threading.Lock()


def _settings_path(data_dir: Path) -> Path:
    return ai_dir(data_dir) / "settings.json"


#: Refused by name rather than read as unset: a default must not quietly replace a cap or an endpoint.
_STORED_TYPES: dict[str, type | tuple[type, ...]] = {"provider": str, "model": str, "base_url": str, "api_key": str,
                 "max_run_tokens": (int, float), "max_day_tokens": (int, float)}


def _typed_settings(data, path: Path) -> dict:
    if not isinstance(data, dict):
        return {}
    wrong = [key for key, kind in _STORED_TYPES.items() if not isinstance(data.get(key), (kind, type(None)))]
    if wrong:
        raise AiError(f"AI settings have the wrong kind of value for {', '.join(wrong)}; fix or delete {path}",
                      "ai-settings")
    return data


def _read_settings(data_dir: Path) -> dict:
    path = _settings_path(data_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise AiError(f"cannot read AI settings: {exc.strerror or exc}", "ai-settings") from None
    except (ValueError, RecursionError):
        raise AiError("AI settings file is not valid JSON; fix or delete "
                      f"{path}", "ai-settings") from None
    return _typed_settings(data, path)


def _write_settings(data_dir: Path, data: dict) -> None:
    directory = mkdir_private(ai_dir(data_dir))
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    path = _settings_path(data_dir)
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _valid_base_url(url: str, *, local_only: bool = False) -> str:
    url = url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise AiError("base URL must be an http(s) URL", "ai-settings")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise AiError("base URL must not carry credentials, a query or a fragment",
                      "ai-settings")
    loopback = _is_loopback(parsed.hostname)
    if parsed.scheme == "http" and not loopback:
        raise AiError("plain http is allowed only for a loopback endpoint; use https",
                      "ai-settings")
    if local_only and not loopback:
        raise AiError("a local provider must use a loopback address", "ai-settings")
    return url


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def quirk(config: dict, name: str) -> bool:
    if name in config.get("quirks", ()):
        return True
    predicate = PROVIDERS.get(config["provider"], {}).get(name)
    return bool(predicate and predicate(config["model"]))


def _cap(value, default: int, name: str) -> int:
    if value is None or value == "":
        return default
    return bounded_int(value, 1_000, MAX_CAP_TOKENS,
                       f"{name} must be an integer between 1000 and {MAX_CAP_TOKENS}", "ai-settings")


#: Operator opt-in: the one custom endpoint an environment key may be sent to.
#: It lives in the server's own environment, which no API caller can change.
ENV_KEY_ENDPOINT_VAR = "SNECK_AI_ENV_KEY_ENDPOINT"
#: Earlier names, newest first; the first one that is set (even blank) decides.
LEGACY_ENV_KEY_ENDPOINT_VARS = ("JACKFIELD_AI_ENV_KEY_ENDPOINT", "SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT")
LEGACY_ENV_KEY_ENDPOINT_VAR = LEGACY_ENV_KEY_ENDPOINT_VARS[-1]


def _env_key_allowed(spec: dict, stored: dict) -> bool:
    """May an environment key go to the configured endpoint?

    Only to the provider's own default endpoint, or to the one endpoint named in
    ``SNECK_AI_ENV_KEY_ENDPOINT`` (or ``JACKFIELD_AI_ENV_KEY_ENDPOINT``, then
    ``SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT``, when unset). Otherwise any caller of the settings API could point ``base_url``
    at itself and receive ``OPENAI_API_KEY`` on the next call.
    """
    endpoint = (stored.get("base_url") or spec.get("base_url") or "").rstrip("/")
    if endpoint == (spec.get("base_url") or "").rstrip("/"):
        return True
    name = next((v for v in (ENV_KEY_ENDPOINT_VAR, *LEGACY_ENV_KEY_ENDPOINT_VARS) if v in os.environ), ENV_KEY_ENDPOINT_VAR)
    opted_in = os.environ.get(name, "").strip().rstrip("/")
    return bool(opted_in) and opted_in == endpoint


def _env_key(spec: dict, stored: dict) -> tuple[str | None, str]:
    if not _env_key_allowed(spec, stored):
        return None, ""
    for name in spec.get("env", ()):
        value = os.environ.get(name, "").strip()
        if value:
            return value, name
    return None, ""


def _key_source(provider: str, stored: dict) -> tuple[str | None, str]:
    spec = PROVIDERS.get(provider, {})
    value, name = _env_key(spec, stored)
    if value:
        return value, f"env:{name}"
    key = stored.get("api_key")
    if isinstance(key, str) and key:
        return key, "settings"
    return None, "none"


def _provider_list() -> list[dict]:
    return [{"id": pid, "label": spec["label"], "needs_key": spec["key"],
             "local": bool(spec.get("local")), "env": list(spec.get("env", ())),
             "default_base_url": spec["base_url"],
             "suggested_models": list(spec.get("suggested_models", ()))}
            for pid, spec in PROVIDERS.items()]


def _key_hint(key: str | None) -> str:
    """The settings page must keep opening for an unusable key, so it shows no hint for one."""
    if not key or not is_printable_ascii_token(key):
        return ""
    return f"…{key[-4:]}" if len(key) >= 12 else "set"


def public_settings(data_dir: Path) -> dict:
    """Settings as the UI may see them: never the key, only where it comes from."""
    stored = _read_settings(data_dir)
    provider = stored.get("provider") if stored.get("provider") in PROVIDERS else None
    key, source = _key_source(provider, stored) if provider else (None, "none")
    hint = _key_hint(key)
    return {
        "configured": bool(provider and stored.get("model")
                           and (key or not PROVIDERS[provider]["key"])),
        "provider": provider,
        "model": stored.get("model") or "",
        "base_url": stored.get("base_url") or (PROVIDERS[provider]["base_url"] if provider else ""),
        "key_source": source,
        "key_hint": hint,
        "max_run_tokens": stored.get("max_run_tokens") or DEFAULT_RUN_TOKENS,
        "max_day_tokens": stored.get("max_day_tokens") or DEFAULT_DAY_TOKENS,
        "providers": _provider_list(),
        "storage": "Keys typed here are stored in plain text in a file only your user "
                   "account can read; an environment variable always takes precedence.",
        "usage": usage_summary(data_dir),
        "consumers": [{"id": c, "label": key_support.label(c)} for c in key_support.known_consumers()],
    }


def validated_model(value) -> str:
    if not isinstance(value, str):
        raise AiError("model must be a string", "ai-settings")
    model = value.strip()
    if model and (len(model) > MAX_MODEL_CHARS or not _MODEL_RE.match(model)):
        raise AiError("model id contains characters a model id cannot have", "ai-settings")
    return model


def _validated_key(value) -> str:
    stripped = value.strip() if isinstance(value, str) else ""
    if len(stripped) > MAX_KEY_CHARS or not is_printable_ascii_token(stripped):
        raise AiError("the API key must be one line of printable ASCII without spaces", "ai-settings")
    return stripped


def _kept_key(stored: dict, payload: dict, endpoint: str, fresh: bool, spec: dict) -> str | None:
    """The key to store: a new one, or the old one only if provider and endpoint stay.

    A stored key follows neither a provider change nor an endpoint change, so
    redirecting the endpoint cannot quietly send the old key somewhere new.
    """
    if payload.get("api_key") not in (None, ""):
        return _validated_key(payload["api_key"])
    moved = endpoint != (stored.get("base_url") or spec["base_url"])
    return None if fresh or moved or payload.get("clear_key") is True else stored.get("api_key")


def _merged_settings(stored: dict, payload: dict) -> dict:
    provider = payload.get("provider", stored.get("provider"))
    if provider not in list(PROVIDERS):  # a list, so an object or array is refused, not a crash
        raise AiError(f"unknown provider {provider!r}; choose one of "
                      + ", ".join(PROVIDERS), "ai-settings")
    spec = PROVIDERS[provider]
    fresh = provider != stored.get("provider")
    result = {"provider": provider,
              "model": validated_model(payload.get("model", "" if fresh else stored.get("model", "")))}
    base = payload.get("base_url", None if fresh else stored.get("base_url"))
    if provider == "custom" or (base and base != spec["base_url"]):
        if not isinstance(base, str) or not base.strip():
            raise AiError("this provider needs a base URL", "ai-settings")
        result["base_url"] = _valid_base_url(base, local_only=bool(spec.get("local")))
    key = _kept_key(stored, payload, result.get("base_url", spec["base_url"]), fresh, spec)
    if key:
        result["api_key"] = key
    for field, default in (("max_run_tokens", DEFAULT_RUN_TOKENS), ("max_day_tokens", DEFAULT_DAY_TOKENS)):
        result[field] = _cap(payload.get(field, stored.get(field)), default, field)
    return result


def save_settings(data_dir: Path, payload: dict) -> dict:
    """Validate and persist settings; returns ``public_settings``.

    ``api_key``: a string sets it, omission keeps it, ``clear_key: true``
    removes it.  ``provider: null`` disables AI entirely and forgets the key.
    Changing the provider forgets the stored key, so a key is never sent to a
    provider it was not entered for.
    """
    if not isinstance(payload, dict):
        raise AiError("settings must be a JSON object", "ai-settings")
    with _SETTINGS_LOCK, mutation_lock(_settings_path(data_dir)):
        if "provider" in payload and payload["provider"] is None:
            _write_settings(data_dir, {})
        else:
            _write_settings(data_dir, _merged_settings(_read_settings(data_dir), payload))
    return public_settings(data_dir)


def _missing_key_message(spec: dict, stored: dict) -> str:
    envs = [name for name in spec.get("env", ()) if os.environ.get(name, "").strip()]
    if envs and not _env_key_allowed(spec, stored):
        endpoint = (stored.get("base_url") or spec["base_url"]).rstrip("/")
        return (f"{envs[0]} is only sent to {spec['label']}'s default endpoint. Store a key "
                f"for {endpoint} in AI settings, or set {ENV_KEY_ENDPOINT_VAR}={endpoint} "
                "in the server's environment to allow it.")
    names = " or ".join(spec.get("env", ())) or "an API key"
    return f"{spec['label']} needs an API key: add one in AI settings or set {names}."


def _checked_key(key: str | None, source: str) -> str | None:
    """Refuse a key that cannot be sent as one header value, without echoing any of it."""
    if key and not is_printable_ascii_token(key):
        if source.startswith("env:"):
            raise AiError(f"{source[len('env:'):]} contains a line break, a space or a character "
                          "that is not plain ASCII; fix or remove that environment variable, "
                          "or store a valid key in AI settings", "ai-settings")
        raise AiError("the stored API key contains a line break, a space or a character that is "
                      "not plain ASCII; re-enter it in AI settings", "ai-settings")
    return key


def resolve_config(data_dir: Path) -> dict:
    """The full call configuration, key included.  Never serialize this."""
    stored = _read_settings(data_dir)
    provider = stored.get("provider")
    if provider not in PROVIDERS or not stored.get("model"):
        raise AiError("AI features are off. Choose a provider and model in Advanced → Settings "
                      "→ AI service first.", "ai-not-configured", 409)
    spec = PROVIDERS[provider]
    key, source = _key_source(provider, stored)
    key = _checked_key(key, source)
    if spec["key"] and not key:
        raise AiError(_missing_key_message(spec, stored), "ai-not-configured", 409)
    return {
        "provider": provider, "kind": spec["kind"], "label": spec["label"],
        "model": stored["model"], "base_url": stored.get("base_url") or spec["base_url"],
        "key": key, "json_mode": bool(spec.get("json_mode")),
        "max_tokens_field": spec.get("max_tokens_field", "max_tokens"),
        "max_run_tokens": stored.get("max_run_tokens") or DEFAULT_RUN_TOKENS,
        "max_day_tokens": stored.get("max_day_tokens") or DEFAULT_DAY_TOKENS,
        "local": bool(spec.get("local")) or _is_loopback(
            urlparse(stored.get("base_url") or spec["base_url"]).hostname or ""),
    }
