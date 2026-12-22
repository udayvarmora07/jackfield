"""Rules to skills: read the instruction files Sneck already knows and sort their sections.

This is the thin file side of :mod:`rule_sections`. The file list, the size bound
and the rule for links that leave the project come from :mod:`conflicts`, so
there is one list. Nothing is written, and nothing is read outside that list.
A section's text is returned only when it is asked for by name, and only if the
file still has the bytes that were listed.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import conflicts, file_reads, paths, project_sets, rule_sections, tokens
from .errors import StoreError
from .project_sets import ProjectSetError
from .root_discovery import home_label

MAX_FILES = 16
MAX_SECTIONS_PER_FILE = 150
MAX_SECTIONS_TOTAL = 400
MAX_DRAFT_BYTES = 64 * 1024
MAX_LABEL = 512

_HASH = re.compile(r"[0-9a-f]{64}")
_MESSAGES = {
    "too-large": f"This file is over {conflicts.MAX_FILE_BYTES // 1024} KiB, so it is too large to read here.",
    "unreadable": "Sneck could not read this file.",
    "not-text": "This file is not plain UTF-8 text, so Sneck does not read it.",
    "outside-project": "This file is a link that leaves the project, so Sneck does not read it.",
    "empty": "This file is empty.",
    "too-many-sections": f"This file has more than {MAX_SECTIONS_PER_FILE} sections, which is too many to list here.",
    "too-many-in-total": "Other files already filled the list, so this one is not listed.",
}


def _home(home: Path | None) -> Path | None:
    if home is not None:
        return Path(home).resolve()
    try:
        return paths.home_dir().resolve()
    except (OSError, RuntimeError):
        return None


def _scope(data_dir: Path, project: object, home: Path | None) -> tuple[Path | None, str | None, Path | None]:
    """The project folder (``None`` for your own rules), as listed in Project skills, and the home folder."""
    home = _home(home)
    if project is None:
        return None, None, home
    listed = project_sets.resolve_listed(Path(data_dir), project)
    if listed["status"] != "ok":
        raise ProjectSetError("project_unavailable", listed["reason"] or "This project folder can’t be used.")
    real = Path(listed["real"])
    return real, listed["project"], home


def _candidates(project: Path | None, home: Path | None) -> list[dict]:
    """Existing instruction files from the shared list, one record per path.

    Your own rules are the user-level files. A project is only its own files, so
    the two choices never list the same file twice.
    """
    found: dict[str, dict] = {}
    for agent, layer, path in conflicts.instruction_files(project, None if project else home):
        try:
            if not path.exists():
                continue
        except OSError:
            pass
        label = home_label(path, home)
        record = found.setdefault(label, {"label": label, "layer": layer, "path": path, "agents": []})
        if layer == "user" and agent not in record["agents"]:
            record["agents"].append(agent)
    return list(found.values())[:MAX_FILES]


def _failed(state: str, size: int | None = None) -> dict:
    return {"state": state, "message": _MESSAGES[state], "bytes": size, "text": None, "raw": None}


def _read(record: dict, project: Path | None) -> dict:
    """The bytes and text of one file, or a plain state saying why not."""
    path = record["path"]
    try:
        if conflicts.outside_project(record["layer"], path, project):
            return _failed("outside-project")
        raw = file_reads.read_regular_file(path, conflicts.MAX_FILE_BYTES)
    except file_reads.FileTooLarge:
        try:
            size = path.stat().st_size
        except OSError:
            size = None
        return _failed("too-large", size)
    except (OSError, ValueError, RuntimeError):
        return _failed("unreadable")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return _failed("not-text", len(raw))
    if "\x00" in text:
        return _failed("not-text", len(raw))
    if not text.strip():
        return {**_failed("empty", len(raw)), "raw": raw}
    return {"state": "ok", "message": None, "bytes": len(raw), "text": text, "raw": raw}


def _row(record: dict, read: dict, sections: list[dict] | None) -> dict:
    text = read["text"]
    fixed = {"label": record["label"], "layer": record["layer"], "agents": record["agents"],
             "state": read["state"], "message": read["message"], "bytes": read["bytes"]}
    if text is None:
        return {**fixed, **dict.fromkeys(("lines", "tokens", "token_method", "hash")),
                "imports": 0, "sections": []}
    count, method = tokens.count_tokens(text)
    rows = sections or []
    return {**fixed, "lines": len(rule_sections.split_lines(text)), "tokens": count, "token_method": method,
            "hash": rule_sections.digest(read["raw"]), "imports": sum(row["imports"] for row in rows),
            "sections": rows}


def _listed(record: dict, read: dict, room: int) -> dict:
    if read["state"] != "ok":
        return _row(record, read, None)
    try:
        sections = rule_sections.analyse(read["text"], MAX_SECTIONS_PER_FILE)
    except rule_sections.TooManySections:
        return _row(record, {**read, "state": "too-many-sections", "message": _MESSAGES["too-many-sections"]}, None)
    if len(sections) > room:
        return _row(record, {**read, "state": "too-many-in-total", "message": _MESSAGES["too-many-in-total"]}, None)
    return _row(record, read, sections)


def list_files(data_dir: Path, project: object = None, *, home: Path | None = None) -> dict:
    """Every instruction file with its size and sorted sections. Reads only."""
    real, listed_as, home = _scope(data_dir, project, home)
    files, room = [], MAX_SECTIONS_TOTAL
    for record in _candidates(real, home):
        row = _listed(record, _read(record, real), room)
        room -= len(row["sections"])
        files.append(row)
    return {
        "kind": "rules-to-skills", "scope": "project" if real else "user", "project": listed_as,
        "files": files, "labels": rule_sections.LABELS,
        "limits": {"file_bytes": conflicts.MAX_FILE_BYTES, "sections_per_file": MAX_SECTIONS_PER_FILE,
                   "sections_total": MAX_SECTIONS_TOTAL, "draft_bytes": MAX_DRAFT_BYTES},
        "basis": "Word and shape patterns only. No AI, no network. These are suggestions, not decisions.",
        "writes_nothing": True,
    }


def _section_number(value: object) -> int:
    text = str(value) if isinstance(value, int) and not isinstance(value, bool) else value
    if not isinstance(text, str) or not (text.isascii() and text.isdigit()) or not text.lstrip("0"):
        raise StoreError(f"section must be a whole number from 1 to {MAX_SECTIONS_PER_FILE}")
    number = int(text)
    if number > MAX_SECTIONS_PER_FILE:
        raise StoreError(f"section must be a whole number from 1 to {MAX_SECTIONS_PER_FILE}")
    return number


def read_section(data_dir: Path, project: object, file: object, section: object, digest: object,
                 *, home: Path | None = None) -> dict:
    """One section's text and its New skill draft, if the file still has the listed bytes."""
    if not isinstance(file, str) or not file or len(file) > MAX_LABEL:
        raise StoreError("file must be one of the listed instruction files")
    number = _section_number(section)
    if not isinstance(digest, str) or not _HASH.fullmatch(digest):
        raise StoreError("hash must be the 64-character hash from the list")
    real, _listed_as, home = _scope(data_dir, project, home)
    record = next((item for item in _candidates(real, home) if item["label"] == file), None)
    if record is None:
        raise ProjectSetError("file_not_listed", "That is not one of the instruction files Sneck reads.", status=404)
    read = _read(record, real)
    if read["state"] != "ok":
        raise ProjectSetError("file_unreadable", read["message"])
    if rule_sections.digest(read["raw"]) != digest:
        raise ProjectSetError("file_changed", "This file changed after Sneck listed it. "
                              "Reload the list, then try again.", status=409)
    try:
        rows = rule_sections.analyse(read["text"], MAX_SECTIONS_PER_FILE)
    except rule_sections.TooManySections:
        rows = []
    if number > len(rows):
        raise ProjectSetError("section_missing", "That section is not in this file.", status=404)
    row = rows[number - 1]
    text = rule_sections.section_text(read["text"], row)
    if len(text.encode("utf-8")) > MAX_DRAFT_BYTES:
        raise ProjectSetError("section_too_large", f"This section is over {MAX_DRAFT_BYTES // 1024} KiB, "
                              "so it is too large to draft here.")
    return {
        "kind": "rules-to-skills-section", "file": record["label"], "hash": digest,
        "section": {**row, "text": text},
        "draft": rule_sections.build_draft(read["text"], row),
        "after": {"sentence": rule_sections.range_sentence(record["label"], row["start"], row["end"]),
                  "pointer": row["pointer"], "start": row["start"], "end": row["end"]},
        "writes_nothing": True,
    }
