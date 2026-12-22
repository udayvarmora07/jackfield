"""Split an instruction file into sections and say which could become a skill.

Pure text in, plain data out: no file, no network, no model. Sections are cut at
Markdown headings outside code fences, so every line belongs to exactly one
section. The three answers come from fixed word and shape signals and are
advice only. When the signals do not agree the answer is "You decide".

The text of a file is untrusted. It is only counted, matched and quoted back as
short cleaned lines. It is never run, followed or sent anywhere.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

from . import tokens
from .markdown_blocks import lines_with_code_state, lines_with_fences
from .names import MAX_NAME, validate_skill_name

LABELS = {"keep": "Keep as a rule", "skill": "Could be a skill", "decide": "You decide"}
MAX_EVIDENCE = 3
MAX_EVIDENCE_TEXT = 100
MAX_HEADING = 120
MAX_DESCRIPTION = 1024
_MAX_SETEXT_LINES = 4
_MAX_FRONT_MATTER = 200
_WORTH_LINES = 8
_WORTH_TOKENS = 150

_LINES = re.compile(r"\r\n|\n|\r")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
# The text is trimmed in code: a pattern that trims both ends takes time that
# grows with the square of a long run of blanks.
_ATX = re.compile(r"^ {0,3}(#{1,6})(?=[ \t]|$)(.*)")
_UNDERLINE = re.compile(r"^ {0,3}(={2,}|-{2,})[ \t]*$")
_THEMATIC = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_NOT_PARAGRAPH = re.compile(r"^(?: {4,}|\t| {0,3}(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)| {0,3}[>|<])")
_IMPORT = re.compile(r"^ {0,3}@(?![ \t])\S+[ \t]*$")
_NUMBERED = re.compile(r"^ {0,3}\d{1,3}[.)][ \t]+\S")
_BULLET = re.compile(r"^ {0,3}[-*+][ \t]+\S")
_STEP_WORD = re.compile(r"^\W*(?:first|then|next|after that|finally|lastly|step \d+)\b", re.I)
_STRONG = re.compile(r"\b(?:always|never|must|mustn['’]t|must not|do not|don['’]t|should not|shouldn['’]t|"
                     r"required|forbidden|prohibited|not allowed|avoid)\b", re.I)
_PROCEDURE_HEADING = re.compile(
    r"\b(?:deploy\w*|release\w*|publish\w*|ship\w*|rollback|roll back|migrat\w+|how to|how-to|when you|"
    r"when to|when adding|when creating|when making|runbook|playbook|troubleshoot\w*|walkthrough|tutorial|"
    r"upgrad\w+|incident|procedure|checklist|recipe)\b", re.I)
_WEAK_PROCEDURE_HEADING = re.compile(r"\b(?:set ?up|install\w*|workflow|steps?|debug\w*|guide)\b", re.I)
_RULE_HEADING = re.compile(
    r"\b(?:security|style|styles|conventions?|naming|formatting|rules?|principles?|guidelines?|boundaries|"
    r"constraints?|preferences?|safety|permissions?|never|always|do not|don['’]t|must|important|critical|"
    r"standards|tone|communication)\b|\bcode style\b", re.I)
_FACT_HEADING = re.compile(
    r"\b(?:overview|about|stack|layout|structure|environment|context|background|glossary|commands?|"
    r"architecture|project)\b", re.I)


@dataclass
class _Features:
    nonblank: int = 0
    numbered: int = 0
    step_words: int = 0
    code_blocks: int = 0
    code_lines: int = 0
    bullets: int = 0
    strong: int = 0
    imports: int = 0
    long_lines: int = 0
    first_numbered: int = 0
    first_fence: int = 0
    first_step: int = 0
    strong_lines: list[int] = field(default_factory=list)
    first_body: int = 0


def split_lines(text: str) -> list[str]:
    """Lines as the contradiction check counts them: only ``\\n``, ``\\r\\n`` and ``\\r`` end one."""
    if not text:
        return []
    parts = _LINES.split(text)
    if len(parts) > 1 and parts[-1] == "":
        parts.pop()
    return parts


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def clean(text: str, limit: int = MAX_HEADING) -> str:
    """One plain line: controls become spaces, invisible and direction marks go, blanks collapse."""
    out = []
    for char in text:
        category = unicodedata.category(char)
        if category in ("Cc", "Zl", "Zp"):
            out.append(" ")
        elif category not in ("Cf", "Cs", "Co", "Cn"):
            out.append(char)
    line = " ".join("".join(out).split())
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "…"


def _front_matter_end(lines: list[str]) -> int:
    """Index of the closing marker of a leading ``---`` block, or -1."""
    if not lines or lines[0].rstrip() != "---":
        return -1
    for index in range(1, min(len(lines), _MAX_FRONT_MATTER)):
        if lines[index].rstrip() in ("---", "..."):
            return index
    return -1


def _is_paragraph_text(line: str) -> bool:
    if not line.strip() or _NOT_PARAGRAPH.match(line) or _THEMATIC.match(line) or _IMPORT.match(line):
        return False
    return not _ATX.match(line)


def _atx_heading(index: int, match: re.Match) -> dict:
    text = match.group(2).strip()
    without = text.rstrip("#")
    if not without or without[-1] in " \t":  # closing marks need a blank before them
        text = without.rstrip()
    return {"start": index, "level": len(match.group(1)), "text": text, "kind": "atx", "span": 1}


def _setext_heading(lines: list[str], paragraph: int, index: int, underline: re.Match) -> dict:
    start = paragraph if index - paragraph <= _MAX_SETEXT_LINES else index - 1
    text = " ".join(part.strip() for part in lines[start:index])
    return {"start": start, "level": 1 if underline.group(1)[0] == "=" else 2,
            "text": text, "kind": "setext", "span": index - start + 1}


def _opens_comment(line: str) -> bool:
    opened = line.find("<!--")
    return opened >= 0 and "-->" not in line[opened + 4:]


def _find_headings(lines: list[str], first: int) -> list[dict]:
    """Headings outside code, comments and front matter, as ``{start, level, text, kind, span}``."""
    found: list[dict] = []
    paragraph: int | None = None
    in_comment = False
    for offset, (line, in_code) in enumerate(lines_with_code_state(lines[first:])):
        index = first + offset
        if in_code or in_comment:
            in_comment = in_comment and "-->" not in line
            paragraph = None
            continue
        atx = _ATX.match(line)
        underline = _UNDERLINE.match(line) if paragraph is not None and not atx else None
        if atx:
            found.append(_atx_heading(index, atx))
            paragraph = None
        elif underline and paragraph is not None:
            found.append(_setext_heading(lines, paragraph, index, underline))
            paragraph = None
        elif _is_paragraph_text(line):
            paragraph = index if paragraph is None else paragraph
        else:
            paragraph = None
        if _opens_comment(line):
            in_comment = True
            paragraph = None
    return found


def _path_for(stack: list[tuple[int, str]], level: int, text: str) -> list[str]:
    while stack and stack[-1][0] >= level:
        stack.pop()
    stack.append((level, text))
    return [item[1] for item in stack]


def _section(index, heading, level, kind, start, end, span, heading_line, path, front_matter) -> dict:
    return {"index": index, "heading": heading, "level": level, "kind": kind, "start": start, "end": end,
            "heading_lines": span, "heading_line": heading_line, "path": path, "duplicate": False,
            "front_matter": front_matter}


def _mark_duplicates(sections: list[dict]) -> None:
    seen: set[tuple[str, ...]] = set()
    for section in sections:
        key = tuple(part.casefold() for part in section["path"])
        section["duplicate"] = bool(key) and key in seen
        seen.add(key)


def _opening(lines: list[str], first: int, front_end: int, headed: bool) -> bool:
    """Whether the lines before the first heading are a section of their own."""
    if first == 0:
        return False
    return not headed or front_end >= 0 or any(line.strip() for line in lines[:first])


class TooManySections(ValueError):
    pass


def split_sections(text: str, limit: int | None = None) -> list[dict]:
    """Cut at headings outside code fences. The sections cover every line once, in order.

    More than *limit* sections raise :class:`TooManySections`.
    """
    lines = split_lines(text)
    if not lines:
        return []
    front_end = _front_matter_end(lines)
    headings = _find_headings(lines, front_end + 1)
    if limit is not None and len(headings) > limit:
        raise TooManySections
    starts = [item["start"] for item in headings]
    first = starts[0] if starts else len(lines)
    sections: list[dict] = []
    if _opening(lines, first, front_end, bool(starts)):
        sections.append(_section(1, "", 0, "preamble", 1, first, 0, 1, [], front_end >= 0))
    stack: list[tuple[int, str]] = []
    for position, item in enumerate(headings):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        begin = 0 if position == 0 and not sections else item["start"]
        heading = clean(item["text"]) or "Untitled heading"
        sections.append(_section(len(sections) + 1, heading, item["level"], item["kind"], begin + 1, end,
                                 item["span"], item["start"] + 1, _path_for(stack, item["level"], heading), False))
    _mark_duplicates(sections)
    return sections


def _slice(lines: list[str], section: dict) -> str:
    return "\n".join(lines[section["start"] - 1:section["end"]]) + "\n"


def section_text(text: str, section: dict) -> str:
    """The lines of one section, with plain ``\\n`` endings."""
    return _slice(split_lines(text), section)


def _scan(body: list[str], first_line: int) -> _Features:
    found = _Features()
    for offset, (line, in_code, opens) in enumerate(lines_with_fences(body)):
        number = first_line + offset
        if opens:
            found.code_blocks += 1
            found.first_fence = found.first_fence or number
        if not line.strip():
            continue
        found.nonblank += 1
        found.first_body = found.first_body or number
        found.long_lines += len(line) > 100
        if in_code:
            found.code_lines += not _FENCE.match(line)
            continue
        _count_prose(found, line, number)
    return found


def _count_prose(found: _Features, line: str, number: int) -> None:
    if _IMPORT.match(line):
        found.imports += 1
    if _NUMBERED.match(line):
        found.numbered += 1
        found.first_numbered = found.first_numbered or number
    if _BULLET.match(line):
        found.bullets += 1
    if _STEP_WORD.match(line):
        found.step_words += 1
        found.first_step = found.first_step or number
    if _STRONG.search(line):
        found.strong += 1
        found.strong_lines.append(number)


def _body_procedure(found: _Features) -> int:
    score = 3 if found.numbered >= 4 else 2 if found.numbered == 3 else 1 if found.numbered == 2 else 0
    score += 1 if found.step_words >= 2 else 0
    score += 3 if found.code_blocks >= 3 else 2 if found.code_blocks == 2 else 0
    score += 1 if found.code_blocks == 1 and found.code_lines >= 5 else 0
    return score + (1 if score >= 2 and found.nonblank >= 30 else 0)


def _heading_procedure(heading: str) -> int:
    if _PROCEDURE_HEADING.search(heading):
        return 2
    return 1 if _WEAK_PROCEDURE_HEADING.search(heading) else 0


def _rule_score(found: _Features, heading: str) -> int:
    score = 2 if _RULE_HEADING.search(heading) else 2 if _FACT_HEADING.search(heading) else 0
    ratio = found.strong / found.nonblank if found.nonblank else 0
    if found.strong >= 3 and ratio >= 0.25:
        score += 3
    elif found.strong >= 1 and ratio >= 0.15:
        score += 2
    elif found.strong:
        score += 1
    if found.nonblank and found.bullets / found.nonblank >= 0.6 and found.long_lines * 4 < found.nonblank:
        score += 1
    return score


def _evidence_lines(answer: str, found: _Features, heading_line: int, has_heading: bool) -> list[int]:
    if answer == "skill":
        wanted = [found.first_numbered, found.first_fence, found.first_step]
    elif answer == "keep":
        wanted = found.strong_lines[:MAX_EVIDENCE] or [found.first_body]
    else:
        wanted = found.strong_lines[:1] + [found.first_numbered, found.first_fence]
    chosen = [number for number in wanted if number]
    if not chosen and has_heading:
        chosen = [heading_line]
    return sorted(dict.fromkeys(chosen))[:MAX_EVIDENCE]


def _judge_small(found: _Features, token_count: int, front_only: bool) -> tuple[str, str] | None:
    """The answers that need no scoring: nothing there, only imports, or too short to be worth moving."""
    if found.nonblank == 0:
        return "keep", ("Only front matter, nothing to move." if front_only else "Nothing here to move.")
    if found.imports == found.nonblank:
        return "decide", "It pulls in other files, which Sneck does not read here."
    if found.nonblank < _WORTH_LINES and token_count < _WORTH_TOKENS:
        if found.strong:
            return "keep", "Short, and it states rules that apply all the time."
        return "keep", "Short, so moving it would save very little."
    return None


def _judge(heading: str, found: _Features, token_count: int, front_only: bool) -> tuple[str, str]:
    small = _judge_small(found, token_count, front_only)
    if small:
        return small
    body = _body_procedure(found)
    procedure = body + _heading_procedure(heading)
    rule = _rule_score(found, heading)
    if procedure >= 4 and body >= 2 and rule <= 2:
        if found.numbered >= 3:
            return "skill", "A long step-by-step procedure that is only needed for one kind of task."
        if found.code_blocks >= 2:
            return "skill", "Mostly commands and examples for one kind of task."
        return "skill", "Reads like a procedure that is needed only sometimes."
    if rule >= 3:
        if procedure <= 1:
            return "keep", "States rules or facts that apply to every task."
        return "decide", "Part step-by-step, part always-on rules, so you should judge."
    if procedure >= 2:
        return "decide", "Some signs of a procedure, but not enough to say."
    if rule >= 1:
        return "decide", "Some signs of an always-on rule, but not enough to say."
    return "decide", "Sneck can’t tell from the wording, so you should judge."


def suggest_name(heading: str, index: int) -> str:
    """A valid skill name from a heading, or ``moved-rules-N`` when it has no usable letters."""
    folded = unicodedata.normalize("NFKD", heading).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")[:MAX_NAME].strip("-")
    try:
        return validate_skill_name(slug)
    except ValueError:
        return f"moved-rules-{index}"


def suggest_pointer(heading: str, name: str) -> str:
    label = clean(heading, 200)
    if len(label) > 60:
        label = label[:60].rsplit(" ", 1)[0] or label[:60]
    return f"{label or 'Opening text'}: use the {name} skill."


def range_sentence(label: str, start: int, end: int) -> str:
    where = f"Line {start}" if start == end else f"Lines {start}-{end}"
    return f"{where} of {label} can go once the skill works."


def analyse(text: str, limit: int | None = None) -> list[dict]:
    """Every section with its size, answer, one reason and the lines behind the answer."""
    lines = split_lines(text)
    rows = []
    for section in split_sections(text, limit):
        own = _slice(lines, section)
        body_from = section["heading_line"] - 1 + section["heading_lines"]
        body_from = max(body_from, section["start"] - 1)
        if section["front_matter"]:
            body_from = _front_matter_end(lines) + 1
        body = lines[body_from:section["end"]]
        found = _scan(body, body_from + 1)
        token_count = tokens.count_tokens(own)[0]
        answer, reason = _judge(section["heading"], found, token_count, section["front_matter"])
        picks = _evidence_lines(answer, found, section["heading_line"], bool(section["heading"]))
        evidence = [{"line": number, "text": clean(lines[number - 1], MAX_EVIDENCE_TEXT)} for number in picks]
        name = suggest_name(section["heading"], section["index"])
        rows.append({**section, "lines": section["end"] - section["start"] + 1, "tokens": token_count,
                     "imports": found.imports, "answer": answer, "answer_label": LABELS[answer],
                     "reason": reason, "evidence": [item for item in evidence if item["text"]],
                     "name": name, "pointer": suggest_pointer(section["heading"], name)})
    return rows


def build_draft(text: str, section: dict) -> dict:
    """The New skill form's name, description and body for one section. Nothing is saved."""
    body = section_text(text, section).strip("\n")
    heading = clean(section["heading"], 80)
    origin = f"the section “{heading}”" if heading else "the opening text of the file"
    description = ("Use when ... (Finish this sentence before you save: say when an agent should read "
                   f"this skill. Drafted from {origin}.)")
    return {"name": suggest_name(section["heading"], section["index"]),
            "description": description[:MAX_DESCRIPTION], "body": body + "\n"}
