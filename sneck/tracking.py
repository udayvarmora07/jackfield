"""What the web app tracks: agents, project folders and tool groups (B1).

``<data>/tracking.json`` only changes what the web UI shows, never a skill on
disk. Only the web app binds an :class:`Overlay`; the CLI sees every scope.
Paths are stored home-relative. A missing or broken file means track everything
found; a broken one is copied aside before the first new save.
"""

from __future__ import annotations

import copy
import json
import os
import re
import stat
from collections.abc import Iterable
from pathlib import Path

from . import effective, paths, scopes
from .agents import formerly
from .atomic_io import atomic_write_text, mutation_lock
from .clock import stamp
from .context import active_store, bound_scope_overlay
from .documents import DOCUMENT_NAMES
from .errors import StoreError
from .file_reads import FileTooLarge, NotRegularFile, SymlinkNotAllowed, read_regular_file
from .observations import GLOBAL_LABEL
from .root_discovery import ProjectScope, home_label, project_scope_specs, unique_physical_scopes

FILE_NAME = "tracking.json"
VERSION = 1
TOOL_GROUPS = ("add-skills", "check-setup", "ai-assist")
SHARED_ID = "agents"
SHARED_LABEL = "Shared folder"
#: Built-in agents added after this file format. Someone may already track the
#: same folder as a custom agent, which then keeps its column, Trash and snapshots.
LATER_AGENTS = frozenset({"antigravity"})
MAX_FILE_BYTES = 256 * 1024
MAX_CUSTOM_AGENTS = 50
MAX_PROJECT_FOLDERS = 100
MAX_PATH_CHARS = 1024
MAX_NAME_CHARS = 40
ONLY_HERE_NAMES = 50
_COUNT_DIR_LIMIT = 20_000
_CUSTOM_ID_RE = re.compile(r"^custom-[a-z0-9](?:[a-z0-9-]{0,62})$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class TrackingConflict(StoreError):
    """The settings changed in another window since the client read them."""

    status = 409


def _home() -> Path:
    return paths.home_dir()


def _real(path: Path) -> Path:
    try:
        return Path(os.path.realpath(path))
    except (OSError, ValueError):
        return Path(os.path.abspath(path))


def _inside_home(path: Path) -> bool:
    home = _real(_home())
    real = _real(path)
    return real == home or home in real.parents


def display_path(path: Path) -> str:
    return home_label(os.path.abspath(path), os.path.abspath(_home()))


def expand_path(value: str) -> Path:
    text = value.strip()
    if text == "~" or text.startswith("~/") or text.startswith("~\\"):
        return Path(os.path.abspath(_home() / text[2:])) if len(text) > 1 else Path(os.path.abspath(_home()))
    return Path(os.path.abspath(Path(text)))




def _built_in_scopes(customs: Iterable[dict]) -> list[scopes.Scope]:
    """Without a later agent whose folder one of *customs* already tracks."""
    folders = {_real(expand_path(custom["folder"])) for custom in customs}
    return [s for s in scopes.builtin_agent_scopes() if s.id not in LATER_AGENTS or _real(s.base) not in folders]


def known_agents(customs: Iterable[dict] = ()) -> list[scopes.Scope]:
    return [s for s in _built_in_scopes(customs) if s.kind == "agent" and s.id != SHARED_ID]


def _scope_labels() -> dict[str, str]:
    labels = {s.id: s.label for s in scopes.builtin_agent_scopes()}
    labels[SHARED_ID] = SHARED_LABEL
    return labels


def _reads(agent_id: str) -> list[str]:
    spec = effective.CONSUMERS.get(agent_id) or {}
    found: list[str] = []
    for tier in spec.get("tiers", ()):
        for root in tier.get("roots", ()):
            sid = root.get("scope")
            if sid and sid not in found:
                found.append(sid)
    if agent_id in found:
        found.remove(agent_id)
    return [agent_id] + found


def reads_shared(agent_id: str) -> bool:
    return SHARED_ID in _reads(agent_id)




def settings_path(data_dir: Path) -> Path:
    return Path(data_dir) / FILE_NAME


def _startup_project() -> Path | None:
    """A candidate that *is* a built-in root (starting in the home folder) doesn't count."""
    cwd = scopes.working_directory()
    built_in = {_real(s.base) for s in scopes.builtin_agent_scopes()}
    for spec in project_scope_specs():
        try:
            candidate = cwd / spec.rel
            if candidate.is_dir() and _real(candidate) not in built_in:
                return cwd
        except OSError:
            continue
    return None


def default_document() -> dict:
    start = _startup_project()
    folder = display_path(start) if start is not None else None
    return {
        "version": VERSION,
        "revision": 0,
        "agents": {"chosen": False, "tracked": [], "seen": [], "count_projects": {}},
        "custom_agents": [],
        "projects": {"folders": [folder] if folder else [], "showing": folder},
        "tool_groups": {group: True for group in TOOL_GROUPS},
    }


def _need(condition: object, message: str) -> None:
    if not condition:
        raise StoreError(message)


def _string_list(value, label: str, limit: int) -> list[str]:
    _need(isinstance(value, list), f"{label} must be a list")
    _need(len(value) <= limit, f"{label} holds too many entries")
    out: list[str] = []
    for item in value:
        _need(isinstance(item, str) and item.strip() and len(item) <= MAX_PATH_CHARS,
              f"{label} entries must be non-empty text")
        text = item.strip()
        if text not in out:
            out.append(text)
    return out


def _normalize_custom(raw) -> dict:
    _need(isinstance(raw, dict), "each custom agent must be an object")
    sid = raw.get("id")
    _need(isinstance(sid, str) and bool(_CUSTOM_ID_RE.match(sid)),
          "a custom agent id must look like custom-name")
    name = raw.get("name")
    _need(isinstance(name, str), "a custom agent needs a name")
    name = " ".join(name.split())
    _need(1 <= len(name) <= MAX_NAME_CHARS, f"Use 1 to {MAX_NAME_CHARS} characters for the name.")
    _need(not _CONTROL_RE.search(name), "The name can't hold control characters.")
    folder = raw.get("folder")
    _need(isinstance(folder, str) and folder.strip() and len(folder) <= MAX_PATH_CHARS,
          "a custom agent needs a folder")
    _need(not _CONTROL_RE.search(folder), "The folder can't hold control characters.")
    project_folder = raw.get("project_folder")
    if project_folder in (None, ""):
        project_folder = None
    else:
        _need(isinstance(project_folder, str) and len(project_folder) <= MAX_PATH_CHARS,
              "the folder inside projects must be text")
        project_folder = project_folder.strip().replace("\\", "/").strip("/")
        parts = [part for part in project_folder.split("/") if part not in ("", ".")]
        _need(bool(parts) and ".." not in parts and not project_folder.startswith("~")
              and not os.path.isabs(project_folder) and not _CONTROL_RE.search(project_folder),
              "The folder inside projects must be a relative path such as .kilo/skills.")
        project_folder = "/".join(parts)
    return {"id": sid, "name": name, "folder": display_path(expand_path(folder)),
            "project_folder": project_folder}


def normalize(raw, *, strict: bool) -> dict:
    """Return a clean document, or raise ``StoreError`` with a plain reason.

    ``strict`` (a save) refuses unknown ids; a read drops them.
    """
    _need(isinstance(raw, dict), "the settings must be a JSON object")
    _need(raw.get("version", VERSION) == VERSION, "the settings were written by another version")
    revision = raw.get("revision", 0)
    _need(isinstance(revision, int) and not isinstance(revision, bool) and revision >= 0,
          "revision must be a whole number")
    agents = raw.get("agents", {})
    _need(isinstance(agents, dict), "agents must be an object")
    chosen = agents.get("chosen", False)
    _need(isinstance(chosen, bool), "agents.chosen must be true or false")
    customs_raw = raw.get("custom_agents", [])
    _need(isinstance(customs_raw, list) and len(customs_raw) <= MAX_CUSTOM_AGENTS,
          "custom_agents must be a list")
    customs = [_normalize_custom(item) for item in customs_raw]
    ids = [c["id"] for c in customs]
    _need(len(set(ids)) == len(ids), "two custom agents share an id")
    valid = {a.id for a in known_agents()} | set(ids)

    def ids_in(value, label):
        items = _string_list(value, label, MAX_CUSTOM_AGENTS + 20)
        unknown = [item for item in items if item not in valid]
        if strict and unknown:
            raise StoreError(f"{label} names an agent the app doesn't know: {unknown[0]}")
        return [item for item in items if item in valid]

    tracked = ids_in(agents.get("tracked", []), "agents.tracked")
    seen = _string_list(agents.get("seen", []), "agents.seen", MAX_CUSTOM_AGENTS + 20)
    seen = [item for item in seen if item in valid]
    counts_raw = agents.get("count_projects", {})
    _need(isinstance(counts_raw, dict), "agents.count_projects must be an object")
    counts: dict[str, bool] = {}
    for key, value in counts_raw.items():
        _need(isinstance(value, bool), "agents.count_projects values must be true or false")
        if key in valid:
            counts[key] = value
        elif strict:
            raise StoreError(f"agents.count_projects names an agent the app doesn't know: {key}")
    projects = raw.get("projects", {})
    _need(isinstance(projects, dict), "projects must be an object")
    folders = [display_path(expand_path(item)) for item in
               _string_list(projects.get("folders", []), "projects.folders", MAX_PROJECT_FOLDERS)]
    folders = list(dict.fromkeys(folders))
    showing = projects.get("showing")
    if showing is not None:
        _need(isinstance(showing, str) and showing.strip(), "projects.showing must be a folder or null")
        showing = display_path(expand_path(showing))
        if showing not in folders:
            _need(not strict, "The folder shown in the table must be in the list of project folders.")
            showing = None
    groups_raw = raw.get("tool_groups", {})
    _need(isinstance(groups_raw, dict), "tool_groups must be an object")
    groups = {}
    for group in TOOL_GROUPS:
        value = groups_raw.get(group, True)
        _need(isinstance(value, bool), f"tool_groups.{group} must be true or false")
        groups[group] = value
    if strict:
        extra = set(groups_raw) - set(TOOL_GROUPS)
        _need(not extra, f"tool_groups names a group the app doesn't know: {sorted(extra)[0] if extra else ''}")
    return {
        "version": VERSION,
        "revision": revision,
        "agents": {"chosen": chosen, "tracked": tracked, "seen": seen, "count_projects": counts},
        "custom_agents": customs,
        "projects": {"folders": folders, "showing": showing},
        "tool_groups": groups,
    }


def load(data_dir: Path) -> tuple[dict, str, str | None]:
    """``(document, state, reason)``; state is ok, default or broken."""
    path = settings_path(data_dir)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return default_document(), "default", None
    except OSError as exc:
        return default_document(), "broken", f"It couldn't be opened ({exc.strerror or exc})."
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return default_document(), "broken", "It isn't a regular file."
    if info.st_size > MAX_FILE_BYTES:
        return default_document(), "broken", "It is larger than a settings file can be."
    try:
        raw = read_regular_file(path, MAX_FILE_BYTES, follow_symlinks=False).decode("utf-8")
    except FileTooLarge:
        return default_document(), "broken", "It is larger than a settings file can be."
    except (NotRegularFile, SymlinkNotAllowed):
        return default_document(), "broken", "It isn't a regular file."
    except (OSError, UnicodeError) as exc:
        return default_document(), "broken", f"It couldn't be read ({getattr(exc, 'strerror', None) or exc})."
    try:
        parsed = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        return default_document(), "broken", f"It isn't valid JSON (line {getattr(exc, 'lineno', '?')})."
    try:
        return normalize(parsed, strict=False), "ok", None
    except StoreError as exc:
        return default_document(), "broken", str(exc)




def custom_folder_safe(folder: Path) -> bool:
    if not _inside_home(folder):
        return False
    real = _real(folder)
    if real == _real(_home()):
        return False
    if any(_real(s.base) == real for s in scopes.builtin_agent_scopes() if s.id not in LATER_AGENTS):
        return False
    store = active_store()
    return store is None or _real(Path(store.skills_dir)) != real


class TrackingView:

    def __init__(self, document: dict, state: str):
        self.document = document
        self.state = state
        agents = document["agents"]
        customs = document["custom_agents"] if state == "ok" else []
        self.agents = known_agents(customs)
        known = [a.id for a in self.agents]
        self.customs = customs
        custom_ids = [c["id"] for c in customs]
        if state != "ok" or not agents["chosen"]:
            self.tracked = set(known) | set(custom_ids)
        else:
            self.tracked = set(agents["tracked"]).intersection(known + custom_ids)
        self.count = dict(agents["count_projects"]) if state == "ok" else {}
        self.shared = any(reads_shared(a) for a in known if a in self.tracked)
        showing = document["projects"]["showing"] if state == "ok" else None
        if state != "ok":
            start = _startup_project()
            showing = display_path(start) if start is not None else None
        self.showing = showing
        self._labels = _scope_labels()

    def shows(self, scope_id: str) -> bool:
        if scope_id == SHARED_ID:
            return self.shared
        return scope_id in self.tracked

    def custom_scopes(self) -> list[tuple[str, str, Path]]:
        """A hand-edited file never gets a write target outside home or on a built-in root or the library."""
        return [(c["id"], c["name"], expand_path(c["folder"])) for c in self.customs
                if c["id"] in self.tracked and custom_folder_safe(expand_path(c["folder"]))]

    def custom_project_specs(self) -> list[ProjectScope]:
        return _project_specs([c for c in self.customs if c["id"] in self.tracked])

    def project(self) -> Path | None:
        if not self.showing:
            return None
        folder = expand_path(self.showing)
        if _inside_home(folder) or _real(folder) == _real(scopes.working_directory()):
            return folder
        return None

    def counts_project(self, consumer: str | None) -> bool:
        if consumer is None:
            return True
        if consumer == "shared-agent-skills":
            return any(self.count.get(a, True) for a in self.tracked if reads_shared(a))
        return consumer in self.tracked and self.count.get(consumer, True)

    def untracked_message(self, scope_id: str) -> str | None:
        label = self._labels.get(scope_id)
        if label is None:
            custom = next((c for c in self.document["custom_agents"] if c["id"] == scope_id), None)
            label = custom["name"] if custom else None
        if label is None:
            return None
        if scope_id == SHARED_ID:
            return "The Shared folder isn't shown: none of the tracked agents read it."
        return f"{label} isn't tracked. Track it in What to track to see or change its skills."


class Overlay:

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self._cache: tuple | None = None

    def _signature(self):
        try:
            info = settings_path(self.data_dir).lstat()
        except OSError:
            info = None
        key = (info.st_mtime_ns, info.st_size, info.st_ino) if info else None
        return key, str(scopes.working_directory()), str(_home())

    def view(self) -> TrackingView:
        signature = self._signature()
        cached = self._cache
        if cached is not None and cached[0] == signature:
            return cached[1]
        document, state, _reason = load(self.data_dir)
        view = TrackingView(document, state)
        self._cache = (signature, view)
        return view




def _has_document(directory: Path | str) -> bool:
    base = os.fspath(directory)
    for name in DOCUMENT_NAMES:
        try:
            if os.path.isfile(os.path.join(base, name)):
                return True
        except OSError:
            continue
    return False


def count_skill_folders(root: Path, *, recursive: bool) -> tuple[str, list[str] | None]:
    """No file is opened. Status is ok, missing, not-a-folder or unreadable (names None)."""
    try:
        info = root.stat()
    except FileNotFoundError:
        return "missing", None
    except OSError:
        return "unreadable", None
    if not stat.S_ISDIR(info.st_mode):
        return "not-a-folder", None
    if not os.access(root, os.R_OK | os.X_OK):
        return "unreadable", None
    names: list[str] = []
    if not recursive:
        try:
            with os.scandir(root) as entries:
                for dirent in entries:
                    try:
                        if dirent.is_dir() and _has_document(dirent.path):
                            names.append(dirent.name)
                    except OSError:
                        continue
        except OSError:
            return "unreadable", None
        names.sort(key=os.path.normcase)
        return "ok", names
    visited = 0
    for current, dirs, _files in os.walk(root, followlinks=False):
        here = Path(current)
        visited += 1
        if visited > _COUNT_DIR_LIMIT:
            break
        if here != root and _has_document(here):
            names.append(here.name)
            dirs[:] = []
            continue
        kept = []
        for entry in sorted(dirs):
            child = here / entry
            if child.is_symlink():
                if child.is_dir() and _has_document(child):
                    names.append(entry)
            else:
                kept.append(entry)
        dirs[:] = kept
    return "ok", names


def _scope_names(scope: scopes.Scope) -> tuple[str, list[str] | None, bool]:
    try:
        if not scope.base.is_dir():
            status, names = count_skill_folders(scope.base, recursive=scope.recursive)
            return status, names, status != "unreadable"
        if not os.access(scope.base, os.R_OK | os.X_OK):
            return "unreadable", None, False
        problems: list[dict] = []
        rows = scopes.scan_agent_root(scope, link_roots=scopes.peer_link_roots(scope), collector=problems)
    except OSError:
        return "unreadable", None, False
    return "ok", [str(row.get("name")) for row in rows], not problems




def _folders_read(agent_id: str, tracked: set[str], shared_shown: bool) -> list[dict]:
    labels = _scope_labels()
    by_id = {s.id: s for s in scopes.builtin_agent_scopes()}
    out = []
    for sid in _reads(agent_id):
        scope = by_id.get(sid)
        if scope is None:
            continue
        shown = shared_shown if sid == SHARED_ID else sid in tracked
        out.append({"id": sid, "name": labels.get(sid, sid), "path": display_path(scope.base),
                    "own": sid == agent_id, "tracked": shown})
    return out


def _project_report(folder: str, showing: str | None, custom_specs: list) -> dict:
    path = expand_path(folder)
    status, _ = count_skill_folders(path, recursive=False)
    found: list[str] = []
    total = 0
    if status == "ok":
        for _label, rel, recursive, _consumer in list(project_scope_specs()) + custom_specs:
            sub_status, names = count_skill_folders(path / rel, recursive=recursive)
            if sub_status == "ok":
                found.append(rel)
                total += len(names or [])
    return {"path": folder, "showing": folder == showing, "status": status,
            "skill_folders": found, "skill_count": total if status == "ok" else None}


class _FolderNames:

    def __init__(self, view: TrackingView, library: Path):
        self._found: dict[str, tuple[str, list[str] | None]] = {}
        self._complete = True
        for scope in _view_scopes(view):
            status, names, complete = _scope_names(scope)
            self._found[scope.id] = status, names
            self._complete &= complete
        status, names = count_skill_folders(library, recursive=False)
        self._complete &= status != "unreadable"
        self._library = names or []

    def count(self, scope_id: str, base: Path, *, recursive: bool) -> tuple[str, list[str] | None]:
        return self._found.get(scope_id) or count_skill_folders(base, recursive=recursive)

    def only_here(self, scope_id: str) -> dict | None:
        """Skills no other shown folder has, or ``None`` when a folder could not be read."""
        _status, mine = self._found.get(scope_id, ("", None))
        if mine is None or not self._complete:
            return None
        elsewhere = {name for other, (_status, names) in self._found.items() if other != scope_id
                     for name in names or ()}.union(self._library)
        lonely = sorted(set(mine) - elsewhere, key=str.lower)
        return {"count": len(lonely), "names": lonely[:ONLY_HERE_NAMES]}


def _folder_facts(status: str, names: list[str] | None, folder: str) -> dict:
    return {"found": status == "ok", "folder": folder, "folder_status": status,
            "skill_count": len(names) if names is not None else None}


def _known_agent_row(agent: scopes.Scope, view: TrackingView, folders: _FolderNames) -> dict:
    tracked = agent.id in view.tracked
    status, names = folders.count(agent.id, agent.base, recursive=agent.recursive)
    reads = _folders_read(agent.id, view.tracked, view.shared)
    return {
        "id": agent.id, "name": agent.label, "formerly": formerly(agent.id), "kind": "known", "tracked": tracked,
        **_folder_facts(status, names, display_path(agent.base)),
        "only_here": folders.only_here(agent.id) if tracked else None,
        "folders_read": reads,
        "also_reads": [r for r in reads if not r["own"] and r["id"] != SHARED_ID],
        "reads_shared": reads_shared(agent.id),
        "count_projects": view.count.get(agent.id, True),
        "has_project_folder": any(spec.consumer == agent.id for spec in project_scope_specs()),
        "project_folder": None,
    }


def _custom_agent_row(custom: dict, view: TrackingView, folders: _FolderNames) -> dict:
    tracked = custom["id"] in view.tracked
    base = expand_path(custom["folder"])
    status, names = (folders.count(custom["id"], base, recursive=False) if custom_folder_safe(base)
                     else ("outside-home", None))
    return {
        "id": custom["id"], "name": custom["name"], "kind": "custom", "tracked": tracked,
        **_folder_facts(status, names, custom["folder"]),
        "only_here": folders.only_here(custom["id"]) if tracked and status == "ok" else None,
        "folders_read": [{"id": custom["id"], "name": custom["name"], "path": custom["folder"],
                          "own": True, "tracked": tracked}],
        "also_reads": [], "reads_shared": False,
        "count_projects": view.count.get(custom["id"], True),
        "has_project_folder": bool(custom.get("project_folder")),
        "project_folder": custom.get("project_folder"),
    }


def _shared_row(view: TrackingView, folders: _FolderNames) -> dict:
    base = next(s.base for s in scopes.builtin_agent_scopes() if s.id == SHARED_ID)
    status, names = folders.count(SHARED_ID, base, recursive=True)
    return {
        "id": SHARED_ID, "name": SHARED_LABEL, "shown": view.shared,
        "read_by": [a.id for a in view.agents if a.id in view.tracked and reads_shared(a.id)],
        **_folder_facts(status, names, display_path(base)),
        "only_here": folders.only_here(SHARED_ID) if view.shared else None,
    }


def _newly_found(agents_doc: dict, rows: list[dict]) -> list[dict]:
    if not agents_doc["chosen"]:
        return []
    seen = {*agents_doc["seen"], *agents_doc["tracked"]}
    return [{"id": row["id"], "name": row["name"], "skill_count": row["skill_count"]} for row in rows
            if row["kind"] == "known" and not row["tracked"] and row["found"] and row["id"] not in seen]


def _project_specs(customs: list[dict]) -> list[ProjectScope]:
    return [ProjectScope(f"Project {c['id']}", c["project_folder"], False, c["id"])
            for c in customs if c.get("project_folder")]


def report(data_dir: Path, store_skills_dir: Path, *, saved_document: dict | None = None) -> dict:
    document, state, reason = (load(data_dir) if saved_document is None else (saved_document, "ok", None))
    saved = state == "ok"
    view = TrackingView(document, state)
    folders = _FolderNames(view, Path(store_skills_dir))
    agents = [_known_agent_row(agent, view, folders) for agent in view.agents]
    agents += [_custom_agent_row(custom, view, folders) for custom in view.customs]
    project_folders = document["projects"]["folders"] if saved else ([view.showing] if view.showing else [])
    custom_specs = _project_specs(view.customs)
    groups = dict(document["tool_groups"]) if saved else {group: True for group in TOOL_GROUPS}
    return {
        "file": {"state": state, "reason": reason, "path": str(settings_path(data_dir)),
                 "copies": sorted(p.name for p in Path(data_dir).glob("tracking.broken-*.json"))[-5:]},
        "settings": document,
        "revision": document["revision"] if saved else 0,
        "tracked": sorted(view.tracked),
        "agents": agents,
        "shared": _shared_row(view, folders),
        "projects": [_project_report(folder, view.showing, custom_specs) for folder in project_folders],
        "showing": view.showing,
        "startup_folder": display_path(scopes.working_directory()),
        "tool_groups": groups,
        "newly_found": _newly_found(document["agents"], agents) if saved else [],
        "summary": {
            "agents_tracked": sum(1 for a in agents if a["tracked"]),
            "agents_total": len(agents),
            "project_folders": len(project_folders),
            "tool_groups_on": sum(1 for group in TOOL_GROUPS if groups.get(group, True)),
        },
    }


def _view_scopes(view: TrackingView) -> list[scopes.Scope]:
    class _Fixed:
        def view(self):
            return view

    with bound_scope_overlay(_Fixed()):
        return [s for s in unique_physical_scopes(scopes.known_scopes()) if s.id != "global"]




def _problem(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def _owner_of(real: Path, document: dict, ignore_id: str | None) -> tuple[str, str] | None:
    for scope in _built_in_scopes(document["custom_agents"]):
        if _real(scope.base) == real:
            return scope.id, (SHARED_LABEL if scope.id == SHARED_ID else scope.label)
    for custom in document["custom_agents"]:
        if custom["id"] != ignore_id and _real(expand_path(custom["folder"])) == real:
            return custom["id"], custom["name"]
    return None


def _suggest_name(path: Path) -> str:
    parts = [p for p in path.parts if p not in ("", os.sep)]
    if not parts:
        return ""
    candidate = parts[-1]
    if candidate.lower() == "skills" and len(parts) > 1:
        candidate = parts[-2]
    candidate = candidate.lstrip(".").replace("-", " ").replace("_", " ").strip()
    return candidate[:1].upper() + candidate[1:MAX_NAME_CHARS] if candidate else ""


def _folder_problems(path: Path) -> tuple[list[dict], str]:
    if not _inside_home(path):
        return [_problem("outside-home", "Pick a folder inside your home folder.")], "outside-home"
    status, _ = count_skill_folders(path, recursive=False)
    if status == "missing":
        return [_problem("missing", "This folder doesn't exist. Check the path, or create it first.")], status
    if status == "not-a-folder":
        return [_problem("not-a-folder", "That's a file, not a folder.")], status
    if status == "unreadable":
        return [_problem("unreadable", "This folder can't be read. Check its permissions.")], status
    return [], status


def _agent_folder_problems(path: Path, document: dict, view: TrackingView, ignore_id: str | None,
                           library: Path) -> list[dict]:
    problems, _status = _folder_problems(path)
    if problems:
        return problems
    real = _real(path)
    if real == _real(library):
        return [_problem("library", "That's Sneck's own library. Pick an agent's folder.")]
    owner = _owner_of(real, document, ignore_id)
    if owner is not None:
        sid, label = owner
        if sid == SHARED_ID:
            return [_problem("already-tracked", "That's the Shared folder. It's shown whenever a tracked agent reads it.")]
        if sid in view.tracked:
            return [_problem("already-tracked", f"That's {label}'s folder. It's already tracked.")]
        return [_problem("already-tracked", f"That's {label}'s folder. Track {label} instead of adding it again.")]
    return []


def _project_folder_problems(path: Path, document: dict, ignore: str | None) -> list[dict]:
    if _real(path) == _real(scopes.working_directory()) and path.is_dir():
        problems: list = []
    else:
        problems, _status = _folder_problems(path)
    if problems:
        return problems
    shown = display_path(path)
    listed = [f for f in document["projects"]["folders"] if f != ignore]
    if any(_real(expand_path(f)) == _real(path) for f in listed) or shown in listed:
        return [_problem("already-listed", "This folder is already in your list.")]
    return []


def check_folder(data_dir: Path, store_skills_dir: Path, data: dict) -> dict:
    raw = data.get("path")
    purpose = data.get("purpose", "agent")
    ignore = data.get("ignore_id")
    if purpose not in ("agent", "project"):
        raise StoreError("purpose must be agent or project")
    if ignore is not None and not isinstance(ignore, str):
        raise StoreError("ignore_id must be text")
    if not isinstance(raw, str):
        raise StoreError("path must be text")
    text = raw.strip()
    result = {"path": raw, "purpose": purpose, "display": None, "ok": False, "problems": [], "preview": None}
    if not text:
        result["problems"] = [_problem("empty", "Type or paste a folder path.")]
        return result
    if len(text) > MAX_PATH_CHARS or _CONTROL_RE.search(text):
        result["problems"] = [_problem("invalid", "That doesn't look like a folder path.")]
        return result
    if not (text.startswith("~") or os.path.isabs(text)):
        result["problems"] = [_problem("relative", "Use a full path, such as ~/.kilo/skills.")]
        return result
    path = expand_path(text)
    result["display"] = display_path(path)
    document, state, _reason = load(data_dir)
    view = TrackingView(document, state)
    if purpose == "agent":
        problems = _agent_folder_problems(path, document, view, ignore, Path(store_skills_dir))
        if not problems:
            _status, names = count_skill_folders(path, recursive=False)
            result["preview"] = {"skill_count": len(names or []), "suggested_name": _suggest_name(path)}
    else:
        problems = _project_folder_problems(path, document, ignore)
        if not problems:
            report_row = _project_report(display_path(path), None, _project_specs(document["custom_agents"]))
            result["preview"] = {"skill_folders": report_row["skill_folders"],
                                 "skill_count": report_row["skill_count"] or 0}
    result["problems"] = problems
    result["ok"] = not problems
    return result




def _takes_label(custom: dict, before: dict | None, known_labels: dict[str, str]) -> bool:
    """A name saved before a built-in agent took it must not block other saves."""
    return custom["name"].lower() in known_labels and (before is None or before["name"] != custom["name"])


def _validate_against(new: dict, current: dict, current_state: str, store_skills_dir: Path) -> None:
    known_labels = {a.label.lower(): a.label for a in known_agents(new["custom_agents"])}
    known_labels.update({SHARED_LABEL.lower(): SHARED_LABEL, GLOBAL_LABEL.lower(): GLOBAL_LABEL})
    old_customs = {c["id"]: c for c in (current["custom_agents"] if current_state == "ok" else [])}
    names: dict[str, str] = {}
    real_folders: dict[Path, str] = {}
    view = TrackingView(new, "ok")
    for custom in new["custom_agents"]:
        lowered = custom["name"].lower()
        before = old_customs.get(custom["id"])
        _need(not _takes_label(custom, before, known_labels),
              f"The name {custom['name']} is already used by {known_labels.get(lowered)}.")
        if lowered in names:
            raise StoreError(f"The name {custom['name']} is already used by another agent.")
        names[lowered] = custom["id"]
        path = expand_path(custom["folder"])
        changed = before is None or before["folder"] != custom["folder"]
        if changed:
            problems = _agent_folder_problems(path, new, view, custom["id"], Path(store_skills_dir))
            if problems:
                raise StoreError(f"{custom['name']}: {problems[0]['message']}")
        elif not _inside_home(path):
            raise StoreError(f"{custom['name']}: Pick a folder inside your home folder.")
        real = _real(path)
        if real in real_folders:
            raise StoreError(f"{custom['name']} uses the same folder as {real_folders[real]}.")
        real_folders[real] = custom["name"]
    agents = new["agents"]
    if agents["chosen"]:
        if not agents["tracked"]:
            raise StoreError("At least one agent stays tracked.")
    old_folders = set(current["projects"]["folders"]) if current_state == "ok" else set()
    start = scopes.working_directory()
    for folder in new["projects"]["folders"]:
        path = expand_path(folder)
        is_start = _real(path) == _real(start)
        if folder in old_folders:
            if not is_start and not _inside_home(path):
                raise StoreError(f"{folder}: Pick a folder inside your home folder.")
            continue
        if is_start and path.is_dir():
            continue
        problems, _status = _folder_problems(path)
        if problems:
            raise StoreError(f"{folder}: {problems[0]['message']}")
    reals = [_real(expand_path(f)) for f in new["projects"]["folders"]]
    if len(set(reals)) != len(reals):
        raise StoreError("This folder is already in your list.")


def _copy_broken_aside(path: Path) -> Path | None:
    if not os.path.lexists(path):
        return None
    target = path.with_name(f"tracking.broken-{stamp()}.json")
    counter = 1
    while os.path.lexists(target):
        counter += 1
        target = path.with_name(f"tracking.broken-{stamp()}-{counter}.json")
    try:
        data = read_regular_file(path, MAX_FILE_BYTES, follow_symlinks=False)
    except (FileTooLarge, NotRegularFile, SymlinkNotAllowed):
        os.replace(path, target)
        return target
    # Create the backup with private permissions without chmod on a path.
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as backup:
            backup.write(data)
            backup.flush()
            os.fsync(backup.fileno())
    except OSError:
        target.unlink(missing_ok=True)
        raise
    return target


def save(data_dir: Path, store_skills_dir: Path, body: dict) -> dict:
    """Replace the whole document; refuse a stale ``revision`` with 409."""
    if not isinstance(body, dict):
        raise StoreError("the settings must be a JSON object")
    expected = body.get("revision")
    if not isinstance(expected, int) or isinstance(expected, bool):
        raise StoreError("revision must be the whole number you read")
    new = normalize(copy.deepcopy(body), strict=True)
    path = settings_path(data_dir)
    with mutation_lock(path):
        current, state, _reason = load(data_dir)
        current_revision = current["revision"] if state == "ok" else 0
        if expected != current_revision:
            raise TrackingConflict("These settings changed in another window. Reload to see them.")
        _validate_against(new, current, state, store_skills_dir)
        first_choice = new["agents"]["chosen"] and not (state == "ok" and current["agents"]["chosen"])
        if first_choice:
            # Agents present at the first choice count as seen; only later ones
            # raise the "Found Gemini" notice (T7).
            seen = new["agents"]["seen"]
            for agent in known_agents():
                if agent.id not in seen and count_skill_folders(agent.base, recursive=False)[0] == "ok":
                    seen.append(agent.id)
        backup = _copy_broken_aside(path) if state == "broken" else None
        new["revision"] = current_revision + 1
        try:
            atomic_write_text(path, json.dumps(new, indent=2) + "\n")
        except OSError:
            if backup and not os.path.lexists(path):
                os.replace(backup, path)
            raise
    return report(data_dir, store_skills_dir, saved_document=new)


def adapters_filter(view: TrackingView):
    known = {a.id for a in known_agents()}

    def keep(record: dict) -> bool:
        rid = record.get("id")
        return rid not in known or rid in view.tracked

    return keep
