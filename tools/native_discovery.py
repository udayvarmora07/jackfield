#!/usr/bin/env python3
"""Compare what installed agents load with what Jackfield says they load.

    python3 tools/native_discovery.py

Linux only. Each agent runs with a throwaway home, no credentials in its
environment and its own empty network namespace (``unshare -rn``), so nothing
can reach a model. Only the network is isolated: like any program you run, an
agent can still open files and local sockets by absolute path. An agent that is
not installed, or an unavailable namespace, is reported as skipped and never as
agreement. Exit status is 1 when any list differs, 2 when nothing was compared.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
NAME = re.compile(r"nv-[a-z]+(?:-off|-nested|-shared|-outside|-inner)?")
#: Folder under home, or under the project when it starts with ``./``.
ROOTS = {
    "claude": ".claude/skills", "codex": ".codex/skills", "agents": ".agents/skills",
    "opencode": ".config/opencode/skills", "commandcode": ".commandcode/skills",
    "projclaude": "./.claude/skills", "projagents": "./.agents/skills", "projcodex": "./.codex/skills",
    "projopencode": "./.opencode/skills", "projcommandcode": "./.commandcode/skills",
}
#: An instruction-less folder named like a skills root; no agent should read it.
STRAY = "./vendor/skills"
OPENCODE = r"""
ip link set lo up || /usr/sbin/ip link set lo up
opencode serve --port 4599 --hostname 127.0.0.1 >serve.log 2>&1 &
server=$!
for _ in $(seq 80); do grep -q password serve.log && break; sleep 0.5; done
password=$(sed -n 's/^server password //p' serve.log)
curl -s -m 20 -u "opencode:$password" http://127.0.0.1:4599/api/skill >/dev/null
sleep 10
curl -s -m 20 -u "opencode:$password" http://127.0.0.1:4599/api/skill
kill $server
rm serve.log
"""


def _skill(base: Path, name: str, disabled: bool = False) -> Path:
    folder = base / name
    folder.mkdir(parents=True)
    document = "SKILL.md.disabled" if disabled else "SKILL.md"
    text = f"---\nname: {name}\ndescription: Fixture {name} for discovery.\n---\n\n# {name}\n"
    (folder / document).write_text(text, encoding="utf-8")
    return folder


def build(root: Path) -> tuple[Path, Path]:
    """Write one skill per folder, plus disabled, nested and linked variants."""
    home, project = root / "home", root / "project"
    for folder in (home, project):
        folder.mkdir(mode=0o700)
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    where = {key: (project / rel[2:] if rel.startswith("./") else home / rel) for key, rel in ROOTS.items()}
    for key, base in where.items():
        _skill(base, f"nv-{key}")
        _skill(base / "group", f"nv-{key}-nested")
    _skill(project / STRAY[2:], "nv-stray")
    for key in ("claude", "codex", "agents"):
        _skill(where[key], f"nv-{key}-off", disabled=True)
        target = _skill(root / "elsewhere", f"nv-{key}-outside")
        (where[key] / target.name).symlink_to(target, target_is_directory=True)
    for key in ("claude", "agents"):
        _skill(where[key] / f"nv-{key}" / "references", f"nv-{key}-inner")
    shared = _skill(where["agents"], "nv-claude-shared")
    (where["claude"] / shared.name).symlink_to(shared, target_is_directory=True)
    return home, project


def _offline(command: list[str], project: Path, env: dict[str, str]) -> str:
    result = subprocess.run(["unshare", "-rn", "timeout", "120", *command], cwd=project, env=env,
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return result.stdout


def _claude(project: Path, env: dict[str, str]) -> list[str] | None:
    """The first stream event lists the skills before any request is sent."""
    out = _offline(["claude", "-p", "hello", "--output-format", "stream-json", "--verbose", "--max-turns", "1"],
                   project, {**env, "ANTHROPIC_API_KEY": "sk-ant-not-a-key"})
    for line in out.splitlines():
        if '"subtype":"init"' in line:
            return NAME.findall(" ".join(json.loads(line).get("skills") or []))
    return None


def _codex(project: Path, env: dict[str, str]) -> list[str] | None:
    out = _offline(["codex", "debug", "prompt-input", "hello"], project, env).replace("\\n", "\n")
    listed = [line for line in out.splitlines() if line.lstrip().startswith("- nv-")]
    return [NAME.search(line).group(0) for line in listed] or None


def _commandcode(project: Path, env: dict[str, str]) -> list[str] | None:
    out = _offline(["commandcode", "skills", "list"], project, env)
    return NAME.findall(out) or None


def _opencode(project: Path, env: dict[str, str]) -> list[str] | None:
    """OpenCode lists skills only through its server, reachable inside the namespace alone."""
    out = _offline(["bash", "-c", OPENCODE], project, env)
    try:
        rows = json.loads(out)["data"]
    except (ValueError, KeyError):
        return None
    return NAME.findall(" ".join(row["name"] for row in rows)) or None


AGENTS = {"claude-code": ("claude", _claude), "codex": ("codex", _codex),
          "commandcode": ("commandcode", _commandcode), "opencode": ("opencode", _opencode)}


#: Deliberate gaps. Codex's documentation does not list its .codex folders, so
#: Jackfield warns about them instead of counting them. Exact names: a disabled
#: or inner skill listed from those folders is still a difference.
UNCOUNTED = {"codex": {"nv-codex", "nv-codex-nested", "nv-codex-outside", "nv-projcodex", "nv-projcodex-nested"}}


def reported(agent: str, project: Path) -> tuple[set[str], set[str]]:
    """``(loadable, linked)``: names Jackfield says load, and links it says it did not open."""
    from skillsmgr import effective

    report = effective.explain(agent, project)
    linked = {item["name"] for tier in report.get("tiers", []) for item in tier["skipped"]
              if item["state"] == "linked"}
    loadable = {name for name, row in (report.get("skills") or {}).items()
                if row.get("resolution") not in ("no-instances", "unresolved-disabled")}
    return {name for name in loadable if NAME.fullmatch(name)}, linked


def compare(agent: str, program: str, listing, project: Path, env: dict[str, str]) -> str:
    if not shutil.which(program, path=env["PATH"]):
        return "skipped (not installed)"
    seen = listing(project, env)
    if seen is None:
        return "skipped (the agent returned no list)"
    version = _offline([program, "--version"], project, env).split("\n")[0]
    native, (ours, linked) = set(seen), reported(agent, project)
    known = (native - ours) & (linked | UNCOUNTED.get(agent, set()))
    missing, extra = native - ours - known, ours - native
    if not missing and not extra:
        return f"agrees on {len(native & ours)} skills, {len(known)} known gaps {sorted(known)} [{version}]"
    return f"DIFFERS [{version}]\n    only the agent: {sorted(missing)}\n    only Jackfield: {sorted(extra)}"


def main() -> int:
    if not shutil.which("unshare") or subprocess.run(["unshare", "-rn", "true"]).returncode != 0:
        print("skipped: no network namespace, so no agent was run")
        return 2
    differs = compared = False
    with tempfile.TemporaryDirectory(prefix="jackfield-native-") as temporary:
        root = Path(temporary).resolve()
        home, project = build(root)
        # Command Code's launcher finds its Node install here; read before HOME changes.
        nvm = os.environ.get("NVM_DIR") or str(Path.home() / ".nvm")
        env = {"HOME": str(home), "PATH": os.environ.get("PATH", os.defpath), "TERM": "dumb", "NVM_DIR": nvm}
        os.environ["HOME"] = str(home)
        os.environ["JACKFIELD_DATA"] = str(root / "data")
        sys.path.insert(0, str(REPO))
        for agent, (program, listing) in AGENTS.items():
            line = compare(agent, program, listing, project, env)
            differs = differs or line.startswith("DIFFERS")
            compared = compared or not line.startswith("skipped")
            print(f"{agent}: {line}", flush=True)
    return 1 if differs else 0 if compared else 2


if __name__ == "__main__":
    sys.exit(main())
