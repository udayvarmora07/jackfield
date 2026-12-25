"""Validation of SKILL.md files against the agentskills.io specification."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from . import frontmatter
from .content_memo import ContentMemo
from .documents import document_path, holds_special_document, read_skill_text
from .names import MAX_NAME, NAME_RE, validate_skill_name
from .observations import PORTABLE_FRONTMATTER_KEYS
from .tokens import count_tokens

__all__ = [
    "Issue",
    "ValidationResult",
    "NAME_RE",
    "MAX_NAME",
    "MAX_DESCRIPTION",
    "MAX_COMPATIBILITY",
    "MAX_BODY_LINES",
    "MAX_BODY_TOKENS",
    "validate_skill_name",
    "description_score",
    "validate_text",
    "validate_skill",
    "validate_skill_issues",
]

MAX_DESCRIPTION = 1024
MAX_COMPATIBILITY = 500
MAX_COMBINED_DESCRIPTION = 1536
MAX_BODY_LINES = 500
MAX_BODY_TOKENS = 5000

_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
_LAYOUT_DIRS = ("scripts", "references", "assets")
_MENTION_RE = re.compile(r"(?:scripts|references|assets)/[^\s)`\"']*")
_REFERENCE_TRAILING_PUNCTUATION = ".,;:!?"
_USE_CONTEXT_RE = re.compile(
    r"(?i)\buse[sd]?\b.{0,80}\bwhen\b|\bwhen you\b|^\s*use\b|^\s*when\b"
)
_FILLER_RE = re.compile(
    r"(?i)\b(various|miscellaneous|etc\.|stuff|things|"
    r"best practices|appropriately|generally)\b"
)
_DOC_MARKER_LINE = re.compile(r"^---(?:\s+#.*)?$")
_PLAIN_ENTRY_RE = re.compile(r"^([^\s:#\"'][^:\"']*):(?:[ \t]+(.*))?$")
_NON_PLAIN_VALUE_PREFIXES = ('"', "'", "|", ">", "[", "{", "&", "*", "!", "#")
_EMPTY_FRONTMATTER_MESSAGE = (
    "frontmatter block is present but empty; "
    "agents will see no name or description"
)
_BOM_MESSAGE = (
    "file starts with a UTF-8 byte-order mark before '---'; Codex reports "
    "'missing YAML frontmatter' and skips the skill, so save it without the mark"
)
_UNQUOTED_COLON_MESSAGE = (
    "value contains an unquoted ': '; strict YAML parsers used by agents "
    "reject this, so quote the value"
)


#: Warnings about frontmatter an agent's parser silently drops; the hygiene
#: report surfaces exactly these as ``agent-parse-risk`` findings.
SILENT_FAILURE_MESSAGES = (_BOM_MESSAGE, _EMPTY_FRONTMATTER_MESSAGE, _UNQUOTED_COLON_MESSAGE)




@dataclass
class Issue:
    level: str
    message: str
    key: str = ""

    def __str__(self) -> str:
        prefix = "ERROR" if self.level == "error" else "WARN "
        if self.key:
            return f"{prefix} [{self.key}] {self.message}"
        return f"{prefix} {self.message}"


@dataclass
class ValidationResult:
    issues: list[Issue] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    body: str = ""
    frontmatter_ok: bool = True

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "warning"]

    @property
    def valid(self) -> bool:
        return not self.errors

    def add(self, level: str, message: str, key: str = "") -> None:
        self.issues.append(Issue(level, message, key))


def validate_text(
    text: str, name: str | None = None, skill_dir: Path | None = None
) -> ValidationResult:
    """With *skill_dir*, relative body links are checked on disk."""
    result = _text_result(text, name)
    if skill_dir is not None and result.frontmatter_ok:
        _check_references(result, _body_references(result.body), _resolved_root(skill_dir))
    return result


def _body_references(body: str) -> tuple[tuple, tuple]:
    return _link_references(body), _layout_references(body)


def _check_references(result: ValidationResult, references: tuple[tuple, tuple], root: Path | None) -> None:
    links, mentions = references
    _check_links(result, links, root)
    _check_layout(result, mentions, root)


def _text_result(text: str, name: str | None) -> ValidationResult:
    """Every check that depends only on the text and the name."""
    result = ValidationResult()

    try:
        data, body = frontmatter.parse_frontmatter(text)
    except frontmatter.FrontmatterError as exc:
        result.frontmatter_ok = False
        result.add("error", f"frontmatter is malformed: {exc}")
        return result
    result.data = data
    result.body = body
    _check_silent_frontmatter_failures(result, data, text)

    if name is not None:
        _check_given_name(result, name)
    _check_frontmatter_name(result, data)
    _check_scalar(
        result, data, "description", required=True, max_len=MAX_DESCRIPTION
    )
    _check_portability(result, data)
    _check_optional_fields(result, data)
    _check_description_quality(result, data.get("description", ""))
    _check_body(result, body)
    return result


_NAME_PATTERN_MESSAGE = (
    "name must match lowercase pattern "
    "'word1-word2' (letters, digits, hyphens)"
)


def _check_given_name(result: ValidationResult, name: object) -> None:
    if not isinstance(name, str) or not name:
        result.add("error", "skill name is empty", "name")
        return
    if len(name) > MAX_NAME:
        result.add("error", f"name must be at most {MAX_NAME} characters", "name")
    if not NAME_RE.fullmatch(name):
        result.add("error", _NAME_PATTERN_MESSAGE, "name")


def _check_frontmatter_name(result: ValidationResult, data: dict) -> None:
    _check_scalar(result, data, "name", required=True, max_len=MAX_NAME)
    name = data.get("name")
    if isinstance(name, str) and name and not NAME_RE.fullmatch(name):
        result.add("error", _NAME_PATTERN_MESSAGE, "name")


def _check_optional_fields(result: ValidationResult, data: dict) -> None:
    if "license" in data and not isinstance(data["license"], str):
        result.add("error", "license must be a string", "license")
    _check_metadata(result, data.get("metadata"))
    allowed = data.get("allowed-tools")
    if allowed is not None and not isinstance(allowed, str):
        result.add("error", "allowed-tools must be a space-separated string", "allowed-tools")


def _check_metadata(result: ValidationResult, metadata: object) -> None:
    if metadata is None:
        return
    if not isinstance(metadata, dict):
        result.add("error", "metadata must be a mapping of string to string", "metadata")
        return
    for key, value in metadata.items():
        if not isinstance(value, str):
            result.add(
                "warning",
                f"metadata[{key!r}] should be a string, got {type(value).__name__}",
                "metadata",
            )


def _check_description_quality(result: ValidationResult, description: object) -> None:
    if not isinstance(description, str):
        return
    if len(description) < 20:
        result.add(
            "warning",
            "description is very short; expand it to a full sentence",
            "description",
        )
    if not description.strip():
        return
    score = description_score(description)
    if not score["has_use_context"]:
        result.add(
            "warning",
            "description has no use-context "
            "('Use ... when ...'); agents may not trigger this skill",
            "description",
        )
    for hit in score["filler_hits"]:
        result.add(
            "warning",
            f"description contains vague filler {hit!r}; "
            "name the concrete tool, format, or condition instead",
            "description",
        )


def _check_body(result: ValidationResult, body: str) -> None:
    if not body.strip():
        result.add("warning", "skill body is empty (no instructions)", "body")
        return
    if len(body.splitlines()) > MAX_BODY_LINES:
        result.add(
            "warning",
            f"body exceeds {MAX_BODY_LINES} lines; consider splitting the skill",
            "body",
        )
    body_tokens, _method = count_tokens(body)
    if body_tokens > MAX_BODY_TOKENS:
        result.add(
            "warning",
            f"body is ~{body_tokens} tokens (over {MAX_BODY_TOKENS}); "
            "move reference material to references/ with "
            "when-to-load guidance (progressive disclosure)",
            "body",
        )


#: ``version`` is portable for observation, but this advisory check reports it
#: as non-spec.
_SPEC_FRONTMATTER_KEYS = PORTABLE_FRONTMATTER_KEYS - {"version"}


def _check_portability(result: ValidationResult, data: dict) -> None:
    if isinstance(data.get("compatibility"), dict):
        result.add("error", "'compatibility' is a mapping; the specification requires a string. Local consumers may ignore it, and uploads may reject it.", "compatibility")
    else:
        _check_scalar(result, data, "compatibility", required=False, max_len=MAX_COMPATIBILITY)
    unknown = sorted(str(key) for key in data if key not in _SPEC_FRONTMATTER_KEYS)
    if unknown:
        result.add("warning", "non-spec top-level frontmatter keys: " + ", ".join(ascii(key) for key in unknown), "frontmatter")
    description = data.get("description")
    when_to_use = data.get("when_to_use")
    if isinstance(description, str) and isinstance(when_to_use, str):
        combined = len(description) + len(when_to_use)
        if combined > MAX_COMBINED_DESCRIPTION:
            result.add("warning", f"description and when_to_use exceed {MAX_COMBINED_DESCRIPTION} characters combined (found {combined})", "description")


def _is_doc_marker(line: str) -> bool:
    return bool(_DOC_MARKER_LINE.match(line.strip()))


def _frontmatter_block_lines(text: str) -> list[str] | None:
    """``None``: no frontmatter block; ``[]``: an empty one."""
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.split("\n")
    if not lines or not _is_doc_marker(lines[0]):
        return None
    for index in range(1, len(lines)):
        line = lines[index]
        if line == line.lstrip() and _is_doc_marker(line):
            return lines[1:index]
    return None


def _plain_frontmatter_entries(lines: list[str]):
    for line in lines:
        stripped = line.strip()
        if not stripped or line[:1].isspace():
            continue
        if stripped.startswith(("#", "-")):
            continue
        match = _PLAIN_ENTRY_RE.match(stripped)
        if match is not None:
            yield match.group(1), match.group(2) or ""


def _strip_plain_comment(value: str) -> str:
    marker = value.find(" #")
    if marker >= 0:
        value = value[:marker]
    return value.rstrip()


def _warn_plain_scalar_colons(
    result: ValidationResult, lines: list[str]
) -> None:
    seen: set[str] = set()
    for key, value in _plain_frontmatter_entries(lines):
        if key in seen:
            continue
        value = _strip_plain_comment(value)
        if not value or value.startswith(_NON_PLAIN_VALUE_PREFIXES):
            continue
        if ": " in value or value.endswith(":"):
            seen.add(key)
            result.add("warning", _UNQUOTED_COLON_MESSAGE, key)


def _warn_byte_order_mark(result: ValidationResult, text: str) -> None:
    """Codex skips a document whose ``---`` follows a BOM (openai/codex#13918)."""
    if text.startswith("\ufeff"):
        result.add("warning", _BOM_MESSAGE, "frontmatter")


def _check_silent_frontmatter_failures(
    result: ValidationResult, data: dict, text: str
) -> None:
    """Warn about frontmatter an agent's strict YAML parser would drop.

    Advisory: never changes ``valid``, never echoes the offending value.
    """
    block = _frontmatter_block_lines(text)
    if block is None:
        return
    _warn_byte_order_mark(result, text)
    if not data:
        result.add("warning", _EMPTY_FRONTMATTER_MESSAGE, "frontmatter")
    _warn_plain_scalar_colons(result, block)




def description_score(description: str) -> dict:
    """Score a description for trigger quality (agentskills.io guide)."""
    text = description or ""
    return {
        "has_use_context": bool(_USE_CONTEXT_RE.search(text)),
        "filler_hits": sorted(set(_FILLER_RE.findall(text))),
        "word_count": len(text.split()),
    }


def _layout_references(body: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple(
        (mention, _reference_candidates(mention))
        for mention in sorted(set(_MENTION_RE.findall(body)))
        if mention.split("/", 1)[0] in _LAYOUT_DIRS
    )


def _check_layout(result: ValidationResult, references: tuple, root: Path | None) -> None:
    if root is None:
        return
    for mention, candidates in references:
        state = _reference_state(root, candidates)
        if state == "unresolvable":
            result.add("warning", f"layout mention {mention!r} cannot be resolved", "body")
        elif state == "missing":
            # An escape is already flagged by _check_links.
            result.add("warning", f"body mentions {mention!r} but it does not exist", "body")


def _check_scalar(
    result: ValidationResult,
    data: dict,
    key: str,
    *,
    required: bool,
    max_len: int,
) -> None:
    value = data.get(key)
    if value is None:
        if required:
            result.add("error", f"{key!r} is required", key)
        return
    if not isinstance(value, str):
        result.add("error", f"{key!r} must be a string", key)
        return
    if not value.strip():
        if required:
            result.add("error", f"{key!r} must not be empty", key)
        return
    if len(value) > max_len:
        result.add(
            "error",
            f"{key!r} must be at most {max_len} characters "
            f"(found {len(value)})",
            key,
        )


# A file:// URL or an absolute home path resolves only on the machine that wrote
# it, so a shared skill links to nothing elsewhere (google-gemini/gemini-cli#29548).
_MACHINE_LOCAL_LINK_RE = re.compile(
    r"^(?:(?i:file):|/(?:Users|home)/[^/]+/|[A-Za-z]:[\\/]Users[\\/])")


def _link_verdict(target: str) -> str | None:
    """``skip``, ``machine-local``, or ``None`` to check on disk."""
    if _MACHINE_LOCAL_LINK_RE.match(target):
        return "machine-local"
    if not target or target.startswith(("#", "mailto:")) or "://" in target:
        return "skip"
    if target.startswith("<") and target.endswith(">"):
        return "skip"
    return None


def _link_references(body: str) -> tuple[tuple[str, str | None, tuple[str, ...]], ...]:
    """Each distinct link target once, with its verdict and filesystem candidates."""
    references: dict[str, tuple] = {}
    for match in _LINK_RE.finditer(body):
        target = match.group(1).strip()
        if target in references:
            continue
        verdict = _link_verdict(target)
        references[target] = (target, verdict, () if verdict else _reference_candidates(target))
    return tuple(item for item in references.values() if item[1] != "skip" and (item[1] or item[2]))


def _check_links(result: ValidationResult, references: tuple, root: Path | None) -> None:
    for target, verdict, candidates in references:
        if verdict == "machine-local":
            result.add("warning", f"link target {target!r} is a path on one machine only", "body")
            continue
        if root is None:
            result.add("warning", "link targets cannot be resolved", "body")
            return
        state = _reference_state(root, candidates)
        if state in _LINK_PROBLEMS:
            result.add("warning", f"link target {target!r} {_LINK_PROBLEMS[state]}", "body")


_LINK_PROBLEMS = {
    "unresolvable": "cannot be resolved",
    "outside": "escapes the skill directory",
    "missing": "does not exist in the skill directory",
}


def _reference_state(root: Path, candidates: tuple[str, ...]) -> str:
    """``exists``, ``missing``, ``outside``, ``unresolvable`` or ``skip`` for one reference.

    Only the first candidate can condemn a reference; later ones are spellings
    without sentence punctuation and can only rescue it.
    """
    if not candidates:
        return "skip"
    for index, candidate in enumerate(candidates):
        state = _candidate_state(root, candidate)
        if state == "exists" or (index == 0 and state != "missing"):
            return state
    return "missing"


def _candidate_state(root: Path, candidate: str) -> str:
    plain = _plain_candidate_state(str(root), candidate)
    if plain is not None:
        return plain
    try:
        target = (root / candidate).resolve()
        inside = target.is_relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return "unresolvable"
    if not inside:
        return "outside"
    try:
        return "exists" if target.exists() else "missing"
    except OSError:
        return "missing"


def _plain_candidate_state(root: str, candidate: str) -> str | None:
    """The answer when no link, ``..`` or odd character is involved, else ``None``.

    ``root`` is already resolved, so walking only the parts below it gives what a
    full resolve would, without looking at every parent folder again.
    """
    if os.sep != "/" or candidate.startswith("/") or "\0" in candidate:
        return None
    parts = [part for part in candidate.split("/") if part not in ("", ".")]
    if ".." in parts:
        return None
    current = root
    try:
        for part in parts:
            current += "/" + part
            if stat.S_ISLNK(os.lstat(current).st_mode):
                return None
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    except (OSError, ValueError):
        return None
    return "exists"


def _resolved_root(skill_dir: Path) -> Path | None:
    try:
        return skill_dir.resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def _reference_candidates(reference: str) -> tuple[str, ...]:
    """Filesystem candidates for a Markdown reference.

    Decodes before containment checks, so encoded traversal is still rejected.
    The second candidate drops sentence punctuation.
    """
    path = reference.split("#", 1)[0].split("?", 1)[0]
    if not path:
        return ()
    decoded = unquote(path)
    candidates = [decoded]
    stripped = decoded.rstrip(_REFERENCE_TRAILING_PUNCTUATION)
    if stripped and stripped != decoded:
        candidates.append(stripped)
    return tuple(candidates)


def _no_document_message(skill_dir: Path) -> str:
    if holds_special_document(skill_dir):
        return f"cannot read SKILL.md: not a regular file in {skill_dir}"
    return f"missing SKILL.md in {skill_dir}"


def validate_skill(name: str, skill_dir: Path) -> ValidationResult:
    result = ValidationResult()
    skill_file = document_path(skill_dir)
    if skill_file is None:
        result.add("error", _no_document_message(skill_dir))
        return result
    try:
        text, decode_error = read_skill_text(skill_file)
    except OSError as exc:
        result.add("error", f"cannot read SKILL.md: {exc}")
        return result
    if decode_error is not None:
        # Same message the loader marks rows with (issue #13).
        result.add("error", decode_error)
        return result

    result = validate_text(text, name=name, skill_dir=skill_dir)
    _check_directory_name(result, result.data.get("name"), skill_dir)
    return result


def _check_directory_name(result: ValidationResult, fm_name: object, skill_dir: Path,
                          *, resolved: bool = False) -> None:
    # The physical basename avoids false mismatches under symlinked roots.
    try:
        directory_name = (skill_dir if resolved else skill_dir.resolve()).name
    except (OSError, RuntimeError, ValueError) as exc:
        result.add("error", f"cannot resolve skill directory: {exc}", "name")
        return
    if isinstance(fm_name, str) and fm_name and fm_name != directory_name:
        result.add(
            "error",
            f"frontmatter name {fm_name!r} does not match directory name "
            f"{directory_name!r}",
            "name",
        )


#: Text checks for whole-library reports. Links are always checked on disk.
_TEXT_CHECKS = ContentMemo(8192)


def validate_skill_issues(name: str, skill_dir: Path) -> list[Issue]:
    """The issues of :func:`validate_skill`, reusing text checks for unchanged content."""
    skill_file = document_path(skill_dir)
    if skill_file is None:
        return validate_skill(name, skill_dir).issues
    try:
        text, decode_error = read_skill_text(skill_file)
    except OSError as exc:
        return [Issue("error", f"cannot read SKILL.md: {exc}")]
    if decode_error is not None:
        return [Issue("error", decode_error)]

    def compute() -> tuple:
        checked = _text_result(text, name)
        issues = tuple((issue.level, issue.message, issue.key) for issue in checked.issues)
        references = _body_references(checked.body) if checked.frontmatter_ok else ((), ())
        return issues, references, checked.data.get("name")

    issues, references, fm_name = _TEXT_CHECKS.get(text, compute, name)
    result = ValidationResult(issues=[Issue(*issue) for issue in issues])
    root = _resolved_root(skill_dir)
    if any(references):
        _check_references(result, references, root)
    # An unresolvable folder is resolved again so its own error is reported.
    _check_directory_name(result, fm_name, root or skill_dir, resolved=root is not None)
    return result.issues
