# Codebase Untangling — Decision Log, 2026-12-04

**Version 0.1.0**

**AI manifest**: Problems found, the fixes that solve them, and what was
deliberately kept. Continues @docs/37-codebase-untangling-2026-11-09.md, whose
"Required distinctions" still hold. Read before changing the module boundaries below.

## Scope

**[SPEC]** Structure only: CLI output and exit codes, HTTP routes and JSON, files on
disk, the SQLite schema, public Store methods and documented Python APIs stay the
same, apart from the bug fixes listed under "Behaviour fixes". The maintainer chose
the Comments and Tests additions, and asked for unwanted files to be removed.

**[NOTE]** Method: an import graph, co-change counts from Git, and eight read-only
audits (core storage, web + CLI, AI, diagnostics + provenance, frontend app, frontend
tools + CSS, tooling, repository files). Each finding was checked in the code before it
was acted on.

## Fixes and the problems they solve

- **One public home for each shared primitive.** (`names.py`, `file_reads.py`,
  `tree_hash.py`, `atomic_io.fsync_directory`)
  - The skill-name rule sat in the validator, so path code imported the most volatile rule module.
  - Four copies each of "open a directory without following links" and "reject duplicate JSON keys"; three directory fsyncs.
  - `store`, `batch` and `scopes` formed an import cycle through a private tree-hash helper.
- **The complexity ratchet guards every module.**
  - A hand-written file list left 34 modules unchecked, and the baseline stored line numbers, so every refactor rewrote it.
