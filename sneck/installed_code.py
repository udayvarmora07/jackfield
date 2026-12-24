"""Hidden-code evidence for skills already sitting in the library and agent folders.

Import, install and update scan a skill before it lands. This looks at what is
already there. It reads files only, and an empty answer is not a safety verdict.
"""

from __future__ import annotations

from .hygiene_base import make_finding, record_fs_path
from .import_check import FINDING_TEXT
from .report_text import bounded_text
from .risk import hidden_code_scan, risk_file_listing

CATEGORY = "installed-hidden-code"
UNREAD_CATEGORY = "installed-code-unread"
MAX_READ_BYTES = 128 * 1024 * 1024
MAX_FILES = 50_000
MAX_NAMED = 50
MAX_EVIDENCE = 10
#: One of these is enough to list the skill. ``run-first`` and ``unread-script``
#: are ordinary on their own, so they count only together.
_ALONE = frozenset({"remote-exec", "decoded-exec", "decode-and-run", "bundled-package"})
_TOGETHER = frozenset({"run-first", "unread-script"})
_UNREADABLE = ("link_escape", "document_missing", "decode_error", "_filesystem_unavailable")
_POLICY = ("Checks for a few known ways to hide code. Finding nothing does not mean a skill is safe. "
           "Skills inside plugins and skills served by MCP servers are not covered.")


def _counts(item: dict) -> bool:
    """A low finding is a mention; a script left unread by file count still matters."""
    return item["severity"] != "low" or item["kind"] == "unread-script"


def _worth_showing(findings: list[dict]) -> bool:
    kinds = {item["kind"] for item in filter(_counts, findings)}
    return bool(kinds & _ALONE) or kinds >= _TOGETHER


def _finding(record: dict, findings: list[dict], partly: bool) -> dict:
    ranked = sorted(filter(_counts, findings), key=lambda item: item["severity"] != "high")
    return make_finding(
        CATEGORY, "warning", "heuristic",
        f"{record.get('name', '')} may run code you can’t see",
        "This installed skill matches a pattern used to hide code from a reader. "
        "Ordinary skills can match too, so read the lines before deciding.",
        [record],
        {"signals": [{"kind": item["kind"], "severity": item["severity"], "text": FINDING_TEXT[item["kind"]],
                      "evidence": item["evidence"], "why": item["why"]}
                     for item in ranked[:MAX_EVIDENCE]],
         "signals_total": len(ranked), "partly_read": partly},
        "Open the skill and read the named files before an agent uses it. If you don’t trust it, turn it off or remove it.",
    )


def _unread_code(findings: list[dict], entries: list[dict]) -> bool:
    """Images and plain data are never read, so only a skipped script or listing counts."""
    return (any(item["kind"] == "unread-script" for item in findings)
            or any(entry.get("truncated") or entry.get("incomplete") for entry in entries))


def _inspect(record: dict) -> tuple[list[dict], bool, int, int] | None:
    """Findings, whether code went unread, bytes and files; ``None`` for an unreadable folder."""
    path = record_fs_path(record)
    if path is None or any(record.get(key) for key in _UNREADABLE):
        return None
    try:
        folder = path.resolve(strict=True)
        if not folder.is_dir():
            return None
        entries = risk_file_listing(folder)
    except (OSError, RuntimeError, ValueError):
        return None
    findings = hidden_code_scan({
        "body": record.get("body"), "description": record.get("description"),
        "frontmatter_extensions": record.get("frontmatter_extensions"), "files": entries,
    })
    return findings, _unread_code(findings, entries), sum(int(entry.get("read_bytes") or 0) for entry in entries), len(entries)


def _unread_finding(records: list[dict]) -> list[dict]:
    if not records:
        return []
    count = f"{len(records)} skill has" if len(records) == 1 else f"{len(records)} skills have"
    return [make_finding(
        UNREAD_CATEGORY, "info", "observed", f"{count} scripts that were not checked",
        "The hidden-code check reads a limited number and size of files in each skill, so some scripts here went unread.",
        records, {"skills": len(records)},
        "Read the scripts in these skills yourself if you don’t know where they came from.",
    )]


def _names(records: list[dict]) -> dict:
    return {"total": len(records), "names": [
        {"name": bounded_text(record.get("name", ""), 128), "scope": bounded_text(record.get("scope", ""), 128)}
        for record in records[:MAX_NAMED]]}


def installed_code_section(records: list[dict]) -> tuple[dict, list[dict]]:
    """*records* are prepared hygiene records, one per physical folder."""
    findings: list[dict] = []
    partly: list[dict] = []
    skipped: list[dict] = []
    read_bytes = files = checked = 0
    for record in records:
        seen = _inspect(record) if read_bytes < MAX_READ_BYTES and files < MAX_FILES else None
        if seen is None:
            skipped.append(record)
            continue
        signals, unread, size, count = seen
        read_bytes += size
        files += count
        checked += 1
        if unread:
            partly.append(record)
        if _worth_showing(signals):
            findings.append(_finding(record, signals, unread))
    return {
        "policy": _POLICY,
        "skills": len(records),
        "checked": checked,
        "flagged": len(findings),
        "partly_checked": _names(partly),
        "not_checked": _names(skipped),
        "limits": {"max_read_bytes": MAX_READ_BYTES, "max_files": MAX_FILES, "max_named": MAX_NAMED},
    }, findings + _unread_finding(partly)


__all__ = ["CATEGORY", "UNREAD_CATEGORY", "installed_code_section"]
