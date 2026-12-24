"""Local web UI backend for Sneck (stdlib only).

Binds to 127.0.0.1 only: local desktop software, never a public service.
"""

from __future__ import annotations

import gzip
import hashlib
import os
import re
import select
import socket
import shutil
import subprocess  # nosec B404 - only the allowlisted installer and trusted opener use it.
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


# The AI modules are imported by the routes that use them: they were over half
# of the start-up imports, and most visits never open an AI tool.
from . import (batch, doctor, effective, evals, install, pause_all, problem_skill, project_lines, project_sets,
               rules_to_skills, scopes, tracking)
from .documents import document_text
from .editor_copy import save_copies, undo_copy
from .context import set_active_store, set_scope_overlay
from .errors import SkillNotFound, StoreError
from .file_reads import read_regular_file_with_stat
from . import __version__
from .cli_output import home_display
from .compiled_ui import CompiledPage
from .store import Store
from . import inventory
from .tree_hash import SHA256_LOWER
from .tokens import DEFAULT_WINDOW, estimate, window_name
from .diagnostics import diagnose as _diagnose
from .launcher_security import trusted_executable
from .web_security import (
    DEFAULT_PORT, RequestError, is_loopback_host, require_same_user, url_host, validate_request,
)
from .web_serialization import json_bytes, parse_json_object
from .adapters import project_observation, workspaces_payload
from .catalog import delete_profile, enrich_rows, load_catalog, profile_preview, save_profile, update_tags
from .external_scan import scan_options
from .path_safety import contained_entry, contained_path
from .skill_create import SKILL_FIELDS, new_skill_document, new_skill_fields
from .skill_reader import read_skill_view
from .source_update import cancel_update_review, commit_update_review, list_update_snapshots, prepare_local_update, prepare_snapshot_update, read_update_review
from .templates import create_template, list_templates, read_template, template_path
from .validator import validate_skill
from .limits import HISTORY_DEFAULT_LIMIT, HISTORY_MAX_LIMIT
from .web_upload import MAX_UPLOAD_BYTES, multipart_boundary, parse_multipart, staged_single_skill, upload_folder

_WEBUI_DIR = Path(__file__).resolve().parent / "webui"
_STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    # Stricter consumers refuse a woff2 sent as application/octet-stream.
    ".woff2": "font/woff2",
    ".woff": "font/woff",
}

_COMPILED_PAGE = CompiledPage(_WEBUI_DIR)


def _static_file(rel: str) -> Path | None:
    """The web UI file for *rel*, or ``None`` when missing, outside, or unnameable here."""
    try:
        candidate = (_WEBUI_DIR / rel).resolve()
        if candidate.is_relative_to(_WEBUI_DIR) and candidate.is_file():
            return candidate
    except (OSError, RuntimeError, ValueError):
        return None
    return None


# One stat on a cache hit avoids rereading or hashing vendored bundles. Include
# the file identity and change time as well as its size and modification time.
_StaticVersion = tuple[str, int, int, int, int, int]
_StaticPayload = tuple[bytes, bytes | None, str, str]
_STATIC_CACHE: dict[_StaticVersion, _StaticPayload] = {}
_STATIC_CACHE_LOCK = threading.Lock()
_STATIC_CACHE_LIMIT = 128
_MAX_STATIC_ASSET_BYTES = 8 * 1024 * 1024
# Once per file version, so the smaller level 6 is worth it (6.9 MB measured:
# level 1 24 ms / 686 KB, level 6 48 ms / 487 KB, level 9 77 ms / 485 KB).
_GZIP_LEVEL = 6
_GZIP_MIN_BYTES = 1024
# Already-compressed or binary formats: gzip wastes CPU and can grow them.
_BINARY_STATIC_SUFFIXES = frozenset({
    ".png", ".ico", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".woff", ".woff2",
    ".gz", ".zip", ".tar", ".pdf",
})


def _static_version(path: Path, info: os.stat_result) -> _StaticVersion:
    return str(path), info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def _remember_static(key: _StaticVersion, payload: _StaticPayload) -> None:
    for old in [entry for entry in _STATIC_CACHE if entry[0] == key[0]]:
        del _STATIC_CACHE[old]
    _STATIC_CACHE[key] = payload
    if len(_STATIC_CACHE) > _STATIC_CACHE_LIMIT:
        del _STATIC_CACHE[next(iter(_STATIC_CACHE))]


def _static_etag(body: bytes) -> str:
    return '"' + hashlib.sha256(body).hexdigest() + '"'


def _static_payload(path: Path) -> _StaticPayload:
    """Identity and gzip bytes with a distinct strong ETag for each."""
    with _STATIC_CACHE_LOCK:
        try:
            key = _static_version(path, path.stat())
        except OSError:
            return b"", None, "", ""
        cached = _STATIC_CACHE.get(key)
        if cached is not None:
            return cached
        try:
            body, opened = read_regular_file_with_stat(path, _MAX_STATIC_ASSET_BYTES, follow_symlinks=False)
            stable = key == _static_version(path, opened) == _static_version(path, path.stat())
        except (OSError, ValueError):
            return b"", None, "", ""
        gzipped = (
            gzip.compress(body, compresslevel=_GZIP_LEVEL, mtime=0)
            if len(body) >= _GZIP_MIN_BYTES and path.suffix.lower() not in _BINARY_STATIC_SUFFIXES
            else None
        )
        cached = (body, gzipped, _static_etag(body), _static_etag(gzipped) if gzipped is not None else "")
        if stable:
            _remember_static(key, cached)
        return cached


_QVALUE = re.compile(r"(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)")


def _encoding_quality(parameters: list[str]) -> float:
    for parameter in parameters:
        key, _, value = parameter.strip().partition("=")
        if key.strip().lower() == "q":
            value = value.strip()
            return float(value) if _QVALUE.fullmatch(value) else 0
    return 1


def _static_encoding(headers: list[str], *, gzip_available: bool) -> str | None:
    weights: dict[str, float] = {}
    for field in headers:
        for token in field.split(","):
            coding, *parameters = token.split(";")
            coding = coding.strip().lower()
            if coding in ("gzip", "identity", "*"):
                quality = _encoding_quality(parameters)
                weights[coding] = min(weights.get(coding, 1), quality)
    wildcard = weights.get("*")
    identity = weights.get("identity", 0 if wildcard == 0 else 1)
    gzip_weight = weights.get("gzip", wildcard or 0)
    if gzip_available and gzip_weight > 0 and gzip_weight >= weights.get("identity", 0):
        return "gzip"
    return "identity" if identity > 0 else None


def _etag_matches(header: str | None, etag: str) -> bool:
    """``If-None-Match`` uses weak comparison; an absent header never matches."""
    if not header:
        return False
    if header.strip() == "*":
        return True
    # Commas are valid inside a quoted opaque tag, so splitting on commas
    # could turn part of a tag into a wildcard or a different validator.
    return any(tag.removeprefix("W/") == etag for tag in re.findall(r'(?:W/)?"[^"]*"', header))


def _client_disconnected(connection) -> bool:
    """Probe without consuming request data or blocking the handler."""
    try:
        readable, _, _ = select.select([connection], [], [], 0)
        return bool(readable) and connection.recv(1, socket.MSG_PEEK) == b""
    except BlockingIOError:
        return False
    except OSError:
        return True


def _install_preview_payload(data: dict, source: str, cmd_str: str,
                             runner: str) -> dict:
    """Build the non-executing ``/api/install`` payload.

    ``preview: true`` adds the offline registry bridge plan; no registry
    request or execution happens.
    """
    payload = {"command": cmd_str, "runner": runner, "source": source, "executed": False}
    if not data.get("preview"):
        return payload
    description = data.get("description")
    registry_plan = install.registry_bridge_plan(
        source,
        runner=runner,
        scope=str(data.get("scope", "global") or "global"),
        agents=_option_list(data.get("agents")),
        skills=_option_list(data.get("skills")),
        copy=bool(data.get("copy")),
        list_only=bool(data.get("list_only")),
        trust_confirmed=data.get("trust_confirmed") is True,
        description=description if isinstance(description, str) else None,
        content_hash=data.get("registry_hash") if isinstance(data.get("registry_hash"), str) else None,
    )
    payload["registry"] = registry_plan
    # A registry skill id installs that skill from its source.
    payload["command"] = registry_plan["install_command"]
    return payload


def _install_command(data: dict) -> tuple[str, str, list[str]]:
    """Validate HTTP option shapes before shared installer value guards."""
    source = install.install_source(data.get("source"))
    raw_scope = data.get("scope", "global")
    raw_runner = data.get("runner", "npx")
    if not isinstance(raw_scope, str):
        raise StoreError("scope must be a string")
    if not isinstance(raw_runner, str):
        raise StoreError("runner must be a string")
    scope = raw_scope.strip() or "global"
    runner = install.install_runner(raw_runner)
    cmd_parts = install.install_argv(
        source, runner, scope,
        _option_list(data.get("agents")), _option_list(data.get("skills")),
        bool(data.get("copy")), bool(data.get("list_only")),
    )
    return source, runner, cmd_parts


def _option_list(value) -> list | None:
    """A bare string is a one-element list; other non-list shapes are dropped."""
    if isinstance(value, list):
        return value
    return [value] if isinstance(value, str) else None


def _registry_install_result(store: Store, data: dict) -> dict | None:
    operation = install.registry_operation(data)
    if operation is None:
        return None
    if data.get("run") or data.get("preview"):
        raise StoreError("registry operations cannot be combined with run or preview")
    allow_stale = bool(data.get("allow_stale"))
    if operation == "fetch":
        return install.registry_fetch(
            store,
            source=data.get("source"),
            review_id=data.get("review_id"),
            trust_confirmed=data.get("trust_confirmed") is True,
            scope=data.get("scope", "global"),
            expected_hash=data.get("registry_hash"),
            allow_stale=allow_stale,
            external_scan=scan_options(data.get("external_scan")),
        )
    params = {"limit": 50, "owner": None, **data}
    return install.read_registry(install.registry_client(store), operation, params, allow_stale)


def _library_latest(data: dict, workspace: Path, skill_dir: Path) -> dict:
    """The last recorded result, for a library skill only: eval records are kept by library name."""
    if data.get("runs") or str(data.get("scope", "global")).strip() != "global":
        return {}
    return {"latest": evals.latest_result(workspace, skill_dir)}


def _validate_payload(store: Store, data: dict, name: str, skill_dir: Path,
                      payload: dict) -> dict:
    """Add the advisory eval harness block on request.

    Recording is opt-in (``runs``) and writes only inside ``<data>/evals/``.
    """
    if not (data.get("evals") or data.get("runs")):
        return payload
    workspace = evals.workspace_for(store.data_dir, name)
    report = evals.eval_report(
        skill_dir, workspace, name, runs=data.get("runs") or None, iteration=data.get("iteration", 1)
    )
    payload["evals"] = {**report, **_library_latest(data, workspace, skill_dir)}
    return payload


def _validated_doctor_query(qs: dict) -> tuple[str, bool, str]:
    scope = _scope_param(qs)
    hygiene = _flag(qs, "hygiene")
    consumer = _text_param(qs, "explain")
    doctor.reject_hygiene_with_explain(hygiene, consumer)
    return scope, hygiene, consumer


def _doctor_explain_listing(qs: dict) -> bool:
    if "listing" not in qs:
        return True
    values = qs["listing"]
    if len(values) != 1 or (values[0] or "").strip() not in ("0", "1"):
        raise StoreError("listing must be 0 or 1")
    return values[0].strip() == "1"


def _tracked_project_root(data_dir: Path, raw: str) -> Path | None:
    """The resolved folder when *raw* names an exact tracked project with status ok."""
    try:
        document, state, _tracked = project_sets.tracking_state(data_dir)
    except (OSError, StoreError, ValueError, TypeError):
        return None
    if state != "ok":
        return None
    folders = document.get("projects", {}).get("folders")
    if not isinstance(folders, list):
        return None
    if raw in folders:
        try:
            status, _reason, real = project_sets.project_status(raw, data_dir)
        except (OSError, StoreError, ValueError):
            return None
        return real if status == "ok" else None
    try:
        candidate = Path(os.path.realpath(tracking.expand_path(raw)))
    except (OSError, ValueError, TypeError):
        return None
    for folder in folders:
        if not isinstance(folder, str):
            continue
        try:
            status, _reason, real = project_sets.project_status(folder, data_dir)
        except (OSError, StoreError, ValueError):
            continue
        if status == "ok" and real == candidate:
            return real
    return None


def _explain_allowed_roots(diagnostics_roots, project, data_dir):
    allowed = diagnostics_roots
    if allowed is not None and project and data_dir is not None:
        roots = list(allowed)
        tracked = _tracked_project_root(Path(data_dir), project)
        if tracked is not None:
            roots.append(tracked)
        allowed = roots
    return allowed


def _doctor_explain(report: dict, qs: dict, consumer: str, diagnostics_roots,
                    data_dir: Path | None = None) -> None:
    if not consumer:
        return
    project = _text_param(qs, "project") or None
    allowed = _explain_allowed_roots(diagnostics_roots, project, data_dir)
    report["explain"] = effective.explain(
        consumer,
        project,
        skill=_text_param(qs, "skill") or None,
        allowed_root=allowed,
        include_listing=_doctor_explain_listing(qs),
    )


def _doctor_project(qs: dict, roots) -> dict | None:
    """Validate project context before any hygiene read; never expand HTTP roots.

    Settings and both skill roots must resolve inside the project. Not atomic
    against another process changing links during the read.
    """
    raw = _text_param(qs, "project")
    if not raw:
        return None
    observed = project_observation(raw, roots)
    if observed["status"] != "accepted":
        raise StoreError("project must be an existing folder inside the server's allowed folders")
    project = Path(observed["path"])
    relatives = (".claude", ".claude/skills", ".claude/settings.json", ".claude/settings.local.json",
                 ".agents", ".agents/skills", "skills-lock.json", "apm.yml")
    try:
        for relative in relatives:
            if not (project / relative).resolve().is_relative_to(project):
                raise StoreError("project context contains a link outside the selected folder")
    except (OSError, RuntimeError, ValueError):
        raise StoreError("project context paths could not be checked") from None
    return observed


def _group_unavailable_signals(report: dict, qs: dict) -> None:
    """Web-only, opt-in aggregation of the per-instance unavailable rows.

    ``doctor --json`` keeps the per-row list verbatim: it is a public contract.
    The Quality page opts in with ``signals_grouped=1`` so thousands of
    ``source-lock`` rows travel as one ``{signal, explanation, count}`` row per
    kind. The key and first-seen order match the grouping the frontend used to
    do, so the page shows the same rows in the same order.
    """
    if not _flag(qs, "signals_grouped"):
        return
    hygiene = report.get("hygiene")
    if not isinstance(hygiene, dict):
        return
    rows = hygiene.get("unavailable_signals")
    if not isinstance(rows, list):
        return
    groups: dict[tuple[str, str], dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("signal", "")), str(row.get("explanation", "")))
        group = groups.get(key)
        if group is None:
            groups[key] = {"signal": key[0], "explanation": key[1], "count": 1}
        else:
            group["count"] += 1
    hygiene["unavailable_signal_groups"] = list(groups.values())
    del hygiene["unavailable_signals"]


def _doctor_payload(store: Store, qs: dict, diagnostics_roots=None) -> dict:
    """Build the ``/api/doctor`` payload.

    SEC-2/SEC-3: ``explain`` is confined to ``diagnostics_roots`` because
    ``project`` comes from the query string; an unbounded walk exposed the home
    directory and other tools' skills. The CLI passes no boundary; HTTP must.
    """
    scope, hygiene_requested, consumer = _validated_doctor_query(qs)
    project = _doctor_project(qs, diagnostics_roots or [store.data_dir]) if hygiene_requested else None
    options = {"project_root": project["path"]} if project else {}
    report = doctor.doctor_report(store, scope, hygiene=hygiene_requested, **options)
    if project:
        report["project"] = project
    _doctor_explain(report, qs, consumer, diagnostics_roots, store.data_dir)
    _group_unavailable_signals(report, qs)
    return report


_REPORT_PARTS = {"hints": doctor.hygiene_hints_report, "code": doctor.installed_code_evidence,
                 "lines": project_lines.tracked_project_lines}


def _doctor_response(store: Store, qs: dict, diagnostics_roots=None) -> dict:
    """``hints=1``, ``code=1`` and ``lines=1`` each ask for one part of the report the attention page shows."""
    parts = list(filter(partial(_flag, qs), _REPORT_PARTS))
    if not parts:
        return _doctor_payload(store, qs, diagnostics_roots)
    scope, hygiene_requested, _consumer = _validated_doctor_query(qs)
    if (len(parts), hygiene_requested, _text_param(qs, "project")) != (1, True, ""):
        raise StoreError(f"{parts[0]} needs hygiene=1, no project and no other part")
    return _REPORT_PARTS[parts[0]](store, scope)


def _enrich_rows_with_tokens(store: Store, rows: list[dict], label: str) -> None:
    """Add physical-path fields and token estimates to global list rows."""
    physical_root = str(store.skills_dir.resolve())
    for row in rows:
        row.setdefault("physical_root", physical_root)
        if row.get("path"):
            row.setdefault("physical_path", scopes.physical_path_of(row["path"]))
        scopes.stamp_row_tokens(store, row, label)


# Stable machine codes for the one error shape (docs/24 §D3-7).
def _error_payload(status: int, message: object, code: str | None = None) -> dict:
    """The one error shape every route sends.

    ``code`` is the exception's own stable code when it has one, else a
    status slug (docs/24 §D3-7).
    """
    payload = getattr(message, "as_dict", lambda: None)()
    if not isinstance(payload, dict):
        payload = {"error": str(message)}
    payload.setdefault("error", str(message))
    payload.setdefault(
        "code",
        code
        or getattr(message, "code", None)
        or _STATUS_CODES.get(status, "error"),
    )
    return payload


_STATUS_CODES = {
    400: "bad_request",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    413: "too_large",
    415: "unsupported_media_type",
    500: "internal_error",
}


_INT_RE = re.compile(r"^[0-9]+$")


def _int_param(qs: dict[str, list[str]], name: str, default: int, *, maximum: int | None = None) -> int:
    """Return a bounded integer query parameter, or raise a clean 400.

    ``^[0-9]+$`` because ``int()`` accepts ``" 5 "``, ``"1_0"`` and non-ASCII
    digits (docs/24 §D3-8).
    """
    raw = qs.get(name, [None])[0]
    if raw is None:
        return default
    text = raw.strip()
    if not _INT_RE.match(text):
        raise StoreError(f"{name} must be a whole number, got {raw!r}")
    # Past 18 digits every caller clamps or pages past the end anyway, and
    # int() of over 4,300 digits raises CPython's own limit message: keep at
    # most 19 significant digits, then cap.
    value = min(int("0" + text.lstrip("0")[:19]), 10**18)
    if maximum is not None:
        value = min(value, maximum)
    return value


def _body_param(qs: dict[str, list[str]]) -> bool:
    """Whether list rows keep their document ``body`` (``?body=``, default 1).

    On a 2,061-instance library bodies were 18.9 MB of a 22.7 MB response.
    Values other than 0 or 1 are a 400 (docs/24 §D3-8).
    """
    values = qs.get("body", [None])
    if len(values) != 1:
        raise StoreError("body must be supplied once as 0 or 1")
    raw = values[0]
    if raw is None:
        return True
    text = raw.strip()
    if text not in ("0", "1"):
        raise StoreError(f"body must be 0 or 1, got {raw!r}")
    return text == "1"


# ``body=0`` also drops the two parsed frontmatter maps, which list views never
# read: on a 2,082-row library they were 18% of the body-less ``scope=all``
# response (896 KB of 4.8 MB).
_LIST_VIEW_OMITTED = ("body", "portable_frontmatter", "frontmatter_extensions")


def _list_page(rows: list, qs: dict[str, list[str]], paging: tuple[int | None, int] | None = None) -> tuple[list, int]:
    include_body = _body_param(qs)
    slim = _slim_param(qs)
    page, total = _page_rows(rows, qs, paging=paging)
    if not include_body:
        _omit_list_view_fields(page)
    _omit_slim_fields(page, enabled=slim)
    return page, total


def _omit_list_view_fields(page: list) -> None:
    # Coalesced reads give each caller its own rows, so popping fields is safe.
    for row in page:
        if isinstance(row, dict):
            for key in _LIST_VIEW_OMITTED:
                row.pop(key, None)


def _slim_param(qs: dict[str, list[str]]) -> bool:
    """Whether rows use the web-only slim shape (``?slim=``, default 0).

    Like ``body=``, values other than a single 0 or 1 are a clean 400
    before any scan. Absent or 0 preserves the documented public shape.
    """
    values = qs.get("slim", [None])
    if len(values) != 1:
        raise StoreError("slim must be supplied once as 0 or 1")
    raw = values[0]
    if raw is None:
        return False
    text = raw.strip()
    if text not in ("0", "1"):
        raise StoreError(f"slim must be 0 or 1, got {raw!r}")
    return text == "1"


# ``slim=1`` drops only fields no web-UI list-row consumer reads (every
# ``sneck/webui/*.js`` file and ``index.html`` were checked): provenance
# and physical_root duplicate path/scope already in the row and the scope
# descriptors, the rest are read-time stamps, an unread hash, and scope
# facts mirrored on every row. ``registry_provenance`` is a different key
# and stays, as do path/physical_path (readers use each spelling) and
# native_state.reason/sources/observed_setting (the settings panel and the
# model read them). Inside native_state only effective_state and partial
# are unread. At 2,000 benchmark rows this is about a third of the bytes.
_SLIM_OMITTED = ("provenance", "physical_root", "metadata_hash", "observed_at",
                "root_availability", "discovery_recursive", "tokens_method",
                "tokens_pct", "effective_state", "encoding_error",
                "document_conflict", "missing_required", "declared_name", "added_at", "updated_at")
_SLIM_NATIVE_OMITTED = ("effective_state", "partial")


def _omit_slim_fields(page: list, *, enabled: bool) -> None:
    # Same ownership as _omit_list_view_fields, plus a fresh native_state
    # dict: two rows can share one state object (duplicate names in one
    # scope batch), so the nested copy is replaced, never mutated.
    if not enabled:
        return
    for row in page:
        if not isinstance(row, dict):
            continue
        for key in _SLIM_OMITTED:
            row.pop(key, None)
        native = row.get("native_state")
        if isinstance(native, dict):
            row["native_state"] = {
                key: value for key, value in native.items()
                if key not in _SLIM_NATIVE_OMITTED
            }


def _scope_summary() -> list[dict]:
    try:
        records = scopes.list_all()
    except StoreError:
        # Scope discovery stays available when the index is unreadable.
        return scopes.list_scopes()
    return scopes.list_scopes(records=records)


def _window_param(qs: dict[str, list[str]], name: str = "window") -> str:
    """Return the requested context window; unknown or blank raises a clean 400."""
    raw = qs.get(name, [DEFAULT_WINDOW])[0]
    if not raw.strip():
        raise StoreError(f"{name} must not be blank")
    return window_name(raw)


def _history_limit(qs: dict[str, list[str]]) -> int:
    value = _int_param(qs, "limit", HISTORY_DEFAULT_LIMIT, maximum=HISTORY_MAX_LIMIT)
    if value < 1:
        raise StoreError("limit must be at least 1")
    return value


def _text_param(qs: dict[str, list[str]], name: str) -> str:
    """A query value, stripped; absent or blank is ``""``."""
    return (qs.get(name, [""])[0] or "").strip()


def _flag(qs: dict[str, list[str]], name: str) -> bool:
    return _text_param(qs, name).lower() in {"1", "true", "yes"}


def _preview_skill_create(qs: dict[str, list[str]]) -> bool:
    if "preview" not in qs:
        return False
    if qs["preview"] != ["1"]:
        raise StoreError("use preview=1 to preview a skill without writing")
    return True


def _scope_param(qs: dict[str, list[str]]) -> str:
    """The requested scope id; absent or blank means ``global``."""
    return _text_param(qs, "scope") or "global"


def _skill_detail_payload(store: Store, name: str, qs: dict[str, list[str]]) -> dict:
    scope = _scope_param(qs)
    if qs.get("view") == ["create-place"]:
        return _skill_create_place(scope, name)
    if qs.get("view") == ["reader"]:
        targets = qs.get("target_path", [])
        if len(targets) != 1 or not targets[0]:
            raise RequestError(400, "Select one skill folder to read.")
        return read_skill_view(scope, name, targets[0])
    record = scopes.get_skill(scope, name)
    enrich_rows([record], data_dir=store.data_dir)
    return record


def _skill_create_place(scope_id: str, name: str) -> dict:
    """Check the flat create destination without scanning or opening any skill."""
    scope = scopes.require_scope(scope_id)
    try:
        target = contained_entry(scope.base, name)
        target.lstat()
    except FileNotFoundError:
        return {"path": str(scope.base), "occupied": False}
    except (OSError, ValueError, RuntimeError) as exc:
        raise StoreError("Couldn’t check this destination safely.") from exc
    return {"path": str(scope.base), "occupied": True}


def _trash_rows(store, qs: dict[str, list[str]]) -> list[dict]:
    """Trash rows for the requested scope; never creates anything."""
    scope = _scope_param(qs)
    if scope == "global":
        return store.trash_list()

    return scopes.scope_trash_list(scope)


# Paging parameters this API does not implement. Refused, or a caller would
# silently get the whole set (docs/24 §D3-9).
_UNIMPLEMENTED_PAGING_PARAMS = ("page", "per_page", "perpage", "cursor",
                                "before", "after", "start", "skip", "first")
MAX_PAGE_LIMIT = 500
# How long to keep reading a refused request's body before closing anyway.
DRAIN_SECONDS = 5.0
#: How long a browser may hold a static-file connection open between requests.
IDLE_SECONDS = 10


def _require_installed(record: dict, name: str) -> None:
    """Refuse (404) a stale index row, so its stored body never leaves the API.

    STORE-10, docs/24 §D3-6.
    """
    if record.get("installed"):
        return
    raise SkillNotFound(
        f"skill '{name}' is not installed; run doctor to see why the index "
        "still has a row for it"
    )


def _paging_params(qs: dict[str, list[str]]) -> tuple[int | None, int]:
    """Validate opt-in ``limit``/``offset`` before scanning any rows."""
    unsupported = [name for name in _UNIMPLEMENTED_PAGING_PARAMS if name in qs]
    if unsupported:
        raise StoreError(
            f"paging parameter(s) {', '.join(unsupported)} are not supported; "
            "use limit and offset"
        )
    # ``limit=0`` is a bad value, not "unpaged". ``offset`` applies on its own.
    limit = _int_param(qs, "limit", 0, maximum=MAX_PAGE_LIMIT) if "limit" in qs else None
    if limit is not None and limit < 1:
        raise StoreError("limit must be at least 1")
    offset = _int_param(qs, "offset", 0)
    return limit, offset


def _page_rows(
    rows: list, qs: dict[str, list[str]], *, paging: tuple[int | None, int] | None = None
) -> tuple[list, int]:
    """Apply opt-in ``limit``/``offset`` and return ``(page, total)``.

    Opt-in because the web UI needs every row.
    """
    limit, offset = _paging_params(qs) if paging is None else paging
    total = len(rows)
    if limit is None:
        return rows[offset:], total
    return rows[offset:offset + limit], total


def _validated_skill_fields(data: dict, *, keep_empty: bool = False) -> dict:
    """Select string fields; PATCH may explicitly clear optional values/body."""
    fields = {}
    for field in SKILL_FIELDS:
        if field not in data:
            continue
        value = data[field]
        if not isinstance(value, str):
            raise StoreError(f"{field} must be a string")
        if value != "" or keep_empty:
            fields[field] = value
    return fields


def _expected_folder(value: object, field: str) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute() or "\x00" in value:
        raise StoreError(f"{field} must be an absolute folder path")
    return Path(value)


def _expected_skill_edit(data: dict, hash_field: str = "content_hash") -> dict:
    if "expected" not in data:
        return {}
    value = data["expected"]
    if not isinstance(value, dict):
        raise StoreError("expected must be an object")
    folder = _expected_folder(value.get("path"), "expected.path")
    digest = value.get(hash_field)
    if not isinstance(digest, str) or not SHA256_LOWER.fullmatch(digest):
        raise StoreError(f"expected.{hash_field} must be a SHA-256 hash")
    return {"expected": (str(folder), digest)}


_METHOD_NOT_ALLOWED_BODY = b'{"error": "method not allowed"}'



def _is_bare_purge(target: str, qs: dict[str, list[str]], body: dict) -> bool:
    """Emptying the trash is irreversible, so only the bare request purges.

    Anything else is a restore, including for a skill named "purge".
    """
    return target == "purge" and not (qs.keys() & {"scope", "snapshot"}) and not body


class WebAppHandler(BaseHTTPRequestHandler):
    server_version = "sneck-webui"
    protocol_version = "HTTP/1.1"
    # Headers and body are two writes; on a reused connection Nagle would hold
    # the second until the browser acknowledges the first.
    disable_nagle_algorithm = True
    _body_read = False
    #: True only while answering a static file in full (see ``_may_reuse``).
    _keep_open = False
    #: True only for the uncompiled page (see ``_send_security_headers``).
    _compiles_templates = False

    @property
    def store(self) -> Store:
        return self.server.store  # type: ignore[attr-defined]

    @property
    def diagnostics_roots(self) -> list[Path]:
        return self.server.diagnostics_roots  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):
        pass

    def _begin_response(self, status: int, ctype: str, length: int,
                        extra_headers: dict[str, str] | None = None,
                        *, cache_control: str = "no-store") -> None:
        headers = {"Content-Type": ctype, "Content-Length": str(length), **(extra_headers or {})}
        self._finish_headers(status, headers, cache_control)

    def _finish_headers(self, status: int, headers: dict[str, str], cache_control: str) -> None:
        self.send_response(status)
        self.send_header("Cache-Control", cache_control)
        # A header set before ``send_response`` corrupts the response.
        for name, value in headers.items():
            self.send_header(name, value)
        self._send_security_headers()
        if not self._keep_open:
            self.send_header("Connection", "close")  # also sets close_connection
        self.end_headers()

    def _may_reuse(self) -> bool:
        """Whether this connection can carry another request after a static file.

        Only a request that announced no body qualifies: nothing unread can then
        be taken for the next request. A header the parser gave up on hides the
        ones after it, so a malformed request closes too. Every other route
        closes, because an upload, a refusal or a download can stop part-way.
        """
        return (
            self.command in ("GET", "HEAD")
            and self.request_version == "HTTP/1.1"
            and not self.close_connection
            and "Content-Length" not in self.headers
            and "Transfer-Encoding" not in self.headers
            and not self.headers.defects
            and "close" not in ",".join(self.headers.get_all("Connection", [])).lower()
        )

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except ConnectionError:  # the client dropped a connection, often an idle one
            self.close_connection = True

    def parse_request(self) -> bool:
        if self._keep_open and self.server.stopping:  # type: ignore[attr-defined]
            self.close_connection = True
            return False
        parsed = super().parse_request()
        self.connection.settimeout(None)  # the idle limit covers only the wait
        return parsed

    def _send(self, status: int, body: bytes, ctype: str = "application/json; charset=utf-8",
               extra_headers: dict[str, str] | None = None,
               *, cache_control: str = "no-store"):
        self._begin_response(status, ctype, len(body), extra_headers, cache_control=cache_control)
        # BUG-9: HEAD keeps the GET headers and Content-Length, with no body.
        self._write_body(b"" if self.command == "HEAD" else body)

    def _write_body(self, body: bytes) -> None:
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # The client left; there is no one to send an error to.
            return

    def _stream_file(self, path: Path) -> None:
        """Chunked: exports are library-sized and must not be buffered whole."""
        try:
            with path.open("rb") as handle:
                while True:
                    chunk = handle.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # The client is gone.
            return

    def _serve_export(self, qs: dict[str, list[str]]) -> None:
        """Stream an export download without leaving an archive behind.

        Built in a temporary directory because ``backups/`` has no retention
        (docs/24 §D3-3). The CLI still writes there.
        """
        scope = _scope_param(qs)
        if scope != "global":
            self._send_error(400, "export is only available for the global scope")
            return
        full = _flag(qs, "full")
        staging = tempfile.mkdtemp(prefix="sneck-webui-export-")
        try:
            archive = self.store.export(
                dest=Path(staging) / f"{'full-export' if full else 'export'}.tar.gz",
                full=full,
            )
            self._begin_response(
                200, "application/gzip", archive.stat().st_size,
                {"Content-Disposition": f'attachment; filename="{archive.name}"'},
            )
            if self.command != "HEAD":
                self._stream_file(archive)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        # `script-src 'unsafe-eval'` is sent only with the uncompiled page, whose
        # Vue build compiles templates in the browser (SEC-4, docs/08-web-ui.md).
        # `'unsafe-inline'` must never join script-src.
        # `form-action` does not fall back to `default-src` (SEC-5).
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'" + (" 'unsafe-eval'" if self._compiles_templates else "")
            + "; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'none'",
        )

    def _send_json(self, obj, status: int = 200,
                   extra_headers: dict[str, str] | None = None, *, compact: bool = False) -> None:
        # No gzip for JSON: on loopback compressing costs more server CPU than
        # the bytes it saves (docs/52 "Rejected"; 653 -> 698 ms for the 2,000-skill
        # list). Static assets are compressed once per file version instead.
        body = json_bytes(obj, compact=compact)
        self._send(status, body, extra_headers=extra_headers)

    def _send_page(
        self, rows: list, qs: dict[str, list[str]],
        paging: tuple[int | None, int] | None = None,
    ) -> None:
        """Send one page of ``rows`` with ``X-Total-Count``."""
        page, total = _list_page(rows, qs, paging)
        self._send_json(page, extra_headers={"X-Total-Count": str(total)}, compact=True)

    def _send_error(self, status: int, message: object, code: str | None = None) -> None:
        self._send_json(_error_payload(status, message, code), status)

    def _read_body(self, limit: int = MAX_UPLOAD_BYTES) -> bytes:
        raw_length = self.headers.get("Content-Length") or "0"
        try:
            length = int(str(raw_length).strip())
        except ValueError:
            raise StoreError("invalid Content-Length")
        if length < 0:
            raise StoreError("invalid Content-Length")
        if length > limit:
            # Do not wait for bytes the peer may never send, and do not let
            # unconsumed bytes become the next request.
            self.close_connection = True
            raise RequestError(413, "request body too large")
        self._body_read = True
        return self.rfile.read(length) if length else b""

    def _discard_unread_body(self) -> None:
        """Read off a body no handler read, once the reply has gone out.

        Closing a socket with unread input resets the connection, which can
        reach the client before a refusal does (WinError 10053 on Windows).
        Bounded in size and time; an over-limit body stays unread.
        """
        if self._body_read:
            return
        try:
            remaining = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            return
        if remaining > MAX_UPLOAD_BYTES:
            return
        deadline = time.monotonic() + DRAIN_SECONDS
        try:
            while remaining > 0 and (left := deadline - time.monotonic()) > 0:
                self.connection.settimeout(left)
                chunk = self.rfile.read1(min(remaining, 64 * 1024))
                if not chunk:
                    return
                remaining -= len(chunk)
        except OSError:
            return

    def _body_json(self, limit: int = MAX_UPLOAD_BYTES) -> dict:
        raw = self._read_body(limit)
        if not raw:
            return {}
        return parse_json_object(raw, self.headers.get("Content-Type", ""))


    def _serve(self, *steps) -> None:
        self._body_read = False
        self._keep_open = self._compiles_templates = False
        try:
            self._validate_request()
            # SCOPE-3: no request-wide containment memo. Each step re-observes
            # links; only one sweep (scopes.list_all, list_scopes and
            # inventory.stats_summary) shares a memo between its check and read.
            # A request-wide memo let a symlink swapped mid-request (between a
            # doctor's scans) pass on the first step's verdict.
            for step in steps:
                step()
        except Exception as exc:
            self._handle_exception(exc)
        finally:
            self._discard_unread_body()
            if not self.close_connection:
                self.connection.settimeout(IDLE_SECONDS)

    def do_GET(self):
        self._serve(self._get)

    def do_POST(self):
        self._serve(self._require_post_media_type, lambda: self._dispatch("POST"))

    def do_PATCH(self):
        self._serve(lambda: self._dispatch("PATCH"))

    def do_DELETE(self):
        self._serve(lambda: self._dispatch("DELETE"))

    def do_PUT(self):
        self._serve(lambda: self._dispatch("PUT"))

    def do_HEAD(self):
        """BUG-9: the stdlib's 501 page for HEAD carried no security headers."""
        self._serve(self._get)

    def do_OPTIONS(self):
        self._serve(self._method_not_allowed)

    def do_TRACE(self):
        self._serve(self._method_not_allowed)

    def _method_not_allowed(self) -> None:
        self._send(405, _METHOD_NOT_ALLOWED_BODY, extra_headers={"Allow": _ALLOWED_METHODS})

    def _require_post_media_type(self) -> None:
        """Every POST must declare ``application/json``, body or not (R9/S4).

        A cross-site form can send ``text/plain`` without a preflight. The
        multipart upload route enforces its own media type.
        """
        if self._parts() == ["api", "source-updates", "reviews"]:
            return
        media = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if media != "application/json":
            raise RequestError(415, "POST requests must declare Content-Type: application/json")

    def _handle_exception(self, exc: Exception) -> None:
        self._keep_open = False
        if isinstance(exc, SkillNotFound):
            self._send_error(404, str(exc))
        elif isinstance(exc, StoreError):
            self._send_error(getattr(exc, "status", 400), exc)
        elif isinstance(exc, ValueError):
            self._send_error(400, str(exc))
        else:
            _diagnose("webui internal error", exc)
            self._send_error(500, "internal error")


    def _require_same_user_once(self) -> None:
        # A socket's owner cannot change, so check once per connection.
        if not getattr(self, "_peer_user_checked", False):
            require_same_user(self.client_address, self.connection.getsockname())
            self._peer_user_checked = True

    def _validate_request(self) -> None:
        self._require_same_user_once()
        validate_request(
            self.headers,
            self.server.allowed_hosts,  # type: ignore[attr-defined]
            self.server.allowed_origins,  # type: ignore[attr-defined]
        )

    def _parts(self) -> list[str]:
        path = urlparse(self.path).path
        # Decode after splitting so an encoded slash stays in the name and
        # reaches the name guard.
        return [unquote(p) for p in path.split("/") if p]

    @staticmethod
    def _static_rel(parts: list[str]) -> str:
        """Map URL segments to a path under the web UI directory."""
        if parts[:1] == ["v2"]:
            parts = parts[1:]
        return "/".join(parts) if parts else "index.html"

    # ``/v2/`` and ``/classic/`` are retired entry points. Locations are fixed
    # strings, so no redirect can leave this host.
    _RETIRED_ENTRY_POINTS = frozenset((
        "/index.html", "/compiled/index.html", "/v2", "/v2/", "/v2/index.html", "/classic", "/classic/", "/classic/index.html"))

    def _redirect_document(self) -> bool:
        """Send retired entry points to ``/``, keeping the query string."""
        parsed = urlparse(self.path)
        if parsed.path not in self._RETIRED_ENTRY_POINTS:
            return False
        location = "/" + ("?" + parsed.query if parsed.query else "")
        self._send(307, b"", "text/plain; charset=utf-8", extra_headers={"Location": location})
        return True

    def _send_static_file(self, candidate: Path) -> None:
        body, gzipped, etag, gzip_etag = _static_payload(candidate)
        if not etag:  # the file disappeared between the checks above and the read
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        self._keep_open = self._may_reuse()
        headers = {"Vary": "Accept-Encoding"}
        encoding = _static_encoding(
            self.headers.get_all("Accept-Encoding", []), gzip_available=gzipped is not None
        )
        if encoding is None:
            self._send(406, b"", extra_headers=headers)
            return
        if encoding == "gzip" and gzipped is not None:
            body, etag = gzipped, gzip_etag
        # index.html is a document carrying the in-DOM Vue template: it keeps
        # the historical no-store policy. Only assets get revalidation.
        is_html = candidate.suffix.lower() == ".html"
        cache = "no-store" if is_html else "no-cache"
        if not is_html:
            headers["ETag"] = etag
            if _etag_matches(",".join(self.headers.get_all("If-None-Match", [])), etag):
                self._finish_headers(304, headers, cache)
                return
        if encoding == "gzip":
            headers["Content-Encoding"] = "gzip"
        ctype = _STATIC_TYPES.get(candidate.suffix, "application/octet-stream")
        self._send(200, body, ctype, extra_headers=headers, cache_control=cache)

    def _page_file(self) -> Path | None:
        """The compiled page, or its source while the two do not match."""
        compiled = _COMPILED_PAGE.index()
        self._compiles_templates = compiled is None
        return compiled or _static_file("index.html")

    def _serve_static(self) -> bool:
        parts = self._parts()
        if parts and parts[0] == "api":
            return False
        if self._redirect_document():
            return True
        rel = self._static_rel(parts)
        candidate = _static_file(rel)
        if candidate is not None and candidate == _static_file("index.html"):
            candidate = self._page_file()
        if candidate is None:
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return True
        self._send_static_file(candidate)
        return True

    # Which handler runs is decided only by ``_ROUTES`` at the end of the file.

    def _dispatch(self, method: str) -> None:
        parts = self._parts()
        qs = parse_qs(urlparse(self.path).query, keep_blank_values=True)
        for pattern, handler in _ROUTES[method]:
            if len(pattern) == len(parts) and all(want in ("*", got) for want, got in zip(pattern, parts)):
                handler(self, parts, qs)
                return
        self._unknown_endpoint()

    def _unknown_endpoint(self) -> None:
        self._send_error(404, "unknown endpoint", code="unknown_endpoint")

    def _source_update_review_get(self, parts, qs):
        self._send_json(read_update_review(self.store.data_dir, parts[3]))

    def _source_update_snapshots_get(self, parts, qs):
        name = _text_param(qs, "name")
        scope = _scope_param(qs)
        target_path = qs.get("target_path", [None])[0] or None
        snapshots = list_update_snapshots(self.store.data_dir, name, scope, target_path=target_path)
        self._send_json({"name": name, "scope": scope, "snapshots": snapshots})

    def _scopes_get(self, parts, qs):
        self._send_json(_scope_summary())

    def _catalog_get(self, parts, qs):
        self._send_json(load_catalog(self.store.data_dir))

    def _tracking_get(self, parts, qs):
        self._send_json(tracking.report(self.store.data_dir, self.store.skills_dir))

    def _project_skills_get(self, parts, qs):
        values = qs.get("project")
        if values is not None and len(values) != 1:
            raise StoreError("project must be supplied once")
        project = None if values is None else values[0]
        self._send_json(project_sets.get_project_skills(self.store.data_dir, project))

    def _problem_skill_get(self, parts, qs):
        self._send_json(self._problem_skill_answer(qs))

    def _problem_skill_answer(self, qs):
        for name, values in qs.items():
            if name not in ("view", "project", "agent"):
                raise StoreError("unknown parameter")
            if len(values) != 1:
                raise StoreError(f"{name} must be supplied once")
        if "project" in qs or "agent" in qs:
            if "project" not in qs or "agent" not in qs or "view" in qs:
                raise StoreError("project and agent must be supplied together")
            return problem_skill.start_check(self.store.data_dir, qs["project"][0], qs["agent"][0])
        view = qs["view"][0] if "view" in qs else "full"
        if view not in ("full", "notice"):
            raise StoreError("view must be full or notice")
        return problem_skill.get_state(self.store.data_dir, notice=view == "notice")

    def _rules_to_skills_get(self, parts, qs):
        """The instruction files and their sections, or one section when ``file``, ``section`` and ``hash`` are given."""
        wanted = ("project", "file", "section", "hash")
        for name, values in qs.items():
            if name not in wanted:
                raise StoreError("unknown parameter")
            if len(values) != 1:
                raise StoreError(f"{name} must be supplied once")
        project = qs["project"][0] if "project" in qs else None
        asked = [name for name in ("file", "section", "hash") if name in qs]
        if not asked:
            self._send_json(rules_to_skills.list_files(self.store.data_dir, project))
        elif len(asked) < 3:
            raise StoreError("file, section and hash must be supplied together")
        else:
            self._send_json(rules_to_skills.read_section(
                self.store.data_dir, project, qs["file"][0], qs["section"][0], qs["hash"][0]))

    def _pause_get(self, parts, qs):
        self._send_json(pause_all.get_state(self.store.data_dir))

    def _workspaces_get(self, parts, qs):
        project = _text_param(qs, "project") or None
        payload = workspaces_payload(project, self.diagnostics_roots)
        keep = tracking.adapters_filter(self.server.tracking_overlay.view())  # type: ignore[attr-defined]
        payload["adapters"] = [record for record in payload["adapters"] if keep(record)]
        self._send_json(payload)

    def _profile_preview_get(self, parts, qs):
        profile_name = parts[3]
        profile = load_catalog(self.store.data_dir)["profiles"].get(profile_name)
        if profile is None:
            raise SkillNotFound(f"profile '{profile_name}' not found")
        self._send_json({"name": profile_name, **profile_preview(profile, scopes.list_all())})

    def _skills_get(self, parts, qs):
        _body_param(qs)  # reject a malformed ``body`` before scanning anything
        _slim_param(qs)  # likewise reject a malformed ``slim`` before any scan
        paging = _paging_params(qs)  # likewise reject bad paging before any scan
        scope = _text_param(qs, "scope")
        q = _text_param(qs, "q")
        if scope and scope != "global":
            rows = scopes.search_all(q, scope_id=scope, store=self.store) if q else scopes.rows_for_scope(scope)
        else:
            if q:
                rows = scopes.search_all(q, scope_id="global", store=self.store)
            else:
                rows = self.store.list()
                for r in rows:
                    r.update(scopes.GLOBAL_SCOPE_FIELDS)
            _enrich_rows_with_tokens(self.store, rows, "global list")
        enrich_rows(rows, data_dir=self.store.data_dir)
        self._send_page(rows, qs, paging)

    def _search_get(self, parts, qs):
        scope = _scope_param(qs)
        rows = scopes.search_all(qs.get("q", [""])[0], scope_id=scope, store=self.store)
        enrich_rows(rows, data_dir=self.store.data_dir)
        self._send_json(rows)

    def _send_raw_document(self, name: str, skill_dir: Path) -> None:
        """D3-1: an undecodable or unreadable document is a 404, never decoder text or a 500."""
        raw = document_text(skill_dir, lossy=False)
        if not raw:
            self._send_error(404, f"skill '{name}' has no readable SKILL.md")
            return
        self._send(200, raw.encode("utf-8"), "text/plain; charset=utf-8")

    def _skill_raw_get(self, parts, qs):
        scope = _scope_param(qs)
        if scope != "global":
            raw = scopes.get_raw(scope, parts[2])
            self._send(200, raw.encode("utf-8"), "text/plain; charset=utf-8")
            return
        # Store.get() runs the name guard before the segment can reach a read.
        record = self.store.get(parts[2])
        _require_installed(record, parts[2])
        self._send_raw_document(parts[2], Path(record["path"]))

    def _skill_detail_get(self, parts, qs):
        """A row whose directory is gone answers 404."""
        self._send_json(_skill_detail_payload(self.store, parts[2], qs))

    def _trash_get(self, parts, qs):
        self._send_json(_trash_rows(self.store, qs))

    def _templates_get(self, parts, qs):
        self._send_json({"templates": list_templates(self.store.templates_dir)})

    def _template_get(self, parts, qs):
        """Read one template without allowing a link to escape the data directory."""
        name = parts[2]
        entry = template_path(self.store.templates_dir, name)
        try:
            contained_path(self.store.data_dir, "templates", entry.name)
            if entry.is_symlink():
                raise StoreError("Linked templates cannot be read; use a regular template file.")
            body = read_template(self.store.templates_dir, name)
        except FileNotFoundError:
            raise RequestError(404, "Template not found.") from None
        except (OSError, UnicodeError, ValueError) as exc:
            raise StoreError("Template could not be read as a contained UTF-8 document.") from exc
        self._send_json({"name": name, "body": body})

    def _doctor_get(self, parts, qs):
        self._send_json(_doctor_response(self.store, qs, self.diagnostics_roots))

    def _export_get(self, parts, qs):
        self._serve_export(qs)

    def _history_get(self, parts, qs):
        name = qs.get("name", [None])[0]
        limit = _history_limit(qs)
        if _flag(qs, "snapshots") and name:
            scope = _scope_param(qs)
            snapshots = scopes.list_snapshots_for(scope, name)
            self._send_json({"name": name, "scope": scope, "snapshots": snapshots})
            return
        self._send_json(self.store.history(name=name, limit=limit))

    def _stats_get(self, parts, qs):
        """Serve ``GET /api/stats``.

        BUG-8/BUG-7: a failed enrichment step reports itself in ``degraded``
        and still fills the keys the UI depends on.
        """
        st = self.store.stats()
        win_qs = _window_param(qs)
        try:
            st.update(inventory.stats_summary(win_qs))
        except Exception as exc:
            _diagnose("stats scope enrichment failed", exc)
            for key, fallback in (
                ("scopes", []), ("all_total", 0), ("all_tokens", 0),
                ("all_avg_tokens", 0), ("window_tokens", 0),
                ("all_pct_window", 0), ("largest", []),
            ):
                st.setdefault(key, fallback)
            st.setdefault("degraded", []).append("scopes")
        st["about"] = {"version": __version__, "data_dir": home_display(str(self.store.data_dir))}
        self._send_json(st)

    def _tokens_get(self, parts, qs):
        win = _window_param(qs)
        name = _text_param(qs, "name")
        scope = (qs.get("scope", ["all"])[0] or "all").strip()
        text = (qs.get("text", [""])[0] or "")
        if text:
            self._send_json(estimate(text, window=win))
        elif name:
            self._send_json(inventory.skill_tokens(name, scope, win)[1])
        else:
            self._send_json(inventory.scope_tokens(scope, win))

    def _ai_settings_get(self, parts, qs):
        """AI settings, never the key itself."""
        from . import ai

        self._send_json(ai.public_settings(self.store.data_dir))

    def _ai_prompt_set_get(self, parts, qs):
        from . import ai_skills

        self._send_json(ai_skills.read_prompt_set(self.store.data_dir, parts[3]))

    def _ai_runs_get(self, parts, qs):
        from .ai_runs import list_runs

        self._send_json({"runs": list_runs(self.store.data_dir)})

    def _ai_run_get(self, parts, qs):
        from .ai_runs import read_run

        self._send_json(read_run(self.store.data_dir, parts[3]))

    def _get(self):
        if not self._serve_static():
            self._dispatch("GET")

    def _batch_preview_post(self, parts, qs):
        self._send_json(batch.preview(self._body_json()))

    def _batch_execute_post(self, parts, qs):
        self._send_json(batch.execute(self._body_json()))

    def _catalog_tags_post(self, parts, qs):
        data = self._body_json()
        names = data.get("names")
        values = data.get("tags")
        if not isinstance(names, list) or not isinstance(values, list):
            raise StoreError("tag updates require names and tags lists")
        self._send_json(update_tags(self.store.data_dir, names, data.get("operation", "add"), values))

    def _catalog_profile_post(self, parts, qs):
        data = self._body_json()
        name = data.pop("name", None)
        if not isinstance(name, str):
            raise StoreError("profile name must be a string")
        self._send_json(save_profile(self.store.data_dir, name, data))

    def _tracking_check_folder_post(self, parts, qs):
        self._send_json(tracking.check_folder(self.store.data_dir, self.store.skills_dir, self._body_json()))

    def _project_skills_preview_post(self, parts, qs):
        self._send_json(project_sets.preview_project_skills(self.store.data_dir, self._body_json()))

    def _project_skills_apply_post(self, parts, qs):
        self._send_json(project_sets.apply_project_skills(self.store.data_dir, self._body_json()))

    def _project_skills_undo_post(self, parts, qs):
        self._send_json(project_sets.undo_project_skills(self.store.data_dir, self._body_json()))

    def _problem_skill_post(self, parts, qs):
        self._send_json(problem_skill.act(
            self.store.data_dir, self._body_json(problem_skill.MAX_BODY_BYTES)))

    def _pause_preview_post(self, parts, qs):
        self._send_json(pause_all.preview(
            self.store.data_dir, self._body_json(pause_all.MAX_BODY_BYTES)))

    def _pause_apply_post(self, parts, qs):
        self._send_json(pause_all.apply(
            self.store.data_dir, self._body_json(pause_all.MAX_BODY_BYTES)))

    def _pause_resume_post(self, parts, qs):
        self._send_json(pause_all.resume(
            self.store.data_dir, self._body_json(pause_all.MAX_BODY_BYTES)))

    @staticmethod
    def _multipart_fields(file_parts: list[dict]) -> tuple[dict, list[dict]]:
        fields: dict[str, str] = {}
        files: list[dict] = []
        for part in file_parts:
            if part.get("filename"):
                files.append(part)
            else:
                fields[part.get("name", "")] = (part.get("content") or b"").decode("utf-8")
        return fields, files

    def _source_update_upload_post(self, parts, qs):
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data"):
            raise RequestError(415, "multipart/form-data request body required")
        boundary = multipart_boundary(content_type)
        fields, files = self._multipart_fields(parse_multipart(self._read_body(), boundary))
        options = scan_options(fields.get("external_scan"))
        with staged_single_skill(files) as source_dir:
            result = prepare_local_update(
                self.store.data_dir, fields.get("name", ""), fields.get("scope", "global"),
                source_dir, target_path=fields.get("target_path") or None,
                source_value="browser-upload", external_scan=options,
            )
        self._send_json(result, 201 if result.get("review_state") == "pending" else 200)

    def _source_update_snapshot_post(self, parts, qs):
        data = self._body_json()
        result = prepare_snapshot_update(
            self.store.data_dir, data.get("name", ""), data.get("scope", "global"),
            data.get("snapshot_id", ""), target_path=data.get("target_path"),
            external_scan=scan_options(data.get("external_scan")),
        )
        self._send_json(result, 201 if result.get("review_state") == "pending" else 200)

    def _source_update_commit_post(self, parts, qs):
        data = self._body_json()
        result = commit_update_review(
            self.store.data_dir, parts[3], name=data.get("name", ""),
            scope=data.get("scope", "global"), target_path=data.get("target_path"),
            approve=data.get("approve") is True,
        )
        self._send_json(result)

    def _sync_post(self, parts, qs):
        """Every field is validated before any copy runs (docs/24 §D3-8)."""
        self._send_json(self._sync_result(self._body_json()))

    @staticmethod
    def _sync_result(data: dict) -> dict:
        raw_name = data.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise StoreError("name must be a string")
        name = raw_name.strip()
        raw_from_scope = data.get("from_scope") or "global"
        if not isinstance(raw_from_scope, str):
            raise StoreError("from_scope must be a string")
        from_scope = raw_from_scope.strip() or "global"
        to_scopes = batch.requested_scopes(data)
        force = data.get("force") is True
        if "edit" in data:
            return WebAppHandler._sync_edited_copies(data["edit"], name, from_scope, to_scopes, force)
        return scopes.sync_skill(name, from_scope, to_scopes, force=force)

    @staticmethod
    def _sync_edited_copies(edit, name, from_scope, to_scopes, force) -> dict:
        if force or not isinstance(edit, dict):
            raise StoreError("An edited copy requires edit fields and an empty destination.")
        expected = _expected_skill_edit(edit)
        fields = _validated_skill_fields(edit, keep_empty=True)
        if not expected or not fields:
            raise StoreError("An edited copy requires the observed source and the edited fields.")
        destinations = edit.get("destinations")
        if not isinstance(destinations, dict) or set(destinations) != set(to_scopes):
            raise StoreError("Each edited copy requires its observed destination folder.")
        roots = {scope: _expected_folder(destinations[scope], "edit.destinations") for scope in to_scopes}
        return save_copies(name, from_scope, roots, fields=fields, **expected)

    def _install_post(self, parts, qs):
        """Only an explicit ``run`` starts a subprocess."""
        data = self._body_json()
        result = _registry_install_result(self.store, data)
        if result is not None:
            self._send_json(result)
            return
        source, runner, cmd_parts = _install_command(data)
        cmd_str = " ".join(cmd_parts)
        if data.get("run") is not True:
            self._send_json(_install_preview_payload(data, source, cmd_str, runner))
            return
        try:
            result = install.run_install(cmd_parts)
        except install.InstallTimeoutError as exc:
            self._send_json({"command": cmd_str, "error": str(exc), "executed": True}, 500)
            return
        self._send_json({
            "command": cmd_str, "runner": runner, "source": source, "executed": True,
            **result,
        })

    def _skill_create_post(self, parts, qs):
        scope = _scope_param(qs)
        name, description, fields = self._skill_creation_input()
        if _preview_skill_create(qs):
            self._preview_skill_creation(name, description, fields)
        else:
            self._send_json(scopes.create_skill(scope, name, description, **fields), 201)

    def _skill_creation_input(self) -> tuple[str, str, dict]:
        data = self._body_json()
        name = data.pop("name", None)
        description = data.pop("description", None)
        if not isinstance(name, str) or not name.strip():
            raise StoreError("name must be a non-empty string")
        if not isinstance(description, str) or not description.strip():
            raise StoreError("description must be a non-empty string")
        return name, description, _validated_skill_fields(data)

    def _preview_skill_creation(self, name: str, description: str, fields: dict) -> None:
        name, description = new_skill_fields(name, description, fields.get("compatibility"))
        content = new_skill_document(name, description, **fields)
        try:
            content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise StoreError("skill text must be valid UTF-8") from exc
        self._send_json({"name": name, "content": content})

    def _skill_toggle_post(self, parts, qs):
        name = parts[2]
        scope = _scope_param(qs)
        if scope != "global":
            self._send_json(scopes.toggle_skill(scope, name, enable=(parts[3] == "enable")))
            return
        action = getattr(self.store, parts[3])
        action(name)
        self._send_json({"name": name, parts[3]: True})

    def _trash_post(self, parts, qs):
        body = self._body_json()
        if _is_bare_purge(parts[2], qs, body):
            self._send_json(self.store.purge_trash())
        else:
            self._restore_trash_post(parts[2], qs, body)

    def _restore_trash_post(self, name: str, qs: dict[str, list[str]], body: dict) -> None:
        """``snapshot`` rolls back the document; ``trash_path`` picks an entry, else newest."""
        snapshot = qs.get("snapshot", [None])[0]
        scope = _scope_param(qs)
        if snapshot:
            self._send_json(scopes.restore_snapshot(scope, name, snapshot, **_expected_skill_edit(body)))
            return
        trash_path = body.get("trash_path")
        if trash_path is not None and not isinstance(trash_path, str):
            raise StoreError("trash_path must be a string")
        result = (self.store.restore(name, trash_path=trash_path) if scope == "global"
                  else scopes.restore_trashed(scope, name, trash_path=trash_path))
        self._send_json(result)

    def _template_create_post(self, parts, qs):
        data = self._body_json()
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            raise StoreError("template name must be a non-empty string")
        body = data.get("body")
        if body is not None and not isinstance(body, str):
            raise StoreError("template body must be a string")
        try:
            path = create_template(self.store.templates_dir, name, data.get("body") or None)
        except (FileExistsError, ValueError) as exc:
            raise StoreError(str(exc)) from exc
        self._send_json({"name": name, "path": str(path)}, 201)

    def _validate_post(self, parts, qs):
        data = self._body_json()
        raw_name = data.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise StoreError("skill name must be a non-empty string")
        name = raw_name.strip()
        requested_scope = data.get("scope", "global")
        if not isinstance(requested_scope, str) or not requested_scope.strip():
            raise StoreError("scope must be a non-empty string")
        requested_scope = requested_scope.strip()
        if requested_scope == "global":
            record = self.store.get(name)
        else:
            record = scopes.get_skill(requested_scope, name)
        if not record.get("path"):
            raise StoreError(f"skill '{name}' has no directory on disk")
        result = validate_skill(name, Path(record["path"]))
        self._send_json(
            _validate_payload(
                self.store,
                data,
                name,
                Path(record["path"]),
                {
                    "valid": result.valid,
                    "issues": [
                        {"level": issue.level, "key": issue.key, "message": issue.message}
                        for issue in result.issues
                    ],
                },
            )
        )

    def _rebuild_post(self, parts, qs):
        self._send_json(self.store.db_rebuild())

    def _resync_post(self, parts, qs):
        self._send_json(self.store.resync())

    def _ai_post(self, parts, qs):
        """Save AI settings or call the user's model.

        The loopback binding is the only boundary: any local process can spend
        the configured key up to its token caps (docs/39 §4).
        """
        from . import ai, ai_features

        if parts[2] not in ai_features.FEATURES:
            self._unknown_endpoint()
            return
        context = ai_features.Context(self.store.data_dir, self.store, self.diagnostics_roots)
        body = self._body_json()
        try:
            result = ai_features.run(parts[2], context, body, lambda: _client_disconnected(self.connection))
        except ai.ClientDisconnected:
            return
        self._send_json(result)

    def _skill_patch(self, parts, qs):
        scope = _scope_param(qs)
        data = self._body_json()
        fields = _validated_skill_fields(data, keep_empty=True)
        self._send_json(scopes.edit_skill(scope, parts[2], **fields, **_expected_skill_edit(data)))

    def _source_update_review_delete(self, parts, qs):
        self._send_json(cancel_update_review(self.store.data_dir, parts[3]))

    def _profile_delete(self, parts, qs):
        self._send_json(delete_profile(self.store.data_dir, parts[3]))

    def _skill_delete(self, parts, qs):
        name = parts[2]
        purge = _flag(qs, "purge")
        scope = _scope_param(qs)
        body = self._body_json()
        length = int(self.headers.get("Content-Length") or "0")
        if not body and not length and not self.headers.get("Transfer-Encoding"):
            self._send_json(scopes.remove_skill(scope, name, purge=purge))
            return
        expected = _expected_skill_edit(body, "tree_hash")
        if not expected or purge:
            raise StoreError("Undo requires the added copy's receipt and moves it to Trash.")
        self._send_json(undo_copy(scope, name, **expected))

    def _tracking_put(self, parts, qs):
        # Agent tracking: replace the whole document (409 when stale).
        self._send_json(tracking.save(self.store.data_dir, self.store.skills_dir, self._body_json()))

    def _import_put(self, parts, qs):
        ctype = self.headers.get("Content-Type", "")
        if ctype.lower().startswith("multipart/form-data"):
            if "preview" in qs or "plan_id" in qs:
                raise StoreError("Archive preview is not available for folder uploads")
            boundary = multipart_boundary(ctype)
            file_parts = parse_multipart(self._read_body(), boundary)
            self._send_json(upload_folder(file_parts, self.store.add))
            return
        filename = os.path.basename(
            qs.get("filename", ["skills-import.tar.gz"])[0] or "skills-import.tar.gz"
        )
        if not filename.lower().endswith((".tar.gz", ".tgz", ".tar", ".zip")):
            self._send_error(400, "unsupported archive type (use .tar.gz/.tgz/.tar/.zip)")
            return
        force = _flag(qs, "force")
        full = _flag(qs, "full")
        preview = _preview_skill_create(qs)
        plan_values = qs.get("plan_id")
        if plan_values is not None and (len(plan_values) != 1 or not SHA256_LOWER.fullmatch(plan_values[0])):
            raise StoreError("plan_id must be a SHA-256 hash")
        if preview and plan_values is not None:
            raise StoreError("Choose either preview or checked import")
        raw = self._read_body()
        if not raw:
            self._send_error(400, "empty archive body")
            return
        target = Path(tempfile.mkdtemp(prefix="sneck-webui-")) / filename
        try:
            target.write_bytes(raw)
            result = self.store.import_(target, force=force, full=full, preview=preview,
                                        plan_id=plan_values[0] if plan_values else None)
        finally:
            shutil.rmtree(target.parent, ignore_errors=True)
        self._send_json(result)


#: (path pattern, handler) per method. ``*`` matches exactly one path segment.
#: ``check_docs.py`` reads these literals to compare against ``docs/08-web-ui.md``.
_H = WebAppHandler
_ROUTES = {
    "GET": (
        (["api", "source-updates", "reviews", "*"], _H._source_update_review_get),
        (["api", "source-updates", "snapshots"], _H._source_update_snapshots_get),
        (["api", "scopes"], _H._scopes_get),
        (["api", "catalog"], _H._catalog_get),
        (["api", "workspaces"], _H._workspaces_get),
        (["api", "tracking"], _H._tracking_get),
        (["api", "project-skills"], _H._project_skills_get),
        (["api", "problem-skill"], _H._problem_skill_get),
        (["api", "rules-to-skills"], _H._rules_to_skills_get),
        (["api", "pause"], _H._pause_get),
        (["api", "catalog", "profiles", "*", "preview"], _H._profile_preview_get),
        (["api", "skills"], _H._skills_get),
        (["api", "search"], _H._search_get),
        (["api", "skills", "*", "raw"], _H._skill_raw_get),
        (["api", "skills", "*"], _H._skill_detail_get),
        (["api", "trash"], _H._trash_get),
        (["api", "templates"], _H._templates_get),
        (["api", "templates", "*"], _H._template_get),
        (["api", "doctor"], _H._doctor_get),
        (["api", "export"], _H._export_get),
        (["api", "history"], _H._history_get),
        (["api", "stats"], _H._stats_get),
        (["api", "tokens"], _H._tokens_get),
        (["api", "ai", "settings"], _H._ai_settings_get),
        (["api", "ai", "prompt-sets", "*"], _H._ai_prompt_set_get),
        (["api", "ai", "runs"], _H._ai_runs_get),
        (["api", "ai", "runs", "*"], _H._ai_run_get),
    ),
    "POST": (
        (["api", "source-updates", "reviews"], _H._source_update_upload_post),
        (["api", "source-updates", "reviews", "from-snapshot"], _H._source_update_snapshot_post),
        (["api", "source-updates", "reviews", "*", "commit"], _H._source_update_commit_post),
        (["api", "batch", "preview"], _H._batch_preview_post),
        (["api", "batch", "execute"], _H._batch_execute_post),
        (["api", "catalog", "tags"], _H._catalog_tags_post),
        (["api", "catalog", "profiles"], _H._catalog_profile_post),
        (["api", "tracking", "check-folder"], _H._tracking_check_folder_post),
        (["api", "project-skills", "preview"], _H._project_skills_preview_post),
        (["api", "project-skills", "apply"], _H._project_skills_apply_post),
        (["api", "project-skills", "undo"], _H._project_skills_undo_post),
        (["api", "problem-skill"], _H._problem_skill_post),
        (["api", "pause", "preview"], _H._pause_preview_post),
        (["api", "pause", "apply"], _H._pause_apply_post),
        (["api", "pause", "resume"], _H._pause_resume_post),
        (["api", "sync"], _H._sync_post),
        (["api", "install"], _H._install_post),
        (["api", "skills"], _H._skill_create_post),
        (["api", "skills", "*", "disable"], _H._skill_toggle_post),
        (["api", "skills", "*", "enable"], _H._skill_toggle_post),
        (["api", "trash", "*"], _H._trash_post),
        (["api", "templates"], _H._template_create_post),
        (["api", "validate"], _H._validate_post),
        (["api", "rebuild"], _H._rebuild_post),
        (["api", "resync"], _H._resync_post),
        (["api", "ai", "*"], _H._ai_post),
    ),
    "PATCH": (
        (["api", "skills", "*"], _H._skill_patch),
    ),
    "PUT": (
        (["api", "tracking"], _H._tracking_put),
        (["api", "import"], _H._import_put),
    ),
    "DELETE": (
        (["api", "source-updates", "reviews", "*"], _H._source_update_review_delete),
        (["api", "skills", "*"], _H._skill_delete),
        (["api", "catalog", "profiles", "*"], _H._profile_delete),
    ),
}
del _H
#: HEAD answers like GET; advertised on a 405 (BUG-9).
_ALLOWED_METHODS = "GET, HEAD, " + ", ".join(method for method in _ROUTES if method != "GET")


def _diagnostics_roots(store: Store, extra_allowed_roots) -> list[Path]:
    """The confinement boundary for read-only diagnostics (SEC-2/SEC-3).

    No request can widen it.
    """
    roots = [Path(store.data_dir)]
    for extra in extra_allowed_roots or ():
        roots.append(Path(extra).expanduser())
    return [Path(root).resolve() for root in roots]


class _StoreBoundHTTPServer(ThreadingHTTPServer):
    """Binds its own Store for each request thread.

    SCOPE-10: a process-wide injection let the last server constructed win, so
    one server answered from another's data dir.
    """

    # The stdlib default is 5: a burst of parallel asset requests can leave
    # browsers waiting for a listen slot on the first paint.
    request_queue_size = 64
    #: Set by ``shutdown`` so an open connection gets no further answers.
    stopping = False

    def process_request_thread(self, request, client_address):
        set_active_store(self.store)  # type: ignore[attr-defined]
        # Request threads only, so the CLI and direct callers never see it.
        set_scope_overlay(self.tracking_overlay)  # type: ignore[attr-defined]
        super().process_request_thread(request, client_address)


class _IPv6Server(_StoreBoundHTTPServer):
    address_family = socket.AF_INET6


#: Keyed by "is the host an IPv6 address".
_SERVER_CLASSES = {False: _StoreBoundHTTPServer, True: _IPv6Server}


def _bind_server(normalized_host: str, port: int, requested_host: str):
    """Bind the *validated* host, translating a socket failure cleanly (docs/24 §D3-12)."""
    server = _SERVER_CLASSES[":" in normalized_host]
    try:
        return server((normalized_host, port), WebAppHandler)
    except OSError as exc:
        raise StoreError(
            f"cannot bind the web UI to {requested_host!r}: {exc.strerror or exc}"
        ) from exc


class WebAppServer:
    def __init__(self, store: Store, host: str = "127.0.0.1", port: int = 0,
                 extra_allowed_roots: list[str | Path] | None = None):
        normalized_host = host.strip().lower()
        if not is_loopback_host(normalized_host):
            raise StoreError("web UI host must be loopback (127.0.0.1, ::1, or localhost)")
        self.httpd = _bind_server(normalized_host, port, host)
        self.httpd.store = store  # type: ignore[attr-defined]
        self.httpd.tracking_overlay = tracking.Overlay(store.data_dir)  # type: ignore[attr-defined]
        self.host = normalized_host
        self.port = self.httpd.server_address[1]
        self.httpd.diagnostics_roots = _diagnostics_roots(store, extra_allowed_roots)  # type: ignore[attr-defined]
        bound_host = self.httpd.server_address[0]
        hostnames = {normalized_host, bound_host}
        if normalized_host == "localhost":
            hostnames.update({"127.0.0.1", "::1"})
        # Issue #14 F-2: `localhost` resolves locally, so accepting it for a
        # loopback bind admits no rebinding page.
        hostnames.add("localhost")
        self.httpd.allowed_hosts = {
            f"{url_host(name)}:{self.port}" for name in hostnames
        }  # type: ignore[attr-defined]
        self.httpd.allowed_origins = {
            f"http://{value}" for value in self.httpd.allowed_hosts
        }  # type: ignore[attr-defined]
        # Also bind the constructing thread, for direct non-HTTP callers.
        set_active_store(store)

    @property
    def url(self) -> str:
        return f"http://{url_host(self.host)}:{self.port}/"

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def shutdown(self) -> None:
        self.httpd.stopping = True
        self.httpd.shutdown()
        self.httpd.server_close()


def _open_browser(url: str, *, which=shutil.which) -> None:
    _launch_browser(trusted_executable("xdg-open", which=which), url)


def _launch_browser(executable: str | None, url: str) -> None:
    if not executable:
        return
    try:
        subprocess.Popen(
            [executable, url],  # nosec B603 - executable is owner/permission validated above.
            shell=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        _diagnose("browser opener failed", exc)


def _warm_up(server: WebAppServer) -> None:
    """Read the inventory once while the browser is still opening.

    It is the page's own first read: a request that arrives during it joins it,
    and a later one still reads and hashes every file. Failures are left for the
    page, which reports them.
    """
    set_active_store(server.httpd.store)  # type: ignore[attr-defined]
    set_scope_overlay(server.httpd.tracking_overlay)  # type: ignore[attr-defined]
    try:
        scopes.rows_for_scope("all")
    except Exception as exc:
        _diagnose("start-up read failed", exc)


def run(
    store: Store | None = None,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    open_browser: bool = True,
) -> int:
    if store is None:
        store = Store()
    server = WebAppServer(store, host, port)
    url = server.url
    print(f"Sneck web UI running at {url}")
    print("Press Ctrl+C to stop.")
    # The socket already accepts connections, so the browser needs no head start.
    if open_browser:
        threading.Thread(target=_open_browser, args=(url,), daemon=True).start()
    threading.Thread(target=_warm_up, args=(server,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(run())
