"""The skill folder an AI proposal works on: safe capture and review staging.

Captures a whole skill tree without following links, reads its primary document
and stages a changed copy as a source-update review.  The captured digest is
compared again after staging, so a skill edited meanwhile is refused.
"""
from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path
from typing import NamedTuple

from . import frontmatter, source_update
from .ai_errors import AiError
from .documents import ACTIVE_DOCUMENT, DISABLED_DOCUMENT
from .file_reads import open_directory
from .sidecar_binding import MANAGER_SIDECARS
from .tree_hash import (MAX_SOURCE_FILES, MAX_SOURCE_FILE_BYTES, MAX_SOURCE_TOTAL_BYTES,
                           MAX_SOURCE_PATH_DEPTH)

MAX_BODY = 100_000
#: ``source`` of a staged review.  An AI edit and an ablation (which stages
#: its removal as a local edit) share the first, so both open in the hunk dialog.
LOCAL_EDIT_SOURCE = 'skillsmgr-ai-edit'
CONCISE_SOURCE = 'skillsmgr-ai-concise'


def guard_available() -> None:
    if (os.name != 'posix' or not getattr(os, 'O_NOFOLLOW', 0)
            or not getattr(os, 'O_DIRECTORY', 0) or os.open not in os.supports_dir_fd
            or os.stat not in os.supports_dir_fd or os.scandir not in os.supports_fd):
        raise AiError('safe tree capture is unavailable on this platform', 'ai-input')


def _read_file(parent: int, name: str) -> tuple[bytes, int]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0), dir_fd=parent)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SOURCE_FILE_BYTES:
            raise ValueError('non-regular or oversized file')
        chunks, total = [], 0
        while total <= MAX_SOURCE_FILE_BYTES:
            chunk = os.read(fd, min(65536, MAX_SOURCE_FILE_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        after = os.fstat(fd)
        if total > MAX_SOURCE_FILE_BYTES or (info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError('file changed or exceeds size limit')
        return b''.join(chunks), stat.S_IMODE(info.st_mode) & 0o777
    finally:
        os.close(fd)


def _walk(directory: int, prefix: str, files: dict, directories: dict, budget: list) -> None:
    names = []
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.name in MANAGER_SIDECARS:
                continue
            names.append(entry.name)
            if len(names) + len(files) + len(directories) > MAX_SOURCE_FILES:
                raise ValueError('skill tree exceeds item count limit')
    for name in sorted(names):
        relative = f'{prefix}/{name}' if prefix else name
        if len(relative.split('/')) > MAX_SOURCE_PATH_DEPTH or '\\' in relative:
            raise ValueError('unsafe or overly deep path')
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if len(files) + len(directories) >= MAX_SOURCE_FILES:
            raise ValueError('skill tree exceeds item count limit')
        if stat.S_ISDIR(info.st_mode):
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            try:
                directories[relative] = stat.S_IMODE(os.fstat(fd).st_mode) & 0o777
                _walk(fd, relative, files, directories, budget)
            finally:
                os.close(fd)
        elif stat.S_ISREG(info.st_mode):
            raw, mode = _read_file(directory, name)
            budget[0] += len(raw)
            if budget[0] > MAX_SOURCE_TOTAL_BYTES or len(files) >= MAX_SOURCE_FILES:
                raise ValueError('skill tree exceeds size or file count limits')
            files[relative] = (raw, mode)
        else:
            raise ValueError('skill tree contains a symlink or special file')


def _tree_hash(files: dict) -> str:
    digest = hashlib.sha256()
    for path, (raw, _mode) in sorted(files.items(), key=lambda item: item[0].split('/')):
        encoded = path.encode('utf-8')
        digest.update(len(encoded).to_bytes(8, 'big'))
        digest.update(encoded)
        digest.update(raw)
    return digest.hexdigest()


def capture(path: Path) -> tuple[dict, dict, str]:
    guard_available()
    try:
        fd = open_directory(path)
        try:
            files: dict[str, tuple[bytes, int]] = {}
            directories = {'': stat.S_IMODE(os.fstat(fd).st_mode) & 0o777}
            _walk(fd, '', files, directories, [0])
        finally:
            os.close(fd)
        return files, directories, _tree_hash(files)
    except (OSError, ValueError, UnicodeError) as exc:
        raise AiError(f'cannot safely capture skill tree: {exc}', 'ai-input') from None


def primary_name(disabled: bool) -> str:
    return DISABLED_DOCUMENT if disabled else ACTIVE_DOCUMENT


def disk_body(body: str, prefix: str) -> str:
    return body.replace('\n', '\r\n') if prefix.endswith('\r\n') else body


def document(files: dict, disabled: bool, name: str) -> tuple[str, str, str]:
    primary = primary_name(disabled)
    try:
        text = files[primary][0].decode('utf-8')
        data, _ = frontmatter.parse_frontmatter(text)
        try:
            prefix, body = frontmatter.split_document(text)
        except frontmatter.FrontmatterError:
            raise ValueError('frontmatter or skill name is invalid') from None
        if data.get('name') != name:
            raise ValueError('frontmatter or skill name is invalid')
        if len(prefix + body) > MAX_BODY:
            raise ValueError('skill document exceeds model input limit')
        return primary, prefix, body
    except (KeyError, UnicodeError, frontmatter.FrontmatterError, ValueError) as exc:
        raise AiError(f'cannot read skill document: {exc}', 'ai-input') from None


class Capture(NamedTuple):
    files: dict
    directories: dict
    digest: str
    primary: str
    prefix: str


def capture_skill(target: dict) -> tuple[Capture, str]:
    """Capture ``target``'s physical folder and read its primary document: ``(capture, body)``."""
    files, directories, digest = capture(Path(target['physical_path']))
    primary, prefix, body = document(files, target['disabled'], target['name'])
    return Capture(files, directories, digest, primary, prefix), body


def _write_candidate(root: Path, files: dict, directories: dict) -> None:
    for directory in sorted(directories, key=lambda p: (p.count('/'), p)):
        if directory:
            (root / directory).mkdir(parents=True, exist_ok=True)
    for path, (raw, mode) in files.items():
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as handle:
            handle.write(raw)
        destination.chmod(mode)
    for directory in sorted(directories, key=lambda p: (-p.count('/'), p)):
        (root / directory).chmod(directories[directory])


def stage(data_dir: Path, target: dict, cap: Capture, proposal: dict, *, local_edit: bool = False,
          provenance: dict | None = None) -> dict:
    original, directories, digest = cap.files, cap.directories, cap.digest
    files = dict(original)
    files[cap.primary] = ((cap.prefix + proposal['body']).encode('utf-8'), original[cap.primary][1])
    for ref in proposal['references']:
        files[ref['path']] = (ref['text'].encode('utf-8'), 0o600)
    with tempfile.TemporaryDirectory(prefix='skillsmgr-ai-candidate-') as temp:
        candidate = Path(temp) / 'candidate'
        candidate.mkdir(mode=0o700)
        _write_candidate(candidate, files, directories)
        review = source_update.prepare_local_update(data_dir, target['name'], target['scope'], candidate,
                                                    target_path=target['physical_path'],
                                                    source_value=LOCAL_EDIT_SOURCE if local_edit else CONCISE_SOURCE,
                                                    local_edit=local_edit, provenance=provenance)
    try:
        current_files, current_directories, current_digest = capture(Path(target['physical_path']))
        if (review.get('current_hash') != digest or current_digest != digest
                or current_files != original or current_directories != directories):
            raise AiError('skill changed while the proposal was being prepared', 'ai-conflict', 409)
    except Exception:
        if review.get('review_id'):
            source_update.cancel_update_review(data_dir, review['review_id'])
        raise
    return review
