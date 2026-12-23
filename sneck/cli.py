"""Command-line entry point for Sneck (``sneck``; the aliases ``jackfield`` and ``skills-mgr`` still work).

Exit codes: 0 on success, 1 on operational errors, 2 on usage errors, 130 on interrupt.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from .cli_parser import build_parser as _build_parser
from .lazy import lazy_callable, lazy_exports

if TYPE_CHECKING:  # static view of the names ``__getattr__`` below resolves lazily
    from .cli_handlers import (
        COMMANDS, EXIT_ERROR, EXIT_INTERRUPT, EXIT_OK, EXIT_USAGE, cmd_add, cmd_ai,
        cmd_backup, cmd_create, cmd_db_rebuild, cmd_db_resync, cmd_disable, cmd_doctor,
        cmd_edit, cmd_enable, cmd_export, cmd_gui, cmd_history, cmd_import, cmd_init,
        cmd_install, cmd_list, cmd_open, cmd_remove, cmd_restore, cmd_scopes, cmd_search,
        cmd_stats, cmd_sync, cmd_templates_list, cmd_templates_new, cmd_tokens,
        cmd_trash_list, cmd_trash_purge, cmd_update, cmd_validate, cmd_view,
    )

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

_HANDLER_EXPORTS = tuple(
    name for name in __all__ if name not in {"build_parser", "main"}
) + ("make_store", "validate_cli_combinations", "validate_cli_names")
_LAZY_MODULES = {"colors": ".colors", "paths": ".paths"}
_LAZY_ATTRIBUTES = {name: (".cli_handlers", name) for name in _HANDLER_EXPORTS}
_LAZY_ATTRIBUTES.update({
    "NAME_RE": (".names", "NAME_RE"),
    "SkillNotFound": (".errors", "SkillNotFound"),
    "StoreError": (".errors", "StoreError"),
    "_err": (".cli_output", "err"),
    "bound_store": (".context", "bound_store"),
})
__getattr__ = lazy_exports(globals(), __package__, _LAZY_MODULES, _LAZY_ATTRIBUTES)


class _LazyCommands:
    """Command table resolving handlers from ``cli_handlers`` only when called."""

    def __init__(self) -> None:
        self._handlers: dict = {}

    def __getitem__(self, name: str):
        handler = self._handlers.get(name)
        if handler is None:
            handler = lazy_callable(".cli_handlers", name)
            self._handlers[name] = handler
        return handler


def build_parser():
    commands = globals().get("COMMANDS")
    if commands is None:
        commands = _LazyCommands()
    return _build_parser(commands)


def _did_you_mean(args, store) -> str:
    """Suggest close library skill names for a missing one, or return ``""``.

    Only canonical names are printed, so a hostile directory name never reaches
    the terminal.
    """
    import difflib

    from .names import NAME_RE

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


#: Commands that act on one library skill, so an agent's copy explains a miss.
_LIBRARY_SKILL_COMMANDS = frozenset({"view", "edit", "open", "remove", "rm", "disable", "enable"})


def _found_elsewhere(args) -> str:
    """Name the agent folders that hold a skill the library does not, or return ``""``."""
    from . import scopes
    from .errors import StoreError

    if (getattr(args, "command", None) not in _LIBRARY_SKILL_COMMANDS
            or getattr(args, "scope", None) not in (None, "global")):
        return ""
    try:
        holders = [scope for scope in scopes.scopes_holding(args.name) if scope != "global"]
    except (OSError, StoreError, ValueError):
        return ""
    if not holders:
        return ""
    where = f" in the library; it is in {', '.join(holders)}"
    if args.command == "view":
        return f"{where} (add --scope {holders[0]})"
    return f"{where} (manage agent copies with `sneck webui`)"


def _miss_hint(args, store) -> str:
    return _found_elsewhere(args) or _did_you_mean(args, store)


def _call_with_hint(args, store) -> int:
    from .cli_handlers import EXIT_OK
    from .errors import SkillNotFound

    try:
        return args.func(args, store) or EXIT_OK
    except SkillNotFound as exc:
        hint = _miss_hint(args, store)
        if not hint:
            raise
        raise SkillNotFound(f"{exc}{hint}") from exc


def _run(args) -> int:
    from .cli_handlers import make_store, validate_cli_combinations, validate_cli_names
    from .context import bound_store

    validate_cli_names(args)
    validate_cli_combinations(args)
    store = make_store(args)
    # ``global`` resolves through this invocation's Store, not a stale one.
    with bound_store(store):
        return _call_with_hint(args, store)


@contextlib.contextmanager
def _scoped_process_state():
    """``--data-dir`` and ``--color`` change process state; restore it for later in-process commands."""
    import os

    from . import colors, paths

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
    from .cli_handlers import EXIT_ERROR, EXIT_INTERRUPT
    from .cli_output import err as _err
    from .errors import StoreError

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


def _validate_ai_args(parser, args):
    if getattr(args, "fail_on_regression", False) or getattr(args, "ai_command", None) == "conflicts":
        from .cli_ai import validate_args

        validate_args(parser, args)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_ai_args(parser, args)
    if not getattr(args, "func", None):
        parser.print_help()
        from .cli_handlers import EXIT_USAGE

        return EXIT_USAGE
    return _run_scoped(args)
