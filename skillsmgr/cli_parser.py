"""Private CLI parser construction; ``skillsmgr.cli`` keeps the canonical :func:`build_parser`."""

from __future__ import annotations

import argparse
import difflib
from pathlib import Path

from . import __version__
from .ai_limits import DEFAULT_MAX_CASES, DEFAULT_MAX_PAIRS, DEFAULT_VOTES, MAX_REPEATS, MAX_SEED, MAX_TRIALS
from .lazy import LazyCallables
from .limits import DEFAULT_PORT, HISTORY_DEFAULT_LIMIT
from .picker_agents import AGENTS as _PICKER_AGENTS
from .tokens import WINDOWS

_WINDOW_HELP = "context window: " + ", ".join(f"{name} ({size:,})" for name, size in WINDOWS.items())
lifecycle = LazyCallables(".cli_lifecycle")
picker_cli = LazyCallables(".cli_picker")


def add_scope_arg(parser) -> None:
    parser.add_argument(
        "--scope",
        metavar="SCOPE",
        default="global",
        help="scope: global, all, or an agent id (claude-code, codex, cursor, opencode, gemini, antigravity, commandcode, agents). Default: global",
    )


def _port_number(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("port must be a whole number from 0 to 65535") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be from 0 to 65535")
    return port


def _seed_number(value: str) -> int:
    try:
        seed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"seed must be a whole number from 0 to {MAX_SEED}") from None
    if not 0 <= seed <= MAX_SEED:
        raise argparse.ArgumentTypeError(f"seed must be from 0 to {MAX_SEED}")
    return seed


def _add_ai_parser(sub, commands) -> None:
    ai = sub.add_parser("ai", help="estimate or run advisory AI checks")
    ai_sub = ai.add_subparsers(dest="ai_command", metavar="ACTION")
    p = ai_sub.add_parser("trigger-test", help="test saved routing prompts (no send without --run)")
    add_scope_arg(p)
    p.add_argument("--saved", action="store_true", required=True, help="use this scope's saved regression prompts")
    p.add_argument("--repeats", type=int, choices=range(1, MAX_REPEATS + 1), default=1)
    p.add_argument("--seed", type=_seed_number, default=0, help="listing-order seed; provider output can vary")
    p.add_argument("--run", action="store_true", help="send prompts and listing to the configured provider")
    p.add_argument("--baseline", metavar="RUN_ID", help="compare this saved run; default: latest saved-prompt run")
    p.add_argument("--fail-on-regression", action="store_true", help="with --run: require a comparable baseline and fail on observed loss")
    p.add_argument("--json", action="store_true", help="versioned JSON evidence (includes prompt text)")
    p.set_defaults(func=commands["cmd_ai"])
    p = ai_sub.add_parser("ablate", help="test whether a library skill or one section earns its place (no send without --run)")
    p.add_argument("name", help="library skill with evals/evals.json cases")
    p.add_argument("--section", type=int, metavar="N", help="section number from the estimate; default: the whole skill")
    p.add_argument("--trials", type=int, choices=range(1, MAX_TRIALS + 1), default=3)
    p.add_argument("--max-cases", type=int, default=DEFAULT_MAX_CASES, metavar="N")
    p.add_argument("--placebo", action="store_true", help="also run with same-length neutral filler in its place")
    p.add_argument("--run", action="store_true", help="send the skill and eval prompts to the configured provider")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_ai"])
    p = ai_sub.add_parser("conflicts", help="find instructions that may contradict CLAUDE.md/AGENTS.md (no model unless --judge --run)")
    add_scope_arg(p)
    p.add_argument("--project", metavar="PATH", help="also read this project's CLAUDE.md, AGENTS.md and GEMINI.md")
    p.add_argument("--judge", action="store_true", help="ask the configured model about the top candidates (estimate without --run)")
    p.add_argument("--max-pairs", type=int, default=DEFAULT_MAX_PAIRS, metavar="N")
    p.add_argument("--votes", type=int, choices=(2, 3), default=DEFAULT_VOTES, help="2: both orders; 3: both orders and a repeat")
    p.add_argument("--run", action="store_true", help="with --judge: send the quoted lines to the configured provider")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_ai"])


def _lifecycle_action(parser, handler):
    parser.add_argument("--json", action="store_true")
    parser.set_defaults(func=handler)
    return parser


def _native_flags(parser):
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--agent", required=True)
    request = parser.add_mutually_exclusive_group(required=True)
    request.add_argument("--off", action="append", metavar="NAME")
    request.add_argument("--profile", metavar="NAME", help="use the saved profile's native off list")


def _register_lifecycle_commands(sub):
    usage = sub.add_parser("usage", help="manage opt-in transcript counts")
    usage_sub = usage.add_subparsers(dest="usage_action", required=True)
    p = _lifecycle_action(usage_sub.add_parser("enable", help="grant consent for specified agents"), lifecycle.usage_command)
    p.add_argument("--agent", action="append", required=True)
    p = _lifecycle_action(usage_sub.add_parser("disable", help="revoke consent"), lifecycle.usage_command)
    select = p.add_mutually_exclusive_group()
    select.add_argument("--agent", action="append")
    select.add_argument("--purge", action="store_true", help="revoke all consent and erase aggregate counts")
    p = _lifecycle_action(usage_sub.add_parser("report", help="show counts and coverage"), lifecycle.usage_command)
    p.add_argument("--agent", action="append")
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--refresh", action="store_true", help="scan previously consented transcript roots")

    lock = sub.add_parser("lock", help="verify or update a Vercel project skill lockfile")
    lock_sub = lock.add_subparsers(dest="lock_action", required=True)
    p = _lifecycle_action(lock_sub.add_parser("verify", help="check locked skills against installed files"), lifecycle.lock_verify)
    p.add_argument("--project", required=True, type=Path)
    p = _lifecycle_action(lock_sub.add_parser("write", help="preview or apply edits to named skill entries"), lifecycle.lock_write)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("names", nargs="+")
    p.add_argument("--source", action="append", default=[], metavar="NAME=PATH")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the preview (default)")
    mode.add_argument("--plan-id", help="apply the matching preview")
    p = _lifecycle_action(lock_sub.add_parser("undo", help="restore the preimage if the lockfile still matches"), lifecycle.lock_undo)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--plan-id", required=True)

    native = sub.add_parser("native-profile", help="review project-specific native skill settings")
    native_profile_sub = native.add_subparsers(dest="native_action", required=True)
    p = _lifecycle_action(native_profile_sub.add_parser("preview", help="show a settings change or a manual alternative"), lifecycle.native_change)
    _native_flags(p)
    p = _lifecycle_action(native_profile_sub.add_parser("apply", help="apply a matching settings preview"), lifecycle.native_change)
    _native_flags(p)
    p.add_argument("--plan-id", required=True)
    p = _lifecycle_action(native_profile_sub.add_parser("undo", help="restore the recorded preimage"), lifecycle.native_change)
    p.add_argument("--backup-id", required=True)

    archive = sub.add_parser("archive", help="review activity and archive library skills")
    archive_sub = archive.add_subparsers(dest="archive_action", required=True)
    p = _lifecycle_action(archive_sub.add_parser("candidates", help="review observed activity and pins"), lifecycle.archive_candidates_command)
    add_scope_arg(p)
    p.add_argument("--days", type=int, default=90)
    p = _lifecycle_action(archive_sub.add_parser("pin", help="preview or apply a pin"), lifecycle.pin_change)
    _pin_flags(p)
    p.add_argument("--note", default="")
    p = _lifecycle_action(archive_sub.add_parser("unpin", help="preview or remove a pin"), lifecycle.pin_change)
    _pin_flags(p)
    p = _lifecycle_action(archive_sub.add_parser("undo-pin", help="restore the previous pin state"), lifecycle.undo_pin)
    p.add_argument("--plan-id", required=True)
    p = _lifecycle_action(archive_sub.add_parser("apply", help="preview or archive one library skill"), lifecycle.archive_apply)
    p.add_argument("name")
    p.add_argument("--plan-id", help="archive the exact reviewed copy")
    p = _lifecycle_action(archive_sub.add_parser("restore", help="return one exact archive to the library"), lifecycle.archive_restore)
    p.add_argument("archive_id")


def _pin_flags(parser):
    parser.add_argument("name")
    add_scope_arg(parser)
    parser.add_argument("--plan-id", help="apply the matching preview")


def _register_picker_commands(sub):
    picker = sub.add_parser("picker", help="install and check the local skill picker hook")
    picker_sub = picker.add_subparsers(dest="picker_action", required=True)
    p = _lifecycle_action(picker_sub.add_parser("preview", help="show the hook change and plan token"), picker_cli.picker_command)
    p.add_argument("--agent", required=True, choices=_PICKER_AGENTS)
    p = _lifecycle_action(picker_sub.add_parser("install", help="install a matching hook preview"), picker_cli.picker_command)
    p.add_argument("--agent", required=True, choices=_PICKER_AGENTS)
    p.add_argument("--plan", required=True, metavar="TOKEN")
    p = _lifecycle_action(picker_sub.add_parser("remove", help="remove Sneck's picker hook entry"), picker_cli.picker_command)
    p.add_argument("--agent", required=True, choices=_PICKER_AGENTS)
    p = _lifecycle_action(picker_sub.add_parser("status", help="report picker install and health without writing"), picker_cli.picker_command)
    p.add_argument("--agent", choices=_PICKER_AGENTS)
    p = _lifecycle_action(picker_sub.add_parser("test", help="try the picker with one prompt"), picker_cli.picker_command)
    p.add_argument("prompt", nargs="?")
    p.add_argument("--agent", required=True, choices=_PICKER_AGENTS)


class _SuggestingParser(argparse.ArgumentParser):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if hasattr(self, "suggest_on_error"):
            self.suggest_on_error = True

    def _check_value(self, action, value):
        """Python before 3.14 has no ``suggest_on_error``."""
        try:
            super()._check_value(action, value)
        except argparse.ArgumentError as exc:
            choices = action.choices
            if hasattr(self, "suggest_on_error") or not choices or not isinstance(value, str):
                raise
            close = difflib.get_close_matches(value, [str(c) for c in choices], n=1)
            if not close:
                raise
            raise argparse.ArgumentError(action, f"{exc.message} -- did you mean '{close[0]}'?") from None


def build_parser(commands) -> argparse.ArgumentParser:
    """``commands`` maps helper names to callables."""
    parser = _SuggestingParser(
        prog="sneck",
        description="Manage agentic AI skills (SKILL.md) from the command line.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument(
        "--data-dir",
        metavar="PATH",
        help="override the data directory (default: $SNECK_DATA or ~/.local/share/sneck; an existing ~/.local/share/jackfield or ~/.local/share/skills-manager is used in place)",
    )
    color_group = parser.add_mutually_exclusive_group()
    color_group.add_argument(
        "--color", dest="color", action="store_const", const="always"
    )
    color_group.add_argument(
        "--no-color", dest="color", action="store_const", const="never"
    )
    parser.set_defaults(color=None)

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    _add_ai_parser(sub, commands)
    _register_lifecycle_commands(sub)
    _register_picker_commands(sub)

    p = sub.add_parser("init", help="create the data directories and database")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_init"])

    p = sub.add_parser("list", aliases=["ls"], help="list installed skills")
    p.add_argument("--json", action="store_true")
    p.add_argument("--disabled", action="store_true", help="only disabled skills")
    p.add_argument("--category", metavar="CAT", help="filter by category")
    add_scope_arg(p)
    p.set_defaults(func=commands["cmd_list"])

    p = sub.add_parser("create", help="create a new skill")
    p.add_argument("name")
    p.add_argument("-d", "--description", help="one-line description")
    p.add_argument("--license", help="license identifier")
    p.add_argument("--category", help="category")
    p.add_argument("--compatibility", help="compatibility notes")
    p.add_argument("--version", help="skill version")
    p.add_argument("--allowed-tools", help="space-separated allowed tools")
    p.add_argument(
        "--metadata", action="append", metavar="KEY=VALUE", help="extra frontmatter"
    )
    p.add_argument("--body", help="skill body text")
    p.add_argument("--body-file", metavar="PATH", help="read body from a file")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_create"])

    p = sub.add_parser("add", help="install an existing skill directory")
    p.add_argument("path")
    p.add_argument("--name", help="override the directory name")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_add"])

    p = sub.add_parser("view", help="show skill metadata (--raw shows SKILL.md)")
    p.add_argument("name")
    p.add_argument("--raw", action="store_true")
    p.add_argument("--json", action="store_true")
    add_scope_arg(p)
    p.set_defaults(func=commands["cmd_view"])

    p = sub.add_parser("edit", help="update skill metadata or body")
    p.add_argument("name")
    p.add_argument("-d", "--description")
    p.add_argument("--license")
    p.add_argument("--category")
    p.add_argument("--compatibility")
    p.add_argument("--version")
    p.add_argument("--allowed-tools")
    p.add_argument("--metadata", action="append", metavar="KEY=VALUE")
    p.add_argument("--body")
    p.add_argument("--body-file", metavar="PATH")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_edit"])

    p = sub.add_parser("open", help="edit SKILL.md in $EDITOR")
    p.add_argument("name")
    p.set_defaults(func=commands["cmd_open"])

    p = sub.add_parser("remove", aliases=["rm"], help="trash or purge a skill")
    p.add_argument("name")
    action_group = p.add_mutually_exclusive_group()
    action_group.add_argument("--purge", action="store_true", help="delete permanently")
    action_group.add_argument("--trash", dest="purge", action="store_false")
    p.set_defaults(purge=False)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_remove"])

    p = sub.add_parser("disable", help="disable a skill")
    p.add_argument("name")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_disable"])

    p = sub.add_parser("enable", help="re-enable a disabled skill")
    p.add_argument("name")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_enable"])

    p = sub.add_parser("validate", help="lint skills against the schema")
    p.add_argument("names", nargs="*", metavar="NAME")
    p.add_argument("--all", action="store_true", help="validate every installed skill")
    p.add_argument("--path", metavar="DIR", help="validate a skill directory")
    p.add_argument("--evals", action="store_true", help="also report the advisory eval harness status (evals/evals.json)")
    p.add_argument("--evals-run", metavar="FILE", help="score eval runs from FILE and record results in the iteration workspace (advisory)")
    p.add_argument("--workspace", metavar="DIR", help="override the eval run workspace directory")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_validate"])

    p = sub.add_parser("search", help="search skills by name or description")
    p.add_argument("term")
    p.add_argument("--limit", type=int, metavar="N", help="max results")
    p.add_argument("--json", action="store_true")
    add_scope_arg(p)
    p.set_defaults(func=commands["cmd_search"])

    p = sub.add_parser("import", help="install skills from an archive")
    p.add_argument("archive")
    p.add_argument("--force", action="store_true", help="overwrite existing skills")
    p.add_argument("--full", action="store_true", help="also restore trash and templates from a full export")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_import"])

    p = sub.add_parser("export", help="package skills into a tar.gz archive")
    p.add_argument("--dest", metavar="PATH")
    p.add_argument("--full", action="store_true", help="also include trash and templates for full migration")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_export"])

    p = sub.add_parser("backup", help="alias for export")
    p.add_argument("--dest", metavar="PATH")
    p.add_argument("--full", action="store_true", help="also include trash and templates for full migration")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_backup"])

    p = sub.add_parser("restore", help="restore a skill from the trash")
    p.add_argument("name")
    p.add_argument("--snapshot", metavar="TS", help="roll back to a snapshot id instead of the trash")
    add_scope_arg(p)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_restore"])

    p = sub.add_parser("doctor", help="check filesystem/database consistency")
    p.add_argument("--json", action="store_true")
    p.add_argument("--explain", metavar="CONSUMER", help="read-only effective-resolution diagnostic: derive which instance of a skill a consumer would load for --project (derived at read time; writes nothing)")
    p.add_argument("--hygiene", action="store_true", help="include the deterministic read-only Skill Hygiene Report")
    p.add_argument("--project", metavar="DIR", help="with --explain: the project directory the consumer resolves from (default: the current directory)")
    p.add_argument("--skill", metavar="NAME", help="with --explain: explain one skill name only")
    add_scope_arg(p)
    p.set_defaults(func=commands["cmd_doctor"])

    p = sub.add_parser("stats", help="show store statistics")
    p.add_argument("--json", action="store_true")
    add_scope_arg(p)
    p.set_defaults(func=commands["cmd_stats"])

    trash = sub.add_parser("trash", help="manage the trash")
    trash_sub = trash.add_subparsers(dest="trash_command", metavar="ACTION")
    p = trash_sub.add_parser("list", help="list trashed skills")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_trash_list"])
    p = trash_sub.add_parser("restore", help="restore a trashed skill")
    p.add_argument("name")
    p.add_argument("--snapshot", metavar="TS", help="roll back to a snapshot id instead of the trash")
    add_scope_arg(p)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_restore"])
    p = trash_sub.add_parser("purge", help="permanently delete all trashed skills")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_trash_purge"])
    trash.set_defaults(func=commands["cmd_trash_list"])

    templates = sub.add_parser("templates", help="manage skill templates")
    templates_sub = templates.add_subparsers(dest="templates_command", metavar="ACTION")
    p = templates_sub.add_parser("list", help="list templates")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_templates_list"])
    p = templates_sub.add_parser("new", help="create a template")
    p.add_argument("name")
    p.add_argument("--body")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_templates_new"])
    templates.set_defaults(func=commands["cmd_templates_list"])

    p = sub.add_parser("history", help="show the action log")
    p.add_argument("name", nargs="?", help="filter to one skill")
    p.add_argument("--limit", type=int, default=HISTORY_DEFAULT_LIMIT, metavar="N")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_history"])

    db = sub.add_parser("db", help="database maintenance")
    db_sub = db.add_subparsers(dest="db_command", metavar="ACTION", required=True)
    p = db_sub.add_parser("rebuild", help="rebuild the index from disk")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_db_rebuild"])
    p = db_sub.add_parser("resync", help="sync index entries with disk")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_db_resync"])

    p = sub.add_parser("sync", help="copy a skill from one scope to others (global -> all agents by default)")
    p.add_argument("name", help="skill name to sync")
    p.add_argument("--from", dest="from_scope", metavar="SCOPE", default="global", help="source scope (default: global)")
    p.add_argument("--to", dest="to_scopes", metavar="SCOPE", action="append", help="target scope(s); repeatable (default: all writable agents)")
    p.add_argument("--force", action="store_true", help="overwrite existing skills in targets")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_sync"])

    p = sub.add_parser("scopes", help="list known skill scopes and their counts")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-tokens", action="store_true", help="skip token totals (faster for large installs)")
    p.set_defaults(func=commands["cmd_scopes"])

    p = sub.add_parser("tokens", help="estimate token/context usage for a skill, text, or scope")
    p.add_argument("name", nargs="?", help="skill name; omit to aggregate over --scope")
    p.add_argument("--scope", metavar="SCOPE", default="all", help="scope for lookup/aggregate (global, claude-code, all, ...). Default: all")
    p.add_argument("--text", metavar="TEXT", help="raw text to estimate instead of a skill (prefix @ for file path)")
    p.add_argument("--window", metavar="WINDOW", default="claude", help=_WINDOW_HELP)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_tokens"])

    p = sub.add_parser("install", help="install skills via runners or browse/fetch the skills.sh registry")
    p.add_argument("source", nargs="?", help="source e.g. vercel-labs/agent-skills or owner/repo/skill")
    p.add_argument("--runner", metavar="RUNNER", default="npx", help="runner: npx (default), pnpm, yarn, bunx")
    p.add_argument("--scope", metavar="SCOPE", default="global", help="global (-g) vs project scope")
    p.add_argument("--agent", metavar="AGENT", action="append", help="target agent(s) e.g. claude-code; repeatable")
    p.add_argument("--skill", metavar="SKILL", action="append", help="filter to specific skill name(s); repeatable")
    p.add_argument("--copy", action="store_true", help="copy files instead of symlinking")
    p.add_argument("--list-only", action="store_true", help="list available skills without installing (-l)")
    p.add_argument("--dry-run", action="store_true", help="print command without executing")
    p.add_argument("--preview", action="store_true", help="offline registry bridge preview: audit links, registry hash, and the exact install command (no network, no execution)")
    p.add_argument("--trust-confirmed", action="store_true", help="with --preview/fetch commit: confirm the reviewed snapshot and target")
    p.add_argument("--registry-hash", metavar="HEX", help="with --preview/fetch: registry content hash for change detection")
    p.add_argument("--review", metavar="REVIEW_ID", help="with --fetch: commit a previously fetched registry review without another network request")
    registry_ops = p.add_mutually_exclusive_group()
    registry_ops.add_argument("--browse", action="store_true", help="browse one skills.sh leaderboard page")
    registry_ops.add_argument("--search", metavar="QUERY", help="search the skills.sh catalog")
    registry_ops.add_argument("--curated", action="store_true", help="list the skills.sh curated catalog")
    registry_ops.add_argument("--fetch", action="store_true", help="fetch one skills.sh skill for review, or commit it with --review")
    p.add_argument("--page", type=int, default=0, help="registry leaderboard page (default: 0)")
    p.add_argument("--per-page", type=int, default=25, help="registry leaderboard page size (default: 25)")
    p.add_argument("--view", choices=("all-time", "trending", "hot"), default="all-time", help="registry leaderboard view")
    p.add_argument("--allow-stale", action="store_true", help="use an expired registry cache if the network is unavailable")
    p.add_argument("--external-scan", action="store_true", help="also run an installed SkillSpector on the candidate (advisory; static, may contact api.osv.dev)")
    p.add_argument("--external-scan-llm", action="store_true", help="like --external-scan, with SkillSpector's LLM stage using your own provider key from the environment (sends file contents to that provider)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_install"])

    update = sub.add_parser("update", help="review and safely apply a local skill source update")
    update_sub = update.add_subparsers(dest="update_command", metavar="ACTION")
    p = update_sub.add_parser("preview", help="preview a local folder or retained snapshot")
    p.add_argument("name")
    source_group = p.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--from", dest="source_dir", metavar="DIR", help="local candidate directory")
    source_group.add_argument("--snapshot", dest="snapshot_id", metavar="SNAPSHOT_ID", help="retained recovery snapshot")
    add_scope_arg(p)
    p.add_argument("--target-path", metavar="PATH")
    p.add_argument("--external-scan", action="store_true", help="also run an installed SkillSpector on the candidate (advisory; static, may contact api.osv.dev)")
    p.add_argument("--external-scan-llm", action="store_true", help="like --external-scan, with SkillSpector's LLM stage using your own provider key from the environment (sends file contents to that provider)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_update"])
    p = update_sub.add_parser("apply", help="apply one reviewed update")
    p.add_argument("name")
    p.add_argument("review_id")
    add_scope_arg(p)
    p.add_argument("--target-path", metavar="PATH")
    p.add_argument("--yes", action="store_true", required=True, help="confirm the displayed review")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_update"])
    p = update_sub.add_parser("snapshots", help="list retained recovery snapshots")
    p.add_argument("name")
    add_scope_arg(p)
    p.add_argument("--target-path", metavar="PATH")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=commands["cmd_update"])
    update.set_defaults(func=commands["cmd_update"])

    p = sub.add_parser(
        "webui",
        aliases=["gui"],
        help="launch the local web UI (opens in your browser)",
    )
    p.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    p.add_argument("--port", type=_port_number, default=DEFAULT_PORT, help=f"port (default: {DEFAULT_PORT})")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.set_defaults(func=commands["cmd_gui"])

    return parser
