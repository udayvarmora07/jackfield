"""The line-hunk engine behind a reviewable AI edit: diff, accept a subset, merge.

A hunk id is bound to its position and text, so a proposal that changed since
it was shown no longer matches the ids the user accepted.
"""
from __future__ import annotations

import difflib
import hashlib
import json

from .ai_errors import AiError

_DIFF_CELLS = 90_000


def _changed_window(old: list, new: list) -> tuple[int, int]:
    """Lengths of the common leading and trailing lines."""
    lead = 0
    while lead < min(len(old), len(new)) and old[lead] == new[lead]:
        lead += 1
    tail = 0
    while tail < min(len(old), len(new)) - lead and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    return lead, tail


def _opcodes(old: list, new: list) -> list:
    """Diff only the changed middle. Above ``_DIFF_CELLS`` it is one hunk, so cost stays bounded."""
    lead, tail = _changed_window(old, new)
    middle_old, middle_new = old[lead:len(old) - tail], new[lead:len(new) - tail]
    if len(middle_old) * len(middle_new) > _DIFF_CELLS:
        found = [('replace', 0, len(middle_old), 0, len(middle_new))]
    else:
        found = difflib.SequenceMatcher(None, middle_old, middle_new, autojunk=False).get_opcodes()
    return [(tag, i1 + lead, i2 + lead, j1 + lead, j2 + lead) for tag, i1, i2, j1, j2 in found
            if tag != 'equal']


def hunks(before: str, after: str) -> list:
    """Line hunks from ``before`` to ``after``. Each id is bound to its position and text."""
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    hunks = []
    for _tag, i1, i2, j1, j2 in _opcodes(old, new):
        removed, added = ''.join(old[i1:i2]), ''.join(new[j1:j2])
        digest = hashlib.sha256(json.dumps([i1, i2, removed, added]).encode('utf-8')).hexdigest()[:16]
        hunks.append({'id': digest, 'line': i1 + 1, 'removed': removed, 'added': added, 'span': (i1, i2, j1, j2)})
    return hunks


def public_hunks(before: str, after: str) -> list:
    return [{key: hunk[key] for key in ('id', 'line', 'removed', 'added')} for hunk in hunks(before, after)]


def merge(before: str, after: str, hunks: list, accepted: set) -> str:
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    merged, cursor = [], 0
    for hunk in hunks:
        i1, i2, j1, j2 = hunk['span']
        merged.extend(old[cursor:i1])
        merged.extend(new[j1:j2] if hunk['id'] in accepted else old[i1:i2])
        cursor = i2
    merged.extend(old[cursor:])
    return ''.join(merged)


def accepted_ids(raw, hunks: list) -> set:
    known = {hunk['id'] for hunk in hunks}
    if (not isinstance(raw, list) or not all(isinstance(item, str) for item in raw)
            or len(set(raw)) != len(raw)):
        raise AiError('accepted must be a list of distinct change ids', 'ai-input')
    if not set(raw) <= known:
        raise AiError('the proposal changed. Generate the edit again', 'ai-conflict', 409)
    if not raw or len(raw) == len(known):
        raise AiError('keep at least one change and leave at least one out', 'ai-input')
    return set(raw)
