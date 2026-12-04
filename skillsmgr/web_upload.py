"""Internal multipart and folder-upload helpers for the local web UI."""

from __future__ import annotations

import re
import shutil
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import compat32 as _email_policy
from email.utils import collapse_rfc2231_value, unquote
from pathlib import Path, PurePosixPath
from typing import Callable

from .documents import ACTIVE_DOCUMENT, DOCUMENT_NAMES
from .errors import StoreError
from .path_safety import canonical_mkdtemp


MAX_UPLOAD_PARTS = 200
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def multipart_boundary(content_type: str) -> str:
    match = re.search(r"boundary=([^;]+)", content_type)
    if not match:
        raise StoreError("multipart boundary missing")
    return match.group(1).strip('"')


def parse_multipart(raw: bytes, boundary: str) -> list[dict]:
    """Parse the limited multipart form used by webkitdirectory uploads.

    Returns dicts of ``name``, ``filename`` and ``content``; the caller must
    validate filename containment. SEC-11: RFC 2046 framing keeps content bytes
    exact, and the email parser decodes RFC 2231/5987 filenames.
    """

    marker = b"--" + boundary.encode()
    chunks = _split_multipart(raw, marker)
    # A two-chunk body is unterminated and still carries its framing CRLF.
    has_delimiter = len(chunks) > 2
    parts = []
    for index, chunk in enumerate(chunks):
        if chunk.startswith(b"--"):
            break
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        elif chunk.startswith(b"\n"):
            chunk = chunk[1:]
        header_blob, sep, content = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        # Only an unterminated body still has the framing CRLF here.
        if not has_delimiter and index == len(chunks) - 1:
            if content.endswith(b"\r\n"):
                content = content[:-2]
            elif content.endswith(b"\n"):
                content = content[:-1]
        headers = BytesParser(policy=_email_policy).parsebytes(header_blob + b"\r\n")
        name = headers.get_param("name", header="content-disposition") or ""
        filename = headers.get_param("filename", header="content-disposition")
        if isinstance(filename, tuple):
            filename = collapse_rfc2231_value(filename)
        elif filename is not None:
            filename = unquote(filename)
        parts.append(
            {
                "name": name,
                "filename": filename,
                "content": content,
            }
        )
    return parts


def _split_multipart(raw: bytes, marker: bytes) -> list[bytes]:
    """Split a multipart body on exact RFC 2046 delimiter lines.

    Bare LF framing is accepted from hand-rolled local clients.
    """
    for line_break in (b"\r\n", b"\n"):
        framed = line_break + raw
        prefix = line_break + marker
        chunks: list[bytes] = []
        cursor = 0
        search = 0
        while True:
            index = framed.find(prefix, search)
            if index < 0:
                chunks.append(framed[cursor:])
                break
            after = index + len(prefix)
            suffix = framed[after:after + 2]
            if suffix not in (b"\r\n", b"\n", b"--", b""):
                # Content, not framing: advance only the search cursor.
                search = index + len(line_break)
                continue
            chunks.append(framed[cursor:index])
            cursor = after
            search = after
        if len(chunks) > 1:
            return chunks
    return [raw]


def _unsafe_part_reason(rel: str) -> str | None:
    """Why *rel* may not be staged under the upload root, or ``None`` (docs/24 §D3-5)."""
    if not rel:
        # A form field has no path to judge.
        return None
    if rel.startswith("/"):
        return "absolute path"
    if "\\" in rel:
        return "backslash separator"
    if ".." in PurePosixPath(rel).parts:
        return "parent-directory segment"
    if "\x00" in rel:
        return "NUL byte in the file name"
    return None


def _plan_staging(file_parts: list[dict]) -> list[tuple[str, bytes]]:
    """Decide every destination before touching disk.

    An unsafe path rejects the whole upload (docs/24 §D3-5), as does a name
    that is both file and directory (SEC-6).
    """
    planned: list[tuple[str, bytes]] = []
    staged: set[str] = set()
    for part in file_parts:
        rel = part["filename"]
        if not rel:
            continue
        reason = _unsafe_part_reason(rel)
        if reason is not None:
            raise StoreError(f"uploaded file {rel!r} is unsafe: {reason}")
        parts = PurePosixPath(rel).parts
        for index in range(len(parts) - 1):
            if "/".join(parts[: index + 1]) in staged:
                raise StoreError(
                    f"a file and a directory share the name {parts[index]!r}"
                )
        for existing in staged:
            if existing.startswith(rel + "/"):
                raise StoreError(
                    f"a file and a directory share the name "
                    f"{PurePosixPath(rel).name!r}"
                )
        staged.add(rel)
        planned.append((rel, part.get("content") or b""))
    return planned


def _check_limits(file_parts: list[dict]) -> None:
    if len(file_parts) > MAX_UPLOAD_PARTS:
        raise StoreError(f"too many upload parts (max {MAX_UPLOAD_PARTS})")
    if sum(len(part.get("content") or b"") for part in file_parts) > MAX_UPLOAD_BYTES:
        raise StoreError("upload too large")


def _write_staged(tmp_root: Path, planned: list[tuple[str, bytes]]) -> None:
    for rel, content in planned:
        target = (tmp_root / rel).resolve()
        if not target.is_relative_to(tmp_root):
            raise StoreError(f"uploaded file {rel!r} is unsafe: it escapes the upload root")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        except (OSError, ValueError) as exc:
            # SEC-6: the OS wording, never a raw Python exception.
            reason = getattr(exc, "strerror", None) or "unsupported file name"
            raise StoreError(f"cannot stage uploaded file {rel!r}: {reason}") from exc


def upload_folder(file_parts: list[dict], add_skill: Callable[[Path], dict]) -> dict:
    """Stage a webkitdirectory upload, then add each discovered skill.

    **[SPEC] An unsafe part aborts the upload** before anything is written.
    """

    _check_limits(file_parts)
    skill_files = [
        part
        for part in file_parts
        if part["filename"] and part["filename"].endswith(ACTIVE_DOCUMENT)
    ]
    if not skill_files:
        raise StoreError("no SKILL.md files in upload")

    planned = _plan_staging(file_parts)

    tmp_root = canonical_mkdtemp("skillsmgr-add-")
    imported: list[str] = []
    skipped: list[str] = []
    try:
        _write_staged(tmp_root, planned)
        for skill_file in sorted(tmp_root.rglob(ACTIVE_DOCUMENT)):
            source_dir = skill_file.parent
            try:
                result = add_skill(source_dir)
                imported.append(result["name"])
            except StoreError as exc:
                skipped.append(f"{source_dir.name}: {exc}")
        return {"imported": imported, "skipped": skipped}
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


@contextmanager
def staged_single_skill(file_parts: list[dict]):
    """Yield one uploaded skill root for review-first operations; never installs."""
    _check_limits(file_parts)
    names = [part.get("filename") for part in file_parts if part.get("filename")]
    primary = [name for name in names if PurePosixPath(name).name in DOCUMENT_NAMES]
    if len(primary) != 1:
        raise StoreError("upload must contain exactly one SKILL.md or SKILL.md.disabled")
    root_name = PurePosixPath(primary[0]).parent
    if str(root_name) in ("", "."):
        root_name = PurePosixPath(".")
    if any(PurePosixPath(name).parts[:len(root_name.parts)] != root_name.parts for name in names):
        raise StoreError("upload must contain exactly one skill root")
    planned = _plan_staging(file_parts)
    tmp_root = canonical_mkdtemp("skillsmgr-update-")
    try:
        # Wrap only staging: the caller's own errors re-enter at the ``yield``.
        try:
            _write_staged(tmp_root, planned)
        except (OSError, ValueError) as exc:
            reason = getattr(exc, "strerror", None) or "unsupported file name"
            raise StoreError(f"cannot stage uploaded file: {reason}") from exc
        yield tmp_root if str(root_name) == "." else tmp_root / root_name
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
