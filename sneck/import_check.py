"""Information-only checks shown for each skill in an import preview.

The checks read the extracted temporary copy only. They never follow links,
run code or open a network connection, and they never change an import plan.
"""

from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path, PurePosixPath

from . import risk
from .documents import document_path, read_skill_text
from .validator import validate_skill

MAX_LIST = 20
MAX_TEXT = 512
TIME_BUDGET_SECONDS = 1.5

NOT_CHECKED_LARGE = "This archive is very large."
NOT_CHECKED_CRASH = "This skill could not be checked."
PARTLY_FILES = "Some bundled files could not be read by these checks."
PARTLY_DOCUMENT = "The skill file could not be read completely."

_clock = time.monotonic
_CONTROL_RANGES = ((0x00, 0x1F), (0x7F, 0x9F))
_LINE_SEPARATORS = "\u2028\u2029\u0085"
_LEVEL_ORDER = {"error": 0, "warning": 1, "info": 2}
_DYNAMIC_CODE = re.compile(r"^(?P<path>.+?):(?P<line>\d+) ")

_FIXES_BY_KEY = {
    "name": "Set the name to lowercase words joined by hyphens and match the folder name.",
    "license": "Write license as a string.",
    "metadata": "Use string values in metadata.",
    "allowed-tools": "Write allowed-tools as one space-separated string.",
    "frontmatter": "Remove keys the specification does not define, or move them under metadata.",
}

#: One plain sentence per risk kind emitted by ``sneck/risk.py``. The test
#: suite parses risk.py and fails when a kind is added without an entry here.
FINDING_TEXT = {
    "unicode": "Uses hidden characters that can change how text is read.",
    "script": "Contains shell commands that can change files or settings.",
    "link": "Links to an outside address.",
    "tool": "Asks for unrestricted tool access.",
    "pattern": "Tells the agent to ignore earlier instructions.",
    "webhook-or-paste-endpoint": "Sends data to a webhook or public paste site.",
    "token-shaped-secret": "Contains text that looks like a password or access token.",
    "remote-exec": "Downloads a script and runs it.",
    "decoded-exec": "Decodes hidden text and runs it.",
    "credential-path": "Reads a private key or credentials file.",
    "persistence": "Sets up something that runs later without asking.",
    "suppression": "Tells the agent to hide warnings or not tell the user.",
    "remote-instructions": "Tells the agent to fetch and follow outside instructions.",
    "secret-solicitation": "Asks the user to share a password or key.",
    "padding": "Uses long runs of spaces or blank lines to hide text.",
    "broad-trigger": "Claims it should be used for almost every task.",
    "bytecode": "Ships compiled code that is hard to read.",
    "listing-incomplete": "Some files could not be listed, so this check is incomplete.",
    "integration-hook": "Adds a hook or tool setup that can run other actions.",
    "package-install-script": "Runs a script automatically during package install.",
    "bundled-archive": "Ships an archive whose contents were not checked.",
    "bundled-binary": "Ships a binary or unreadable file whose content was not checked.",
    "oversized-file": "Ships a file too large to check.",
    "run-first": "Asks the agent to run a script before it starts the task.",
    "bundled-package": "Ships its own copy of a package, which can hide changed code.",
    "decode-and-run": "Unpacks hidden data and runs text as code.",
    "unread-script": "Ships a script that was not checked.",
    "dynamic-code": "Runs or builds code from text that is hard to review.",
}


def clean_text(value: object, limit: int = MAX_TEXT) -> str:
    text = value if isinstance(value, str) else str(value)
    chars: list[str] = []
    for char in text:
        code = ord(char)
        if any(low <= code <= high for low, high in _CONTROL_RANGES):
            chars.append("?")
        elif char in _LINE_SEPARATORS or unicodedata.category(char) in ("Cf", "Cs"):
            chars.append("?")
        else:
            chars.append(char)
    cleaned = "".join(chars)
    return cleaned if len(cleaned) <= limit else cleaned[: max(0, limit - 1)] + "…"


def _split_tools(text: str) -> list[str]:
    tokens: list[str] = []
    buffer: list[str] = []
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
            buffer.append(char)
        elif char == ")":
            depth = max(0, depth - 1)
            buffer.append(char)
        elif depth == 0 and (char.isspace() or char == ","):
            _flush_tool(tokens, buffer)
        else:
            buffer.append(char)
    _flush_tool(tokens, buffer)
    return tokens


def _flush_tool(tokens: list[str], buffer: list[str]) -> None:
    token = "".join(buffer).strip()
    buffer.clear()
    if token:
        tokens.append(token)


def _permission_pair(key: object, value: object) -> str:
    name = str(key).strip()
    if not name:
        return ""
    if isinstance(value, str) and value.strip() and "(" not in name:
        return f"{name}({value.strip()})"
    return name


def _permission_items(value: object) -> list[str]:
    items: list[str] = []
    pending: list[object] = [value]
    while pending:
        current = pending.pop()
        if current is None:
            continue
        if isinstance(current, str):
            items.extend(_split_tools(current))
        elif isinstance(current, dict):
            for key, val in reversed(list(current.items())):
                pending.append(_permission_pair(key, val))
        elif isinstance(current, (list, tuple)):
            for item in reversed(current):
                pending.append(item)
        else:
            text = str(current).strip()
            if text:
                items.append(text)
    return items


def _permissions(value: object) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in _permission_items(value):
        cleaned = clean_text(item)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _script_paths(entries: list[dict]) -> list[str]:
    suffixes = risk._RISK_SCRIPT_SUFFIXES
    found: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("truncated") or entry.get("incomplete"):
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not path:
            continue
        if PurePosixPath(path).suffix.lower() not in suffixes:
            continue
        found.add(clean_text(path))
    return sorted(found)


def _description_fix(message: str) -> str:
    if "is required" in message or "must not be empty" in message:
        return "Add a description that says what the skill does and when to use it."
    if "at most" in message:
        return "Shorten the description to at most 1024 characters."
    if "very short" in message:
        return "Expand the description into a full sentence."
    if "no use-context" in message:
        return "Say when to use the skill, for example 'Use when ...'."
    if "vague filler" in message:
        return "Replace vague words with the concrete tool, format or condition."
    return "Shorten or rewrite the description."


def _body_fix(message: str) -> str | None:
    if "link target" in message and "does not exist" in message:
        return "Fix the link target or include the linked file in the skill folder."
    if "one machine only" in message:
        return "Use a relative link inside the skill folder."
    if "layout mention" in message:
        return "Add the mentioned file or remove the mention."
    if "body is empty" in message:
        return "Add instructions to the body."
    if "exceeds" in message and "tokens" in message:
        return "Shorten the body or move reference material to references/."
    if "exceeds" in message:
        return "Move reference material to references/ and link it from the body."
    return None


def _frontmatter_fix(message: str) -> str | None:
    if "byte-order mark" in message:
        return "Save the file as UTF-8 without a byte-order mark."
    if "empty" in message:
        return "Add name and description to the frontmatter."
    if "unquoted" in message:
        return "Put quotes around a value that contains a colon."
    return None


def _fix_for(issue) -> str | None:
    message = str(issue.message)
    if "frontmatter is malformed" in message:
        return "Fix the YAML in the frontmatter."
    if "not valid UTF-8" in message:
        return "Save the skill file as UTF-8."
    key = issue.key
    if key == "description":
        return _description_fix(message)
    if key == "compatibility":
        if "at most" in message:
            return "Shorten compatibility to at most 500 characters."
        return "Write compatibility as one string."
    if key == "body":
        return _body_fix(message)
    if key == "frontmatter":
        return _frontmatter_fix(message) or _FIXES_BY_KEY[key]
    return _FIXES_BY_KEY.get(key)


def _reported_issues(validation) -> list:
    description = validation.data.get("description")
    if isinstance(description, str) and description.strip():
        return list(validation.issues)
    return [issue for issue in validation.issues
            if not (issue.key == "description" and "very short" in str(issue.message))]


def _problems(validation, source: Path, name: str) -> list[dict]:
    ordered = sorted(_reported_issues(validation),
                     key=lambda issue: _LEVEL_ORDER.get(issue.level, 3))
    result: list[dict] = []
    source_text = str(source)
    for issue in ordered[:MAX_LIST]:
        message = clean_text(issue.message)
        if source_text in message:
            message = message.replace(source_text, name)
        fix = _fix_for(issue)
        result.append({
            "level": clean_text(issue.level),
            "message": message,
            "fix": clean_text(fix) if fix is not None else None,
        })
    return result


def _line_of_snippet(snippet: str, text: str) -> int | None:
    candidate = snippet.strip()
    if not candidate or not text:
        return None
    pieces = [candidate]
    for marker in ("[REDACTED", "\\u"):
        if marker in candidate:
            pieces.append(candidate.split(marker, 1)[0].strip())
    for length in (80, 50, 30):
        if len(candidate) > length:
            pieces.append(candidate[:length].strip())
    lowered = text.lower()
    for piece in pieces:
        if len(piece) < 3:
            continue
        position = text.find(piece)
        if position < 0:
            position = lowered.find(piece.lower())
        if position >= 0:
            return text.count("\n", 0, position) + 1
    return None


def _strip_file_label(evidence: str, files: list[str]) -> tuple[str | None, str]:
    for path in sorted(files, key=len, reverse=True):
        prefix = f"{path}: "
        if evidence.startswith(prefix):
            return path, evidence[len(prefix):]
    if evidence.startswith("description: "):
        return "description", evidence[len("description: "):]
    return None, evidence


def _finding_location(kind: str, evidence: str, file_texts: dict[str, str],
                      known_files: set[str], document_name: str) -> tuple[str, int | None]:
    match = _DYNAMIC_CODE.match(evidence)
    if match:
        path = match.group("path")
        if path in known_files or path in file_texts:
            return clean_text(path), int(match.group("line"))
    label, snippet = _strip_file_label(evidence, list(known_files))
    if label == "description":
        line = _line_of_snippet(snippet, file_texts.get(document_name, ""))
        return document_name, line
    if label and (label in file_texts or label in known_files):
        text = file_texts.get(label, "")
        return clean_text(label), _line_of_snippet(snippet, text)
    if evidence in known_files:
        return clean_text(evidence), None
    text = file_texts.get(document_name, "")
    return document_name, _line_of_snippet(snippet, text)


def _finding_message(finding: dict) -> str:
    why = finding.get("why")
    if not isinstance(why, str) or not why.strip():
        why = str(finding.get("kind") or "Risk finding")
    return clean_text(why)


def _finding_text(kind: str, finding: dict) -> str:
    if kind == "tool":
        evidence = finding.get("evidence")
        name = evidence.strip().split()[0] if isinstance(evidence, str) and evidence.strip() else ""
        if name and len(name) <= 32 and re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            return f"Asks for unrestricted {name} access."
        return FINDING_TEXT["tool"]
    sentence = FINDING_TEXT.get(kind)
    if sentence:
        return sentence
    fallback = finding.get("why")
    if isinstance(fallback, str) and fallback.strip():
        return clean_text(fallback)
    return "This line needs a closer look."


def _finding_excerpt(finding: dict, known_files: set[str]) -> str:
    evidence = finding.get("evidence")
    if not isinstance(evidence, str):
        return ""
    text = evidence
    match = _DYNAMIC_CODE.match(text)
    if match:
        text = text[match.end():]
    else:
        label, snippet = _strip_file_label(text, list(known_files))
        if label:
            text = snippet
    return clean_text(text.strip(), 160)


def _map_findings(raw: list[dict], file_texts: dict[str, str],
                  known_files: set[str], document_name: str) -> list[dict]:
    mapped: list[dict] = []
    for finding in raw:
        if not isinstance(finding, dict):
            continue
        kind = clean_text(finding.get("kind") or "risk")
        severity = clean_text(finding.get("severity") or "low")
        evidence = finding.get("evidence")
        evidence = evidence if isinstance(evidence, str) else ""
        file_name, line = _finding_location(kind, evidence, file_texts,
                                            known_files, document_name)
        mapped.append({
            "severity": severity,
            "rule": kind,
            "file": file_name,
            "line": line,
            "message": _finding_message(finding),
            "text": clean_text(_finding_text(kind, finding)),
            "excerpt": _finding_excerpt(finding, known_files),
        })
    return mapped


def _document_text(source: Path) -> tuple[str, str]:
    path = document_path(source)
    if path is None:
        return "SKILL.md", ""
    try:
        text, _error = read_skill_text(path)
    except OSError:
        return path.name, ""
    return path.name, text


def _document_unreadable(validation) -> bool:
    for issue in validation.issues:
        message = str(issue.message)
        if ("not valid UTF-8" in message
                or message.startswith("missing SKILL.md")
                or message.startswith("cannot read SKILL.md")
                or message.startswith("cannot resolve skill directory")):
            return True
    return not validation.frontmatter_ok


def _file_texts(listing: list[dict], document_name: str,
                document: str) -> tuple[dict[str, str], set[str]]:
    texts = {document_name: document}
    known: set[str] = {document_name}
    for entry in listing:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not path:
            continue
        known.add(path)
        contents = entry.get("contents")
        if isinstance(contents, str):
            texts[path] = contents
    return texts, known


def _evaluate_skill(name: str, source: Path) -> dict:
    validation = validate_skill(name, Path(source))
    problems = _problems(validation, Path(source), name)
    listing = risk.risk_file_listing(source)
    scripts = _script_paths(listing)
    permissions = _permissions(validation.data.get("allowed-tools"))
    document_name, document = _document_text(Path(source))
    file_texts, known_files = _file_texts(listing, document_name, document)
    record = {
        "name": name,
        "body": validation.body,
        "allowed_tools": validation.data.get("allowed-tools"),
        "description": validation.data.get("description"),
        "compatibility": validation.data.get("compatibility"),
        "files": listing,
        "frontmatter": validation.data,
    }
    findings = _map_findings(risk.risk_scan(record), file_texts,
                             known_files, document_name)
    partial: list[str] = []
    if _document_unreadable(validation):
        partial.append(PARTLY_DOCUMENT)
    unread = risk.risk_unread(str(source), listing)
    if unread is None or unread > 0:
        partial.append(PARTLY_FILES)
    return {
        "status": "partly" if partial else "checked",
        "reason": clean_text(" ".join(partial)) if partial else None,
        "problems": problems,
        "scripts": scripts[:MAX_LIST],
        "scripts_total": len(scripts),
        "permissions": permissions[:MAX_LIST],
        "permissions_total": len(permissions),
        "findings": findings[:MAX_LIST],
        "findings_total": len(findings),
    }


def _empty_check(status: str, reason: str) -> dict:
    return {
        "status": status,
        "reason": reason,
        "problems": [],
        "scripts": [],
        "scripts_total": 0,
        "permissions": [],
        "permissions_total": 0,
        "findings": [],
        "findings_total": 0,
    }


def check_planned_skills(planned: list, *, time_budget: float | None = None) -> list[dict]:
    budget = TIME_BUDGET_SECONDS if time_budget is None else time_budget
    start = _clock()
    checks: list[dict] = []
    for index, item in enumerate(planned):
        if _clock() - start >= budget:
            checks.extend(_empty_check("not-checked", NOT_CHECKED_LARGE)
                          for _ in range(len(planned) - index))
            break
        name, source = item[0], item[1]
        try:
            checks.append(_evaluate_skill(name, source))
        except Exception:  # noqa: BLE001 - one failed check must not break the preview.
            checks.append(_empty_check("not-checked", NOT_CHECKED_CRASH))
    return checks


def summarize_checks(checks: list[dict]) -> dict:
    summary = {
        "checked": 0, "partly": 0, "not_checked": 0,
        "problems": 0, "scripts": 0, "permissions": 0, "findings": 0,
    }
    for check in checks:
        status = check.get("status")
        summary["not_checked" if status == "not-checked" else str(status)] += 1
        if check.get("problems"):
            summary["problems"] += 1
        if check.get("scripts_total"):
            summary["scripts"] += 1
        if check.get("permissions_total"):
            summary["permissions"] += 1
        if check.get("findings_total"):
            summary["findings"] += 1
    return summary


def with_checks(review: dict, planned: list, *,
                time_budget: float | None = None) -> dict:
    checks = check_planned_skills(planned, time_budget=time_budget)
    entries = []
    for index, row in enumerate(review.get("entries") or []):
        updated = dict(row)
        if index < len(planned) and row.get("place") == "library":
            updated["check"] = checks[index]
        entries.append(updated)
    result = dict(review)
    result["entries"] = entries
    result["checks_summary"] = summarize_checks(checks)
    return result
