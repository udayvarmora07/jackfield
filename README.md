<div align="center">

<img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/skillsmgr/webui/logo.svg" width="72" height="72" alt="">

# Sneck

**One place to inspect, sync and back up `SKILL.md` skills across your coding agents.**

A local CLI and web UI for Claude Code, Codex, Grok Build (formerly Cursor), OpenCode, Gemini CLI, Antigravity, Command Code and anything that reads `~/.agents/skills`.
No account, no telemetry, no runtime dependencies.

<img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/claude-code.svg" width="28" height="28" alt="Claude Code" title="Claude Code"> <img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/codex.png" width="28" height="28" alt="Codex" title="Codex"> <picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/cursor-light.png"><img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/cursor.png" width="28" height="28" alt="Grok Build (formerly Cursor)" title="Grok Build (formerly Cursor)"></picture> <picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/opencode-dark.svg"><img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/opencode-light.svg" width="28" height="28" alt="OpenCode" title="OpenCode"></picture> <img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/gemini-cli.png" width="28" height="28" alt="Gemini CLI" title="Gemini CLI"> <img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/command-code.svg" width="28" height="28" alt="Command Code" title="Command Code"> <img src="https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/agents/antigravity.svg" width="28" height="28" alt="Antigravity" title="Antigravity">

Agent names and logos belong to their owners. Sneck is not made or endorsed by them.

[![CI](https://github.com/udayvarmora07/jackfield/actions/workflows/ci.yml/badge.svg)](https://github.com/udayvarmora07/jackfield/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/skill-control-plane.svg)](https://pypi.org/project/skill-control-plane/)
[![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue.svg)](https://github.com/udayvarmora07/jackfield/blob/main/pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/udayvarmora07/jackfield/blob/main/LICENSE)
[![Dependencies: none](https://img.shields.io/badge/runtime%20deps-0-brightgreen.svg)](https://github.com/udayvarmora07/jackfield/blob/main/pyproject.toml)

[Install](#install) · [Quickstart](#quickstart) · [Web UI](#the-web-ui) · [Recipes](#recipes) · [Privacy](#what-it-will-not-do-and-what-leaves-your-machine) · [Docs](#documentation-map) · [Contributing](#contributing)

![Skills table in light mode](https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/paper-skills-light.png)

![Skills table in dark mode](https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/paper-skills-dark.png)

![Skills table on a phone](https://raw.githubusercontent.com/udayvarmora07/jackfield/main/docs/images/paper-skills-phone.png)

<sub>Skills table views captured with synthetic fixtures. No personal skills are shown.</sub>

</div>

> **Names at a glance.** Sneck was called Jackfield until December 2026, and Skills Manager before that. The command is `sneck`; `jackfield` and `skills-mgr` still work as aliases. The `skill-control-plane` distribution is available on PyPI; release 1.0.2 installs only `skills-mgr`. The one-command installer creates a `sneck` alias for it; `pipx install` and `pip install` of 1.0.2 give you only `skills-mgr` (check with `skills-mgr --version`). The next release ships all three commands and also keeps an existing library in `~/.local/share/jackfield` working and reads the older `JACKFIELD_*` variables. The Python import package remains `skillsmgr`; `~/.local/share/skills-manager` and `SKILLS_MANAGER_*` keep working.

---

## Table of contents

- [Why this exists](#why-this-exists)
- [Features](#features)
- [Install](#install)
- [Quickstart](#quickstart)
- [Core ideas in 60 seconds](#core-ideas-in-60-seconds)
- [Agent scopes](#agent-scopes)
- [The web UI](#the-web-ui)
- [Recipes](#recipes)
- [AI assist (optional, bring your own key)](#ai-assist-optional-bring-your-own-key)
- [What it will not do, and what leaves your machine](#what-it-will-not-do-and-what-leaves-your-machine)
- [How it works](#how-it-works)
- [Troubleshooting and FAQ](#troubleshooting-and-faq)
- [Documentation map](#documentation-map)
- [Contributing](#contributing)
- [Security](#security)
- [Roadmap](#roadmap)
- [License](#license)

---

## Why this exists

[Agent Skills](https://agentskills.io) (`SKILL.md` folders) are an open format that many coding agents now load. Once you use more than one agent, the skills pile up in several places:

- **Copies drift.** The same skill sits in `~/.claude/skills`, `~/.codex/skills` and `~/.agents/skills`. You fix one copy and forget the others.
- **Skills fail silently.** A byte-order mark, an unquoted `:` in the frontmatter or a listing over the agent's budget can make an agent skip or truncate a skill. Nothing tells you.
- **Mistakes are hard to undo.** A bad edit or a deleted folder has no history and no trash.

Sneck inventories copies in supported skill folders. It shows where they differ and flags what an agent may skip. Edits keep snapshots, and ordinary removals go to trash for recovery.

**How it relates to other tools.** [Vercel's `skills` CLI](https://github.com/vercel-labs/skills) installs and updates skills from a source into many agents. This project manages the copies you already have: it inspects them, compares them, keeps them in sync and recovers them. The two work together, and `sneck install` can call the `skills` CLI for you.

## Features

| | |
|---|---|
| **See your skill copies** | One inventory across supported agent folders, with duplicates, drift and broken copies marked. |
| **Lint what agents silently skip** | `validate` and `doctor --hygiene` flag malformed frontmatter, oversized bodies, dead links, vague descriptions, ignored keys and listing-budget overflow for Claude Code and Codex. |
| **Sync on purpose** | Copy a skill from one agent to others. Overwrites are explicit, and a snapshot of the old copy is kept. |
| **Recover previous copies** | Restore from trash or an edit snapshot, and export a full backup. |
| **Review before you update** | Updating from a folder or the [skills.sh](https://skills.sh) registry shows a diff, validation and advisory risk findings, then waits for your approval. |
| **Explain agent behaviour** | `doctor --explain` identifies likely copies from documented discovery rules and flags ambiguous cases. |
| **Budget context** | `tokens` shows how much of a model's context window your skills take. |
| **Local web UI** | A full interface on `127.0.0.1`, vendored Vue, nothing to build, works offline. |
| **Optional AI checks** | Bring your own key to test whether a skill gets picked, tighten descriptions and get review briefings. Off by default. (from the next release) |
| **Zero dependencies** | Python standard library only. |

## Install

PyPI publishes the latest release (1.0.2). This guide also marks features that
arrive in the next release. [Release history](https://github.com/udayvarmora07/jackfield/releases)

### One command

Linux and macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/udayvarmora07/jackfield/main/install.sh | sh
```

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/udayvarmora07/jackfield/main/install.ps1 | iex"
```

The installer reuses an existing Sneck installation, otherwise `uv`, `pipx` or
a private virtual environment under `~/.local/share/skill-control-plane`
(Windows: `%LOCALAPPDATA%\skill-control-plane`). It creates a `sneck` alias
beside `skills-mgr` when the installed release does not ship `sneck` yet, and
never edits your PATH, shell start-up files or skills. If the private method
finds no Python 3.11 or newer with `venv` and `pip`, it downloads a private
Python 3.13 (about 20-32 MB, SHA-256 checked) into the same folder.

Then open the app:

```bash
sneck webui
```

Check the installed version with `sneck --version`.

If your shell answers "command not found", `~/.local/bin` is not on your PATH.
Use the full command the installer printed as its next step, or add the
`export PATH=...` line it printed to your shell's start-up file.

Prefer to read it first? Download [`install.sh`](https://github.com/udayvarmora07/jackfield/blob/main/install.sh) or [`install.ps1`](https://github.com/udayvarmora07/jackfield/blob/main/install.ps1), look at it, then run it.

| Option (`install.sh` / `install.ps1`) | What it does |
|---|---|
| `--with-tiktoken` / `-WithTiktoken` | Also install `tiktoken` for exact token counts. It downloads one encoding file on first use. |
| `--version 1.0.2` / `-Version 1.0.2` | Install that release instead of the latest. |
| `--source` / `-Source` | Install the current `main` branch from GitHub instead of PyPI. |
| `--from SPEC` / `-From SPEC` | Install from a local checkout, a URL or a wheel. |
| `--method uv\|pipx\|venv` / `-Method …` | Pick the method instead of reusing an existing install or the first one available. |
| `--dry-run` / `-DryRun` | Print the commands, change nothing. |
| `--uninstall` / `-Uninstall` | Remove what the installer put there. Your skills and the manager's data stay. |

Pass options to the piped form like this:

```bash
curl -fsSL https://raw.githubusercontent.com/udayvarmora07/jackfield/main/install.sh | sh -s -- --with-tiktoken
```

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/udayvarmora07/jackfield/main/install.ps1))) -WithTiktoken
```

### With pipx or pip

```bash
pipx install skill-control-plane   # isolated app environment
# or
pip install skill-control-plane
```

The published 1.0.2 release installs only the `skills-mgr` command; check it
with `skills-mgr --version`. The one-command installer above also creates a
`sneck` alias for that release. The next release adds `sneck` and `jackfield`
to the package itself.

<details>
<summary><b>Run from source instead</b></summary>

```bash
git clone https://github.com/udayvarmora07/jackfield
cd jackfield
python3 -m skillsmgr --help   # nothing to install; stdlib only
```

Anywhere this README says `sneck`, you can use `python3 -m skillsmgr`.

</details>

## Quickstart

Start by inventorying the folders and copies Sneck can see. These
commands leave your skill files untouched.

```bash
sneck scopes
sneck list --scope all
```

### Try recovery with a sample skill

The following commands create a separate manager library, move a sample skill
to trash, and restore it. They act on the manager library under the temporary
directory. Print the restored document to verify the sample is back.

Linux and macOS:

```bash
demo=$(mktemp -d)
sneck --data-dir "$demo" create demo-review -d "Reviews a sample change. Use when trying Sneck." --body "Check the sample diff before approval."
sneck --data-dir "$demo" remove demo-review --trash
sneck --data-dir "$demo" restore demo-review
sneck --data-dir "$demo" view demo-review --raw
```

Windows (PowerShell):

```powershell
$demo = Join-Path ([System.IO.Path]::GetTempPath()) ('skillsmgr-demo-' + [guid]::NewGuid())
[void] [System.IO.Directory]::CreateDirectory($demo)
sneck --data-dir "$demo" create demo-review -d "Reviews a sample change. Use when trying Sneck." --body "Check the sample diff before approval."
sneck --data-dir "$demo" remove demo-review --trash
sneck --data-dir "$demo" restore demo-review
sneck --data-dir "$demo" view demo-review --raw
```

`--data-dir` selects the manager library for a command. Agent scopes still
refer to the real agent folders. The sample only uses the manager's global
scope. You can delete the temporary directory when you finish.

To inspect your real skills in the browser, use the [web UI](#the-web-ui).

## Core ideas in 60 seconds

1. **The filesystem is the truth.** A skill is a folder holding `SKILL.md`. The manager's library lives under `~/.local/share/skills-manager/skills/` in 1.0.2 and `~/.local/share/sneck/skills/` from the next release. A SQLite file next to it is only a search index, and `sneck db rebuild` regenerates it at any time.
2. **Scopes are places.** `global` is the manager's own library. Every other scope is an agent's own skill folder, and the tool reads and writes it directly. See [Agent scopes](#agent-scopes).
3. **Disabled means renamed.** Disabling turns `SKILL.md` into `SKILL.md.disabled` in place, so agents stop loading the skill and nothing is lost.
4. **Nothing disappears.** `remove` moves a skill to trash, and `restore` brings it back. `--purge` is the only permanent delete.
5. **Review, then apply.** Updates and registry installs create a short-lived review with a diff and findings. Nothing is written until you approve that exact review.
6. **Evidence, not verdicts.** Risk and hygiene findings are advisory. The tool never calls a skill "safe", and it never guesses an agent's load order where the vendor has not documented one.

## Agent scopes

| Scope id | Folder | Read by |
|---|---|---|
| `global` (default) | `~/.local/share/sneck/skills/` | the manager's own library |
| `claude-code` | `~/.claude/skills` | Claude Code |
| `codex` | `~/.codex/skills` | Codex |
| `cursor` | `~/.cursor/skills` | Grok Build (formerly Cursor) |
| `opencode` | `~/.config/opencode/skills` | OpenCode |
| `gemini` | `~/.gemini/skills` | Gemini CLI, and the Antigravity terminal |
| `antigravity` | `~/.gemini/config/skills` | Antigravity (from the next release) |
| `commandcode` | `~/.commandcode/skills` | Command Code (from the next release) |
| `agents` | `~/.agents/skills` | Codex, Command Code, OpenCode and other tools that read the shared folder |
| `all` | every scope above, merged | read-only combined view |

Project-local folders (for example `<project>/.claude/skills`) appear as extra scopes when present. `sneck scopes` lists what exists on your machine.

`list`, `view`, `search`, `doctor` and `stats` take `--scope`. `sync` copies between scopes, and `tokens` and `install` have their own `--scope` meanings. Details: [CLI reference](https://github.com/udayvarmora07/jackfield/blob/main/docs/03-cli-surface.md).

## The web UI

```bash
sneck webui                 # http://127.0.0.1:8765 and opens your browser
sneck webui --no-browser    # server only
sneck webui --port 9000     # another port
```

| Page | What you do there |
|---|---|
| **Overview** | See counts, scopes and a short guide to the first scan. |
| **Library** | Browse skills and observed agent copies, then read, edit, validate, sync or remove them. |
| **Profiles** | Review and apply reusable skill profiles. |
| **Workspaces** | Inspect consumers and projects and their adapter observations. |
| **Install** | Install via a runner or from the skills.sh registry, with a review step. |
| **Recovery** | Review trash, source snapshots, history, backups and imports. |
| **Quality** | Review validity, provenance and size evidence without collapsing it into a score. |
| **Settings** | Theme, text size and local preferences. |

The next release groups these into four places: Skills, Needs attention, Trash & backups and Advanced. On a phone they sit in a bottom tab bar.

Press <kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>K</kbd> for the command palette and <kbd>?</kbd> for shortcuts.

> ⚠️ **The web UI has no login.** It binds to `127.0.0.1`, and that binding is its only security boundary. Any program on your machine can reach it. Never forward, tunnel or publish the port. See the [threat model](https://github.com/udayvarmora07/jackfield/blob/main/skills-manager-threat-model.md).

<details>
<summary><b>Open it as a desktop window</b></summary>

The optional `desktop_launcher.py` (repository only, not in the package) opens the same UI in a chromeless Chromium app window, and falls back to your browser:

```bash
python3 desktop_launcher.py
```

</details>

<details>
<summary><b>Build on top of it (REST API)</b></summary>

The same server is a JSON REST API for local scripts and editor extensions. Call it at `127.0.0.1` or `localhost` (same port) from a host process, not from a web page. Contract: [docs/08-web-ui.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/08-web-ui.md#local-client-integration-contract-non-browser-clients--issue-8).

</details>

## Recipes

<details open>
<summary><b>Find and fix copies that drifted apart</b></summary>

```bash
sneck doctor --scope all                     # same-name skills in several places; flags differing descriptions
sneck doctor --hygiene --scope all           # also flags copies whose bodies differ (divergent-name)
sneck view deploy-staging --scope claude-code
sneck sync deploy-staging --from claude-code --to agents --force   # old copy is snapshotted first
```

In the web UI, use **Skills** to inspect copies and **Needs attention** to review differences.

</details>

<details>
<summary><b>Find out why an agent ignores a skill</b></summary>

```bash
sneck validate --all
sneck doctor --hygiene --scope all
sneck doctor --explain claude-code --project . --skill deploy-staging
```

The hygiene report covers frontmatter that agents' parsers silently drop, an estimate of the Claude Code and Codex skill listings against their budgets, files OpenCode would truncate, and `~/.agents/skills` entries Claude Code cannot see.

</details>

<details>
<summary><b>Turn a skill off without deleting it</b></summary>

```bash
sneck disable deploy-staging     # SKILL.md -> SKILL.md.disabled
sneck enable  deploy-staging
```

On the command line `disable`/`enable` act on the manager library; turn a copy in an agent folder on or off from the web UI's Skills page.

</details>

<details>
<summary><b>Undo a removal or a bad edit</b></summary>

```bash
sneck remove deploy-staging      # goes to trash
sneck trash list
sneck restore deploy-staging

sneck history deploy-staging     # lists retained snapshot ids
sneck restore deploy-staging --snapshot <ID>
```

</details>

<details>
<summary><b>Back up and move to another machine</b></summary>

```bash
sneck export --full --dest skills-backup.tar.gz   # skills, trash, templates and catalog metadata
sneck import skills-backup.tar.gz --full          # on the other machine
```

A full export holds skills, trash, templates and catalog metadata. It does not
hold archived skills (`archive/`), edit snapshots or agent folders.

Archives are checked before anything is written: size limits, path traversal, links and a versioned manifest.

</details>

<details>
<summary><b>Update a skill safely from a folder</b></summary>

```bash
sneck update preview deploy-staging --from ./deploy-staging-v2   # diff + validation + risk, writes nothing
sneck update apply   deploy-staging <REVIEW_ID> --yes            # snapshot, then atomic swap
sneck update snapshots deploy-staging                            # rollback points
```

</details>

<details>
<summary><b>Install from the skills.sh registry with a review step</b></summary>

```bash
sneck install --search "react native"
sneck install --fetch vercel-labs/skills/find-skills --json        # download + review, nothing installed
sneck install --fetch --review <REVIEW_ID> --trust-confirmed       # commit exactly what you reviewed
```

Or hand off to the `skills` CLI, previewing first:

```bash
sneck install vercel-labs/agent-skills --dry-run
```

Background and limits: [ADR-005](https://github.com/udayvarmora07/jackfield/blob/main/docs/ADR-005-registry-network-and-provenance.md).

</details>

<details>
<summary><b>Lint skills in CI</b></summary>

A copy-paste pull-request check built on `sneck validate --path`: [docs/36-skill-ci-recipe-2026-11-08.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/36-skill-ci-recipe-2026-11-08.md).

</details>

<details>
<summary><b>Measure whether a skill actually helps (evals)</b></summary>

Put an [`evals/evals.json`](https://agentskills.io/skill-creation/evaluating-skills) inside the skill, then:

```bash
sneck validate deploy-staging --evals
sneck validate deploy-staging --evals-run runs.json   # grades with/without-skill outputs
```

Scores are written as files under the data directory. They are advisory and never block an install or edit. See [ADR-003](https://github.com/udayvarmora07/jackfield/blob/main/docs/ADR-003-registry-bridge-and-eval-harness.md).

</details>

## AI assist (optional, bring your own key)

AI features arrive in the next release. They are **off until you choose a provider**
in the web UI (**Tools → AI assist → Settings**). Supported providers: Anthropic, OpenAI-compatible endpoints (OpenAI, OpenRouter, Gemini's compatibility endpoint) and local models through Ollama or LM Studio.

- **Trigger test:** does the agent pick the right skill for a given prompt?
- **Improve a description:** proposals verified on held-out prompts, applied only through a normal edit.
- **Overlap check, listing-budget fit, porting notes, risk-finding explainer, ask your library, draft a skill, conciseness advice, profile suggestions.**

Guard rails: environment-variable keys take precedence, and a stored key is never returned by the API. Every call runs against per-run and per-day token caps that you set. Every page offers an estimate mode that sends nothing. Model output is never written to a skill without your explicit, snapshot-backed approval.

From the CLI or CI (estimate by default; `--run` sends):

```bash
sneck ai trigger-test --scope claude-code --saved --json   # from the next release
```

Details: [AI CLI/CI contract](https://github.com/udayvarmora07/jackfield/blob/main/docs/42-ai-cli-ci-2026-11-09.md) and [AI features research](https://github.com/udayvarmora07/jackfield/blob/main/docs/39-ai-features-research-and-catalogue-2026-11-09.md).

## What it will not do, and what leaves your machine

Checked against the source. Only `skillsmgr/registry.py` and the optional AI client open network connections themselves. Every other connection below comes from a program you chose to run.

It will **not**:

- send telemetry, analytics, crash reports or update checks;
- run in the background or install a daemon;
- write an agent's native settings files without a reviewed preview: from the next release, `native-profile apply` writes the selected project's native skill settings and `picker install` adds one prompt hook to the user settings file, both only after a read-only preview and a matching plan token; outside those reviewed commands, native settings files (Claude Code settings, OpenCode permissions, Codex `config.toml` and similar) are read for display only;
- pick a winner where an agent's loading order is undocumented;
- delete a skill outright unless you ask it to purge (removal goes to trash);
- listen on anything but loopback.

Network traffic happens **only** in these cases:

| When | Where it goes | What is sent |
|---|---|---|
| You browse, search or fetch from the registry | `https://skills.sh` only; other hosts and redirects are refused | The query or skill id, plus `SKILLS_MANAGER_REGISTRY_TOKEN` / `VERCEL_OIDC_TOKEN` if you set one (the next release also reads `SNECK_REGISTRY_TOKEN`) |
| You run a package install (`install SOURCE` without `--dry-run`/`--preview`) | Whatever `npx`/`pnpm`/`yarn`/`bunx skills add` contacts | Decided by that tool, not by this one |
| You turn on AI assist and run a check (from the next release) | The provider and endpoint you configured | The prompts, skill names and descriptions (and, for some checks, skill bodies) that the check shows you in estimate mode |
| You opt into the SkillSpector scan (`--external-scan`) (from the next release) | `api.osv.dev`, from SkillSpector | Declared dependency names |
| You opt into its LLM mode (`--external-scan-llm`) (from the next release) | The LLM provider you configured | Skill file contents, using your own key from the environment |
| `tiktoken` is installed (optional) | tiktoken's download host, once, then cached | A request for the `cl100k_base` encoding file |

`webui` also opens your default browser on the local URL. Pass `--no-browser` to skip that.

## How it works

```text
 sneck (CLI)        web UI (Vue, vendored)
        │                       │  JSON over 127.0.0.1
        └───────────┬───────────┘
                    ▼
         Store  +  scopes layer           ← one code path for both front-ends
           │              │
           ▼              ▼
  manager library    agent folders        ← the filesystem is the source of truth
  (SKILL.md files)   (~/.claude/skills, ~/.agents/skills, …)
           │
           ▼
   SQLite index (rebuildable cache, never authoritative)
```

- **Data directory:** in the published 1.0.2 release the manager library lives under `~/.local/share/skills-manager` (`$SKILLS_MANAGER_DATA` overrides the base; `$XDG_DATA_HOME` is honoured). From the next release the base follows `$SNECK_DATA` → `$XDG_DATA_HOME` → `~/.local/share`, then `/sneck` (an existing `/jackfield` or pre-rename `/skills-manager` is used in place and never moved; `$JACKFIELD_DATA` and `$SKILLS_MANAGER_DATA` are still read, in that order). It holds `skills/`, `trash/`, `backups/`, `templates/`, `snapshots/` and the index. Unsafe roots (shared or world-writable) are refused. `--data-dir PATH` overrides the location for one command.
- **Locking:** a CLI process and a web UI process on the same data directory exclude each other through advisory file locks.
- **Safety:** every skill name is validated before it becomes a path, and every path is checked to stay inside its root. Uploads and archives are size-bounded. Skill text is escaped everywhere it is displayed.

Deeper reading: [architecture](https://github.com/udayvarmora07/jackfield/blob/main/docs/01-architecture.md) · [modules](https://github.com/udayvarmora07/jackfield/blob/main/docs/02-modules.md) · [Store API and schema](https://github.com/udayvarmora07/jackfield/blob/main/docs/04-store-api.md).

## Troubleshooting and FAQ

<details>
<summary><b>"unsafe data root: … is writable by another user"</b></summary>

The data root (the base folder: `$SKILLS_MANAGER_DATA`, `$XDG_DATA_HOME`, or
`~/.local/share` in 1.0.2) must not be writable by other users. Run the exact
command the message prints, for example:

```bash
chmod 700 ~/.local/share/skills-manager
```

</details>

<details>
<summary><b><code>doctor</code> reports index drift</b></summary>

The SQLite index is a cache. Rebuild it from the files:

```bash
sneck db resync     # or: sneck db rebuild
```

</details>

<details>
<summary><b>The web UI answers 403</b></summary>

Use `http://127.0.0.1:<port>` or `http://localhost:<port>` with the port the server printed. A 403 means another port, a different hostname (including look-alikes such as `localhost.example`) or a cross-origin request; the server only accepts its own loopback host and same-origin requests.

</details>

<details>
<summary><b>Port 8765 is already in use</b></summary>

```bash
sneck webui --port 9000
```

</details>

<details>
<summary><b>Does disabling a skill here change Claude Code's <code>skillOverrides</code>?</b></summary>

No. Disabling renames the file. Native settings are shown read-only in the skill detail, so you can see both.

</details>

<details>
<summary><b>Is my data uploaded anywhere?</b></summary>

No, unless you use one of the opt-in features listed in [what leaves your machine](#what-it-will-not-do-and-what-leaves-your-machine).

</details>

<details>
<summary><b>Exit codes and machine-readable output</b></summary>

`0` ok · `1` error · `2` usage · `130` interrupted. Most commands accept `--json`. See the full [CLI reference](https://github.com/udayvarmora07/jackfield/blob/main/docs/03-cli-surface.md).

</details>

## Documentation map

| If you want to… | Read |
|---|---|
| Learn every command and flag | [docs/03-cli-surface.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/03-cli-surface.md) |
| Understand the design | [docs/01-architecture.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/01-architecture.md) |
| Use the REST API or web UI internals | [docs/08-web-ui.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/08-web-ui.md) |
| Migrate hand-managed skill folders safely | [docs/17-adoption-and-distribution.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/17-adoption-and-distribution.md) |
| See why decisions were made | the `docs/ADR-*.md` files, starting at [docs/README.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/README.md) |
| Know what changed in each release | [CHANGELOG.md](https://github.com/udayvarmora07/jackfield/blob/main/CHANGELOG.md) |
| Work on the code with an AI agent | [AGENTS.md](https://github.com/udayvarmora07/jackfield/blob/main/AGENTS.md) and [docs/SESSION-CONTEXT.md](https://github.com/udayvarmora07/jackfield/blob/main/docs/SESSION-CONTEXT.md) |

An agent-facing management skill ships inside the package at `skillsmgr/examples/sneck-management/`. Copy it into your agent's skills folder to let the agent drive this tool with preview-first, approval-gated steps.

## Contributing

Contributions are welcome. Bug reports, new agent scopes, validation rules, UI polish and tests are especially useful. Start with [CONTRIBUTING.md](https://github.com/udayvarmora07/jackfield/blob/main/CONTRIBUTING.md), which covers setup and every check CI runs.

```bash
git clone https://github.com/udayvarmora07/jackfield && cd jackfield
python3 -m unittest discover -s tests   # stdlib only, no network
python3 smoke_store.py && python3 smoke_web.py
python3 check_docs.py && python3 check_complexity.py
```

The project holds a few deliberate constraints, and changes to them need maintainer approval:

1. The filesystem stays the source of truth.
2. The SQLite schema stays unchanged.
3. The CLI stays stdlib-only.
4. The web UI keeps a stdlib backend, no build step for users, no new runtime dependencies and a loopback bind.
5. No new CLI commands or Store methods without approval. Propose them in an [issue](https://github.com/udayvarmora07/jackfield/issues) or a draft PR first.

## Security

Please report vulnerabilities privately, as described in [SECURITY.md](https://github.com/udayvarmora07/jackfield/blob/main/SECURITY.md). Design notes: [threat model](https://github.com/udayvarmora07/jackfield/blob/main/skills-manager-threat-model.md) · [security review](https://github.com/udayvarmora07/jackfield/blob/main/security_best_practices_report.md) · [static analysis policy](https://github.com/udayvarmora07/jackfield/blob/main/docs/STATIC-ANALYSIS.md). Release artifacts are built with a hash-pinned toolchain and carry build provenance attestations.

## Roadmap

See [ROADMAP.md](https://github.com/udayvarmora07/jackfield/blob/main/ROADMAP.md) for what is shipped, what is next and what is still a proposal.

## License

[MIT](https://github.com/udayvarmora07/jackfield/blob/main/LICENSE). Built on the open [Agent Skills](https://agentskills.io) format. Thanks to everyone who files issues and shares skills.
