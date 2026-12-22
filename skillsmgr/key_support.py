"""Documented frontmatter key support per consumer, copied from ``docs/34``.

A key a consumer does not document has "no documented effect", which is different from
"rejected": only the claude.ai upload and Skills API surfaces are documented to reject
unknown keys.
"""

from __future__ import annotations

DOCUMENTED_KEYS: dict[str, dict] = {
    "claude-code": {
        "label": "Claude Code",
        "source": "https://code.claude.com/docs/en/skills",
        "keys": (
            "name",
            "description",
            "when_to_use",
            "argument-hint",
            "arguments",
            "disable-model-invocation",
            "user-invocable",
            "allowed-tools",
            "disallowed-tools",
            "model",
            "effort",
            "context",
            "agent",
            "background",
            "hooks",
            "paths",
            "shell",
            "metadata",
            "license",
            "compatibility",
        ),
        "unknown_keys": "ignores unrecognized keys without reporting an error",
    },
    "claude.ai-api": {
        "label": "Claude.ai / Skills API",
        "source": "https://code.claude.com/docs/en/skills",
        "keys": (
            "name",
            "description",
            "license",
            "compatibility",
            "metadata",
            "allowed-tools",
        ),
        "unknown_keys": "Other keys cause a hard error",
    },
    "codex": {
        "label": "Codex",
        "source": "https://learn.chatgpt.com/docs/build-skills",
        "keys": ("name", "description"),
        "note": "implicit invocation is set in agents/openai.yaml -> "
        "policy.allow_implicit_invocation",
    },
    "cursor": {
        "label": "Grok Build (formerly Cursor)",
        "source": "https://docs.grok.com/build/agents-window/skills",
        "keys": (
            "name",
            "description",
            "paths",
            "disable-model-invocation",
            "icon",
            "color",
            "metadata",
            "globs",
        ),
        "note": "legacy globs is still accepted as a fallback for paths",
    },
    "gemini": {
        "label": "Gemini CLI",
        "source": "https://geminicli.com/docs/cli/skills/",
        "keys": ("name", "description"),
    },
    "antigravity": {
        "label": "Antigravity",
        "source": "https://antigravity.google/docs/skills/",
        "keys": ("name", "description", "disable-slash-command"),
    },
    "opencode": {
        "label": "OpenCode",
        "source": "https://opencode.ai/docs/skills/",
        "keys": (
            "name",
            "description",
            "metadata.opencode/autoinvoke",
            "disable-model-invocation",
            "license",
            "compatibility",
        ),
        "note": "license/compatibility are accepted but not interpreted",
    },
    "cline": {
        "label": "Cline",
        "source": "https://docs.cline.bot/features/skills",
        "keys": ("name", "description"),
    },
    "kiro": {
        "label": "Kiro",
        "source": "https://kiro.dev/docs/skills/",
        "keys": ("name", "description", "license", "compatibility", "metadata"),
    },
    "amp": {
        "label": "Amp",
        "source": "https://ampcode.com/docs/customize/skills",
        "keys": ("name", "description", "mcpServers"),
        "note": "the page states its list is incomplete",
    },
    "roo": {
        "label": "Roo Code",
        "source": "https://roocodeinc.github.io/Roo-Code/features/skills",
        "keys": ("name", "description"),
    },
    "zed": {
        "label": "Zed",
        "source": "https://zed.dev/docs/ai/skills",
        "keys": ("name", "description", "disable-model-invocation"),
        "note": "other specification fields are planned but not yet supported",
    },
}


#: Keys with a documented behavioural effect in Claude Code. The hygiene finding reports one
#: only when it is in an instance's top-level frontmatter and the reader does not document it.
BEHAVIOURAL_KEYS = tuple(
    key for key in DOCUMENTED_KEYS["claude-code"]["keys"]
    if key not in ("name", "description", "metadata", "license", "compatibility"))


def known_consumers() -> tuple[str, ...]:
    return tuple(sorted(DOCUMENTED_KEYS))


def label(consumer: str) -> str:
    entry = DOCUMENTED_KEYS.get(consumer)
    return entry["label"] if entry else consumer


def source(consumer: str) -> str | None:
    entry = DOCUMENTED_KEYS.get(consumer)
    return entry["source"] if entry else None


def documented_keys(consumer: str) -> tuple[str, ...]:
    entry = DOCUMENTED_KEYS.get(consumer)
    return entry["keys"] if entry else ()


def documents(consumer: str, key: str) -> bool:
    """A dotted entry such as ``metadata.opencode/autoinvoke`` documents its top-level key
    (``metadata``), because that is the key a document carries.
    """
    for documented in documented_keys(consumer):
        if documented == key or documented.split(".", 1)[0] == key:
            return True
    return False


def documents_anywhere(key: str) -> bool:
    return any(documents(consumer, key) for consumer in DOCUMENTED_KEYS)


__all__ = [
    "BEHAVIOURAL_KEYS",
    "DOCUMENTED_KEYS",
    "documented_keys",
    "documents",
    "documents_anywhere",
    "known_consumers",
    "label",
    "source",
]
