"""Command-line entry point for Sneck (``sneck``; the aliases ``jackfield`` and ``skills-mgr`` still work).

Exit codes: 0 on success, 1 on operational errors, 2 on usage errors, 130 on interrupt.
"""

from __future__ import annotations

import contextlib
import os

import difflib

from . import colors, paths
from .cli_handlers import (
    COMMANDS,
    cmd_ai,
    cmd_init,
    cmd_list,
    cmd_create,
    cmd_add,
    cmd_view,
    cmd_edit,
    cmd_open,
    cmd_remove,
    cmd_disable,
    cmd_enable,
    cmd_validate,
    cmd_search,
    cmd_import,
    cmd_export,
    cmd_backup,
    cmd_restore,
    cmd_doctor,
    cmd_stats,
    cmd_trash_list,
    cmd_trash_purge,
    cmd_templates_list,
    cmd_templates_new,
    cmd_history,
    cmd_db_rebuild,
    cmd_db_resync,
    cmd_sync,
    cmd_scopes,
    cmd_tokens,
    cmd_install,
    cmd_update,
    cmd_gui,
    EXIT_ERROR,
    EXIT_INTERRUPT,
    EXIT_OK,
    EXIT_USAGE,
    make_store,
    validate_cli_combinations,
    validate_cli_names,
)
from .cli_output import err as _err
from .cli_parser import build_parser as _build_parser
from .errors import SkillNotFound, StoreError
from .names import NAME_RE
from .context import bound_store
from .cli_ai import validate_args as _validate_ai_args

__all__ = [
    "EXIT_OK",
    "EXIT_ERROR",
    "EXIT_USAGE",
    "EXIT_INTERRUPT",
    "COMMANDS",
    "cmd_ai",
    "build_parser",
    "main",
    "cmd_init",
    "cmd_list",
    "cmd_create",
    "cmd_add",
    "cmd_view",
    "cmd_edit",
    "cmd_open",
    "cmd_remove",
    "cmd_disable",
    "cmd_enable",
    "cmd_validate",
    "cmd_search",
    "cmd_import",
    "cmd_export",
    "cmd_backup",
    "cmd_restore",
    "cmd_doctor",
    "cmd_stats",
    "cmd_trash_list",
    "cmd_trash_purge",
    "cmd_templates_list",
    "cmd_templates_new",
    "cmd_history",
    "cmd_db_rebuild",
    "cmd_db_resync",
    "cmd_sync",
    "cmd_scopes",
    "cmd_tokens",
    "cmd_install",
    "cmd_update",
    "cmd_gui",
]


def build_parser():
    return _build_parser(COMMANDS)


def _did_you_mean(args, store) -> str:
    """Suggest close library skill names for a missing one, or return ``""``.

    Only canonical names are printed, so a hostile directory name never reaches
    the terminal.
    """
    name = getattr(args, "name", None)
    if not isinstance(name, str) or getattr(args, "scope", None) not in (None, "global"):
        return ""
    try:
        names = [p.name for p in store.skills_dir.iterdir()
                 if NAME_RE.fullmatch(p.name) and p.is_dir()]
    except OSError:
        return ""
    close = difflib.get_close_matches(name, names, n=3)
    return f"; did you mean {', '.join(repr(c) for c in close)}?" if close else ""


def _call_with_hint(args, store) -> int:
    try:
        return args.func(args, store) or EXIT_OK
    except SkillNotFound as exc:
        hint = _did_you_mean(args, store)
        if not hint:
            raise
        raise SkillNotFound(f"{exc}{hint}") from exc


def _run(args) -> int:
    validate_cli_names(args)
    validate_cli_combinations(args)
    store = make_store(args)
    # ``global`` resolves through this invocation's Store, not a stale one.
    with bound_store(store):
        return _call_with_hint(args, store)


@contextlib.contextmanager
def _scoped_process_state():
    """``--data-dir`` and ``--color`` change process state; restore it for later in-process commands."""
    saved = os.environ.get(paths.DATA_ENV)
    saved_color = colors.COLORS.enabled
    try:
        yield
    finally:
        colors.COLORS.enabled = saved_color
        if saved is None:
            os.environ.pop(paths.DATA_ENV, None)
        else:
            os.environ[paths.DATA_ENV] = saved


def _run_scoped(args) -> int:
    """Run one command; errors print inside the scope so ``--color`` still applies to them."""
    with _scoped_process_state():
        try:
            return _run(args)
        except (StoreError, ValueError, OSError) as exc:
            _err(str(exc))
            return EXIT_ERROR
        except KeyboardInterrupt:
            _err("interrupted")
            return EXIT_INTERRUPT
        except Exception as exc:
            _err(f"unexpected error: {exc}")
            return EXIT_ERROR


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_ai_args(parser, args)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    return _run_scoped(args)

