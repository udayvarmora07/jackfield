"""The on-disk shape of one skill.

A skill directory holds exactly one of ``SKILL.md`` or ``SKILL.md.disabled``;
other modules ask here rather than spelling the names.
"""

from __future__ import annotations

import os
import stat
import time
from hashlib import sha256

from pathlib import Path

from .atomic_io import IS_WINDOWS, WINDOWS_RETRY_DELAY, mutation_lock
from .errors import SkillNotFound, StoreError
from .file_reads import read_whole_regular_file

ACTIVE_DOCUMENT = "SKILL.md"
DISABLED_DOCUMENT = "SKILL.md.disabled"
DOCUMENT_NAMES = frozenset({ACTIVE_DOCUMENT, DISABLED_DOCUMENT})

__all__ = [
    "ACTIVE_DOCUMENT",
    "DISABLED_DOCUMENT",
    "DOCUMENT_NAMES",
    "active_document_text",
    "check_mutation_documents",
    "conflicting_documents",
    "document_path",
    "document_text",
    "has_document",
    "holds_special_document",
    "read_skill_text",
    "read_skill_text_strict",
    "reject_conflicting_documents",
    "require_enabled_document",
    "skill_lock",
    "toggle_document",
]


def check_mutation_documents(skill_dir: Path) -> None:
    for filename in DOCUMENT_NAMES:
        if (skill_dir / filename).is_symlink():
            raise StoreError("cannot mutate a symlinked skill document; replace the link with a regular file first")


def skill_lock(skill_dir: Path):
    """The mutation lock every writer of one skill holds, whatever its scope."""
    return mutation_lock(Path(skill_dir) / ACTIVE_DOCUMENT)


def read_skill_text(path: Path | str) -> tuple[str, str | None]:
    """``(text, decode_error)``; invalid UTF-8 stays readable with U+FFFD (issue #13).

    Write paths must use :func:`read_skill_text_strict`, so replacement
    characters are never written back. A pipe or other special file raises
    ``OSError`` instead of blocking.
    """
    raw = read_whole_regular_file(path)
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return raw.decode("utf-8", errors="replace"), (
            f"{path} is not valid UTF-8 (byte 0x{raw[exc.start]:02x} at offset "
            f"{exc.start}); re-save it as UTF-8"
        )


def read_skill_text_strict(path: Path, *, subject: str) -> str:
    """Read a document that is about to be rewritten; undecodable fails closed."""
    text, decode_error = read_skill_text(path)
    if decode_error is not None:
        raise StoreError(f"cannot safely rewrite {subject}: {decode_error}")
    return text


def check_edit_target(document: Path, text: str, expected: tuple[str, str] | None) -> None:
    if expected is None:
        return
    folder, digest = expected
    if document.is_symlink() or document.parent.resolve() != Path(folder) or sha256(text.encode("utf-8")).hexdigest() != digest:
        raise StoreError("This skill changed on disk. Refresh files before saving.")


def edit_receipt(expected: tuple[str, str] | None, snapshot: str | None, text: str) -> dict:
    if expected is None or snapshot is None:
        return {}
    return {"snapshot": snapshot, "content_hash": sha256(text.encode("utf-8")).hexdigest()}


def document_link_escapes(
    candidate: Path | str, skill_dir: Path | str, *, mode: int | None = None
) -> bool:
    """True when *candidate* is a symlink whose real target leaves *skill_dir*.

    One ``lstat``; the real paths are resolved only when it actually is a link.
    Anything that cannot be proven contained counts as escaping.
    """
    if mode is None:
        try:
            mode = os.lstat(candidate).st_mode
        except OSError:
            return True
    if not stat.S_ISLNK(mode):
        return False
    try:
        root = Path(skill_dir).resolve()
        target = Path(os.path.realpath(candidate))
    except (OSError, RuntimeError):
        return True
    return not target.is_relative_to(root)


def _usable_candidate(candidate: Path, skill_dir: Path) -> bool:
    return candidate.is_file() and not document_link_escapes(candidate, skill_dir)


def document_path(skill_dir: Path) -> Path | None:
    """The usable document a skill directory holds (enabled first), or ``None``.

    A document that is a link out of the skill folder is not usable and its
    content is never read through here; the loader reports it as ``link_escape``.
    """
    for filename in (ACTIVE_DOCUMENT, DISABLED_DOCUMENT):
        candidate = skill_dir / filename
        if _usable_candidate(candidate, skill_dir):
            return candidate
    return None


def _lexical_document_path(skill_dir: Path) -> Path | None:
    """The first document name that exists as a file, link or not."""
    for filename in (ACTIVE_DOCUMENT, DISABLED_DOCUMENT):
        candidate = skill_dir / filename
        if candidate.is_file():
            return candidate
    return None


def active_document_text(skill_dir: Path) -> str:
    """The enabled document's text, or ``""`` when absent or an escaping link."""
    document = skill_dir / ACTIVE_DOCUMENT
    return read_skill_text(document)[0] if _usable_candidate(document, skill_dir) else ""


#: Windows only. A document being replaced is briefly "delete pending", where
#: ``stat``/``open`` raise ``PermissionError``; readers retry for about 100 ms.
#: The writer side is ``atomic_io._replace``.
WINDOWS_READ_ATTEMPTS = 10


def read_through_replace(read):
    """``read()``, retried on Windows while a replace hides or refuses the file.

    *read* returns ``None`` when it finds no document. The last attempt's
    result or ``PermissionError`` reaches the caller.
    """
    attempts = WINDOWS_READ_ATTEMPTS if IS_WINDOWS else 1
    for attempt in range(1, attempts + 1):
        try:
            result = read()
        except PermissionError:
            if attempt == attempts:
                raise
        else:
            if result is not None or attempt == attempts:
                return result
        time.sleep(WINDOWS_RETRY_DELAY)


def document_text(skill_dir: Path, *, lossy: bool = True) -> str:
    """The document's text, or ``""`` when absent or unreadable.

    ``lossy=False`` also returns ``""`` for invalid UTF-8.
    """
    attempts = WINDOWS_READ_ATTEMPTS if IS_WINDOWS else 1
    for attempt in range(1, attempts + 1):
        text = _read_document_once(skill_dir, lossy)
        if text is not None:
            return text
        if attempt < attempts:
            time.sleep(WINDOWS_RETRY_DELAY)
    return ""


def _read_document_once(skill_dir: Path, lossy: bool) -> str | None:
    """``None`` when absent or unreadable."""
    document = document_path(skill_dir)
    if document is None:
        return None
    try:
        text, decode_error = read_skill_text(document)
    except OSError:
        return None
    return "" if decode_error and not lossy else text


def has_document(skill_dir: Path) -> bool:
    """Whether a document file exists, even one the loader will refuse as a link escape."""
    return _lexical_document_path(skill_dir) is not None


def holds_special_document(skill_dir: Path) -> bool:
    """Whether a document name is a pipe, socket or device, which is never read."""
    for filename in (ACTIVE_DOCUMENT, DISABLED_DOCUMENT):
        try:
            mode = os.stat(skill_dir / filename).st_mode
        except (OSError, ValueError):
            continue
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            return True
    return False


def conflicting_documents(skill_dir: Path) -> bool:
    """True when a skill directory holds *both* documents.

    A toggle would silently destroy one, so every toggle or install must refuse.
    """
    return (skill_dir / ACTIVE_DOCUMENT).is_file() and (skill_dir / DISABLED_DOCUMENT).is_file()


def _where(scope_id: str | None) -> str:
    return f" in scope '{scope_id}'" if scope_id else ""


def reject_conflicting_documents(skill_dir: Path, name: str, *, scope_id: str | None = None) -> None:
    """Raise :class:`StoreError` unless *skill_dir* holds at most one document."""
    if conflicting_documents(skill_dir):
        raise StoreError(
            f"skill '{name}' has both SKILL.md and SKILL.md.disabled{_where(scope_id)}; "
            "remove one of the two documents first"
        )


def require_enabled_document(skill_dir: Path, name: str, *, scope_id: str | None = None) -> Path:
    document = skill_dir / ACTIVE_DOCUMENT
    if document.is_file():
        return document
    where = _where(scope_id)
    if (skill_dir / DISABLED_DOCUMENT).is_file():
        raise StoreError(f"skill '{name}' is disabled{where}; enable it first")
    raise SkillNotFound(f"skill '{name}' has no SKILL.md{where}")


def toggle_document(skill_dir: Path, name: str, *, enable: bool, scope_id: str | None = None) -> None:
    """The caller holds the lock that makes the checks and the rename one step."""
    src = skill_dir / (DISABLED_DOCUMENT if enable else ACTIVE_DOCUMENT)
    dst = skill_dir / (ACTIVE_DOCUMENT if enable else DISABLED_DOCUMENT)
    where = _where(scope_id)
    if not src.is_file():
        if dst.is_file():
            raise StoreError(f"skill '{name}' is already {'enabled' if enable else 'disabled'}{where}")
        raise SkillNotFound(f"skill '{name}' is not installed{where}")
    reject_conflicting_documents(skill_dir, name, scope_id=scope_id)
    try:
        src.rename(dst)
    except FileNotFoundError:
        # STORE-11: a change made outside the tool can still race the lock.
        raise StoreError(
            f"skill '{name}' changed concurrently{where} (another process moved "
            f"{src.name}); retry the {'enable' if enable else 'disable'}"
        ) from None
