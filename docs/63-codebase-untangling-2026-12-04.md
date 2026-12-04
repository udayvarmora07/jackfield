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
- **One implementation of each skill edit.** (`skill_create.edited_skill_text`, `documents.require_enabled_document`, `snapshots.py`)
  - The library and the agent folders each had their own frontmatter edit, "is it disabled?" check and first half of a snapshot restore; a fix to one left the other wrong.
  - Snapshots lived in `store.py` although every scope writes them.
- **Names and stamps are defined once.** (`clock`, `atomic_io`, `path_safety`)
  - The trash suffix, snapshot id, staging marker and data-folder names were spelled by the code that wrote them and again by the code that recognised them.
- **Hygiene is split per agent.** (`hygiene_base`, `hygiene_claude`, `hygiene_codex`, `hygiene_opencode`, `hygiene_plugins`)
  - A change to how one agent lists skills meant editing a 1,900-line module shared with the others.
- **Usage transcript parsers are one function per agent.** (`usage_parsers.py`)
- **AI saved runs, errors, answer parsing and eval trials have owners.** (`ai_runs`, `ai_errors`, `ai_parse`, `ai_trials`, `ai_trigger_evidence`)
  - `ai` and `ai_skills` imported each other; eleven modules imported a private save function.
  - Eval run, compare edit and ablate each had their own trial loop and bounds.
- **The web UI is one file per feature.** (`table.js`, `tracking.js`, `attention.js`, `reader.js`, `editor.js`, `recovery.js`, `dialog.js`, `shell.js`)
  - `app.js` held every screen's state and methods; it now only starts the app. A name defined by two features fails at start-up.
  - The script list was repeated in the package check, the tests and the test loader; they now read `index.html`.
- **Browser preferences have one owner.** (`preferences.js`)
  - Storage keys and allowed values were repeated in four files.
- **Names used by another module are public.** Modules no longer import each other's underscore names.

## Behaviour fixes

**[SPEC]** Found by the restructuring and kept small:

- Reading a library skill's raw text falls back to the Store in use, not the default data folder.
- Any true value of the AI `estimate` flag is a free estimate. A value such as `1` was read as a paid request by some features.
- Numbers and dates on every screen follow the regional format chosen in Settings.
- An invalid stored theme, text size or regional format shows the default in Settings.
- An upload error raised by the caller is no longer reported as a problem with the uploaded file.
