"""Out-of-date instruction lines of the projects the user tracks, for the Needs attention page."""
from __future__ import annotations

from pathlib import Path

from . import conflicts, project_sets, tracking
from .errors import StoreError
from .stale_lines import MAX_WALK, ProjectFacts, stale_references

# Shared by every project in one request, so a long project list cannot keep the page waiting.
MAX_ENTRIES = 200_000


def tracked_project_lines(store, scope: str) -> dict:
    """Lines in tracked projects' instruction files that the project contradicts; no model is used."""
    if scope != "all":
        raise StoreError("instruction lines are checked for tracked projects; use scope=all")
    rows, left = [], MAX_ENTRIES
    for folder in _tracked_project_folders(store.data_dir):
        row, seen = _project_lines(folder, store.data_dir, left)
        left -= seen
        rows.append(row)
    return {"hygiene": {"version": 1, "scope": "all", "view": "lines", "projects": rows, "degraded": []}}


def _tracked_project_folders(data_dir) -> list[str]:
    """The listed projects, and the one on screen when tracking has not been set up yet."""
    document, state, _reason = tracking.load(Path(data_dir))
    listed = document["projects"]["folders"] if state == "ok" else []
    return list(dict.fromkeys([*listed, *filter(None, [tracking.TrackingView(document, state).showing])]))


def _project_lines(folder: str, data_dir, max_entries: int) -> tuple[dict, int]:
    status, reason, real = project_sets.project_status(folder, data_dir)
    # A missing folder and the home folder are told apart on the tracking screen already.
    row: dict = {"folder": folder, "name": project_sets.project_name(folder), "status": status, "lines": [],
                 "not_checked": reason if status == "unreadable" else None}
    if status != "ok":
        return row, 0
    sources, unreadable = conflicts.instruction_sources(real, None)
    for source in sources:
        # Name the file to edit: CLAUDE.md is often a link to AGENTS.md.
        source["label"] = Path(source["label"]).resolve().relative_to(real).as_posix()
    facts = ProjectFacts(real, min(max_entries, MAX_WALK))
    row["lines"] = stale_references(sources, facts)
    if unreadable:
        row["not_checked"] = "Its instruction files couldn’t all be read."
    elif not facts.complete:
        row["not_checked"] = "Some of its folders couldn’t be read, or it has too many files to check."
    return row, facts.entries
