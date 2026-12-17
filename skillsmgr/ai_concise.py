"""Propose a shorter skill and stage it through the source-update review."""
from __future__ import annotations

import re
from pathlib import Path

from . import skill_tree, source_update
from .ai import MAX_OUTPUT_TOKENS, AiError, AiRun, UNTRUSTED_RULE, untrusted_block
from .ai_runs import save_run
from .ai_parse import estimate_flag, utf8_size
from .ai_transport import output_allowance
from .markdown_blocks import HEADING, lines_with_code_state
from .tree_hash import MAX_SOURCE_FILE_BYTES
from .tokens import count_tokens

MAX_REFS = 12
MAX_REF_BYTES = 32_000
_SYSTEM = ('You help shorten an AI coding-agent skill. Return JSON with body and references. '
           'Keep essential instructions in the body and move details to reference files. '
           'Each reference has a path references/<lowercase-slug>.md and a text field. '
           'The body must link every new reference. Do not change frontmatter.')
_REF_PATH = re.compile(r'^references/[a-z0-9]+(?:-[a-z0-9]+)*\.md$')


def _section_row(heading: str, line: int, text: str) -> dict:
    tokens, method = count_tokens(text)
    return {'heading': heading, 'line': line, 'tokens': tokens, 'method': method}


def _sections(body: str) -> list[dict]:
    sections: list = []
    chunk: list = []
    heading, start = 'Preamble', 1
    for number, (line, in_code) in enumerate(lines_with_code_state(body.splitlines(keepends=True)), 1):
        title = None if in_code else HEADING.match(line.rstrip('\r\n'))
        if title:
            if chunk:
                sections.append(_section_row(heading, start, ''.join(chunk)))
            heading, start, chunk = title.group(2), number, []
        chunk.append(line)
    if chunk:
        sections.append(_section_row(heading, start, ''.join(chunk)))
    return sections


def _reference(item, existing: set) -> dict:
    if not isinstance(item, dict):
        raise AiError('model returned invalid reference', 'ai-bad-output', 502)
    path, text = item.get('path'), item.get('text')
    if (not isinstance(path, str) or len(path) > 200 or not _REF_PATH.fullmatch(path)
            or path.casefold() in existing or not isinstance(text, str) or utf8_size(text) > MAX_REF_BYTES):
        raise AiError('model reference has an unsafe path, collision, or oversized text', 'ai-bad-output', 502)
    existing.add(path.casefold())
    tokens, method = count_tokens(text)
    return {'path': path, 'text': text, 'tokens': tokens, 'method': method}


def _references(answer: dict, files: dict, directories: dict) -> list[dict]:
    raw = answer.get('references')
    if not isinstance(raw, list) or len(raw) > MAX_REFS:
        raise AiError('model returned invalid references', 'ai-bad-output', 502)
    existing = {p.casefold() for p in files} | {p.casefold() for p in directories}
    if ('references' in {p.casefold() for p in files}
            or any(p.casefold() == 'references' and p != 'references' for p in directories)):
        raise AiError('references path conflicts with an existing entry', 'ai-input')
    return [_reference(item, existing) for item in raw]


def _visible_markdown(body: str) -> str:
    body = re.sub(r'<!--.*?(?:-->|\Z)', '', body, flags=re.DOTALL)
    visible = [re.sub(r'`+[^`]*`+', '', line)
               for line, in_code in lines_with_code_state(body.splitlines()) if not in_code]
    return '\n'.join(visible)


def _has_reference_link(body: str, path: str) -> bool:
    pattern = r'(?<!!)\[[^]\n]+\]\((?:' + re.escape(path) + r'|<' + re.escape(path) + r'>)\)'
    return bool(re.search(pattern, _visible_markdown(body)))


def _proposal(answer, files: dict, directories: dict) -> dict:
    if not isinstance(answer, dict) or not isinstance(answer.get('body'), str):
        raise AiError('model returned no proposed body', 'ai-bad-output', 502)
    body = answer['body']
    if not body.strip() or len(body) > skill_tree.MAX_BODY or utf8_size(body) > MAX_SOURCE_FILE_BYTES:
        raise AiError('model returned an empty or oversized body', 'ai-bad-output', 502)
    refs = _references(answer, files, directories)
    for ref in refs:
        if not _has_reference_link(body, ref['path']):
            raise AiError('the proposed body must link each new reference', 'ai-bad-output', 502)
    return {'body': body, 'references': refs}


def _counts(original: str, modified: str | None, refs: list[dict]) -> dict:
    before, method = count_tokens(original)
    after = count_tokens(modified)[0] if modified is not None else None
    added = sum(r['tokens'] for r in refs)
    return {'primary_before': before, 'primary_after': after, 'reference_added': added if modified is not None else None,
            'total_before': before, 'total_after': after + added if after is not None else None,
            'method': method, 'primary_saved': before - after if after is not None else None,
            'total_saved': before - after - added if after is not None else None,
            'scope': 'primary document plus newly added references; existing companions excluded'}


def _review_status(state: object) -> str:
    statuses = {'pending': 'review-required', 'blocked': 'blocked', 'no-change': 'no-change'}
    return statuses.get(state if isinstance(state, str) else "", 'blocked')


def concise_skill(data_dir: Path, payload: dict) -> dict:
    name, scope = payload.get('name'), payload.get('scope')
    try:
        target = source_update.resolve_target(Path(data_dir), name, scope, payload.get('target_path'))
    except (source_update.SourceUpdateError, ValueError, TypeError) as exc:
        raise AiError(str(exc), 'ai-input') from None
    cap, body = skill_tree.capture_skill(target)
    original_text = cap.files[cap.primary][0].decode('utf-8')
    estimate = estimate_flag(payload)
    run = AiRun(data_dir, 'concise', estimate_only=estimate)
    request = ('Shorten this skill and propose reference files.\n' + untrusted_block('skill', cap.prefix + body)
               + '\nReturn JSON: {"body":"...","references":[{"path":"references/name.md","text":"..."}]}')
    preview = {'system': _SYSTEM + '\n\n' + UNTRUSTED_RULE, 'user': request,
               'max_output_tokens': output_allowance(run.config, MAX_OUTPUT_TOKENS)}
    plan = run.review_plan(payload, [target['scope'], target['physical_path'], cap.digest, preview])
    answer = run.ask_json(_SYSTEM, request, max_output=MAX_OUTPUT_TOKENS)
    result = {'kind': 'concise', 'scope': scope, 'name': name, 'status': 'estimate',
              'sections': _sections(body), 'tokens': _counts(original_text, None, []),
              'proposal': None, 'review': None,
              'egress': [f'The full primary skill document for {name} goes to the configured model.'],
              'run': run.label()}
    if estimate:
        result.update({**plan, 'request_preview': preview})
    if not estimate:
        proposal = _proposal(answer, cap.files, cap.directories)
        review = skill_tree.stage(data_dir, target, cap, proposal,
                                  provenance=run.provenance('Shorten this skill', 'whole tree'))
        status = _review_status(review.get('review_state'))
        result.update({'status': status, 'proposal': proposal, 'review': review,
                       'tokens': _counts(original_text, cap.prefix + proposal['body'], proposal['references'])})
        try:
            result['run_id'] = save_run(data_dir, result)
        except Exception:
            if review.get('review_id'):
                source_update.cancel_update_review(data_dir, review['review_id'])
            raise
    return result
