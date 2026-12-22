"""CLI output and dispatch for ``sneck picker``."""

from __future__ import annotations

import sys

from .cli_output import home_display, print_json, sanitize_text
from . import picker


def _print_foreign_entries(result: dict) -> None:
    for row in result.get("foreign_entries", []):
        print("Foreign Sneck entry left untouched (source",
              sanitize_text(str(row.get("source", ""))) + "):",
              home_display(row.get("file", "")), "->", home_display(row.get("path", "")))


def _print_preview_changes(result: dict) -> None:
    for change in result.get("changes", []):
        operation = sanitize_text(change.get("operation", ""))
        print("Change:", operation)


def _print_preview_index(result: dict) -> None:
    index = result.get("index") or {}
    if result.get("index_action") not in ("build", "manual") and not index.get("summary"):
        return
    line = "Index status: " + sanitize_text(str(index.get("state") or "unknown"))
    if index.get("summary"):
        line += ": " + sanitize_text(str(index["summary"]))
    print(line)
    if index.get("advice"):
        print("Index advice:", sanitize_text(str(index["advice"])))


def _print_preview_entry(agent: str, entry: dict) -> None:
    if agent == "claude-code":
        command = str(entry.get("command", ""))
        args = " ".join(str(part) for part in entry.get("args", []))
        print("Runs on each prompt:", home_display((command + " " + args).strip()))
    else:
        print("Runs on each prompt:", home_display(str(entry.get("command", ""))))


def _print_preview(result: dict) -> None:
    agent = sanitize_text(result["agent"])
    print("Agent:", agent)
    print("File:", home_display(result["path"]))
    print("Status:", sanitize_text(result["status"]))
    if result["status"] == "manual-patch":
        print(sanitize_text(result.get("manual_reason") or "Settings cannot be edited safely."))
        print(f"Add this entry to {result['manual_remove_path']} by hand:")
        for line in result.get("manual_add_lines", []):
            print(sanitize_text(line))
    elif result.get("diff"):
        for line in result["diff"].splitlines():
            print(sanitize_text(line))
    elif result.get("diff_suppressed"):
        print(sanitize_text(result.get("diff_note") or "Full diff suppressed."))
    _print_preview_changes(result)
    _print_preview_index(result)
    if result["status"] == "no-op":
        print("No change needed.")
    _print_foreign_entries(result)
    _print_preview_entry(agent, result.get("entry", {}))
    program = result.get("program", {})
    print("Program copy:", home_display(str(program.get("copy", ""))),
          f"({sanitize_text(str(program.get('copy_action', '')))})")
    storage = result.get("storage", {})
    print("Index:", home_display(str(storage.get("index_dir", ""))))
    print("Repeat records:", home_display(str(storage.get("sessions_dir", ""))),
          f"kept for {storage.get('session_retention_days', 30)} days, no prompt text")
    print("Backups:", home_display(str(storage.get("backups_dir", ""))),
          f"(keeps the last {storage.get('backup_retention', picker.BACKUP_RETENTION)} per agent; "
          "contain the old settings, which may include secrets)")
    print(home_display(result.get("coverage_note", picker.COVERAGE_NOTE)))
    if result.get("trust_note"):
        print(sanitize_text(result["trust_note"]))
    for warning in result.get("warnings", []):
        print("Warning:", sanitize_text(warning))
    print(f"Delete these lines from {result['manual_remove_path']} by hand "
          "if Sneck is uninstalled first:")
    for line in result.get("manual_remove_lines", []):
        print(sanitize_text(line))
    print("Plan ID", sanitize_text(str(result.get("plan_id", ""))))


def _print_install(result: dict) -> None:
    if result["status"] == "no-op":
        print("No change needed.")
        return
    agent = sanitize_text(result["agent"])
    if result.get("settings_changed"):
        print(f"Picker hook installed for {agent} in", home_display(result["path"]))
    elif result.get("program_changed"):
        print(f"Picker program refreshed for {agent} at",
              home_display(result.get("program_copy", "")))
    else:
        print(f"Picker index rebuilt for {agent}.")
    build = result.get("build")
    if build:
        print(f"Index built: {build['builtSkills']} of {build['totalSkills']} skills.")
    if result.get("backup_id"):
        print("Backup ID", sanitize_text(str(result["backup_id"])))
    if result["agent"] == "codex":
        print(picker.TRUST_NOTE)


def _print_remove(result: dict) -> None:
    if result.get("settings_file_removed"):
        print(f"Removed the picker hook for {sanitize_text(result['agent'])} and deleted",
              home_display(result["path"]), "because it had no other settings.")
    elif result.get("status") == "removed":
        print(f"Removed the picker hook for {sanitize_text(result['agent'])} from",
              home_display(result["path"]))
    else:
        print(f"No picker hook found for {sanitize_text(result['agent'])}.")
    if result.get("program_removed"):
        print("Removed the program copy at", home_display(result.get("program_copy", "")))
    elif result.get("program_kept"):
        print("Kept the program copy because another agent hook still uses it.")
    _print_foreign_entries(result)
    print(home_display(result.get("data_note", "")))


def _print_program_status(result: dict) -> None:
    switched = result.get("switched_off", {})
    if switched.get("off"):
        print("Picker is switched off:", sanitize_text(", ".join(switched.get("reasons", []))))
    else:
        print("Picker is switched on.")
    program = result["program"]
    source = program["source"]
    if source["present"]:
        print("Picker program:", home_display(str(source["path"])),
              "version", sanitize_text(str(source["version"])))
    else:
        print(sanitize_text(picker.PROGRAM_MISSING))
    copy = program["copy"]
    relation = sanitize_text(str(program.get("copy_relation", "unknown")))
    if not copy["exists"]:
        print("Program copy: missing at", home_display(str(copy["path"])))
        return
    if not copy.get("works"):
        problem = sanitize_text(str(copy.get("problem") or "cannot be run"))
        print("Program copy: not working at", home_display(str(copy["path"])),
              f"({problem})")
        return
    source_version = source.get("version")
    comparison = {
        "same": f"same as source {source_version}",
        "older": f"older than source {source_version}",
        "newer": f"newer than source {source_version}",
    }.get(relation, "unknown compared with the source program")
    print("Program copy:", home_display(str(copy["path"])),
          "version", sanitize_text(str(copy.get("version") or "unknown")),
          f"({comparison})")


def _print_agent_probe(probe: dict) -> None:
    if not probe["ran"]:
        print("  Probe: not run")
    elif probe["valid"]:
        print("  Probe: valid", sanitize_text(probe["result"]))
    else:
        print("  Probe: invalid:", sanitize_text(str(probe.get("reason") or "")))


def _print_agent_entries(agent: dict) -> None:
    if agent["duplicate"]:
        files = ", ".join(
            f"{home_display(row['file'])} ({home_display(row['path'])})"
            for row in agent["duplicate_entries"]
        )
        print("  Duplicate Sneck entries:", sanitize_text(files))
    for row in agent.get("not_run_entries", []):
        print("  Found entry, not run (source",
              sanitize_text(str(row.get("source", ""))) + "):",
              home_display(row["file"]), "->", home_display(row["path"]))
    for row in agent["other_data_entries"]:
        print("  Entry from another data folder:",
              home_display(row["data_dir"]), "at", home_display(row["path"]))
    for row in agent["stopped_by"]:
        print("  Stopped by:", sanitize_text(row["setting"]), "in",
              home_display(row["file"]))
    for warning in agent["warnings"]:
        print("  Warning:", sanitize_text(warning))
    print("  Not covered:", sanitize_text(", ".join(agent["not_covered"])))


def _print_agent_index(index: dict) -> None:
    if index.get("readable") and index.get("exists"):
        parts = [f"format {index.get('formatVersion')}"]
        built = index.get("builtSkills")
        total = index.get("totalSkills")
        if type(built) is int and type(total) is int:
            parts.append(f"{built} of {total} skills indexed")
        elif index.get("skills") is not None:
            parts.append(f"skills {index.get('skills')}")
        else:
            parts.append("unreadable")
        if index.get("builtAt") is not None:
            parts.append("built " + sanitize_text(str(index.get("builtAt"))))
        if index.get("fresh") is not None:
            parts.append("fresh" if index["fresh"] else "stale")
        print("  Index:", home_display(index["path"]), "(" + ", ".join(parts) + ")")
    elif index.get("readable"):
        print("  Index: not built")
    else:
        print("  Index: unavailable:", sanitize_text(str(index.get("error") or "unknown")))
    if index.get("summary"):
        print("  Index status:", sanitize_text(str(index.get("state") or "")),
              "-", sanitize_text(str(index["summary"])))
    if index.get("advice"):
        print("  Index advice:", sanitize_text(str(index["advice"])))


def _print_agent_status(name: str, agent: dict) -> None:
    print(sanitize_text(name) + ":",
          "installed" if agent["installed"] else "not installed")
    print("  Settings:", home_display(agent["settings_path"]))
    if agent["configured_path"]:
        status = "works" if agent["configured_path_works"] else "does not work"
        version = sanitize_text(str(agent.get("configured_version") or "unknown"))
        print("  Configured path:", home_display(agent["configured_path"]),
              f"({status}, version {version})")
    else:
        print("  Configured path: none")
    _print_agent_index(agent["index"])
    if "trust" in agent:
        print("  Trust:", sanitize_text(str(agent["trust"]["status"])))
    _print_agent_probe(agent["probe"])
    _print_agent_entries(agent)


def _print_status(result: dict) -> None:
    _print_program_status(result)
    print("Coverage:", sanitize_text(result["coverage"]["note"]))
    for name, agent in result["agents"].items():
        _print_agent_status(name, agent)


def _print_test(result: dict) -> None:
    if result["silent"]:
        reason = sanitize_text(str(result.get("silent_reason_text") or "the picker stayed silent"))
        if result.get("silent_reason") == "building":
            built = result.get("built_skills")
            total = result.get("total_skills")
            if type(built) is int and type(total) is int:
                reason += f" ({built} of {total} skills built)"
        print("It would stay silent:", reason)
    else:
        print("Would name:", sanitize_text(result["pick"]))
    if result.get("silent_reason") == "off":
        print("No index was consulted because the picker is switched off.")
    elif result.get("silent_reason") not in (
        "building", "too_many_skills", "index_too_large",
    ) and not (result.get("policy") or {}).get("skills_blocked"):
        for row in result["next"]:
            print("Next:", sanitize_text(row["skill"]), f"(score {row['score']})")
        print("Skills indexed:", result["skills"])
    for reason in result.get("blocked_reasons", []):
        print("Blocked:", sanitize_text(reason))


def _read_stdin_prompt() -> str:
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        try:
            return sys.stdin.read(picker.MAX_PROMPT_BYTES + 1)
        except (OSError, UnicodeError, ValueError):
            return ""
    try:
        raw = stream.read(picker.MAX_PROMPT_BYTES + 1)
    except (OSError, ValueError):
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def _run_test(args, agent, data_dir):
    prompt = args.prompt
    if prompt is None:
        prompt = _read_stdin_prompt()
    return picker.test_picker(agent, prompt, data_dir)


_ACTIONS = {
    "preview": (
        lambda args, agent, data_dir: picker.preview_picker(agent, data_dir),
        _print_preview,
    ),
    "install": (
        lambda args, agent, data_dir: picker.install_picker(
            agent, args.plan, data_dir
        ),
        _print_install,
    ),
    "remove": (
        lambda args, agent, data_dir: picker.remove_picker(agent, data_dir),
        _print_remove,
    ),
    "status": (
        lambda args, agent, data_dir: picker.status_picker(data_dir, agent),
        _print_status,
    ),
    "test": (_run_test, _print_test),
}


def picker_command(args, store):
    entry = _ACTIONS.get(args.picker_action)
    if entry is None:
        raise picker.PickerError("Choose a picker subcommand.")
    runner, renderer = entry
    result = runner(args, getattr(args, "agent", None), store.data_dir)
    if args.json:
        print_json(result)
    else:
        renderer(result)
