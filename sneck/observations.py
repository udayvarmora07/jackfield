"""Non-persisted observations for skill documents and frontmatter."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from .clock import now_iso

GLOBAL_LABEL = "Global"
GLOBAL_CONSUMER = "skills-manager"

PORTABLE_FRONTMATTER_KEYS = frozenset(
    {
        "name",
        "description",
        "license",
        "compatibility",
        "version",
        "allowed-tools",
        "metadata",
    }
)


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _document_directory(skill_dir: Path | str) -> str:
    # ``str(Path)`` is the normalized spelling callers have always seen; avoid
    # copying a Path through ``Path(skill_dir)`` (which reparses every row).
    return str(skill_dir) if isinstance(skill_dir, Path) else str(Path(skill_dir))


def document_observations(
    skill_dir: Path | str,
    text: str,
    frontmatter: dict,
    *,
    content_hash: str | None = None,
    normalized_path: str | None = None,
) -> dict:
    portable = {key: value for key, value in frontmatter.items() if key in PORTABLE_FRONTMATTER_KEYS}
    extensions = {key: value for key, value in frontmatter.items() if key not in PORTABLE_FRONTMATTER_KEYS}
    if content_hash is None:
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if normalized_path is None:
        directory = _document_directory(skill_dir)
    else:
        directory = normalized_path
    return {
        "portable_frontmatter": portable,
        "frontmatter_extensions": extensions,
        "content_hash": content_hash,
        "metadata_hash": hashlib.sha256(_canonical_json(frontmatter)).hexdigest(),
        "observed_at": now_iso(),
        "provenance": {
            "path": directory,
            "scope": None,
            "consumer": None,
        },
    }


def stamp_provenance(record: dict, scope: str, consumer: str | None) -> None:
    if isinstance(record.get("provenance"), dict):
        record["provenance"]["scope"] = scope
        record["provenance"]["consumer"] = consumer