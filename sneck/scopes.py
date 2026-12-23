"""Skill scopes: the global store plus per-agent filesystem roots (no DB)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import threading
from collections.abc import Callable, Collection, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from datetime import datetime, timezone
from pathlib import Path

from . import paths
from .agents import formerly, home_skill_folders
from . import path_safety
from .diagnostics import diagnose as _diagnose
from .document_cache import document_reuse_worthwhile
from .frontmatter import parse_frontmatter
from .file_reads import read_regular_file, unique_keys
from .documents import (
    ACTIVE_DOCUMENT,
    DOCUMENT_NAMES,
    check_edit_target,
    check_mutation_documents,
    document_path,
    document_text,
    edit_receipt,
    has_document,
    read_skill_text,
    read_skill_text_strict,
    read_through_replace,
    reject_conflicting_documents,
    require_enabled_document,
    skill_lock,
    toggle_document,
)
from .loader import load_skill, named_loader, presence_loader, scan_dir
from . import root_discovery
from .atomic_io import BACKUP_MARKER, STAGE_MARKER, atomic_write_text, move_trash_tree
from .context import active_scope_overlay, active_store
from .read_flights import coalesced_read
from .errors import SkillNotFound, StoreError
from .store import Store
from .native_state import observe_native_entries
from .search import MAX_SEARCH_LENGTH, rank_results
from .observations import GLOBAL_CONSUMER, GLOBAL_LABEL, stamp_provenance
from .snapshots import begin_document_restore, list_snapshots, read_snapshot, write_snapshot, write_snapshot_bytes
from .tokens import aggregate, estimate
from .names import require_skill_name, validate_skill_name
from .skill_create import edited_skill_text, new_skill_document, new_skill_fields
from .clock import STAMP_FORMAT, iso, parse_scope_trash_name, scope_trash_base

_SCOPE_READ_FLIGHTS: dict = {}
_SCOPE_READ_FLIGHTS_LOCK = threading.Lock()


def library_store() -> Store:
    store = active_store()
    return store if store is not None else Store()


def _global_skills_dir() -> Path:
    """The one authoritative skills tree for ``global``: the injected Store's.

    SCOPE-9: deriving it from the environment as well let a sync write a copy no
    read could see.
    """
    store = active_store()
    return store.skills_dir if store is not None else paths.skills_dir()


def safe_scope_skill_path(scope: "Scope", name: object) -> Path:
    """Return a validated skill path contained by an agent scope root.

    Addresses the *named* entry, not its link target (SCOPE-3): otherwise a
    write through an in-root alias mutates a different skill.
    """
    try:
        valid_name = validate_skill_name(name)
        direct = path_safety.contained_entry(scope.base, valid_name)
        # SCOPE-18: a grouping folder may share its nested skill's name.
        if not scope.recursive or has_document(direct):
            return direct
        # No flat skill: take the first observed nested instance.
        resolved_base = root_discovery.resolved_root(scope)
        for record in scan_agent_root(scope):
            if record.get("name") == name and record.get("path"):
                try:
                    relative = Path(record["path"]).resolve().relative_to(resolved_base)
                except (ValueError, OSError):
                    continue
                return path_safety.contained_entry_under(resolved_base, *relative.parts)
        return direct
    except ValueError as exc:
        raise _refused_path_error(scope, name, exc) from exc


def _writable_dir(scope: "Scope", name: str, folder: str | None) -> Path:
    """The folder a writer changes.

    A name addresses one folder, but subfolders can hold the same name twice.
    *folder* is the resolved path of the copy a caller reviewed.
    """
    named = safe_scope_skill_path(scope, name)
    if folder is None or os.path.realpath(named) == folder:
        return named
    base = root_discovery.resolved_root(scope)
    for record in scan_agent_root(scope):
        if record.get("name") == name and os.path.realpath(record.get("path") or "") == folder:
            try:
                return path_safety.contained_entry_under(base, *Path(folder).relative_to(base).parts)
            except ValueError:
                break
    raise StoreError(f"the selected copy of '{name}' can't be changed from here; review it again")


def peer_link_roots(scope: "Scope") -> tuple[Path, ...]:
    """Resolved bases of the *other* managed agent roots (SCOPE-2).

    The global store is excluded to keep its own containment policy.
    """
    if scope.id == "global":
        return ()
    try:
        own = scope.base.resolve()
    except OSError:
        own = scope.base
    roots: list[Path] = []
    # Untracked built-ins count as peers too, so a tracked agent's link into one
    # is not a link escape (B1).
    for other in known_scopes() + builtin_agent_scopes():
        if other.id == "global" or other.id == scope.id:
            continue
        try:
            if not other.base.is_dir():
                continue
            resolved = other.base.resolve()
        except OSError:
            continue
        if resolved == own or resolved in roots:
            continue
        roots.append(resolved)
    return tuple(roots)


def _peer_link_info(scope: "Scope", name: object) -> dict | None:
    """Describe a flat scope entry that is a link into a peer root, else ``None``.

    A chain of links leaving the peer root is refused.
    """
    try:
        valid_name = validate_skill_name(name)
    except ValueError:
        return None
    link = scope.base / valid_name
    try:
        if not link.is_symlink():
            return None
        target = Path(os.path.realpath(link))
    except OSError:
        return None
    if not target.is_dir():
        return None
    peer = path_safety.peer_target(target, peer_link_roots(scope))
    if peer is None:
        return None
    peer_root, contained = peer
    return {
        "path": str(link),
        "target": contained,
        "linked_to": str(target),
        "link_target_root": str(peer_root),
    }


def _refused_path_error(scope: "Scope", name: object, exc: Exception) -> StoreError:
    """The clean refusal for a path guard that rejected *name*.

    SCOPE-2: a link into a peer root is readable but never writable here.
    """
    link = _peer_link_info(scope, name)
    if link is None:
        return StoreError(str(exc))
    return StoreError(
        f"skill '{name}' in scope '{scope.id}' is a link into "
        f"{link['link_target_root']}; change it there"
    )


def _scope_read_dir(scope: "Scope", name: str) -> tuple[Path, dict | None]:
    """``(directory, link)``, following a peer link. Writers must not use this."""
    try:
        skill_dir = safe_scope_skill_path(scope, name)
    except StoreError:
        link = _peer_link_info(scope, name)
        if link is None:
            raise
        return Path(link["target"]), link
    if not skill_dir.is_dir():
        link = _peer_link_info(scope, name)
        if link is not None:
            return Path(link["target"]), link
    return skill_dir, None


def _apply_link_read(entry: dict, skill_dir: Path, link: dict | None) -> dict:
    """Stamp the observed path of a read, marking a followed link read-only."""
    if link is None:
        entry["path"] = str(skill_dir)
        return entry
    entry["name"] = Path(link["path"]).name
    entry["path"] = link["path"]
    entry["linked_to"] = link["linked_to"]
    entry["link_target_root"] = link["link_target_root"]
    entry["read_only"] = True
    entry["link_followed"] = True
    return entry


@dataclass(frozen=True)
class Scope:
    id: str
    label: str
    base: Path
    kind: str
    writable: bool
    recursive: bool = False
    supported: bool = True
    consumer: str | None = None
    # Project folder that owns a project-local scope; ``None`` for user scopes.
    project: Path | None = None


def scan_agent_root(scope: Scope, **options) -> list[dict]:
    if scope.consumer == "commandcode":
        options["stop_at_skill"] = True
    return scan_dir(scope.base, recursive=scope.recursive, **options)


def _escaping_links(root: Path) -> list[str]:
    """Return links inside *root* whose target leaves *root* (SCOPE-1)."""
    resolved_root = root.resolve()
    escaping: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_symlink():
            continue
        try:
            target = Path(os.path.realpath(path))
            inside = target == resolved_root or target.is_relative_to(resolved_root)
        except OSError:
            inside = False
        if not inside:
            escaping.append(str(path.relative_to(root)))
    return escaping


def copy_skill_tree(src_dir: Path, dest: Path) -> None:
    """Copy a skill directory without following symlinks out of it (SCOPE-1).

    Links are copied as links; one that escapes the source is refused.
    """
    escaping = _escaping_links(src_dir)
    if escaping:
        raise StoreError(
            "cannot sync a skill containing symlinks that point outside it: "
            + ", ".join(escaping[:3])
            + (" ..." if len(escaping) > 3 else "")
        )
    shutil.copytree(src_dir, dest, symlinks=True)


def working_directory() -> Path:
    try:
        return Path.cwd()
    except OSError:
        return paths.home_dir()


def _aliases_known_scope(candidate: Path, scopes: list[Scope]) -> bool:
    physical = candidate.resolve()
    return any(physical == Path(os.path.realpath(scope.base)) for scope in scopes if os.path.exists(scope.base))


def _home_scope(home: Path, row: tuple[str, str, str, bool, str]) -> Scope:
    scope_id, label, folder, recursive, consumer = row
    return Scope(scope_id, label, home / folder, "agent", True, recursive=recursive, consumer=consumer)


def builtin_agent_scopes() -> list[Scope]:
    """Every built-in agent root, without the global store.

    ``paths.home_dir()`` keeps an empty ``$HOME`` from moving every scope to
    ``/`` (SCOPE-17). Needs no data root.
    """
    home = paths.home_dir()
    return list(map(partial(_home_scope, home), home_skill_folders()))


def base_agent_scopes() -> list[Scope]:
    return [Scope("global", GLOBAL_LABEL, _global_skills_dir(), "global", True, consumer=GLOBAL_CONSUMER),
            *builtin_agent_scopes()]


def project_scope_id(label: str) -> str:
    return label.lower().replace(" ", "-").replace(".", "")


def _overlaid_scopes(base: list[Scope], view) -> tuple[list[Scope], list, Path | None]:
    specs = list(root_discovery.project_scope_specs())
    if view is None:
        return list(base), specs, working_directory()
    kept = [s for s in base if s.id == "global" or view.shows(s.id)]
    kept.extend(Scope(sid, label, folder, "agent", True, consumer=sid)
                for sid, label, folder in view.custom_scopes())
    specs.extend(view.custom_project_specs())
    return kept, specs, view.project()


def _project_scopes(project: Path, specs: list, view, known: list[Scope],
                    include_project_aliases: bool) -> list[Scope]:
    """Project-local scopes under *project* that exist and are counted.

    Aliases are judged against every built-in root, so an untracked agent cannot
    return under another name.
    """
    found: list[Scope] = []
    for label, rel, recursive, consumer in specs:
        if view is not None and not view.counts_project(consumer):
            continue
        cand = project / rel
        # os.path.isdir, unlike Path.is_dir before 3.14, does not raise for a locked parent.
        if os.path.isdir(cand) and (include_project_aliases or not _aliases_known_scope(cand, known)):
            found.append(Scope(project_scope_id(label), label, cand, "project", True, recursive, True,
                               consumer, project=project))
    return found


def known_scopes(*, include_project_aliases: bool = False) -> list[Scope]:
    """All scopes we know about, in stable UI order.

    Under a tracking overlay (B1, web app only) just what the user tracks.
    """
    base = base_agent_scopes()
    overlay = active_scope_overlay()
    view = overlay.view() if overlay is not None else None
    scopes, specs, project = _overlaid_scopes(base, view)
    if project is not None:
        scopes.extend(_project_scopes(project, specs, view, base + scopes, include_project_aliases))
    return scopes


def _unopened_project_scopes() -> list[str]:
    """Ids of project skill folders that are there but cannot be opened, so are not listed as scopes."""
    overlay = active_scope_overlay()
    view = overlay.view() if overlay is not None else None
    _scopes, specs, project = _overlaid_scopes(base_agent_scopes(), view)
    return [project_scope_id(label) for label, rel, _recursive, consumer in specs
            if project is not None and (view is None or view.counts_project(consumer))
            and not os.path.isdir(project / rel) and root_discovery.cannot_open(project / rel)]


def _untracked_reason(scope_id: str) -> str | None:
    overlay = active_scope_overlay()
    return overlay.view().untracked_message(scope_id) if overlay is not None else None


def _unknown_skip_reason(scope_id: str) -> str:
    unopened = dict.fromkeys(_unopened_project_scopes(), "the folder could not be opened")
    return unopened.get(scope_id, _untracked_reason(scope_id) or "unknown scope")


def unknown_scope_error(scope_id: str) -> StoreError:
    return StoreError(_untracked_reason(scope_id) or f"unknown scope {scope_id!r}")


def scope_by_id(scope_id: object) -> Scope | None:
    for s in known_scopes():
        if s.id == scope_id:
            return s
    return None


def require_scope(scope_id: str) -> Scope:
    scope = scope_by_id(scope_id)
    if scope is None:
        raise unknown_scope_error(scope_id)
    return scope


def _global_summary_token_overrides(records: list[dict], root: Path) -> dict[str, int]:
    """Token totals already observed for global rows in the caller's snapshot.

    ``Store.list()`` records carry provenance only after a live observation
    succeeded; unindexed, unaddressable or failed rows still load from disk.

    **SPEC** The reused totals describe the caller's snapshot, not the file at
    the time of this call: an edit or a deleted ``SKILL.md`` after the snapshot
    is not seen. That keeps the summary consistent with the rows the same
    response sends. Pass only a snapshot taken in the same request.
    """
    overrides: dict[str, int] = {}
    root_text = str(root)
    for record in records:
        name = record.get("name")
        tokens = record.get("tokens")
        provenance = record.get("provenance")
        if (
            not isinstance(name, str)
            or not isinstance(tokens, int)
            or isinstance(tokens, bool)
            or not isinstance(provenance, dict)
            or provenance.get("scope") != "global"
            or provenance.get("path")
            != (os.path.join(root_text, name) if name else root_text)
            or record.get("addressable") is False
        ):
            continue
        overrides[name] = tokens
    return overrides


def _summary_entries(s: Scope, exists: bool, by_scope: dict[str, list[dict]] | None,
                     loader=None) -> list[dict]:
    if by_scope is None:
        return scan_agent_root(s, link_roots=peer_link_roots(s), loader=loader) if exists else []
    if s.id == "global":
        root = root_discovery.resolved_root(s)
        overrides = _global_summary_token_overrides(by_scope.get("global", []), root)
        return scan_agent_root(s, preloaded_tokens=overrides) if exists else []
    return by_scope.get(s.id, [])


def _records_by_scope(records: list[dict] | None) -> dict[str, list[dict]] | None:
    if records is None:
        return None
    by_scope: dict[str, list[dict]] = {}
    for record in records:
        by_scope.setdefault(str(record.get("scope", "")), []).append(record)
    return by_scope


def _no_fields(_entries: list[dict]) -> dict:
    return {}


def _token_summary(entries: list[dict]) -> dict:
    agg = aggregate(entries)
    return {"tokens": agg["total_tokens"], "avg_tokens": agg["avg_tokens"], "max_tokens": agg["max_tokens"]}


def list_scopes(
    *, include_missing: bool = False, records: list[dict] | None = None,
    counts_only: bool = False,
) -> list[dict]:
    """Return scope descriptors with live counts and token totals.

    ``counts_only`` leaves the token fields out and reads no document.

    ``records``: a caller's merged snapshot, used instead of rescanning agent
    roots. Global membership still comes from its folder, since the index can
    lag, while token totals already observed in the snapshot are reused.
    """
    # A broken layout must fail here as on every other route (docs/24 §D3-4).
    library_store()._check_store_layout()
    by_scope = _records_by_scope(records)
    loader, extra_fields = (presence_loader, _no_fields) if counts_only else (None, _token_summary)
    out: list[dict] = []
    with path_safety.containment_memo():
        for s in root_discovery.unique_physical_scopes(known_scopes()):
            exists = os.path.isdir(s.base)
            availability = root_discovery.availability(s)
            if not exists and not include_missing and s.id != "global":
                continue
            entries = _summary_entries(s, exists, by_scope, loader)
            out.append(
                {
                    "id": s.id,
                    "label": s.label,
                    "formerly": formerly(s.id),
                    "path": str(s.base),
                    "physical_root": str(root_discovery.resolved_root(s)),
                    "kind": s.kind,
                    "writable": s.writable,
                    "availability": availability,
                    "recursive": s.recursive,
                    "supported": s.supported,
                    "consumer": s.consumer,
                    "exists": exists,
                    "count": len(entries),
                    **extra_fields(entries),
                }
            )
    return out


def _global_row_path(name: str, resolved_root: Path):
    """Return the on-disk path of a global row, or ``None`` when unaddressable.

    SCOPE-15: one invalid row name must not abort every aggregate listing.
    """
    try:
        return str(path_safety.contained_entry_under(resolved_root, name))
    except ValueError:
        return None


def _memoized_realpath(path: str, parents: dict[str, str] | None) -> str:
    """``os.path.realpath(path)``, using a per-scan memo of parent directories.

    Saves one ``lstat`` per path component per row. Never share the memo across
    requests.
    """
    if parents is not None and os.name == "posix":
        head, _, tail = path.rpartition(os.sep)
        if head and tail and tail not in (".", ".."):
            try:
                resolved_head = parents.get(head)
                if resolved_head is None:
                    resolved_head = parents[head] = os.path.realpath(head)
                candidate = os.path.join(resolved_head, tail)
                if not stat.S_ISLNK(os.lstat(candidate).st_mode):
                    return candidate
            except (OSError, ValueError):
                pass
    return os.path.realpath(path)


def physical_path_of(path: str, parents: dict[str, str] | None = None) -> str:
    """The resolved physical spelling of *path*, or best effort.

    ``os.path.realpath`` rather than ``Path.resolve()``: reparsing through
    ``Path`` was the largest per-row cost (docs/24 §D1).
    """
    try:
        return _memoized_realpath(path, parents)
    except OSError:
        return str(path)


def _annotate_scope_entries(entries: list[dict], scope: Scope, physical_root: str) -> list[dict]:
    availability = root_discovery.availability(scope)
    parents: dict[str, str] = {}
    for e in entries:
        e["scope"] = scope.id
        e["scope_label"] = scope.label
        try:
            # SCOPE-3: keep the named entry.
            e["path"] = e.get("path") or str(path_safety.contained_entry(scope.base, e["name"]))
        except (ValueError, OSError):
            continue
        e["physical_root"] = physical_root
        e["physical_path"] = physical_path_of(e["path"], parents)
        e["status"] = "disabled" if e.get("disabled") else "active"
        e.setdefault("tokens_pct", 0)
        e.setdefault("chars", 0)
        e["root_availability"] = availability
        e["discovery_recursive"] = scope.recursive
        e["consumer"] = scope.consumer
        stamp_provenance(e, scope.id, scope.consumer)
    return _annotate_native_entries(entries, scope)


def _skill_document(entry: dict) -> Path | None:
    return Path(entry["path"], ACTIVE_DOCUMENT) if entry.get("path") else None


def _native_documents(entries: list[dict], scope: Scope) -> list[tuple[str, Path | None]]:
    if scope.consumer == "codex":
        return [(entry["name"], _skill_document(entry)) for entry in entries]
    # Only the Codex rule matcher reads the document path.
    return [(entry["name"], None) for entry in entries]


def _project_for_scope(scope: Scope) -> Path:
    if scope.kind == "project" and scope.project is not None:
        return scope.project
    return working_directory()


def _annotate_native_entries(entries: list[dict], scope: Scope) -> list[dict]:
    states = observe_native_entries(scope.consumer, _native_documents(entries, scope),
                                    home=paths.home_dir(), project=_project_for_scope(scope))
    for entry, state in zip(entries, states):
        entry["native_state"] = state
    return entries


GLOBAL_SCOPE_FIELDS = {"scope": "global", "scope_label": GLOBAL_LABEL}


def stamp_row_tokens(store: Store, row: dict, label: str = "global scope") -> None:
    """Give *row* a token estimate if it lacks a non-zero one."""
    if row.get("tokens"):
        return
    try:
        document = path_safety.safe_skill_path(store.skills_dir, row["name"])
        tok = estimate(document_text(document))
    except Exception as exc:
        _diagnose(f"{label} token enrichment failed", exc)
        row.setdefault("tokens", 0)
        row.setdefault("tokens_method", "unavailable")
        row.setdefault("tokens_pct", 0)
        row.setdefault("chars", 0)
        return
    row["tokens"] = tok["tokens"]
    row["tokens_method"] = tok["method"]
    row["tokens_pct"] = tok["pct_window"]
    row["chars"] = tok["chars"]


def stamp_global_row(
    r: dict, store: Store, physical_root: str, parents: dict[str, str] | None = None,
    *, resolved_root: Path | None = None,
) -> None:
    r.update(GLOBAL_SCOPE_FIELDS)
    if not r.get("path"):
        root = resolved_root if resolved_root is not None else Path(physical_root)
        r["path"] = _global_row_path(r["name"], root)
    r["physical_root"] = physical_root
    if r.get("path"):
        r["physical_path"] = physical_path_of(r["path"], parents)
    stamp_row_tokens(store, r)
    r.setdefault("tokens_pct", 0)
    r.setdefault("chars", 0)
    r["root_availability"] = "writable"
    r["discovery_recursive"] = False
    r["consumer"] = GLOBAL_CONSUMER


def _instance_states(records: list[dict], annotate_states: bool) -> list[dict]:
    if not annotate_states:
        return records
    return root_discovery.annotate_instance_states(records)


def scan_global(
    store: Store, *, include_husks: bool = False, collector: list[dict] | None = None,
    annotate_states: bool = True,
) -> list[dict]:
    rows = (store.list() if collector is None else
            scan_dir(store.skills_dir, include_husks=include_husks, collector=collector))
    return _instance_states(_stamp_global_rows(store, rows), annotate_states)


def _stamp_global_rows(store: Store, rows: list[dict]) -> list[dict]:
    resolved_root = store.skills_dir.resolve()
    physical_root = str(resolved_root)
    parents: dict[str, str] = {}
    for r in rows:
        stamp_global_row(r, store, physical_root, parents, resolved_root=resolved_root)
    return rows


def scan_scope(
    scope_id: str, *, include_husks: bool = False, collector: list[dict] | None = None,
    annotate_states: bool = True,
) -> list[dict]:
    if scope_id == "global":
        return scan_global(
            library_store(), include_husks=include_husks, collector=collector,
            annotate_states=annotate_states,
        )
    scope = require_scope(scope_id)
    return scan_agent_scope(
        scope, include_husks=include_husks, collector=collector,
        annotate_states=annotate_states,
    )


def rows_for_scope(scope_id: str | None) -> list[dict]:
    if scope_id in ("all", "", None):
        return list_all()
    return scan_scope(scope_id)


def scan_agent_scope(
    scope: Scope, *, include_husks=False, collector=None, annotate_states: bool = True,
    loader=None,
) -> list[dict]:
    entries = scan_agent_root(
        scope,
        include_husks=include_husks,
        annotate_paths=True,
        link_roots=peer_link_roots(scope),
        loader=loader,
        **({"collector": collector} if collector is not None else {}),
    )
    _annotate_scope_entries(entries, scope, str(root_discovery.resolved_root(scope)))
    return _instance_states(
        sorted(entries, key=lambda r: (r["name"].lower(), r.get("path", ""))),
        annotate_states,
    )


def _merged_scope_ids(*, include_missing: bool = False) -> list[str]:
    """Visit the same roots as ``list_scopes()`` without a preliminary scan."""
    ids: list[str] = []
    for scope in root_discovery.unique_physical_scopes(known_scopes()):
        if not os.path.isdir(scope.base) and not include_missing and scope.id != "global":
            continue
        ids.append(scope.id)
    return ids


def list_all(*, include_missing: bool = False) -> list[dict]:
    store = library_store()
    key = ("list-all", str(Path(store.data_dir).resolve()), include_missing)
    return coalesced_read(
        _SCOPE_READ_FLIGHTS,
        _SCOPE_READ_FLIGHTS_LOCK,
        key,
        lambda: _list_all_uncached(include_missing=include_missing),
    )


def list_all_sharing(scanned: Mapping[str, list[dict]]) -> list[dict]:
    """The rows of :func:`list_all`, taking each scope in *scanned* from there.

    Only pass scopes whose scan reported no event: those rows equal a fresh scan.
    """
    def scan(scope_id: str) -> list[dict]:
        rows = scanned.get(scope_id)
        return scan_scope(scope_id, annotate_states=False) if rows is None else [dict(row) for row in rows]
    return _merged_rows(_merged_scope_ids(), scan)


def list_named(names: Collection[str]) -> list[dict]:
    """The rows of :func:`list_all` called one of *names*, without reading any other skill."""
    return _merged_rows(_merged_scope_ids(), partial(_scan_named, names=names))


def _scan_named(scope_id: str, *, names: Collection[str]) -> list[dict]:
    if scope_id == "global":
        store = library_store()
        return _stamp_global_rows(store, store._list_named(names))
    return scan_agent_scope(require_scope(scope_id), annotate_states=False, loader=named_loader(names))


def _list_all_uncached(*, include_missing: bool = False) -> list[dict]:
    return _merged_rows(_merged_scope_ids(include_missing=include_missing),
                        lambda scope_id: scan_scope(scope_id, annotate_states=False))


def _merged_rows(scope_ids: list[str], scan: Callable[[str], list[dict]]) -> list[dict]:
    """Merged list across global + every existing agent scope.

    SCOPE-11: dedupe keys include the path, because one recursive scope can hold
    different skills with the same name (``apps/*/<root>/``).
    """
    merged: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    with path_safety.containment_memo():
        for sid in scope_ids:
            for rec in scan(sid):
                key = (sid, str(rec["name"]), str(rec.get("path") or ""))
                if key in seen:
                    continue
                seen.add(key)
                merged.append(rec)
    merged.sort(key=lambda r: (r["name"].lower(), r["scope"]))
    return root_discovery.annotate_instance_states(merged)


def _merged_records(records: list[dict] | None) -> list[dict]:
    return list_all() if records is None else records


def find_duplicates(records: list[dict] | None = None) -> list[dict]:
    """Same-name skills present in more than one scope (read-only).

    Each entry is {"name", "scopes", "count", "descriptions_differ", "records"}.
    ``records`` is an already merged snapshot, if the caller has one.
    """
    groups: dict[str, list[dict]] = {}
    for rec in _merged_records(records):
        groups.setdefault(rec["name"], []).append(rec)
    dupes: list[dict] = []
    for name in sorted(groups):
        recs = groups[name]
        scopes_seen = sorted({r["scope"] for r in recs})
        if len(scopes_seen) < 2:
            continue
        descs = {(r.get("description") or "").strip() for r in recs}
        dupes.append(
            {
                "name": name,
                "scopes": scopes_seen,
                "count": len(scopes_seen),
                "descriptions_differ": len(descs) > 1,
                "records": [
                    {
                        "scope": r["scope"],
                        "scope_label": r.get("scope_label", r["scope"]),
                        "description": r.get("description", ""),
                        "disabled": bool(r.get("disabled")),
                        "tokens": r.get("tokens", 0),
                        "instance_state": r.get("instance_state", "unresolved"),
                        "instance_states": r.get("instance_states", ["unresolved"]),
                        "effective_state": r.get("effective_state", "unresolved"),
                    }
                    for r in sorted(recs, key=lambda x: x["scope"])
                ],
            }
        )
    return dupes


def _attach_frontmatter_fields(entry: dict, raw: str, scope_id: str) -> None:
    try:
        data, _ = parse_frontmatter(raw)
        if isinstance(data.get("compatibility"), str):
            entry["compatibility"] = data["compatibility"]
        if isinstance(data.get("allowed-tools"), str):
            entry["allowed_tools"] = data["allowed-tools"]
    except Exception as exc:
        _diagnose(f"scope detail enrichment failed for {scope_id!r}", exc)


def get_skill(scope_id: str, name: str) -> dict:
    """Full record for one skill in one scope (includes body, path)."""
    if scope_id == "global":
        rec = library_store().get(name)
        if not rec.get("installed"):
            # STORE-10: never serve the stored body of a missing document.
            raise SkillNotFound(
                f"skill '{name}' is not installed; run doctor to see why the index "
                "still has a row for it"
            )
        rec["scope"] = "global"
        rec["scope_label"] = GLOBAL_LABEL
        raw = document_text(Path(rec["path"]))
        tok = estimate(raw)
        rec.update(tokens=tok["tokens"], tokens_method=tok["method"], tokens_pct=tok["pct_window"],
                   chars=tok["chars"], lines=tok["lines"])
        rec["body_tokens"] = estimate(rec.get("body") or "")["tokens"]
        rec["frontmatter_tokens"] = max(0, tok["tokens"] - rec["body_tokens"])
        _attach_frontmatter_fields(rec, raw, "global")
        return rec
    scope = require_scope(scope_id)
    skill_dir, link = _scope_read_dir(scope, name)
    if not skill_dir.is_dir():
        raise SkillNotFound(f"skill '{name}' is not installed in scope '{scope_id}'")
    entry = load_skill(skill_dir)
    entry["scope"] = scope.id
    entry["scope_label"] = scope.label
    _apply_link_read(entry, skill_dir, link)
    entry["status"] = "disabled" if entry.get("disabled") else "active"
    stamp_provenance(entry, scope.id, scope.consumer)
    try:
        raw = document_text(skill_dir)
        data, _ = parse_frontmatter(raw)
        if isinstance(data.get("compatibility"), str):
            entry["compatibility"] = data["compatibility"]
        if isinstance(data.get("allowed-tools"), str):
            entry["allowed_tools"] = data["allowed-tools"]
        entry["body_tokens"] = estimate(entry.get("body") or "")["tokens"]
        entry["frontmatter_tokens"] = max(0, (entry.get("tokens", 0) or 0) - entry["body_tokens"])
        entry["lines"] = estimate(raw)["lines"]
    except Exception as exc:
        _diagnose(f"scope detail enrichment failed for {scope_id!r}", exc)
    return _annotate_native_entries([entry], scope)[0]


def reader_directory(scope_id: str, name: str, target_path: str) -> Path:
    validate_skill_name(name)
    scope = require_scope(scope_id)
    try:
        return _reader_directory(scope, name, Path(target_path))
    except (OSError, RuntimeError, ValueError):
        raise SkillNotFound("The selected skill folder is unavailable. Refresh files to find it.") from None


def _reader_directory(scope: Scope, name: str, target: Path) -> Path:
    root = root_discovery.resolved_root(scope)
    base = scope.base.absolute()
    if scope.id == "global":
        folder = path_safety.contained_entry_under(root, name)
        if folder == root or target not in (base / name, root / name, folder):
            raise ValueError("invalid library skill folder")
        return folder
    relative = target.relative_to(base if target.is_relative_to(base) else root)
    if relative.name != name or ".." in relative.parts:
        raise ValueError("invalid skill folder")
    if relative.parent != Path("."):
        if not scope.recursive or not _reader_recursive_entry(root, relative, scope.consumer):
            raise ValueError("outside skill discovery")
        return path_safety.contained_path_under(root, *relative.parts)
    return _reader_direct_entry(scope, root, name)


def _reader_direct_entry(scope: Scope, root: Path, name: str) -> Path:
    try:
        folder = path_safety.safe_skill_path_under(root, name)
    except ValueError:
        link = _peer_link_info(scope, name)
        if link is None:
            raise
        return Path(link["linked_to"])
    if folder == root or (scope.recursive and scope.consumer != "commandcode" and (root / name).is_symlink()):
        raise ValueError("outside skill discovery")
    return folder


def _reader_recursive_entry(root: Path, relative: Path, consumer: str | None) -> bool:
    # Recursive discovery skips directory links. Command Code also stops at the
    # first skill in each branch.
    folder = root
    for part in relative.parts[:-1]:
        folder /= part
        if folder.is_symlink() or (consumer == "commandcode" and has_document(folder)):
            return False
    return not (root / relative).is_symlink()


def get_raw(scope_id: str, name: str) -> str:
    if scope_id == "global":
        store = library_store()
        rec = store.get(name)
        p = (
            Path(rec["path"])
            if rec.get("path")
            else path_safety.safe_skill_path(store.skills_dir, name)
        )
    else:
        scope = require_scope(scope_id)
        p, _link = _scope_read_dir(scope, name)

    def read() -> str | None:
        document = document_path(p)
        return None if document is None else read_skill_text(document)[0]

    text = read_through_replace(read)
    if text is None:
        raise SkillNotFound(f"skill '{name}' has no SKILL.md in scope '{scope_id}'")
    return text


def find_skill(name: str, scope_id: str = "all") -> dict:
    """One skill's full record: from ``scope_id``, or the first scope holding it."""
    if scope_id not in ("all", ""):
        return get_skill(scope_id, name)
    holders = scopes_holding(name)
    if not holders:
        raise SkillNotFound(f"skill '{name}' not found")
    return get_skill(holders[0], name)


def scopes_holding(name: str) -> list[str]:
    """Ids of the scopes with a skill called *name*, in the order :func:`list_all` sorts them.

    Agent folders are only listed, so asking about one skill does not read every other one.
    """
    holders = []
    with path_safety.containment_memo():
        for scope in root_discovery.unique_physical_scopes(known_scopes()):
            if scope.id == "global":
                rows = scan_scope("global", annotate_states=False)
            elif os.path.isdir(scope.base):
                rows = scan_agent_root(scope, link_roots=peer_link_roots(scope), loader=presence_loader)
            else:
                continue
            if any(row["name"] == name for row in rows):
                holders.append(scope.id)
    return sorted(holders)


def record_text(record: dict) -> str:
    """The text a token estimate covers: the document, else the stored body."""
    raw = document_text(Path(record["path"])) if record.get("path") else ""
    return raw or record.get("body") or ""


@contextmanager
def scope_mutation_lock(skill_dir: Path):
    # A document symlink changes the lock's key across a rename: refuse it
    # before computing the key, and recheck inside the lock.
    check_mutation_documents(skill_dir)
    with skill_lock(skill_dir):
        check_mutation_documents(skill_dir)
        yield


def create_skill(
    scope_id: str,
    name: str,
    description: str,
    *,
    license: str | None = None,
    category: str | None = None,
    compatibility: str | None = None,
    version: str | None = None,
    allowed_tools: str | None = None,
    body: str | None = None,
) -> dict:
    fields: dict = dict(license=license, category=category, compatibility=compatibility,
                  version=version, allowed_tools=allowed_tools, body=body)
    if scope_id == "global":
        return library_store().create(name, description, **fields)
    scope = require_scope(scope_id)
    name, description = new_skill_fields(name, description, compatibility)
    # Always the flat address: an existing nested skill of the same name must
    # not block creating it.
    try:
        skill_dir = path_safety.contained_entry(scope.base, name)
    except ValueError as exc:
        raise _refused_path_error(scope, name, exc) from exc
    # The lock's preparation must not create the candidate directory.
    scope.base.mkdir(parents=True, exist_ok=True)
    with scope_mutation_lock(skill_dir):
        if skill_dir.exists():
            raise StoreError(f"skill '{name}' already exists in scope '{scope_id}'")
        content = new_skill_document(name, description, **fields)
        try:
            skill_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_text(skill_dir / ACTIVE_DOCUMENT, content)
        except OSError as exc:
            shutil.rmtree(skill_dir, ignore_errors=True)
            raise StoreError(f"could not create skill '{name}' safely: {exc}") from exc
    return {"name": name, "path": str(skill_dir), "scope": scope_id}


def edit_skill(
    scope_id: str,
    name: str,
    *,
    description: str | None = None,
    license: str | None = None,
    category: str | None = None,
    compatibility: str | None = None,
    version: str | None = None,
    allowed_tools: str | None = None,
    body: str | None = None,
    expected: tuple[str, str] | None = None,
) -> dict:
    fields: dict = dict(description=description, license=license, category=category, compatibility=compatibility,
                  version=version, allowed_tools=allowed_tools, body=body)
    if scope_id == "global":
        return library_store().edit(name, expected=expected, **fields)
    scope = require_scope(scope_id)
    skill_dir = safe_scope_skill_path(scope, name)
    with scope_mutation_lock(skill_dir):
        if not skill_dir.is_dir():
            raise SkillNotFound(f"skill '{name}' is not installed in scope '{scope_id}'")
        md = require_enabled_document(skill_dir, name, scope_id=scope_id)
        text = read_skill_text_strict(md, subject=f"skill '{name}'")
        check_edit_target(md, text, expected)
        content, changed = edited_skill_text(text, name, scope_id, **fields)
        snapshot = None
        if changed:
            snapshot = write_snapshot(library_store().data_dir, scope_id, name, text)
            try:
                atomic_write_text(md, content)
            except OSError as exc:
                raise StoreError(f"could not edit skill '{name}' safely: {exc}") from exc
        return {"name": name, "changed": changed, "scope": scope_id, **edit_receipt(expected, snapshot, content)}


def remove_skill(scope_id: str, name: str, *, purge: bool = False) -> dict:
    if scope_id == "global":
        return library_store().remove(name, purge=purge)
    scope = require_scope(scope_id)
    skill_dir = safe_scope_skill_path(scope, name)
    # The writers' lock, so a removal never lands inside a create or an edit. Not
    # scope_mutation_lock: that refuses a linked document, which may be removed.
    with skill_lock(skill_dir):
        if not skill_dir.is_dir():
            raise SkillNotFound(f"skill '{name}' is not installed in scope '{scope_id}'")
        return _discard_skill(scope, scope_id, name, skill_dir, purge)


def _discard_skill(scope: Scope, scope_id: str, name: str, skill_dir: Path, purge: bool) -> dict:
    try:
        if purge:
            shutil.rmtree(skill_dir)
            return {"name": name, "action": "purged", "scope": scope_id}
        target = new_scope_trash_path(scope, scope_id, name)
        move_to_recovery(scope, name, skill_dir, target, skill_dir)
    except OSError as exc:
        raise StoreError(f"could not remove skill '{name}' from scope '{scope_id}': {exc}") from exc
    return {"name": name, "action": "trashed", "scope": scope_id, "trash_path": str(target)}


MAX_SCOPE_TRASH_ROWS = 500

_TRASH_ORIGIN_SUFFIX = ".origin.json"
_MAX_TRASH_ORIGIN_BYTES = 4096


def _origin_sidecar(entry: Path) -> Path:
    return entry.with_name(entry.name + _TRASH_ORIGIN_SUFFIX)


def _origin_relative(scope: Scope, name: str, destination: Path) -> str:
    root = scope.base.resolve()
    try:
        relative = destination.relative_to(root)
    except ValueError:
        try:
            relative = destination.relative_to(scope.base)
        except ValueError as exc:
            raise StoreError("recovery destination is outside its scope") from exc
    parts = relative.parts
    if not parts or parts[-1] != name or any(part in ("", ".", "..") or "\\" in part for part in parts):
        raise StoreError("invalid original recovery destination")
    path_safety.contained_entry_under(root, *parts)
    return "/".join(parts)


def move_to_recovery(scope: Scope, name: str, source: Path, target: Path, destination: Path) -> None:
    relative = _origin_relative(scope, name, destination)
    record = {"version": 1, "scope": scope.id, "name": name,
              "trash_name": target.name, "relative": relative}
    encoded = json.dumps(record, ensure_ascii=True, sort_keys=True).encode("ascii")
    if len(encoded) > _MAX_TRASH_ORIGIN_BYTES:
        raise StoreError("original recovery destination is too long")
    sidecar = _origin_sidecar(target)
    fd = os.open(sidecar, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        move_trash_tree(source, target)
    except BaseException:
        sidecar.unlink(missing_ok=True)
        raise


_origin_object = unique_keys(lambda: ValueError("duplicate recovery metadata key"))


def _origin_parts(raw: bytes, scope_id: str, name: str, trash_name: str) -> list[str]:
    record = json.loads(raw.decode("utf-8"), object_pairs_hook=_origin_object)
    if not isinstance(record, dict) or type(record.get("version")) is not int or record["version"] != 1:
        raise ValueError("invalid version")
    if (record.get("scope"), record.get("name"), record.get("trash_name")) != (scope_id, name, trash_name):
        raise ValueError("recovery origin identity mismatch")
    relative = record.get("relative")
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError("invalid recovery path")
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts) or parts[-1] != name:
        raise ValueError("invalid recovery path")
    return parts


def _safe_origin_parents(root: Path, parts: list[str]) -> None:
    current = root
    for part in parts[:-1]:
        current = current / part
        info = current.lstat()
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise ValueError("unsafe recovery parent")


def _original_recovery_path(scope: Scope, scope_id: str, name: str, source: Path) -> Path | None:
    sidecar = _origin_sidecar(source)
    try:
        raw = read_regular_file(sidecar, _MAX_TRASH_ORIGIN_BYTES, follow_symlinks=False)
    except FileNotFoundError:
        return None  # Legacy trash entries did not carry an origin.
    except (OSError, ValueError) as exc:
        raise StoreError("cannot safely read recovery origin metadata") from exc
    try:
        parts = _origin_parts(raw, scope_id, name, source.name)
        root = scope.base.resolve()
        destination = path_safety.contained_entry_under(root, *parts)
        _safe_origin_parents(root, parts)
        return destination
    except (OSError, ValueError, UnicodeError, TypeError, RecursionError) as exc:
        raise StoreError("invalid or unsafe recovery origin metadata") from exc


def _recovery_destination(scope: Scope, scope_id: str, name: str, entry: dict) -> tuple[Path, Path | None]:
    source = _validated_scope_trash_entry(scope, scope_id, name, entry)
    original = _original_recovery_path(scope, scope_id, name, source)
    return (original if original is not None else safe_scope_skill_path(scope, name)), original


def _recheck_recovery_origin(scope: Scope, scope_id: str, name: str, source: Path, original: Path | None) -> None:
    if _original_recovery_path(scope, scope_id, name, source) != original:
        raise StoreError("recovery origin changed; refresh and retry")


def _retire_origin_metadata(source: Path, original: Path | None) -> None:
    if original is None:
        return
    try:
        _origin_sidecar(source).unlink()
    except OSError as exc:
        _diagnose("recovery succeeded but its origin metadata was retained", exc)


def _agent_scope(scope_id: str) -> Scope:
    """Resolve a non-global scope for trash work.

    ``global`` is refused: its trash is served by ``Store``.
    """
    if scope_id == "global":
        raise StoreError("the global library trash is not an agent trash folder")
    scope = require_scope(scope_id)
    return scope


def _checked_scope_trash_dir(scope: Scope) -> Path:
    # The scope root may be reached through a symlinked home: anchor trash below
    # its resolved parent, and refuse a linked trash root.
    try:
        parent = scope.base.parent.resolve()
        trash = parent / "trash"
        if trash.is_symlink():
            raise StoreError(
                f"the trash folder for scope '{scope.id}' must not be a symlink"
            )
        if trash.exists() and not trash.is_dir():
            raise StoreError(
                f"the trash path for scope '{scope.id}' is not a directory"
            )
        return trash
    except OSError as exc:
        raise StoreError(
            f"could not safely resolve the trash folder for scope '{scope.id}': {exc}"
        ) from exc


def _scope_trash_size(entry: Path) -> int:
    total = 0
    try:
        for path in entry.rglob("*"):
            try:
                if path.is_file() and not path.is_symlink():
                    total += path.stat().st_size
            except OSError:
                continue
    except OSError:
        return total
    return total


def _parse_scope_trash_entry(scope_id: str, entry: Path) -> dict | None:
    """The listing row for one trash directory, or ``None``; never follows a symlink."""
    match = parse_scope_trash_name(scope_id, entry.name)
    if match is None:
        return None
    try:
        if entry.is_symlink() or not entry.is_dir():
            return None
    except OSError:
        return None
    try:
        name = validate_skill_name(match.group("name"))
    except ValueError:
        return None

    try:
        trashed = datetime.strptime(
            match.group("stamp"), STAMP_FORMAT
        ).replace(tzinfo=timezone.utc)
        modified = iso(entry.stat().st_mtime)
    except (ValueError, OSError):
        return None
    return {
        "name": name,
        "scope": scope_id,
        "trash_path": str(entry),
        "trashed_at": iso(trashed),
        "modified": modified,
        "size_bytes": _scope_trash_size(entry),
        "_copy": int(match.group("copy") or 0),
    }


def scope_trash_list(scope_id: str) -> list[dict]:
    """List soft-deleted skills for one agent scope, newest first.

    The filename is an address for recovery, not proof of origin. Creates
    nothing; bounded to ``MAX_SCOPE_TRASH_ROWS``.
    """
    scope = _agent_scope(scope_id)
    trash = _checked_scope_trash_dir(scope)
    if not trash.is_dir():
        return []
    try:
        candidates = list(trash.iterdir())
    except OSError as exc:
        raise StoreError(
            f"could not read the trash folder for scope '{scope_id}': {exc}"
        ) from exc
    rows = [
        row
        for row in (_parse_scope_trash_entry(scope_id, entry) for entry in candidates)
        if row is not None
    ]
    rows.sort(key=lambda row: (row["trashed_at"], row["_copy"]), reverse=True)
    bounded = rows[:MAX_SCOPE_TRASH_ROWS]
    for row in bounded:
        row.pop("_copy", None)
    return bounded


def _select_trash_entry(
    candidates: list[dict], trash_path: str | None, scope_id: str, name: str
) -> dict:
    if trash_path is not None:
        if not isinstance(trash_path, str) or not trash_path.strip():
            raise StoreError("trash_path must be a non-empty string")
        wanted = os.path.realpath(trash_path)
        for entry in candidates:
            if os.path.realpath(entry["trash_path"]) == wanted:
                return entry
        raise StoreError(
            f"the requested trash_path is not a restorable entry for '{name}' in "
            f"scope '{scope_id}'; refresh the trash list and retry"
        )
    if not candidates:
        raise SkillNotFound(f"no trashed copy of '{name}' exists in scope '{scope_id}'")
    return candidates[0]


def _validated_scope_trash_entry(
    scope: Scope, scope_id: str, name: str, entry: dict
) -> Path:
    """Recheck the chosen trash child and its root immediately before restore."""
    trash = _checked_scope_trash_dir(scope)
    source = Path(entry["trash_path"])
    if source.parent != trash:
        raise StoreError(
            f"the trashed copy of '{name}' is outside the trash folder for "
            f"scope '{scope_id}'"
        )
    try:
        if trash.is_symlink() or not trash.is_dir():
            raise StoreError(
                f"the trash folder for scope '{scope_id}' changed; refresh and retry"
            )
        if source.is_symlink() or not source.is_dir():
            raise StoreError(
                f"the trashed copy of '{name}' changed; refresh and retry"
            )
        if source.resolve(strict=True) != source:
            raise StoreError(
                f"the trashed copy of '{name}' is no longer contained in the "
                f"trash folder for scope '{scope_id}'"
            )
        current = _parse_scope_trash_entry(scope_id, source)
        if current is None or current["name"] != name:
            raise StoreError(
                f"the trashed copy of '{name}' changed; refresh and retry"
            )
    except OSError as exc:
        raise StoreError(
            f"could not safely verify the trashed copy of '{name}' in "
            f"scope '{scope_id}': {exc}"
        ) from exc
    return source


def restore_trashed(scope_id: str, name: str, trash_path: str | None = None) -> dict:
    """Move one trashed agent-scope skill back where the agent reads it.

    The destination must be free (a symlink counts as occupied). Across volumes
    the tree is copied, verified, published, then retired; a failure leaves the
    trashed original untouched.
    """
    name = require_skill_name(name)
    scope = _agent_scope(scope_id)
    candidates = [row for row in scope_trash_list(scope_id) if row["name"] == name]
    entry = _select_trash_entry(candidates, trash_path, scope_id, name)
    skill_dir, original = _recovery_destination(scope, scope_id, name, entry)
    with scope_mutation_lock(skill_dir):
        if skill_dir.exists() or skill_dir.is_symlink():
            raise StoreError(
                f"skill '{name}' already exists in scope '{scope_id}'; remove it "
                "before restoring the trashed copy"
            )
        # Revalidate under the lock so a replaced root or entry cannot redirect
        # the rename into a symlinked external tree.
        source = _validated_scope_trash_entry(scope, scope_id, name, entry)
        _recheck_recovery_origin(scope, scope_id, name, source, original)
        try:
            move_trash_tree(source, skill_dir)
        except FileNotFoundError:
            # Another tool may edit this plain directory despite the lock.
            raise StoreError(
                f"the trashed copy of '{name}' changed concurrently in scope "
                f"'{scope_id}'; retry the restore"
            ) from None
        except OSError as exc:
            raise StoreError(
                f"could not restore '{name}' in scope '{scope_id}': {exc}"
            ) from exc
        _retire_origin_metadata(source, original)
    return {"name": name, "scope": scope_id, "action": "restored", "path": str(skill_dir)}


def toggle_skill(scope_id: str, name: str, *, enable: bool, folder: str | None = None) -> dict:
    if scope_id == "global":
        store = library_store()
        return store.enable(name) if enable else store.disable(name)
    scope = require_scope(scope_id)
    skill_dir = _writable_dir(scope, name, folder)
    with scope_mutation_lock(skill_dir):
        toggle_document(skill_dir, name, enable=enable, scope_id=scope_id)
    return {"name": name, "disabled": not enable, "scope": scope_id}


def _snapshot_sync_target(dest: Path, data_dir: Path, scope_id: str, name: str, force: bool) -> bool:
    """Snapshot existing destination bytes; return False if force is required."""
    if not dest.exists():
        return True
    if not force:
        return False
    try:
        document = document_path(dest)
        content = document.read_bytes() if document is not None else b""
        write_snapshot_bytes(data_dir, scope_id, name, content)
    except OSError as exc:
        raise StoreError(f"could not snapshot skill '{name}' in scope '{scope_id}' safely") from exc
    return True


def _publish_sync_stage(stage: Path, dest: Path, backup: Path, name: str, force: bool) -> None:
    if force:
        if dest.exists():
            shutil.move(str(dest), str(backup))
        shutil.move(str(stage), str(dest))
    else:
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(f"destination for '{name}' already exists")
        stage.rename(dest)


def _rollback_sync_stage(stage: Path, dest: Path, backup: Path, force: bool) -> None:
    if force:
        if dest.exists() and backup.exists():
            shutil.rmtree(dest, ignore_errors=True)
        if backup.exists() and not dest.exists():
            shutil.move(str(backup), str(dest))
    shutil.rmtree(stage, ignore_errors=True)


def _default_sync_scopes() -> list[str]:
    """Every writable agent folder, and any that cannot be opened so it is reported, not dropped."""
    ids = [d["id"] for d in list_scopes() if d["id"] != "global" and d["availability"] == "writable"]
    unopened = [s.id for s in known_scopes()
                if s.id != "global" and s.id not in ids and root_discovery.cannot_open(s.base)]
    return ids + unopened + _unopened_project_scopes()


def _refuse_root(scope: Scope, asked: bool, skipped: list[dict], failures: list[tuple[str, str]]) -> bool:
    """Record why a target folder cannot take a copy.

    A folder the caller named that cannot even be reached (a locked parent, a
    loop) also counts as a failure; a locked folder itself is only skipped.
    """
    # ``writable`` is always declared True; availability is what the filesystem
    # allows (SCOPE-8). A writable folder stays writable even if it cannot be listed.
    state = root_discovery.availability(scope)
    if state != "writable" and root_discovery.cannot_open(scope.base):
        reason = "the folder could not be opened"
        if asked and state == "missing":
            failures.append((scope.id, reason))
    elif state == "read-only":
        reason = "read-only root (cannot be written)"
    else:
        return False
    skipped.append({"scope": scope.id, "reason": reason})
    return True


def _install_sync_copy(scope: Scope, name: str, src_dir: Path, dest: Path, force: bool) -> str | None:
    """Stage and publish one copy; return why it failed, or ``None``."""
    stage = scope.base / f".{name}{STAGE_MARKER}"
    backup = scope.base / f".{name}{BACKUP_MARKER}"
    try:
        if stage.exists():
            shutil.rmtree(stage)
        if backup.exists() or backup.is_symlink():
            raise StoreError(f"a previous sync backup for '{name}' in scope '{scope.id}' needs manual review")
        copy_skill_tree(src_dir, stage)
        _publish_sync_stage(stage, dest, backup, name, force)
    except StoreError as exc:
        # Policy refusals happen before replacement.
        return str(exc)
    except OSError as exc:
        _rollback_sync_stage(stage, dest, backup, force)
        return getattr(exc, "strerror", None) or str(exc) or "copy failed"
    return None


def sync_skill(
    name: str,
    from_scope: str,
    to_scopes: list[str] | None = None,
    *,
    force: bool = False,
) -> dict:
    """Copy skill `name` from `from_scope` to each scope in `to_scopes`.

    Default from global: every other writable existing scope. Returns
    {synced:[scope_id], skipped:[{scope,reason}]}. SCOPE-8: targets are
    independent; raises StoreError only when none succeeded.
    """
    name = require_skill_name(name)
    src = get_skill(from_scope, name)
    src_dir = Path(src["path"])
    if not src_dir.is_dir():
        raise SkillNotFound(f"source skill '{name}' has no directory in scope '{from_scope}'")
    # SCOPE-14: a source holding both documents would install that mixed state in
    # every target. Refuse before touching any (STORE-3).
    reject_conflicting_documents(src_dir, name, scope_id=from_scope)

    asked = to_scopes is not None
    if to_scopes is None:
        if from_scope != "global":
            raise StoreError("to_scopes is required when from_scope is not global")
        to_scopes = _default_sync_scopes()

    synced: list[str] = []
    skipped: list[dict] = []
    recovery: dict[str, dict[str, str]] = {}
    failures: list[tuple[str, str]] = []
    refused: list[StoreError] = []
    snapshot_data_dir = library_store().data_dir
    target_roots: set[Path] = set()
    for sid in to_scopes:
        if sid == from_scope:
            skipped.append({"scope": sid, "reason": "same as source"})
            continue
        scope = scope_by_id(sid)
        if scope is None:
            skipped.append({"scope": sid, "reason": _unknown_skip_reason(sid)})
            continue
        root_key = root_discovery.resolved_root(scope)
        if root_key in target_roots:
            skipped.append({"scope": sid, "reason": "same physical root as another target"})
            continue
        target_roots.add(root_key)
        if _refuse_root(scope, asked, skipped, failures):
            continue
        try:
            dest = safe_scope_skill_path(scope, name)
            if dest.resolve() == src_dir.resolve():
                skipped.append({"scope": sid, "reason": "same physical skill as source"})
                continue
            with scope_mutation_lock(dest):
                reject_conflicting_documents(dest, name, scope_id=sid)
                if not _snapshot_sync_target(dest, snapshot_data_dir, sid, name, force):
                    skipped.append({"scope": sid, "reason": "already exists (use force)"})
                    continue
                reason = _install_sync_copy(scope, name, src_dir, dest, force)
                if reason is not None:
                    failures.append((sid, reason))
                    skipped.append({"scope": sid, "reason": f"failed: {reason}"})
                    continue
                if force:
                    backup = scope.base / f".{name}{BACKUP_MARKER}"
                    disposition, path = _retire_sync_backup(scope, sid, name, backup, dest)
                    if disposition:
                        recovery.setdefault(disposition, {})[sid] = path
                synced.append(sid)
        except StoreError as exc:
            # A damaged, busy or unsafe target was not changed and must not
            # hide the copies already written or stop the ones after it.
            refused.append(exc)
            skipped.append({"scope": sid, "reason": f"failed: {exc}"})
    if refused and not synced:
        raise refused[0]
    if failures and not synced:
        failed_scope, reason = failures[0]
        raise StoreError(f"sync to '{failed_scope}' failed: {reason}")
    if "global" in synced:
        # The raw writes above bypass the index.
        library_store().resync()
    return {"name": name, "from_scope": from_scope, "synced": synced, "skipped": skipped, **recovery}


_MAX_SYNC_COMPANION_ENTRIES = 256
_MAX_SYNC_COMPANION_BYTES = 16 * 1024 * 1024


def _companion_entries(root: Path) -> dict[str, object]:
    def refuse_read_error(error):
        raise error

    entries: dict[str, object] = {}
    remaining = _MAX_SYNC_COMPANION_BYTES
    for dirpath, dirnames, filenames in os.walk(root, onerror=refuse_read_error, followlinks=False):
        current = Path(dirpath)
        for name in dirnames + filenames:
            path = current / name
            relative = path.relative_to(root).as_posix()
            if relative in DOCUMENT_NAMES:
                continue
            if len(entries) >= _MAX_SYNC_COMPANION_ENTRIES:
                raise ValueError("too many companion entries to compare")
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                entries[relative] = ("link", os.readlink(path))
            elif stat.S_ISDIR(mode):
                entries[relative] = ("dir", stat.S_IMODE(mode))
            elif stat.S_ISREG(mode):
                contents = read_regular_file(path, remaining, follow_symlinks=False)
                remaining -= len(contents)
                entries[relative] = ("file", stat.S_IMODE(mode), hashlib.sha256(contents).digest())
            else:
                raise ValueError("cannot confirm a special-file companion survived")
    return entries


def _companions_survive(replaced_tree: Path, installed: Path) -> bool:
    """True only when the installed tree still contains every old companion."""
    try:
        original = _companion_entries(replaced_tree)
        if not original:
            return True
        live = _companion_entries(installed)
        return all(live.get(key) == value for key, value in original.items())
    except (OSError, ValueError):
        return False


def new_scope_trash_path(scope: Scope, scope_id: str, name: str) -> Path:
    if scope_id == "global":
        trash = library_store().trash_dir
        trash.mkdir(parents=True, exist_ok=True)
        return path_safety.new_trash_path(trash, name)
    trash = _checked_scope_trash_dir(scope)
    trash.mkdir(parents=True, exist_ok=True)
    return path_safety.new_trash_path(trash, scope_trash_base(scope_id, name))


def _retire_sync_backup(scope: Scope, scope_id: str, name: str, backup: Path, installed: Path) -> tuple[str, str]:
    """Delete the replaced tree, or move it to trash if the sync dropped or changed files.

    The text snapshot covers only the skill document.
    """
    if not (backup.exists() or backup.is_symlink()):
        return "", ""
    try:
        if backup.is_symlink():
            backup.unlink()
            return "", ""
        if _companions_survive(backup, installed):
            shutil.rmtree(backup)
            return "", ""
        target = new_scope_trash_path(scope, scope_id, name)
        if scope_id == "global":
            move_trash_tree(backup, target)
        else:
            move_to_recovery(scope, name, backup, target, installed)
        return "replaced_to_trash", str(target)
    except (OSError, ValueError, StoreError) as exc:
        _diagnose("sync completed but the replaced copy was kept for manual review", exc)
        return "retained_backup", str(backup)


def list_snapshots_for(scope_id: str, name: str) -> list[str]:
    if scope_id == "global":
        return list_snapshots(library_store().data_dir, "global", name)
    require_scope(scope_id)
    return list_snapshots(library_store().data_dir, scope_id, name)


def restore_snapshot(scope_id: str, name: str, snapshot: str, *, expected: tuple[str, str] | None = None) -> dict:
    if scope_id == "global":
        return library_store().restore(name, snapshot=snapshot, expected=expected)
    scope = require_scope(scope_id)
    content = read_snapshot(library_store().data_dir, scope_id, name, snapshot)
    skill_dir = safe_scope_skill_path(scope, name)
    with scope_mutation_lock(skill_dir):
        md = require_enabled_document(skill_dir, name, scope_id=scope_id)
        begin_document_restore(
            md, library_store().data_dir, scope_id, name,
            subject=f"skill '{name}' in scope '{scope_id}'", expected=expected,
        )
        try:
            atomic_write_text(md, content)
        except OSError as exc:
            raise StoreError(f"could not restore skill '{name}' safely: {exc}") from exc
    return {"name": name, "snapshot": snapshot, "scope": scope_id}


def _global_search_pool(store: Store, resolved_root: Path) -> tuple[list[dict], bool]:
    """Active on-disk index rows with bodies attached, before live observation.

    One query, like ``Store._search_uncached``: bodies and metadata stay
    index-sourced so CLI and web search agree with ``Store.search()``, while
    added/deleted documents follow the on-disk name set.
    """
    on_disk = store._skill_names_on_disk()
    rows = store._index_rows(
        "SELECT name, status, description, category, license, version, disabled, "
        "added_at, updated_at, body FROM skills WHERE status = 'active' ORDER BY name"
    )
    records = [row for row in rows if row["name"] in on_disk]
    # With the root, entries cached for this library do not count against
    # the bound, as in Store.list() and loader.scan_dir.
    return records, document_reuse_worthwhile(len(records), resolved_root)


def _rank_search_pool(pool: list[dict], term: str) -> list[tuple[dict, int]]:
    ranked = rank_results(pool, term) if term else [(record, 0) for record in pool]
    ranked.sort(key=lambda pair: (-pair[1], pair[0]["name"].lower()))
    return ranked


def _observe_global_search(
    record: dict, store: Store, resolved_root: Path, *, reuse: bool
) -> None:
    """Finish one matched global row like ``Store.list()`` plus search fields."""
    record.pop("body", None)
    store._observe_index_row(record, resolved_root, reuse=reuse)
    record.update(GLOBAL_SCOPE_FIELDS)


def _search_scope_ids() -> list[str]:
    library_store()._check_store_layout()
    return _merged_scope_ids()


def _global_search_ranked(store: Store, term: str) -> list[tuple[dict, int]]:
    resolved_root = store.skills_dir.expanduser().resolve()
    pool, reuse = _global_search_pool(store, resolved_root)
    ranked = _rank_search_pool(pool, term)
    for record, _score in ranked:
        _observe_global_search(record, store, resolved_root, reuse=reuse)
    return ranked


def _merged_search_ranked(store: Store, term: str) -> list[tuple[dict, int]]:
    scope_ids = _search_scope_ids()
    resolved_root = store.skills_dir.expanduser().resolve()
    pool: list[dict] = []
    global_ids: set[int] = set()
    reuse = False
    for sid in scope_ids:
        if sid == "global":
            global_pool, reuse = _global_search_pool(store, resolved_root)
            global_ids.update(id(record) for record in global_pool)
            pool.extend(global_pool)
        else:
            pool.extend(scan_scope(sid))
    ranked = _rank_search_pool(pool, term)
    for record, _score in ranked:
        if id(record) in global_ids:
            _observe_global_search(record, store, resolved_root, reuse=reuse)
    return ranked


def search_all(
    term: str, scope_id: str | None = None, *, store: Store | None = None
) -> list[dict]:
    selected_store = store or library_store()
    key = (
        "search-all",
        str(Path(selected_store.data_dir).resolve()),
        term,
        scope_id or "all",
    )
    return coalesced_read(
        _SCOPE_READ_FLIGHTS,
        _SCOPE_READ_FLIGHTS_LOCK,
        key,
        lambda: [row for row, _score in search_ranked(term, scope_id, store=selected_store)],
    )


def search_ranked(
    term: str, scope_id: str | None = None, *, store: Store | None = None
) -> list[tuple[dict, int]]:
    """``(row, score)`` pairs, best first; ``scope_id`` None or 'all' means all scopes."""
    if len(term) > MAX_SEARCH_LENGTH:
        raise StoreError("search query too long")
    selected_store = store or library_store()
    if scope_id == "global":
        return _global_search_ranked(selected_store, term)
    if scope_id in (None, "all"):
        return _merged_search_ranked(selected_store, term)
    return _rank_search_pool(scan_scope(scope_id), term)
