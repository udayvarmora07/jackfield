# Changelog

All notable changes to this project are recorded here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

### Changed

- **Large libraries respond faster.** On a copy of a real library (1,337 skill documents in three agent
  folders), the Needs attention check went from 2.4 s and 3.4 MB to 0.2 s and 32 KB, and switching a skill on or
  off applies in about 60 ms instead of 250 ms. `sneck scopes --no-tokens` and `sneck tokens NAME` take less than
  half the time. `sneck doctor` on a data folder with about 6,500 entries takes 0.1 s instead of 0.3 s.
- The skill page checks for similar skills by itself in libraries of up to 1,000 skills (200 before).
- When a skill is not in the library but an agent has it, `sneck view NAME` and the other library commands name
  the agent folders. `sneck validate --all` on an empty library says that the library is empty.
- Doctor and Needs attention again list the shared skills that Claude Code cannot see. On a large library an
  unrelated limit marked that list incomplete and left it empty.
- **The PyPI package is now `sneck`** (releases up to 1.0.2 are `skill-control-plane`). The installers remove
  an old `skill-control-plane` install before or while putting `sneck` in place, so the two never share commands.
  With pip or pipx by hand, run `pip uninstall skill-control-plane` (or `pipx uninstall skill-control-plane`)
  first. A new installer setup uses `~/.local/share/sneck-app` (`%LOCALAPPDATA%\sneck-app` on Windows); an
  existing `skill-control-plane` installer folder is reused.
- **The Python import package is now `sneck`.** Use `python3 -m sneck`. `python3 -m skillsmgr` no longer exists,
  so scripts that call it need this one-word change. The commands `sneck`, `jackfield` and `skills-mgr` all work.
- Browser preferences move to `sneck-*` storage keys the first time the page loads.
- Project links point to `github.com/udayvarmora07/sneck`.
- The project is now called Sneck. The command is `sneck`; `jackfield` and `skills-mgr` still work. A new
  library goes in `~/.local/share/sneck`; an existing `jackfield` or `skills-manager` library stays where it is.
  `SNECK_DATA`, `SNECK_AI_ENV_KEY_ENDPOINT` and `SNECK_REGISTRY_TOKEN` are read first, then the `JACKFIELD_*`
  and `SKILLS_MANAGER_*` names. Backups made under any earlier name still import.
- New logo and blue in the web UI, in light and dark. Error boxes and issue notes no longer have a coloured
  stripe down one side; they start with the word Problem or Check.
- The bundled management skill is now `sneck/examples/sneck-management/`.
- Each agent now shows its maker's own icon, and every other icon is a Lucide 1.91.0 icon (ISC; its notice ships
  with the package). Search shows a grid for a skill and a bolt for "Show all matches". The shortcuts dialog and
  the README say that agent names and logos belong to their owners and that Sneck is not made or endorsed by them.
- A Help page (`#/help`, linked from the `?` dialog): shortcuts, what the words in the Skills table mean, and the
  version and data folder. `GET /api/stats` now includes `about` for it.
- Cursor is shown as Grok Build, its name since 2026-11-30, with "formerly Cursor" where there is room. Gemini is
  shown as Gemini CLI. The scope ids `cursor` and `gemini`, the folders and everything saved under them stay the same.
- Gemini CLI ignores upper and lower case in `skills.disabled`, and Sneck now does too. Before, `ALPHA` in that list
  did not show `alpha` as off.
- For Gemini CLI, `doctor --explain` names the `.agents/skills` copy as the winner over `.gemini/skills` at the
  same level, as Google documents, instead of reporting a tie.
- Releases now publish the pure wheel plus platform wheels that carry the native `sneck-pick` binary for Linux,
  macOS and Windows on x86_64 and arm64. Platform wheels ship the embedded-data third-party notices in their
  licence metadata. Other platforms still install the pure wheel.

- The one-command installer no longer creates folders that other users can write to. Where new folders are
  group-writable by default (common on Ubuntu), Sneck refused to start after a first install.
- The one-command installer ends with a working `sneck`, checks itself and prints one next step. It can fetch a
  private, checksum-verified Python when none is suitable, and it never replaces another program called `sneck`.
- The Skills table appears without waiting for History, and lists of 2,000 or more skills need about a fifth less
  processor time.
- The web UI opens faster: the browser starts at once, the list is requested before the scripts run, and the pages
  ship already compiled. In local tests with 100 skills, the time from typing the command to the first row fell from
  about 1.7 s to 1.0 s, and a repeat visit from about 0.46 s to 0.25 s.
- The page's security policy no longer allows scripts to build code from text (`unsafe-eval`).

### Added

- Find the problem skill (Advanced): when an agent got worse and you suspect a skill, Sneck turns skills off by halves
  in one project, asks what you see after each step, and puts your settings back at the end.
- Move rules into skills (Advanced): Sneck reads your `CLAUDE.md` and `AGENTS.md` files, says for each section whether
  it should stay a rule or could be a skill, and drafts the skill. It never edits those files.
- Pause all skills (Project skills): turn every skill off in one project for the agents Sneck can write settings for,
  and get them back with Resume.
- Project skills (Advanced, or "Choose skills for a project" in the command palette): pick the skills one project
  needs and see every change first. Sneck writes the project settings of Claude Code, OpenCode and Gemini CLI and
  gives you the exact command or text for Codex and Command Code. Undo restores each settings file, and refuses if
  you edited it since. A skill whose folder and file give different names is listed with the reason, not offered.
- "Why isn't this skill used?" starts with the answer, then checks the name, the header, the description and whether
  the skill fits the agent's list. `doctor --explain AGENT --skill NAME` prints the same checks.
- Import shows what Sneck's own checks found in each skill before you import it. Nothing new is blocked.
- Updating a skill you edited names the files the update replaces and the snapshot that keeps your version.
- Antigravity has its own column and scope id, `antigravity`, for `~/.gemini/config/skills`. It appears only when
  that folder exists, and `sync` without `--to` now includes it, as with every agent. If you had already added that
  folder as a custom agent, your agent keeps its column, Trash and snapshots. `doctor --explain antigravity` names
  a winner only where Google documents one.
- Turning copies on or off from Skill copies can be undone; copies that already were on or off stay as they were.
- A skill's page has a "Checks" card with what the local risk scan found in the copy you are reading. No
  model is asked.
- On Skill copies, select two copies of one skill and choose "Compare" to read them side by side, with
  "Explain changes with AI" while AI assist is on.
- The Quality page's findings for a long skill and a weak description offer "Shorten with AI" and
  "Improve with AI" for that copy.
- "Make these match" lists what the target agent does not document before you confirm (found on this
  computer, first 20 skills), with "Explain with AI" for each skill when AI assist is on.
- "Improve with AI" beside a skill's description, and "Test this description" in the editor.
- A skill's page lists similar skills found on this computer; its "AI maintenance" box is gone and those
  actions sit under Testing.
- New skill offers "Describe it, and AI drafts it" beside writing it yourself, and the draft fills the form.
- A library skill's page shows its last "Does it help?" result, marks it out of date when a skill file is
  edited, added, removed or renamed afterwards, and says how to add test cases when there are none.
- What to track shows each tracked agent's skills and "only here" counts on the
  page itself, with a Skills table preview of the tracked columns, instead of
  only inside each agent's Details.
- Settings keeps the AI service section visible while AI assist is off, with a Show AI
  actions switch and a Hidden state; the connection is kept and the form returns when the
  switch is turned on.
- Add to another agent shows what changes in each agent you tick (settings it
  does not document, text that names another agent), found on this computer
  with no AI. With AI assist on, "Explain with AI" opens as a drawer inside the
  same dialog; nothing is sent until you confirm.
- Why didn't it run shows the skill's description and a "Test this description"
  button that opens the trigger test as a drawer in the same dialog. Profiles
  has "Suggest from a project", and Add project offers two optional AI steps
  once the folder checks out. Each opens the AI step in place and sends nothing
  until you confirm.
- The editor has "Improve with AI" under the Description. It opens the rewrite
  tool beside the editor; choosing a proposal fills the Description field and
  saves nothing until you save the editor (which keeps its Undo). The panel says
  when the field has unsaved changes, because proposals are tested from the saved
  description.
- Needs attention gains a "Worth a look" group after the things to fix: pairs of
  skills whose names and descriptions read alike ("may overlap", a text match,
  not a confirmed duplicate) and Claude Code's skill list running past its
  estimated budget. Each shows what was found on this computer with no AI, and
  with AI assist on offers "Ask AI to judge" or "Fit with AI" in the side panel,
  with the pair already chosen. These items are not counted in "to go", and
  "Skip for now" lasts for the session.
- When AI assist is on but no service is connected, the AI panel opens on a short
  "Connect an AI service" form (provider, model, endpoint, key and spending caps)
  instead of sending you to Settings. Saving carries straight on to the tool's
  "what will be sent" step; nothing is sent to the model.

- Advanced no longer has an "AI assist" group. With AI assist on, a short "Looking
  for the AI tools?" list says where each one now lives (the editor, a skill's
  page, Needs attention, Quality, Profiles, Where agents look), and the AI service
  settings are a section of Settings. Bookmarks to the old AI tool pages and the
  command palette still work. A skill's page also has "Check for overlap".

### Fixed

- **Data loss:** if a skill in your library is a link to another library skill, removing, purging, editing or
  switching off the link no longer does that to the other skill. The change is refused, and the message says which
  skill the link points to and where the link is.
- A `SKILL.md` that links to a file outside its skill folder is no longer read. Before, a downloaded skill could
  show, index and copy into snapshots any text file you can read. The skill stays listed and says why. The same
  holds for `evals/evals.json` and its input files. Linked skill folders work as before. If you had such a skill in
  your library, run `sneck db resync` once to clear the old text from the index.
- An API key or registry token that contains a line break, a space or a character that is not plain ASCII is
  refused with a message that names the setting. Before, a line break made the error repeat the whole key.
- AI eval input files in a subfolder are read on Windows again; a slash path was refused as an invalid backslash path.
- `db resync` removes a library skill whose `SKILL.md` is gone, as `db rebuild` does. Before, it stayed listed.
- `sync` to several agents no longer stops at a copy that is damaged or in use by another process: it lists that
  copy under "skipped" and continues. Before, the agents after it were left out and the ones already written
  were not reported.
- A damaged review, source record or sync plan is refused with a reason instead of "internal error", and an
  AI answer with a malformed text block no longer fails the request.
- The effective-skills report no longer says Claude Code or Cursor load every project folder named `skills`.
- It now counts a skill linked from one skill folder into another, calls a link elsewhere "linked" instead of an
  invalid document, and searches subfolders for Codex and OpenCode as those agents do. One folder reached
  through two links counts once, and a linked skill keeps the link's name.
- Turning a copy off or on now changes the copy you selected when two subfolders hold a skill of the same name.
  Before, it could change the other one.
- A locked folder or a link loop no longer stops commands or the effective-skills report, or hides the skills
  beside it. The report says a folder could not be opened, and over the web it no longer reads a project
  skill whose document links out of the project.
- `sync` now lists a locked or looping agent or project folder under "skipped" instead of leaving it out
  silently, and one such folder no longer stops the rest with a permission error.
- An AI service that reports zero or negative token counts no longer lowers the day's total that your token
  cap is checked against.
- The web interface matches the design boards more closely: the Skills table, panels, search and phone list;
  a skill's page, editor, New skill and its dialogs; every Advanced tool; Settings, What to track, Needs
  attention and Trash & backups.
- "Why isn't it running?" no longer scrolls sideways, and quoted setting names show as code instead of
  between backticks.
- Importing an archive with a file name too long for the disk now gives an "invalid archive" message instead
  of a Python error.
- Deleting a skill from an agent folder now waits for any create or edit of that skill, and a folder that
  cannot be deleted gives a clear message instead of "internal error".
- The web API acts on `run`, `force`, `trust_confirmed`, `replace` and `clear_key` only when the value is
  JSON `true`; before, text such as `"false"` counted as yes and could overwrite a copy or start an install.
- An update review shows each file's changes as marked lines instead of a raw list, and an install review
  lists its risk findings and validation warnings instead of keeping them inside a collapsed raw block.
- Opening an AI tool for another skill while its side panel is open now switches to that skill, and a
  Quality finding no longer starts open because another one was open in its place.
- A value of the wrong type is refused with a reason instead of "internal error": the AI provider, a tag
  operation, the folder of an update, a damaged AI settings or tracking file, and a model answer that is
  nested too deeply or cites something that is not a file name.
- Very deeply nested JSON no longer ends in "internal error" anywhere it is read, including a downloaded
  skill's test cases and source files and a registry's replies.
- With AI assist off, the editor, New skill, the install and update reviews and the Needs attention
  comparison no longer offer AI actions, and Needs attention's AI button is no longer the main button.
- `webui --host ::1` starts instead of failing with an address family error.
- Windows: opening a skill while it is being saved no longer reports it as
  unreadable, and waiting for another Jackfield process no longer sleeps in
  one-second steps.
- The web UI no longer resets the connection when it refuses a request without
  reading its body, so the client receives the error instead of a network failure
  (seen mostly on Windows).
- UX review round 3 (ten findings): a skill the app cannot read now says why Edit is off and
  what the top of the file should look like, shows "Description unknown" instead of "No
  description yet", and a typed edit address explains itself; Shorten with AI opens with the
  skill's folder chosen ("Folder", not "Physical copy") and says what is still needed; an AI answer
  the app cannot use is said in plain words where Send was pressed; the tool sidebar no longer lists
  the AI pages until one is open; Advanced's Settings card mentions the AI service; each version
  card of a Different item says where that version is now; the phone header has the same two
  buttons on every page; the Undo bar's dismiss button is a plain ×.
- The first scan's wait screen names the agents it reads and says it only reads, instead of two generic lines.

- A Skills square no longer reads as "pressed" to a screen reader, which sounded like a second On or Off. It now says whether its copy panel is open; its name still carries the status.
- The Skills table beside an open side panel (or the AI dock) fits more agent columns:
  4 at 1024px and 6 at 1280px. Columns that still do not fit scroll with soft edges, a
  sticky skill column and the chosen square kept in view.
- Needs attention version cards say which agents hold each version.
- Choosing an AI action with no service connected points to Advanced → Settings →
  AI service (the old "Tools" page is gone) and offers an Open Settings link in the
  editor and New skill dialogs.
- A lost connection while saving in the editor says the save may not have happened and
  that the edits are kept, instead of "Failed to fetch".
- The Edit with AI dialog no longer scrolls sideways with a long folder path, and the
  first-launch card says "1 agent" and "1 skill" in the singular.
- The editor's Improve with AI button no longer points at a panel that is not open, and the AI panel no longer claims a dialog role on a sidebar element.
- New skill creation can retry remaining destinations after a failed agent is
  removed, while warning that its old folder may contain a partial copy.

- Several saves of one skill within a second kept the wrong undo snapshots:
  the newest could be deleted and "restore the latest" could return an older one.

- A failed write no longer walks the parent's parent folder looking for its
  temporary files, and restoring a snapshot checks the document inside the lock.
- The editor's description counter and limit count characters the way the
  backend does, so 600 emoji are accepted.
- AI options `candidates`, `per_skill` and `near_misses` reject out-of-range
  or non-numeric values with a clear error instead of clamping them or
  failing with a server error, and a damaged earlier trigger-test run no
  longer loses a new result.
- `jackfield view` on a non-UTF-8 library skill reports a clean error.
- `--color` and `--no-color` no longer leak into later in-process commands.

### Changed

- Removed unused result keys from AI responses and saved runs (`first_output`
  and per-case `output` and `margin` on ablate, `generated_prompts`, `models`)
  and the unused `evals.benchmark` and `insights.bundle_policy`.
- Usage transcripts are scanned again once because the known skill roots now
  follow the agent table.
- Split archive review, derived document caching, registry provenance and
  feature-specific web workflows into their owning modules.

- Removed unreachable legacy Home, Sync map and Skills shelf code, unused styles
  and migration token aliases. Existing bookmarks continue to open the current
  interface. Doctor's copy-comparison guidance names the Skills table in the
  CLI and on the web UI Quality screen, and the What to track form no longer
  mentions the Sync map.

- **Skills Manager is now Jackfield.** (An earlier step in this same release: the
  Sneck entries above replace the names, folders and package described here.)
  The command is `jackfield`; `skills-mgr`
  stays as an alias. The web UI, docs and the shipped management skill
  (`jackfield-management`) use the new name, and the logo is the Jackfield
  field mark. New installs keep their library in `~/.local/share/jackfield`;
  an existing `~/.local/share/skills-manager` library is used where it is and
  never moved. `JACKFIELD_DATA`, `JACKFIELD_REGISTRY_TOKEN` and
  `JACKFIELD_AI_ENV_KEY_ENDPOINT` replace the `SKILLS_MANAGER_*` variables,
  which are still read when the new ones are unset. The PyPI distribution
  stays `skill-control-plane` until the release that publishes `jackfield`.
  Backup archives keep their `skills-mgr` format id, so old backups restore.

- The Paper Skills table shows observed agent settings and previews copy
  changes. Tracking and Undo preserve changes made in other windows.
- The Paper Skill page reads the exact selected copy from disk and shows
  supporting-file line counts, Claude listing estimates and snapshot history.
  The editor checks each selected copy before saving and restoring it.

### Added

- The Skill page offers Edit with AI, Shorten with AI, a Testing section and
  Second opinion on risk when AI assist is tracked. Each opens the existing tool
  in an AI side panel beside the skill, with the skill already chosen. Skills,
  Quality and Where agents look offer Ask AI which skill fits, Fit with AI and
  Check for contradictions in the same panel.
- A New skill page with starting layouts, stored templates and an exact
  preview of the file to be created in each selected place.
- Per-skill diagnosis shows what was found on disk and in agent settings,
  with a recheck after settings change.

- CLI-only transcript usage consent and cached activity reports, archive
  candidate review and reversible pins.
- Offline Vercel project lock verification, previewed v2 writes and guarded undo.
- Project native settings previews and guarded writes for supported Claude Code,
  Gemini and OpenCode JSON, plus Codex launch and Command Code patch handoffs.
  Native previews accept a list saved in v2 Profiles.

- Measured Rust/stack assessment and bounded scan/size evidence. Combined
  single-agent Doctor/hygiene reuses one observation, with compatibility
  fallback for malformed recursive layouts. Exact-copy font resources are
  shared while retaining the existing weight/range declarations.

- Read-only grouped personal-folder and Codex project declaration diagnostics,
  plugin invocation-intent caveats, lock-name collisions and source-path
  uncertainty. Native activation remains unknown.
- Indexed, lossless archives for completed task/progress history, with all
  pending owner, human-review and release gates retained in the live tracker.

- Packaged Bash/Zsh completion scripts and optional Python 3.14 command typo
  suggestions, without shell configuration changes or a new command.
- Per-skill discovery evidence in Workspaces, matching current inventory with
  the existing consumer root catalog and keeping runtime loading unknown.

- Quality can compare primary skill documents with a baseline explicitly saved
  in browser storage. It stores hashes and opaque identifiers, preserves
  unobserved entries, and blocks updates when the scan reports missing evidence.

- A shared project selector in v2 Quality and Workspaces, using the server's
  existing allowed folders for read-only lockfile and Claude listing checks.
  Changing the path clears old evidence and ignores stale responses.
- Informational authoring hints for examples, validation language and nested
  references; grouped counts retain bounded exact-instance links.
- Advisory prose and bundled-file risk signals with redacted credential and
  endpoint evidence, bounded inspection and incomplete-scan notices.

- **One-command install.** `curl -fsSL …/install.sh | sh` on Linux/macOS and
  `irm …/install.ps1 | iex` on Windows install `skills-mgr` with uv, pipx or a
  private virtual environment, whichever is available. Options cover tiktoken,
  a pinned version, installing from `main`, dry runs and uninstalling. The
  installers never edit shell start-up files or PATH and never touch skills.

- Approved AI CLI/CI routing checks: `ai trigger-test --saved` defaults to a
  no-send estimate, records versioned JSON provenance and listing snapshots,
  and can fail on an observed regression against a compatible complete baseline.
  Seed controls listing order; provider answers can vary.
- Guarded developer fidelity study reproduction with sanitized two-case native
  Claude Skill-event evidence. The small synthetic study does not establish
  general fidelity or validate the product's HTTP provider transport.
- Shared free AI verification runner for local checks and existing CI jobs,
  including retained-evidence validation and an isolated exact-wheel CLI probe
  with a fake provider. Manual workflow dispatch is available; CI needs no key.

- Read-only Codex native skill declarations using stdlib TOML; Python >=3.11
  is now required. Agent-scope removals can be restored from v2 Recovery.
- Read-only inspection of skill directory links into another managed agent
  root, with a writable owner retained in the merged Library. Writes through
  the linked alias remain refused.
- Manager-side binding of provenance and source-lock bytes to their physical
  install path; copied or changed sidecars are reported as untrusted.

- **Optional SkillSpector scan during reviews.** When NVIDIA SkillSpector is
  installed, `install --fetch` and `update preview` accept `--external-scan`
  (static checks) or `--external-scan-llm` (adds SkillSpector's LLM stage with
  your own provider key from the environment). The REST review routes take an
  `external_scan` field, and v2 has a Settings control plus a findings panel in
  both review screens. The tool runs on a private copy of the candidate, never
  receives unrelated credentials, and its findings are advisory: they never
  block or allow an install or update. SkillSpector is not a dependency.

### Fixed

- AI confirmations show every disclosure line. Saved AI runs omit temporary
  review fields, and briefings read folded skill descriptions.
- Open Settings controls update when appearance preferences change in the
  header or another tab.

- Skill readers and editor previews now render Markdown tables, nested lists,
  task checkboxes, headings, quotes and code consistently. Wide tables scroll
  within the reader and can be scrolled with the keyboard.

- Usage reports keep only observed events in their UTC window. Opted-in
  OpenCode 2.3.2 reports read persisted tool activations from a checkpointed
  database. Codex counts distinct skills read in one call, and capped text
  scans can retry uncounted records.
- OpenCode usage honors the configured database path and counts explicit
  skill activation messages. Usage reports with mismatched cache and
  consent roots suppress the stale counts.
- Capped JSONL refreshes reuse their last saved position after an unfinished
  append and keep reporting partial coverage for earlier skipped records.
- Transcript refreshes keep evidence gathered before the byte or time limit.
  Long JSONL sessions can be read over successive refreshes, and bounded
  OpenCode scans prioritize newly inserted rows.
- Capped text-transcript refreshes can reach later files across multiple
  runs. Directories have a separate metadata budget, and busy sources
  take turns going first when selected agents exhaust the shared budget.
- AI and registry clients close HTTP error responses as soon as they finish
  reading the error details.
- Archive previews list documented scope readers and the evidence still
  required to establish inactivity.
- Archive previews expose incomplete inventory scans, include reader hints
  for project scopes, and label cached usage as a name match.
- Repeated clicks in the skill reader issue one Sync request. The reader and
  Needs attention point to Trash & backups for the previous folder when
  supporting files change. Scrolled controls clear the sticky header and phone
  navigation.
- Both release jobs use the reviewed PyPI publish action v1.14.3.
- Release verification installs both distributions and exercises full-folder
  recovery. The GitHub release waits until public PyPI downloads match the
  tested wheel and source package.
- Full-backup restore rolls back trash, templates and catalog metadata after
  interrupted installs and failed index writes. Forced imports keep originals
  in a reported recovery directory when rollback is blocked. Restoring the
  catalog preserves files beside its metadata.
- TAR backups support larger libraries within bounded member, directory and
  byte limits. Export verifies the archive before replacing an existing
  backup. Round trips preserve hardlinked file contents and omit local
  provenance and source-lock metadata.
- Same-second automatic backups keep distinct filenames. Archive preflight
  rejects file/directory conflicts and refuses reserved names and case
  aliases on Windows.
- Backups check the primary document bytes before replacing an earlier archive
  and refuse output paths that would overwrite the library or index. Archive
  manifest and catalog decoder failures surface as preflight errors.
- Backups preserve the previous archive if a supporting folder cannot be read
  or the source changes during capture. Both Recovery views offer a retry
  after a source-change conflict. Full restore checks recorded skill
  checksums before replacing library or recovery data.
- Forced full imports reject incompatible metadata destinations before changing
  skills. If an import history write fails, the corresponding skill and index
  revert together and the import reports the failure for that skill.
- Both Recovery interfaces keep archive import results visible, including
  restored metadata and the reasons entries were skipped.
- Full imports finish restoring trash, templates and catalog before changing
  active skills. Duplicate manifest payload entries fail preflight.
- Pin and unpin undo remains available when a write is interrupted just
  after the pin file is replaced. An older pending receipt cannot undo a
  later change to the same skill.
- Project lock and native settings undo receipts are usable as soon as
  the staged file reaches its destination. They refuse a later replacement
  even when its contents match.

- On Windows, Undo accepts the writable mode of a newly created project lock,
  and portable lock hashes preserve binary file bytes. Codex usage scans keep
  backslashes in quoted transcript command paths and preserve CRLF byte offsets.

- `archive candidates` now shows observed primary document modification times
  for active and disabled copies. It checks modifications and cached usage
  over the same UTC date window.

- Forced Sync preserves a previous folder in the target scope when it would
  discard or change supporting files. Both interfaces surface recovery guidance.
- v2 Inbox lists the affected locations for the selected Sync source.

- Recovery and Undo restore the selected global trash entry in both web
  interfaces, even when several entries have the same name. Restoring a skill
  named `purge` is distinct from emptying the global trash.
- Removing a skill again within the same second gives it a fresh trash path.
  Old Restore buttons and Undo actions reject the moved entry.
- A failed global Recovery index or history write rolls back to the exact
  trash entry, so the restore can be retried after the index problem clears.
- Global Recovery works when the trash folder is linked to another volume:
  it accepts the listed or the returned path, and a cross-volume restore or
  rollback copies, verifies and then retires the original, leaving the
  original intact if any step fails.
- Agent-scope Recovery also restores across volumes, and the default global
  restore picks the copy trashed last even if an older entry's timestamp
  changed. `POST /api/trash/purge` with a JSON body now restores a skill named
  `purge` instead of emptying the trash.
- Older responses no longer replace newer trash, history or catalog reads.

- Hygiene now reports bounded filesystem acquisition failures instead of
  treating failed reads as an empty scan; known partial evidence blocks baseline
  updates while ordinary non-skill folders remain normal.
- Unreadable Codex invocation metadata leaves listing inclusion unknown; known
  token subtotals and budget evidence stay separate in JSON and CLI.
- AI routing and budget pages consistently describe model simulations rather
  than native skill activation or safety guarantees.

- Cursor's read-only diagnostic includes its documented Claude/Codex
  compatibility folders while retaining unknown same-name precedence.
- Codex listing estimates honor the user's `skills.max_context_tokens`, capped
  at 10,000; invalid or unreadable settings report an unknown budget.
- DeepSeek V4.1 Flash and Muse Ember get reasoning headroom through the OpenAI
  transport. Run estimates and in-flight reservations include that allowance;
  thinking-only failures record usage before reporting the error.

- Empty global listings point to populated agent scopes. Fresh empty stores
  pass Doctor without creating an index; unusable existing indexes still
  require repair. Permission remedies quote paths safely, Doctor/scope text
  abbreviates home paths, and candidate advice appears only near a known budget.

- Bound native settings, eval and lockfile reads to checked regular-file
  descriptors, preserving each reader's size and symlink policy. Scope doctor
  now shares managed-link inspection with scope listing and reports unreadable
  roots; explicit invalid eval-run documents fail cleanly.

- **`/` no longer breaks Python 3.10 clients.** The redirect to the default
  interface is now a temporary `307` instead of a permanent `308`, which
  Python 3.10's `urllib` does not follow and browsers cache indefinitely.
  Trailing-slash redirects (`/v2`, `/classic`) remain `308`.

### Changed

- `GET /api/skills?scope=all&body=0` is 29-49% faster on synthetic 1,000- and
  10,000-record libraries with an unchanged response: containment checks and
  `physical_path` no longer re-walk every path component per row, and list
  pages use compact JSON separators. Measured in
  `docs/52-list-request-performance-2026-11-19.md`.
- Share install, document, doctor, batch, eval and token workflows between CLI
  and HTTP, with dedicated context, timestamp and read modules. Preserve the
  documented Python compatibility APIs, and derive v2 tool navigation from one
  inventory. No new runtime dependency, schema or public Store method.

- **V2 is now the default web interface.** `/` and `/index.html` redirect to
  `/v2/`, preserving queries and hash routes; classic remains at `/classic/`.
  The selected v2 design now includes Install, Profiles, Templates, Quality,
  Workspaces, Settings, exact-copy batch actions, logical tags, rich editing,
  source updates/snapshots, scoped history and full-archive recovery. No build
  step or new runtime dependency is required. New template reads are contained;
  PATCH supports explicit optional-field/body clearing while preserving omitted
  values. Folder review approval is bound to the selected files, and exact-copy
  editing starts from that copy's description and scope.

- **The classic web UI was redesigned.** The visual system is now specified in
  `DESIGN.md` at the repository root — tokens, their measured contrast ratios,
  and the reasoning — and enforced by `check_design_tokens.py`, which
  re-derives every ratio from the shipped stylesheet on each run. The palette
  moved off a warm canvas-and-copper scheme onto a cool bone ground with one
  reserved ink, because the previous one sat in a named AI-tell cluster;
  the composition, density and type were kept. A new **context-budget meter**
  leads the Overview: on a machine where three scope roots each hold more
  skill text than an entire 1M-token context window, that is the most
  consequential thing this tool observes, and burying it under a skill count
  is the wrong priority. Library rows now **group their observed identities by
  state with problems first**, so the scopes that disagree are the first thing
  the eye lands on, and a value shared by every visible row is stated once in
  the pane header instead of badged hundreds of times. The typeface (IBM Plex)
  is **vendored** rather than fetched, so the app works offline and no third
  party is in the page.

### Fixed

- **The UI said "Malformed" for skills that are not malformed.** The backend
  reports a precise reason and the interface collapsed every reason into one
  word. On a machine where skills are symlinked into a shared store, that
  mislabelled 301 of 1,962 instances and pointed readers at repairing
  frontmatter when the actual remedy is to stop linking or copy the tree in.
  A refused symlink is now reported as **"Linked outside root"**, its own
  state, with its own count in Quality and on the Overview. The behaviour is
  unchanged — the tool still declines to follow a symlink out of its managed
  root, which is what keeps a write from landing outside it — only the name
  is now accurate.
- **The vendored typeface covered no ASCII.** Faces shipped, the files were in
  the package, and every check for them passed, while every page silently
  rendered in the fallback: all six rules carried only a `latin-ext`
  character range. A vendored face that covers none of the glyphs a page uses
  is the same failure as one that was never shipped. Coverage and `src`
  resolution are now asserted.
- **The typeface did not ship at all.** The package manifest listed the
  vendored runtime assets but not the font directory, so an installed copy
  would have declared the family and rendered the fallback. Both the wheel and
  the sdist now carry it, verified by a clean install.


- **CI is green again.** `main` had been failing on every push since
  2026-09-16. `unit (py3.10)` and `unit (py3.11)` failed on a test that asserted
  one of two both-correct outcomes of a failed purge, chosen by the order the
  filesystem enumerates directory entries. The test now asserts the invariant it
  exists to protect — a skill is never advertised once its document is gone — and
  is verified order-independent across ten directory names. The browser,
  package/release-artifact, docs, and adversarial-security gates had been skipped
  on every run as a result and now execute.
- **The registry client works again.** skills.sh moved its read API behind
  project OIDC, so `--browse`, `--search`, `--curated` and the whole `--fetch`
  install path returned HTTP 401 in production. Search now reads the public
  `/api/search` route and fetch/detail the public `/api/download` route. The
  download route's `hash` is produced by an undocumented upstream algorithm, so
  it is recorded as `upstream_hash` with `upstream_hash_verified: false` instead
  of being asserted; integrity rests on the manager's own framed digest.
  `--browse`/`--curated` need a token and now say so, naming the working
  alternative, rather than surfacing a bare 401.
- **A legacy over-permissive data directory is no longer a dead end.** A root
  created before the ownership control landed was permanently unusable, with an
  error that named the condition but not the fix. A directory that is
  owner-held, has an acceptable parent chain, and is recognisably this tool's
  data is now tightened to `0o700` with its contents intact; anything else is
  refused with the exact `chmod` command.
- **The agent-scope toggle is now excluded.** `toggle_skill` did
  check-then-rename with no lock while its sibling scope writers all took one.
- **A concurrent edit can no longer be lost to an update commit.** The update
  commit revalidated the target and then replaced the tree under a review lock
  that `Store.edit` never took, so an edit landing in that window was silently
  overwritten. The library index lock is now held across the whole window.
- **Corrected the documented locking model.** The architecture doc still
  described in-process `threading.RLock` with cross-process exclusion "OPEN";
  the code has used an advisory `flock`/`msvcrt` lock since the fix. Three code
  comments repeating the same belief were corrected.
- **An undefined spacing token.** `--s3` was used 13 times and defined nowhere,
  the only undefined custom property in the stylesheet, so eight components
  rendered with no intended spacing.
- **Reduced motion now stops the strobe.** Two animations are `infinite` and the
  reduced-motion block only forced duration, so they still ran.
- **Border contrast.** The token forming the only visible boundary on form
  inputs measured 1.62:1 in light and 2.06:1 in dark, failing WCAG 1.4.11 in
  both themes. Both now clear 3:1.
- Accessibility: the "Update from folder" control failed WCAG 2.5.3
  `label-content-name-mismatch`; adapter links rendered in default browser blue;
  the trash purge control now names what it destroys and sits below the list it
  removes.
- **The agent-facing management skill now ships.** It was absent from the sdist
  *and* the wheel, so `pip install` gave no access to the only artifact that
  lets an AI agent drive this tool safely. It ships as package data, and the
  packaging gate now proves it is present and readable.
- **A read no longer writes.** `GET /api/skills` (and the other read routes)
  created four directories and a 32 KB SQLite index on first request, and a
  damaged layout answered a mixture of `400`s and `200`s. Reads now create
  nothing, and a broken layout answers one repairable `404` naming the path.
- **An unsafe multipart upload part no longer vanishes.** It was skipped while
  the response still said `200 {"skipped": []}` — user data silently dropped
  under a payload claiming nothing was skipped.
- **`GET /api/export` no longer writes an archive** into `<data>/backups` on
  every request; it streams the download and leaves nothing behind.
- **Bad query parameters are `400`s, not silent defaults.** This includes
  `/api/sync` iterating a string `to_scopes` one character at a time.
- **One error shape everywhere:** `{"error", "code"}`, so a client can branch on
  one key.
- **A skill whose directory is gone is a `404` in REST** and no longer serves
  its stored body, while `doctor()` still reports it as a stale row.
- **The web server binds the host it validated.** A trailing space or a bare
  IPv6 literal passed the loopback policy and then raised a raw `gaierror`.
- **One Ctrl-C no longer permanently wedges a coalesced read endpoint.**
- **The frontend's observed state has one source.** Five hand-copied predicates
  (the audit counted three) disagreed with each other, `invalid` was missing from
  the domain label map so it never appeared in Quality, and the Escape ladder
  hand-copied a key order it did not match. Requests across 10 navigations fell
  from 17 to 9.

### Changed

- **The primary read path is 34-40% faster** (interleaved A/B at 1,200 skills:
  `list()` -34%, `list_all()` -40%, `doctor()` -16%, `search()` -39%).
- **The two god routers were split.** `_route_get` 89 -> 13 and `_route_post`
  80 -> 11, guarded by 16 characterisation tests that pass on the pre-refactor
  tree as well.
- **`GET /api/skills` accepts opt-in `limit`/`offset`** with `X-Total-Count`;
  paging parameters that are not implemented are refused rather than ignored.
- **The complexity ratchet fails when a baseline entry sits above its measured
  metric.** It previously carried silent headroom -- `_route_get` was recorded
  at 96 while the code measured 13 -- and the ratchet only fails on *increase*.

- **The complexity ratchet now measures real modules.** It tracked `cli.py`, which
  became a 160-line adapter in a CLI split, leaving 2,076 lines of CLI logic
  unguarded and 43 of 169 baseline entries resolving to nothing. Targets now
  cover 16 modules (261 → 631 functions, ~4,750 → ~13,000 LOC), and a baseline
  entry that no longer matches a measured function is a hard failure rather than
  a silently dropped guard.
- The browser harness reports which ownership check rejected an executable, and
  reports Chrome's own startup error instead of discarding its stderr. CI
  re-enables Chrome's user-namespace sandbox on the runner and tightens the Node
  tool cache, rather than passing `--no-sandbox` and weakening the pinned SEC-15
  decision.

- **The Library was reworked so the Overview leads with what needs attention.**
  The Overview hero is gone and the attention queue is the first block on the
  page; the duplicated "Observed state" panel it displaced now appears once, as
  the `Observed copies` / `Malformed` / `Unaddressable` metrics of the summary
  list. The Library uses a single 40px filter bar instead of stacked controls,
  suppresses a uniform scope or state to screen-reader-only text rather than
  repeating it on every row, holds an 11px type floor and 56px rows, and makes
  each row's primary line the scope and observed state — paths move into
  disclosures carrying a Copy button, and the `Largest:` chip row is deleted
  from every viewport. Rendered evidence for six viewports is committed at
  `.specs/evidence/ui-g8-release-1.0.2-2026-10-06/`.
  **Not yet done:** no human perceptual review, no non-Chromium engine, no
  forced-colors mode, no 200%/400% zoom, and no screen-reader pass — the
  harness renders, it does not sign off. That gate is the participant pilot in
  `docs/25-design-partner-pilot-kit.md`, which has not been run.

### Tests

- 902 tests, up from 888. New coverage: the purge invariant across ten
  enumeration orders, the registry's public routes and hash demotion, the
  orphaned-baseline-key gate, the agent-scope toggle's critical section, the
  update commit's exclusion window, the data-root upgrade path, and the Markdown
  renderer executed over 17 hostile payloads in a Node `vm` (it had been stubbed
  at 8 sites and run by no test at all).

### Package release candidate

- Prepared version 1.0.2 metadata and PyPI installation copy for the next
  release. The candidate build is verified locally and remains unpublished.

### Guided first scan and performance evidence

- Added a skippable first-scan guide for populated and empty libraries. It shows
  observed roots, one exact instance, divergent-copy evidence, and existing
  Library/Quality/read-only explanation paths without inferring a loaded winner
  or changing skills.
- Added an opt-in `skills-manager-management` skill example with dry-run-first
  inventory, exact-target preview, explicit approval, recovery checks, and
  manual installation/removal instructions. It is not auto-installed or
  included in the Python distribution.
- Extended the bounded baseline harness for cold and warm inventories of 100,
  1,000, and 10,000 actual `SKILL.md` files, with explicit incomplete-sample
  and p95 rules. The 10,000-skill run is recorded as incomplete where its
  runtime budget was reached.

### Public onboarding

- Corrected the README's comparison with the multi-agent skills CLI and
  clarified the local-candidate update boundary. Added a dated current-build
  screenshot captured with synthetic fixtures and a draft-PR route for
  contributors who cannot open an issue.

### P0 trust gate and release metadata hardening

- Fixed full-import rollback diagnostics so an `OSError` restoring a previous
  payload reports the surviving dotted backup path without masking the
  original `StoreError`.
- Added a single pinned Ruff 0.16.8 CI gate for `F821`/`F822`/`F823`, completed
  the dated Bandit 1.9.4 review, and replaced silent CLI/scope enrichment
  failures with diagnostics and bounded degradation evidence.
- Made documentation discovery deterministic across tracked Markdown,
  first-party `docs/` plans, and an explicit top-level allowlist; hardened the
  optional web opener against unsafe PATH entries.
- Migrated packaging to SPDX/PEP 639 metadata and made artifact checks verify
  `License-Expression`, `License-File`, deprecated-classifier removal, and
  byte-identical `LICENSE` content.

### Web UI robustness

Ported the remaining valid findings from the historical frontend test report:
CRLF-safe Markdown rendering, array-safe compatibility formatting, accessible
Path metadata markup, stronger chip-count contrast, visible raw-metadata
enrichment failures, and clean drained `413` responses for oversized bodies.
The current suite is **728 tests** with **222 complexity-tracked functions**.

### Final audit tail

The final five low/info audit findings are closed: frontmatter dumping now
rejects over-depth/cyclic programmatic containers (`FM-20`), template names use
canonical bounded/reserved-name validation (`FM-21`), script-risk matches are
explicitly advisory heuristics (`INS-1`), offline registry previews never
self-assert trust/hash/eligibility (`INS-2`), and the `cmd_open` report is a
verified false positive (`INFO-1`). The current suite is **721 tests** with
**219 complexity-tracked functions**. No command, Store method, schema,
dependency, or bind changed.

The remaining partial frontmatter finding (`FM-9`) is now fixed: control-bearing
keys round-trip through escaped double-quoted output, and serialized-key
collisions fail before duplicate-key documents are emitted. The current suite
is **722 tests** with **221 complexity-tracked functions**.

### Security hardening

The next six low/info audit findings are addressed. First-party GitHub Actions
are pinned to reviewed commit SHAs; the browser harness keeps Chrome's sandbox
enabled and binds its ephemeral CDP listener to loopback; and both developer
launchers skip unsafe PATH matches through a shared ownership/permission check
(`SEC-14`…`SEC-16`). Environment-selected data roots are canonicalized and
validated before use (`SEC-19`). `CODEOWNERS`, GitHub Actions Dependabot updates, and the
protected `release` environment strengthen release governance (`SEC-17`), while
`.gitignore` covers local configuration, databases, credentials, and private
keys (`SEC-18`). No product command, Store method, schema, runtime dependency,
or public bind changed.

### Frontmatter and validation

The frontmatter validator follow-up closes five low-severity audit findings:
folded `>` scalars preserve line breaks around more-indented content (`FM-13`),
Windows device names are rejected before they become paths (`FM-15`), NUL-byte
link/layout references become validation warnings instead of raw path errors
(`FM-16`), frontmatter names are checked even when no caller name is supplied
(`FM-17`), and passive "should be used when" descriptions satisfy the
use-context check (`FM-18`). The audit tracker now reads **88 fixed, 1 partial,
1 accepted, 12 open** of 102.

The follow-up also normalizes URL-decoded link and layout references so existing
targets with fragments, queries, encoded spaces, or sentence punctuation do not
produce false warnings (`FM-19`).

### Security

Batch 5 of the 2026-09-11 deep-audit remediation: the last Medium findings
(`SEC-5`…`SEC-9`) plus `SEC-13`, whose open question a real build settled. The
tracker now reads **67 fixed, 1 partial, 1 accepted, 33 open** of 102; the
remaining 33 are 3 Medium (`STORE-11`, `SCOPE-5`, `SCOPE-8`) and 30 Low/Info.
No locked constraint moved — no new CLI command,
no `Store` method, no schema change, no runtime dependency, no build step in the
web UI.

- **CSP.** `form-action 'none'` is now sent, because `form-action` does not fall
  back to `default-src`, so an injected `<form action="https://…">` can no longer
  submit (`SEC-5`). `script-src 'unsafe-eval'` stays: the vendored bundle is the
  runtime+compiler build and removing it needs precompiled render functions, i.e.
  a build step, which the locked constraints forbid. That trade-off, its cost and
  the condition that would revisit it are now documented in `docs/08-web-ui.md`
  and pinned by a test instead of being left implicit (`SEC-4`, recorded as
  *accepted*).
- **Malicious or merely unlucky uploads returned HTTP 500 with the exception
  text in the server log.** A multipart folder upload containing both `a` (a
  file) and `a/b/SKILL.md` (a directory) failed with a raw `IsADirectoryError`,
  and a NUL byte in a filename returned the interpreter's own `embedded null
  byte` message. Both are now a plain `400` naming the conflict
  (`a file and a directory share the name 'a'`), and no raw exception text
  reaches the client (`SEC-6`).
- **Release supply chain.** The `contents: write` release job no longer installs
  or executes a distribution fetched from public PyPI: every install there is
  `--no-index` against the artifacts that workflow built and attested, and the
  post-publish PyPI verification moved to a new job with `contents: read` only
  (`SEC-7`). The build backend is exactly pinned (`setuptools==84.0.0`) and the
  outer toolchain is locked and hash-verified in `requirements-build.txt`,
  installed with `--require-hashes` and used with `--no-isolation`, in both CI
  and the release workflow — so the attested bytes no longer depend on whatever
  PyPI serves on release day (`SEC-8`).
- **Vendored frontend dependency.** `check_package_data.py` records and verifies
  the vendored `vue.global.prod.js` upstream version, URL, sha256 and size, in the
  source tree and inside both built artifacts, before the optional build step —
  previously a PR could replace a 158 KB minified file that runs same-origin with
  access to every mutation endpoint with nothing to notice it (`SEC-9`).
  `.gitattributes` marks the file `-text` so line-ending translation cannot break
  the recorded hash.
- **Published sdist contents.** The sdist shipped `tests/test*.py`, and the gate
  could not see it: sdist members outside `skillsmgr/` were dropped before the
  "must never ship" policy ran, so its own regression test only ever covered a
  wheel fixture. Members are now inspected and `MANIFEST.in` prunes `tests`
  (73 → 45 members) (`SEC-13`, now fully closed).

### Fixed

Remediation of the 2026-09-11 deep audit (`DEEP-AUDIT-2026-09-11.md`), run as
four batches in the audit's own severity order: **61 finding IDs closed and 3
partially closed, out of 102** (`FM-9`; plus `SEC-5` and `SEC-13`, whose closed
halves came from `BUG-9` and `BUG-13`). Per-finding disposition is recorded in
`docs/13-audit-remediation-status-2026-09-11.md`. (The batches set out to close
46 agenda items; they closed more IDs than that, because several items covered
more than one finding.)

- **Data loss.** An indented `---` inside a multi-line frontmatter value silently
  truncated the value and promoted the remainder into the body on every write.
  An interrupt during `import`'s commit move could destroy the user's only copy of
  a skill. A skill directory holding both `SKILL.md` and `SKILL.md.disabled` was
  installed by `add` and then silently destroyed one document on the next toggle.
  A force-import could discard an already-committed `edit`. `restore`/`purge_trash`
  raced and could leave an index row `resync` could never repair.
- **Crashes on one bad document.** A sequence frontmatter root, an out-of-range
  `\U` escape, a lone surrogate, an unreadable `SKILL.md`, and a raw
  `sqlite3.OperationalError` from `create()` on a fresh data dir all failed
  loudly-but-raw or aborted whole views; each is now a clean error or a reported
  drift row.
- **Security.** `GET` routes now pass the same Host/Origin/Fetch-Metadata policy as
  mutations (closing the tracked DNS-rebinding read gap), the
  `doctor?explain=` diagnostic no longer discloses the real agent-skill inventory
  or `data_dir` and is confined to the manager's data directory, and its
  directory walk is bounded by work rather than result count.
- **Untrusted input.** A hostile `evals.json` regex could hang the CLI and freeze
  the web-UI process GIL-wide; regex assertions now run under a wall-clock budget.
  Control characters in `--metadata` keys are rejected, and both edit paths fail
  closed on a malformed document instead of emitting a second frontmatter block.
  ANSI/control characters are stripped from untrusted display fields.
- **Round-trip fidelity.** Multi-line frontmatter values now survive
  dump → parse exactly (indentation, whitespace-only lines, CR content, tabs
  before `#`, newline-only values, YAML chomping indicators).
- **Store integrity.** `purge_trash` no longer holds one write transaction across
  every directory removal; `remove(purge=True)` displaces the tree before deleting
  it, so a partial purge can never advertise a skill whose document is already
  gone; `export()` is atomic, collision-free within a second, and leaves no
  truncated archive; `export`/`tree_content_hash` no longer follow symlinks (an
  archive containing one used to be rejected by the importer); reads and `stats`
  reflect filesystem truth instead of index residue; `resync`/`db_rebuild` take
  the shared library lock; and `doctor` reports document-less directories as drift.
- **Web-app hardening.** All nine silent `except Exception: pass` blocks now
  report through the diagnostics channel and mark the affected payload as
  degraded; `HEAD` answers like `GET`; `OPTIONS`/`TRACE` return a JSON 405 with
  the standard security headers instead of a header-less HTML 501.
- **Loader and scope consistency.** Names that fail the canonical rule are listed
  but flagged unaddressable rather than erroring on click; an undecodable
  document no longer publishes replacement characters as its description; one
  rogue index row can no longer abort every global aggregate; `HOME=""` no longer
  relocates agent scopes to `/`; and a grouping directory sharing a skill's name
  no longer hides the skill beneath it.
- **Gate and hygiene.** The package-data check now refuses artifacts shipping
  tests, docs, environment files, databases or bytecode; the CI SHA-pin contract
  now covers reusable-workflow references; the mutation-lock table is bounded;
  and dead frontend/frontmatter helpers were removed.
- **Documentation truth.** `docs/04-store-api.md` now matches the implementation
  for the constructor, `list`, `create`, `edit` and the trash-timestamp regex.
- **Diagnostics and UI.** The effective-resolution diagnostic no longer over-claims
  its top-level verdict, no longer reports one file as two candidates or as its own
  shadowed copy, and shares one identity for the global scope. Two in-process web
  servers on different data dirs can no longer read or write each other's data.
  The All-skills view no longer hides same-name instances inside one recursive
  scope. The frontend remove dialog is bound to the skill it was opened for.

### Docs

- Documentation truth pass after the deep-audit remediation (no product change):
  `docs/SESSION-CONTEXT.md` no longer claims reads are not `Host`-validated
  (`SEC-1` closed that; the request policy guards `GET`/`HEAD` too) and its gate
  counts now match a real run (607 tests, 216 functions);
  `docs/03-cli-surface.md` documents the `--metadata` control-character
  rejection, the fail-closed `edit`, and the terminal-output sanitization seam;
  `docs/08-web-ui.md` documents the all-method request policy,
  `HEAD`/`OPTIONS`/`TRACE`, the `degraded` arrays, the `doctor?explain` disclosure
  boundary and `addressable: false`; `docs/01-architecture.md` records the symlink
  policy and the locking model; the security docs mark the read-path and terminal
  threats as mitigated and the remainder as open; and every `file.py:line`
  citation in the threat model, the security report and `docs/04-store-api.md` was
  replaced with a symbol name because all of them had drifted.
- The documentation gate (`check_docs.py`) now also checks HADS headers for every
  `docs/*.md`, local link **anchors**, markdown table integrity, single trailing
  newlines, `Store`/REST/CLI surface parity and the session-context file
  inventory; each new check is pinned by a regression test. Three real defects it
  found are fixed: an unescaped `|` that gave a table an extra column, a line
  starting with `#2` that rendered as a spurious H1, and eleven files that did not
  end with a newline.

### Changed

- `Store.edit` / `scopes.edit_skill` now **refuse** a document whose frontmatter is
  unparseable, instead of rewriting it (which produced a second frontmatter block).
- `sync_skill` now **refuses** to copy a skill holding a symlink that points outside
  it, and copies in-scope symlinks as links rather than following them.
- A skill cluster addressed by name now resolves to the *named* entry, so an in-root
  symlink alias no longer makes a write mutate its target.

## [1.0.1] — 2026-09-10

### Added

- Published the `skill-control-plane` 1.0.1 distribution through the controlled
  TestPyPI → PyPI → GitHub Release workflow, including provenance attestation
  and post-publish install/CRUD verification. The `skills-manager` repository,
  `skillsmgr` import package, and `skills-mgr` CLI executable remain unchanged.
- ZIP archive import for the existing `import` command and `PUT /api/import`
  route (issue #5, approved 2026-09-10): content-sniffed tar/ZIP detection,
  canonical member-name and layout allowlists, duplicate detection,
  compressed/expanded/member/path/nesting/ratio budgets, ZIP symlink-bit
  rejection, explicit contained-path extraction, and the existing staged
  commit/hash pipeline. No new CLI command, no schema change, no dependency.
- Regression corpus for the ZIP slice: round trip, traversal, absolute,
  backslash, drive-letter, symlink, duplicate, malformed central metadata,
  slash-only directory entries, per-member ratio bombs, full-import failures,
  and a live REST import.

### Fixed

- A failed staging copy no longer deletes the destination skill. Previously a
  `copytree` failure that happened before the original was moved aside was
  indistinguishable from "no original existed", so the user's skill directory
  was removed (`skillsmgr/archive.py`).
- ZIP compression-ratio budget is enforced per member as well as per archive; a
  stored incompressible member can no longer mask a later highly compressible
  one.
- `--full` imports of trash/templates are now one all-or-nothing transaction:
  every payload is validated before any mutation, each is staged and swapped
  with rollback, and failures surface as `StoreError` (REST → 400) instead of
  raw `OSError` with mixed old/new state. Restored trash names are reconciled
  into the index so `stats()`/`doctor()` agree with `trash_list()`.
- Manifest validation rejects a non-boolean `full` flag and non-plain
  `trash`/`templates` entry names before any filesystem work.
- The REST no-mutation tests compare persisted state instead of
  `Store.get()` snapshots that embed the read-time `observed_at` stamp, which
  made them fail whenever two reads straddled a UTC second boundary (seen on
  the Python 3.14 CI leg). A genuine mutation is still detected.
- The concurrency contract helper waits for worker threads with a generous
  deadline instead of a fixed 10 s per-thread join, which flaked on loaded CI
  runners while still detecting genuinely stuck threads.
- `check_package_data.py --dist-dir --install` now actually installs the exact
  artifacts it inspected; the install step used to be skipped silently.
- CI portability: the cross-platform job compiles with `python -m compileall`
  (Windows runners do not expand `skillsmgr/*.py`), `contained_path` test
  expectations resolve the root (macOS `/var` → `/private/var`), the ZIP
  backslash case asserts the contained-import invariant on Windows (where
  `zipfile` normalizes `\` to `/` inside `ZipInfo`), and the browser harness
  discovers Chrome's DevTools port from `DevToolsActivePort` with a longer
  cold-start budget and requires Node ≥ 22 for the global WebSocket (the CI
  browser job is pinned accordingly).

- Milestone 9 read-only insight foundation (`skillsmgr/insights.py`, pure stdlib-only helpers, no CLI/Store/schema/network changes): per-consumer observed views with precedence explicitly unresolved, two-way/three-way diffs, five-state ownership classification, provenance summaries, update previews with rollback flags, stage-only quarantine plans, explainable static risk scans, offline registry dry-runs gated on explicit trust, provider-neutral advisory eval plans, and a deferred signed-bundle policy. Locked by 57 red-first hermetic tests in `tests/test_insights_contracts.py` (20 foundation + 11 fail-closed + 9 round-3 strictness + 7 round-4 boundaries + 5 round-5 audit locks + 5 deep-E2E).
- Browser UX/a11y baseline: dev-only Chrome CDP viewport harness with console/runtime/network failure capture; keyboard `/`, `?`, `Esc`, and Tab dialog contracts; labelled/inert modal focus lifecycle; safer destructive defaults; live status announcements; escaped Markdown editor preview; and sync source/target/overwrite/rollback preview.
- Internal seams: CLI parser and handlers split behind `skillsmgr.cli` compatibility adapters; no-build frontend domain policy split into `webui/domain.js` before `app.js`.
- Release engineering baseline: CI now runs a 3.10–3.14 unit matrix plus a
  Linux/macOS/Windows path/archive matrix, separate unit/adversarial/package/
  docs/browser jobs with least-privilege `contents: read` permissions, and a
  build-once package gate (`check_package_data.py --dist-dir` inspects the
  exact wheel/sdist CI publishes). A tag-gated `release.yml` builds once,
  verifies the exact artifacts, attests build provenance, publishes via PyPI
  Trusted Publishing (TestPyPI then the protected `release` environment, no
  long-lived token), creates a GitHub Release, and verifies the PyPI install
  (CLI help, vendored web assets, hermetic CRUD) plus tag/version alignment.
- Cross-platform containment parity: `contained_path()` and archive member
  validation now reject Windows `\` separators and drive-letter prefixes on
  every host, with hermetic regressions proving the behavior on Linux.

- Atomic sibling-temp skill/snapshot/template writes with flush/fsync/replace,
  same-process per-document mutation serialization, rollback on index/history
  failures, doctor diagnostics for transaction artifacts and filesystem/index
  drift, SHA-256 archive content-hash verification, and a CI-backed
  `check_docs.py` documentation/source consistency gate.
- Root discovery baseline: corrected Cursor's `~/.cursor/skills` path,
  deduplicated resolved physical scope roots for aggregate counts and sync,
  and recorded the approval-gated consumer/effective-state model plus official
  discovery research.
- Scope observations now support consumer-specific recursive discovery, explicit
  root availability (`writable`, `read-only`, `missing`, `unsupported`), and
  observed instance states; precedence-based shadowing remains approval-gated.
- Preserved unknown frontmatter extensions and added derived document observations
  (portable fields, extension fields, content/metadata hashes, timestamps, and
  provenance). Extracted archive, atomic-I/O, and root-discovery policy into
  internal modules, plus root-containment into `path_safety.py`, with compatibility
  adapters.

- Archive/trash safety hardening: forced imports cannot turn invalid names into
  destructive paths; tar members are preflighted in a private temporary tree;
  duplicate, traversal, unexpected-layout, symlink, hard-link, FIFO, and other
  special members are rejected; tar extraction uses `data_filter` when
  available and a guarded regular-file/directory fallback otherwise; malformed
  trash entries are ignored consistently.
- Archive intake budgets and migration contract: tar and ZIP
  compressed/expanded/member/path/nesting/ratio limits, strict versioned
  manifests, extracted frontmatter name checks, content-based format detection,
  guarded ZIP extraction (including symlink-bit rejection), and staged per-skill
  import rollback with explicit imported/skipped reporting.
- Spec-lint+ (`validator.py`): `description_score()` (use-context + filler detection), description warnings (missing "Use … when …", vague filler), body token warning (`MAX_BODY_TOKENS=5000`, progressive-disclosure guidance), `scripts/`/`references/`/`assets/` layout check for dangling mentions.
- Cross-scope dedup: `scopes.find_duplicates()` (same-name + descriptions-differ flag), surfaced in `doctor --scope all`, `/api/doctor?scope=all`, and the doctor modal with Sync… converge buttons.
- Token budget view (verified complete): `tokens --scope all` aggregate + `largest`, `/api/stats?window=` + `/api/tokens`, frontend budget bar with window selector.
- Open-source launch kit: `README.md`, `LICENSE` (MIT), `pyproject.toml`, CI workflow, issue/PR templates, `SECURITY.md`, `ROADMAP.md`.

## [1.0.0] — 2026-09-04

### Added

- CLI (`skills-mgr`): 26 commands + `trash`/`templates`/`db` subcommands; `--json` output; exit codes 0/1/2/130.
- Agent scopes: `global`, `claude-code`, `codex`, `cursor`, `opencode`, `gemini`, `commandcode`, `agents`, merged `all` view; `sync` between scopes; scope-aware `list/view/search/doctor/stats/tokens/install`.
- Local web UI (stdlib backend, vendored Vue 3, loopback-only): CRUD, live search, trash with undo, validate/doctor/stats/history, templates, import/export, sync modal, dark theme.
- `tokens`: per-skill/scope token and context-window estimates (tiktoken when available, chars/4 fallback).
- `install`: dry-run-first wrapper over the `skills` npm package with allowlist validation.
- Filesystem-as-source-of-truth model with rebuildable SQLite index (`db rebuild`/`resync`).

### Fixed

- `validate --all` crash, PATCH `name` 500, import traversal/type/empty guards, 25 MB body caps, generic 500s, tar `filter="data"`, restore/purge timestamp handling, frontend race guards, scope-aware undo/restore.

### Security

- No critical findings. See `security_best_practices_report.md` and `skills-manager-threat-model.md`.
