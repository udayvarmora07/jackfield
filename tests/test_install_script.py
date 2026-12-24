"""Contracts for the one-command installers (`install.sh`, `install.ps1`).

The shell installer is run for real under `/bin/sh` with a sandboxed PATH:
fake `uv`, `pipx` and `python3` executables record the arguments they were
given, so every branch is exercised offline and nothing touches the network
or the real home directory. A real install from this checkout is done by the
cross-platform CI job (`.github/workflows/ci.yml`, job `xplat`).
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = ROOT / "install.sh"
INSTALL_PS1 = ROOT / "install.ps1"
# What both scripts install until PyPI has our sneck.
SOURCE_ARCHIVE = "https://github.com/udayvarmora07/sneck/archive/refs/heads/main.tar.gz"


def released(script: Path, folder: Path) -> Path:
    """A copy with the PyPI switch on, as both scripts will be after the release."""
    text = script.read_text(encoding="utf-8")
    for off, on in (("\nON_PYPI=0\n", "\nON_PYPI=1\n"), ("\n$OnPyPI = $false\n", "\n$OnPyPI = $true\n")):
        text = text.replace(off, on)
    assert text != script.read_text(encoding="utf-8"), f"{script.name} has no PyPI switch"
    copy = folder / script.name
    copy.write_text(text, encoding="utf-8")
    return copy


POWERSHELL = shutil.which(os.environ.get("SNECK_TEST_POWERSHELL", "pwsh"))

# The only host programs install.sh may rely on besides the fakes.
HOST_TOOLS = (
    "sh", "sed", "dirname", "mkdir", "rmdir", "ln", "readlink", "grep", "id", "rm", "cat", "cmp",
    "uname", "ls", "mktemp", "chmod", "mv", "tar",
)
# Needed by the fakes below, not by install.sh.
FAKE_TOOLS = ("cp", "touch")

# What earlier releases used. The script can no longer create such installs, so
# the tests lay them down by hand.
OLD_DIST = "skill-control-plane"
OLD_COMMANDS = ("jackfield", "skills-mgr")
OLD_RECORD = ".skills-manager-install"
OLD_VENV_OWNER = "skill-control-plane venv 1\n"
OLD_PYTHON_OWNER = "skill-control-plane python 1\n"
RECORD = ".sneck-install"
# The installer keeps a leftover folder while the process numbered in its name runs.
# No system hands out a number this large, so these folders always count as abandoned.
NO_PID = 99999999
ALIAS_COMMENT = "@rem Created by the Sneck installer."


def _launcher_text(version: str) -> str:
    return f'#!/bin/sh\ncase "$*" in --version) echo "{version}" ;; *) exit 0 ;; esac\n'


# Both fakes keep one tool per package, as the real programs do, and leave the
# links of a command a new version no longer ships: the worst case.
FAKE_UV = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_LOG"
case "$1 $2" in
    "tool list") cat "$FAKE_STATE"/uv-tool.* 2>/dev/null ;;
    "tool dir")
        if [ "${3:-}" = --bin ]; then
            printf '%s\\n' "$FAKE_STATE/uv-bin"
        else
            printf '%s\\n' "$FAKE_STATE/uv-tools-dir"
        fi
        ;;
    "tool install")
        spec=""
        for arg in "$@"; do spec=$arg; done
        case "$spec" in *failed-install*) exit 23 ;; esac
        names=sneck
        case "$spec" in *no-sneck*) names=other ;; esac
        tool="$FAKE_STATE/uv-tools-dir/sneck/bin"
        rm -rf "$tool"
        mkdir -p "$FAKE_STATE/uv-bin" "$tool"
        printf 'sneck v1.1.0\\n' > "$FAKE_STATE/uv-tool.sneck"
        for name in $names; do
            printf '#!/bin/sh\\ncase "$*" in --version) echo "sneck 9.9.9" ;; *) exit 0 ;; esac\\n' > "$tool/$name"
            chmod +x "$tool/$name"
            rm -f "$FAKE_STATE/uv-bin/$name"
            ln -s "$tool/$name" "$FAKE_STATE/uv-bin/$name"
            printf -- '- %s\\n' "$name" >> "$FAKE_STATE/uv-tool.sneck"
        done
        ;;
    "tool uninstall")
        # The real uv removes the tool's command names, even when another tool
        # has since taken them over.
        while IFS= read -r line; do
            case "$line" in "- "*) rm -f "$FAKE_STATE/uv-bin/${line#- }" ;; esac
        done < "$FAKE_STATE/uv-tool.$3"
        rm -rf "$FAKE_STATE/uv-tools-dir/$3"
        rm -f "$FAKE_STATE/uv-tool.$3"
        [ -z "${FAKE_SHARED_COMMAND:-}" ] || rm -f "$FAKE_STATE/uv-bin/sneck"
        ;;
esac
exit 0
"""

FAKE_PIPX = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_LOG"
case "$1 $2" in
    "list --short") cat "$FAKE_STATE"/pipx-tool.* 2>/dev/null ;;
    "environment --value")
        case "$3" in
            PIPX_BIN_DIR) printf '%s\\n' "$FAKE_STATE/pipx-bin" ;;
            PIPX_LOCAL_VENVS) printf '%s\\n' "$FAKE_STATE/pipx-venvs" ;;
        esac
        ;;
    "install "*|"install --force "*)
        spec=""
        for arg in "$@"; do spec=$arg; done
        case "$spec" in *failed-install*) exit 23 ;; esac
        names=sneck
        case "$spec" in *no-sneck*) names=other ;; esac
        tool="$FAKE_STATE/pipx-venvs/sneck/bin"
        rm -rf "$tool"
        mkdir -p "$FAKE_STATE/pipx-bin" "$tool"
        printf 'sneck 1.1.0\\n' > "$FAKE_STATE/pipx-tool.sneck"
        for name in $names; do
            printf '#!/bin/sh\\ncase "$*" in --version) echo "sneck 9.9.9" ;; *) exit 0 ;; esac\\n' > "$tool/$name"
            chmod +x "$tool/$name"
            rm -f "$FAKE_STATE/pipx-bin/$name"
            ln -s "$tool/$name" "$FAKE_STATE/pipx-bin/$name"
            :
        done
        ;;
    "inject "*) : ;;
    "uninstall "*)
        # The real pipx removes only links that still point into that package.
        # Where it copies launchers instead, it removes them by name.
        [ -z "${FAKE_SHARED_COMMAND:-}" ] || rm -f "$FAKE_STATE/pipx-bin/sneck"
        for path in "$FAKE_STATE"/pipx-bin/*; do
            [ -L "$path" ] || continue
            case "$(readlink "$path")" in
                "$FAKE_STATE/pipx-venvs/$2/"*) rm -f "$path" ;;
            esac
        done
        rm -rf "$FAKE_STATE/pipx-venvs/$2"
        rm -f "$FAKE_STATE/pipx-tool.$2"
        ;;
esac
exit 0
"""

# The part of a fake environment's `python` that stands in for pip. `$dir`
# holds the commands and `$site` the installed package records.
FAKE_PIP = r"""printf 'pip %s\n' "$*" >> "$FAKE_LOG"
case "$*" in *failed-install*) exit 23 ;; esac
make_launcher() {
    printf '#!/bin/sh\ncase "$*" in --version) echo "sneck 9.9.9" ;; *) exit 0 ;; esac\n' > "$1"
    chmod +x "$1"
}
make_broken() {
    printf '#!/bin/sh\nexit 1\n' > "$1"
    chmod +x "$1"
}
spec=""
for arg in "$@"; do [ "$arg" = tiktoken ] || spec=$arg; done
if [ "$3" = uninstall ]; then
    rm -rf "$site"/skill_control_plane-*.dist-info
    rm -f "$dir/skills-mgr"
    # As pip does when two packages installed a file of the same name.
    [ -z "${FAKE_SHARED_COMMAND:-}" ] || rm -f "$dir/sneck"
    exit 0
fi
record=sneck-1.1.0
# Like pip, a package asked for by name that is already installed is left alone.
case "$*" in
    *--force-reinstall*) : ;;
    *) case "$spec" in
           sneck|sneck==*) [ ! -d "$site/$record.dist-info" ] || exit 0 ;;
       esac ;;
esac
mkdir -p "$site/$record.dist-info"
printf 'Metadata-Version: 2.1\nName: sneck\n' > "$site/$record.dist-info/METADATA"
"""

# A python3 that is "3.12": answers the version probe, creates a fake venv
# whose pip records its arguments, and publishes a launcher without replacing it.
FAKE_PYTHON = r"""#!/bin/sh
case "$1" in
    -c) exit 0 ;;
    -m)
        if [ "$2" = venv ]; then
            [ -n "${FAKE_SEED:-}" ] || [ -f "$3.sneck-lock/pid" ] || { echo "lock pid missing" >&2; exit 9; }
            mkdir -p "$3/bin"
            printf 'home = %s\n' "${FAKE_VENV_HOME:-fake}" > "$3/pyvenv.cfg"
            cat > "$3/bin/python" <<'PY'
#!/bin/sh
case "$1" in
    -c) exit 0 ;;
esac
dir=$(dirname "$0")
site=$(dirname "$dir")/lib/python3.12/site-packages
""" + FAKE_PIP + r"""make_old_doctor() {
    printf '#!/bin/sh\ncase "$*" in\n  --version) echo "sneck 1.1.0" ;;\n  *doctor*) printf "issues found:\\n  repair: the skill index is missing or unusable; rebuild it\\n"; exit 1 ;;\n  *) exit 0 ;;\nesac\n' > "$1"
    chmod +x "$1"
}
case "$*" in
    *no-sneck*) : ;;
    *always-broken*) make_broken "$dir/sneck" ;;
    *old-doctor*) make_old_doctor "$dir/sneck" ;;
    *bad-first*)
        case "$*" in
            *--force-reinstall*) make_launcher "$dir/sneck" ;;
            *) make_broken "$dir/sneck" ;;
        esac ;;
    *) make_launcher "$dir/sneck" ;;
esac
PY
            chmod +x "$3/bin/python"
            printf 'venv %s\n' "$3" >> "$FAKE_LOG"
            printf 'env PIP_USER=%s PIP_NO_INPUT=%s PIP_INDEX_URL=%s\n' "${PIP_USER-}" "${PIP_NO_INPUT-}" "${PIP_INDEX_URL-}" >> "$FAKE_LOG"
            exit 0
        fi ;;
esac
exit 1
"""


FAKE_PS_PYTHON = r"""#!/bin/sh
case "$1" in
    -c) exit 0 ;;
    -m)
        if [ "$2" = venv ]; then
            mkdir -p "$3/Scripts"
            printf 'home = fake\n' > "$3/pyvenv.cfg"
            cat > "$3/Scripts/python" <<'PY'
#!/bin/sh
case "$1" in
    -c) exit 0 ;;
esac
dir=$(dirname "$0")
site=$(dirname "$dir")/Lib/site-packages
""" + FAKE_PIP + r"""case "$*" in
    *always-broken*) make_broken "$dir/sneck" ;;
    *bad-first*)
        case "$*" in
            *--force-reinstall*) make_launcher "$dir/sneck" ;;
            *) make_broken "$dir/sneck" ;;
        esac ;;
    *) make_launcher "$dir/sneck" ;;
esac
PY
            chmod +x "$3/Scripts/python"
            printf 'venv %s\n' "$3" >> "$FAKE_LOG"
            exit 0
        fi ;;
esac
exit 1
"""


# install.ps1 runs native commands, which on Windows are copies rather than
# links, so these fakes write files into the bin folder.
_FAKE_PS_TOOL = '''#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_LOG"
bin="$FAKE_STATE/@TOOL@-bin"
venvs="$FAKE_STATE/@TOOL@-venvs"
held="$FAKE_STATE/@TOOL@-tool"
spec=""
for arg in "$@"; do spec=$arg; done
install_sneck() {
    case "$spec" in *failed-install*) exit 23 ;; esac
    mkdir -p "$bin" "$venvs/sneck/bin"
    rm -f "$venvs/sneck/bin/"*
    printf 'sneck v1.1.0\\n%s' "$1" > "$held.sneck"
    : > "$venvs/sneck/bin/sneck"
    printf '#!/bin/sh\\ncase "$*" in --version) echo "sneck 9.9.9" ;; *) exit 0 ;; esac\\n' > "$bin/sneck.exe"
    chmod +x "$bin/sneck.exe"
}
remove_tool() {
    rm -f "$held.$1"
    rm -rf "$venvs/$1"
}
@CASES@
exit 0
'''
FAKE_PS_UV = _FAKE_PS_TOOL.replace("@TOOL@", "uv").replace("@CASES@", '''case "$1 $2" in
    "tool list") cat "$held".* 2>/dev/null ;;
    "tool dir") if [ "${3:-}" = --bin ]; then echo "$bin"; else echo "$venvs"; fi ;;
    "tool install") install_sneck "- sneck
" ;;
    "tool uninstall")
        # The real uv removes the tool's command names.
        while IFS= read -r line; do
            case "$line" in "- "*) [ "${line#- }" = sneck ] || rm -f "$bin/${line#- }.exe" ;; esac
        done < "$held.$3"
        remove_tool "$3" ;;
esac''')
FAKE_PS_PIPX = _FAKE_PS_TOOL.replace("@TOOL@", "pipx").replace("@CASES@", '''case "$1" in
    list) cat "$held".* 2>/dev/null ;;
    environment) case "$3" in PIPX_BIN_DIR) echo "$bin" ;; PIPX_LOCAL_VENVS) echo "$venvs" ;; esac ;;
    install) install_sneck "" ;;
    uninstall)
        [ "$2" = sneck ] || rm -f "$bin/skills-mgr.exe"
        remove_tool "$2" ;;
esac''')


def _write_exe(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@unittest.skipUnless(os.name == "posix" and Path("/bin/sh").exists(), "POSIX shell required")
class InstallShTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin = self.tmp / "sandbox-bin"
        self.bin.mkdir()
        self.state = self.tmp / "state"
        self.state.mkdir()
        self.log = self.tmp / "calls.log"
        for tool in HOST_TOOLS + FAKE_TOOLS:
            found = shutil.which(tool)
            if found is None:
                self.skipTest(f"host tool {tool!r} not found")
            (self.bin / tool).symlink_to(found)

    def add_fake(self, name: str, body: str) -> None:
        target = self.bin / name
        if target.is_symlink():
            target.unlink()
        _write_exe(target, body)

    def run_sh(self, *args: str, expect: int | None = 0, extra_env: dict | None = None,
               umask: int = -1, script: Path = INSTALL_SH) -> subprocess.CompletedProcess:
        env = {
            "PATH": str(self.bin),
            "HOME": str(self.home),
            "FAKE_LOG": str(self.log),
            "FAKE_STATE": str(self.state),
            "TMPDIR": str(self.tmp),
        }
        if extra_env:
            env.update(extra_env)
        proc = subprocess.run(
            ["/bin/sh", str(script), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            umask=umask,
        )
        if expect is not None:
            self.assertEqual(
                proc.returncode, expect, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
            )
        return proc

    def calls(self) -> list[str]:
        if not self.log.exists():
            return []
        return self.log.read_text(encoding="utf-8").splitlines()

    def next_step_command(self, out: str) -> str:
        for line in out.splitlines():
            lower = line.lower()
            marker = "next step: run "
            if marker in lower:
                start = lower.index(marker) + len(marker)
                tail = line[start:]
                return tail.rsplit(" to open the local web app", 1)[0]
        self.fail(f"no next step in output:\n{out}")

    def run_printed_command(self, command: str) -> subprocess.CompletedProcess:
        env = {
            "PATH": str(self.bin),
            "HOME": str(self.home),
            "FAKE_LOG": str(self.log),
            "FAKE_STATE": str(self.state),
        }
        return subprocess.run(
            ["/bin/sh", "-c", command],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    # --- earlier installs ---------------------------------------------------

    def share(self, app: str = "sneck-app") -> Path:
        return self.home / ".local/share" / app

    def bindir(self) -> Path:
        return self.home / ".local/bin"

    def seed_alias(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "sneck").symlink_to("skills-mgr")

    def seed_venv(self, app: str = OLD_DIST, *, dist: str = "skill_control_plane",
                  commands: tuple = ("skills-mgr",), record: bool = True,
                  prefix: Path | None = None, bindir: Path | None = None,
                  python: bool = False, extra: tuple = ()) -> Path:
        """What an earlier installer left behind: environment, links, records."""
        self.add_fake("python3", FAKE_PYTHON)
        prefix = prefix or self.share(app) / "venv"
        bindir = bindir or self.bindir()
        prefix.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(self.bin / "python3"), "-m", "venv", str(prefix)], check=True,
                       env={"PATH": str(self.bin), "FAKE_SEED": "1", "FAKE_LOG": str(self.tmp / "seed.log")})
        for name in (dist, *extra):
            info = prefix / f"lib/python3.12/site-packages/{name}-1.0.2.dist-info"
            info.mkdir(parents=True)
            (info / "METADATA").write_text(
                f"Metadata-Version: 2.1\nName: {name.replace('_', '-')}\n", encoding="utf-8")
        bindir.mkdir(parents=True, exist_ok=True)
        for name in commands:
            _write_exe(prefix / "bin" / name, _launcher_text("skills-mgr 1.0.2"))
            (bindir / name).symlink_to(prefix / "bin" / name)
        if "sneck" not in commands:
            self.seed_alias(bindir)
        if record:
            (prefix / OLD_RECORD).write_text(OLD_VENV_OWNER, encoding="utf-8")
        if python:
            pydir = prefix.parent / "python"
            (pydir / "bin").mkdir(parents=True)
            _write_exe(pydir / "bin/python3", FAKE_PYTHON)
            (pydir / OLD_RECORD).write_text(OLD_PYTHON_OWNER, encoding="utf-8")
        return prefix

    def seed_tool(self, method: str, dist: str = OLD_DIST, commands: tuple = ("skills-mgr",)) -> Path:
        """What `uv tool install` or `pipx install` of an earlier release left."""
        tools = self.state / ("uv-tools-dir" if method == "uv" else "pipx-venvs")
        bindir = self.state / f"{method}-bin"
        bindir.mkdir(parents=True, exist_ok=True)
        (tools / dist / "bin").mkdir(parents=True)
        for name in commands:
            _write_exe(tools / dist / "bin" / name, _launcher_text("skills-mgr 1.0.2"))
            (bindir / name).symlink_to(tools / dist / "bin" / name)
        if "sneck" not in commands:
            self.seed_alias(bindir)
        listed = "".join(f"- {name}\n" for name in commands) if method == "uv" else ""
        (self.state / f"{method}-tool.{dist}").write_text(f"{dist} v1.0.2\n{listed}", encoding="utf-8")
        return bindir

    def seed_library(self) -> Path:
        skill = self.home / ".local/share/skills-manager/skills/demo/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: demo\n---\n", encoding="utf-8")
        return skill

    def bin_targets(self, folder: Path) -> dict[str, str]:
        return {p.name: os.readlink(p) for p in sorted(folder.iterdir()) if p.is_symlink()}

    def installed_records(self, prefix: Path) -> list[str]:
        return sorted(p.name for p in prefix.glob("lib/python*/site-packages/*.dist-info"))

    def assert_only_new_venv(self, prefix: Path, bindir: Path | None = None) -> None:
        self.assertEqual(self.bin_targets(bindir or self.bindir()), {"sneck": str(prefix / "bin/sneck")})
        self.assertEqual(self.installed_records(prefix), ["sneck-1.1.0.dist-info"])
        self.assertEqual((prefix / RECORD).read_text(encoding="utf-8"), "sneck venv 1\n")
        self.assertFalse((prefix / OLD_RECORD).exists())

    # --- folder permissions -------------------------------------------------

    def modes(self, *folders: Path) -> list[str]:
        return [oct(stat.S_IMODE(folder.stat().st_mode)) for folder in folders]

    def test_new_folders_are_never_writable_by_other_users(self):
        """Sneck refuses a data folder below one that other users can write to."""
        self.add_fake("python3", FAKE_PYTHON)
        local = self.home / ".local"
        for umask, mode in ((0o002, "0o755"), (0o000, "0o755"), (0o077, "0o700")):
            with self.subTest(umask=oct(umask)):
                shutil.rmtree(local, ignore_errors=True)
                self.run_sh("--method", "venv", umask=umask)
                self.assertEqual(self.modes(local, local / "share", local / "bin"), [mode] * 3)

    def test_tools_the_installer_runs_create_private_folders_too(self):
        for name, body, folder in (("uv", FAKE_UV, "uv-tools-dir"), ("pipx", FAKE_PIPX, "pipx-venvs")):
            with self.subTest(method=name):
                self.add_fake(name, body)
                self.run_sh("--method", name, umask=0o002)
                self.assertEqual(self.modes(self.state / folder), ["0o755"])

    def test_an_existing_folder_keeps_its_permissions(self):
        self.add_fake("python3", FAKE_PYTHON)
        share = self.home / ".local" / "share"
        share.mkdir(parents=True)
        share.chmod(0o775)
        self.run_sh("--method", "venv", umask=0o002)
        self.assertEqual(self.modes(share), ["0o775"])

    # --- method selection -------------------------------------------------

    def test_uv_is_preferred_and_gets_python_and_extras(self):
        self.add_fake("uv", FAKE_UV)
        self.add_fake("pipx", FAKE_PIPX)
        self.run_sh("--version", "1.1.0", "--with-tiktoken", script=released(INSTALL_SH, self.tmp))
        self.assertIn(
            "tool install --force --python >=3.11 --with tiktoken sneck==1.1.0",
            self.calls(),
        )
        self.assertFalse(any(c.startswith("install") for c in self.calls()), "pipx must not run")

    def test_pipx_is_used_when_uv_is_absent(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh("--with-tiktoken")
        calls = self.calls()
        self.assertIn(
            f"install --force --python {self.bin / 'python3'} {SOURCE_ARCHIVE}", calls
        )
        self.assertIn("inject sneck tiktoken", calls)

    def test_venv_install_links_a_working_command(self):
        self.add_fake("python3", FAKE_PYTHON)
        startup_files = (".bashrc", ".zshrc", ".profile", ".bash_profile")
        for name in startup_files:
            (self.home / name).write_text("# mine\n", encoding="utf-8")
        out = self.run_sh("--source").stdout
        prefix = self.home / ".local/share/sneck-app/venv"
        link = self.home / ".local/bin/sneck"
        self.assertIn(f"venv {prefix}", self.calls())
        self.assertTrue(
            any(c.startswith("pip -m pip install") and c.endswith("main.tar.gz") for c in self.calls()),
            self.calls(),
        )
        self.assertTrue(link.is_symlink())
        self.assertEqual(Path(os.readlink(link)), prefix / "bin/sneck")
        self.assertIn("installed: sneck 9.9.9", out)
        # PATH does not contain ~/.local/bin here, and the rc files stay untouched.
        self.assertIn('export PATH="', out)
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), sorted((".local", *startup_files)))
        for name in startup_files:
            self.assertEqual((self.home / name).read_text(encoding="utf-8"), "# mine\n")

    def test_xdg_data_home_and_explicit_dirs_are_honoured(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.tmp / "custom/env"
        bindir = self.tmp / "custom/bin"
        self.run_sh("--method", "venv", "--prefix", str(prefix), "--bin-dir", str(bindir))
        self.assertTrue((prefix / "pyvenv.cfg").exists())
        self.assertTrue((bindir / "sneck").is_symlink())
        self.assertFalse((self.home / ".local").exists())

    def test_dry_run_changes_nothing(self):
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh("--dry-run").stdout
        self.assertIn("-m venv", out)
        self.assertIn("dry run: nothing was changed", out)
        self.assertEqual(self.calls(), [])
        self.assertEqual(list(self.home.iterdir()), [])

    # --- refusals ---------------------------------------------------------

    def test_no_python_and_no_uv_is_a_clear_error(self):
        proc = self.run_sh(expect=1)
        self.assertIn("no Python 3.11 or newer found", proc.stderr)
        self.assertIn("uv", proc.stderr)

    def test_bad_arguments_are_refused_before_anything_runs(self):
        self.add_fake("uv", FAKE_UV)
        for args, message in (
            (("--method", "brew"), "--method must be uv, pipx or venv"),
            (("--version", "1.0; rm -rf ~"), "invalid --version"),
            (("--version", "-e"), "invalid --version"),
            (("--source", "--version", "1.0.2"), "cannot be combined"),
            (("--from", "--editable"), "cannot start with '-'"),
            (("--frobnicate",), "unknown option"),
            (("--method",), "needs a value"),
        ):
            with self.subTest(args=args):
                proc = self.run_sh(*args, expect=1)
                self.assertIn(message, proc.stderr)
        self.assertEqual(self.calls(), [])

    def test_existing_non_venv_prefix_is_not_touched(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.tmp / "precious"
        prefix.mkdir()
        (prefix / "keep.txt").write_text("mine", encoding="utf-8")
        proc = self.run_sh("--prefix", str(prefix), expect=1)
        self.assertIn("is not a virtual environment", proc.stderr)
        self.assertEqual([p.name for p in prefix.iterdir()], ["keep.txt"])

    def test_install_and_uninstall_leave_an_unowned_virtualenv_alone(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.tmp / "unrelated"
        prefix.mkdir()
        (prefix / "pyvenv.cfg").write_text("home = unrelated\n", encoding="utf-8")
        (prefix / "keep.txt").write_text("keep me", encoding="utf-8")
        args = ("--method", "venv", "--prefix", str(prefix))
        self.assertIn("does not belong to Sneck", self.run_sh(*args, expect=1).stderr)
        self.assertIn("leaving", self.run_sh(*args, "--uninstall").stdout)
        self.assertEqual(sorted(p.name for p in prefix.iterdir()), ["keep.txt", "pyvenv.cfg"])
        self.assertEqual(self.calls(), [])

    # --- uninstall --------------------------------------------------------

    def test_uninstall_removes_venv_and_link_but_never_skill_data(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        data = self.home / ".local/share/skills-manager/skills/demo"
        data.mkdir(parents=True)
        (data / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        out = self.run_sh("--uninstall").stdout
        self.assertIn("removed", out)
        self.assertFalse((self.home / ".local/share/sneck-app/venv").exists())
        self.assertFalse((self.home / ".local/share/sneck-app").exists())
        self.assertFalse(os.path.lexists(self.home / ".local/bin/sneck"))
        self.assertTrue((data / "SKILL.md").exists())

    def unmarked_custom_env(self, *distributions: str) -> Path:
        """An environment outside the default folder, without an ownership record."""
        prefix = self.home / "my envs/venv"
        launcher = prefix / "bin/skills-mgr"
        launcher.parent.mkdir(parents=True)
        _write_exe(launcher, "#!/bin/sh\necho skills-mgr 1.0.2\n")
        (prefix / "pyvenv.cfg").write_text("home = fake\n", encoding="utf-8")
        (prefix / "keep.txt").write_text("keep", encoding="utf-8")
        for name in distributions:
            info = prefix / f"lib/python3.12/site-packages/{name}-1.0.2.dist-info"
            info.mkdir(parents=True)
            (info / "METADATA").write_text(
                f"Metadata-Version: 2.1\nName: {name.replace('_', '-')}\n", encoding="utf-8")
        link = self.bindir() / "skills-mgr"
        link.parent.mkdir(parents=True)
        link.symlink_to(launcher)
        return prefix

    def test_uninstall_keeps_an_unrecorded_environment_with_anything_else_in_it(self):
        for distributions in ((), ("pip",), ("skill_control_plane", "django")):
            with self.subTest(distributions=distributions):
                shutil.rmtree(self.home / "my envs", ignore_errors=True)
                shutil.rmtree(self.home / ".local", ignore_errors=True)
                prefix = self.unmarked_custom_env(*distributions)
                out = self.run_sh("--uninstall", "--method", "venv", "--prefix", str(prefix)).stdout
                self.assertIn("ownership could not be verified", out)
                self.assertTrue((prefix / "keep.txt").exists())

    def test_uninstall_removes_an_unrecorded_custom_environment_holding_only_sneck(self):
        prefix = self.unmarked_custom_env("skill_control_plane", "pip", "tiktoken")
        self.run_sh("--uninstall", "--method", "venv", "--prefix", str(prefix))
        self.assertFalse(prefix.exists())

    def test_empty_home_is_refused_before_anything_is_written(self):
        self.add_fake("python3", FAKE_PYTHON)
        xdg = self.tmp / "xdg"
        proc = self.run_sh("--dry-run", expect=None, extra_env={"HOME": "", "XDG_DATA_HOME": str(xdg)})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("HOME is not set", proc.stderr)
        self.assertFalse(xdg.exists())

    def test_marked_virtualenv_can_be_uninstalled_if_the_launcher_went_missing(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        prefix = self.home / ".local/share/sneck-app/venv"
        (self.home / ".local/bin/sneck").unlink()
        self.run_sh("--uninstall")
        self.assertFalse(prefix.exists())

    def test_failed_dependency_install_can_be_retried_in_the_owned_prefix(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.home / ".local/share/sneck-app/venv"
        launcher = self.home / ".local/bin/sneck"
        self.run_sh("--from", "failed-install", expect=23)
        self.assertTrue((prefix / RECORD).is_file())
        self.assertFalse(os.path.lexists(launcher))
        self.assertFalse(prefix.with_name("venv.sneck-lock").exists())
        self.run_sh()
        self.assertTrue(launcher.is_symlink())

    def test_locked_virtualenv_refuses_a_second_install_or_uninstall(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        prefix = self.home / ".local/share/sneck-app/venv"
        prefix.with_name("venv.sneck-lock").mkdir()
        previous = self.calls()
        for args in ((), ("--uninstall",)):
            with self.subTest(args=args):
                self.assertIn("could not lock", self.run_sh(*args, expect=1).stderr)
        self.assertTrue((prefix / RECORD).is_file())
        self.assertEqual(self.calls(), previous)

    def test_linked_prefix_is_also_refused_with_a_trailing_slash(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        real = self.home / ".local/share/sneck-app/venv"
        alias = self.tmp / "alias"
        alias.symlink_to(real, target_is_directory=True)
        prefix = ("--method", "venv", "--prefix", str(alias) + "/")
        self.assertIn("is a link", self.run_sh(*prefix, expect=1).stderr)
        self.assertIn("leaving", self.run_sh(*prefix, "--uninstall").stdout)
        self.assertTrue(real.exists())
        self.assertTrue(alias.is_symlink())

    def test_uninstall_leaves_a_foreign_link_alone(self):
        bindir = self.home / ".local/bin"
        bindir.mkdir(parents=True)
        (bindir / "sneck").symlink_to("/opt/elsewhere/skills-mgr")
        out = self.run_sh("--uninstall").stdout
        self.assertIn("leaving", out)
        self.assertTrue((bindir / "sneck").is_symlink())

    # --- versions that can no longer be installed ----------------------------

    def test_releases_before_1_1_0_are_refused_before_anything_runs(self):
        self.add_fake("uv", FAKE_UV)
        wheel = self.tmp / "skill_control_plane-1.0.2-py3-none-any.whl"
        wheel.write_bytes(b"")
        for args in (
            ("--version", "1.0.2"), ("--version=1.0.0",), ("--version", "1.0"), ("--version", "0.9"),
            ("--version", "1.0rc1"), ("--from", "skill-control-plane"), ("--from", "skill_control_plane"),
            ("--from", "skill-control-plane==1.0.2"), ("--from", str(wheel)),
            ("--from", "skill-control-plane @ https://example.invalid/a.whl"),
        ):
            with self.subTest(args=args):
                proc = self.run_sh(*args, expect=1)
                self.assertIn("versions before 1.1.0 cannot be installed with this script", proc.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_later_versions_and_a_checkout_folder_of_any_name_are_installed(self):
        self.add_fake("uv", FAKE_UV)
        checkout = self.tmp / "skill-control-plane"
        checkout.mkdir()
        script = released(INSTALL_SH, self.tmp)
        for args, spec in (
            (("--version", "1.1.0"), "sneck==1.1.0"),
            (("--version", "1.10.0"), "sneck==1.10.0"),
            (("--from", str(checkout)), str(checkout)),
        ):
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                self.run_sh(*args, script=script)
                self.assertIn(f"tool install --force --python >=3.11 {spec}", self.calls())

    def test_pypi_is_never_asked_for_sneck_before_the_release(self):
        for method, name, body in (("uv", "uv", FAKE_UV), ("pipx", "pipx", FAKE_PIPX), ("venv", "python3", FAKE_PYTHON)):
            with self.subTest(method=method):
                self.log.unlink(missing_ok=True)
                self.add_fake(name, body)
                self.run_sh("--method", method)
                self.assertTrue(any(SOURCE_ARCHIVE in call.split() for call in self.calls()), self.calls())
                self.assertFalse(any("install" in call and re.search(r" sneck(==|$)", call) for call in self.calls()),
                                 self.calls())

    def test_running_again_replaces_a_copy_of_main_with_the_same_version(self):
        self.add_fake("python3", FAKE_PYTHON)
        for args, forced in (((), True), (("--source",), True), (("--from", "./wheel.whl"), False)):
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                self.run_sh("--method", "venv", *args)
                installs = [call for call in self.calls() if call.startswith("pip -m pip install")]
                self.assertEqual(["--force-reinstall" in call for call in installs], [forced])

    def test_a_pypi_version_is_refused_before_the_release(self):
        self.add_fake("uv", FAKE_UV)
        proc = self.run_sh("--version", "1.1.0", expect=1)
        self.assertIn("sneck is not on PyPI yet", proc.stderr)
        self.assertEqual(self.calls(), [])

    def test_the_release_switch_installs_from_pypi(self):
        self.add_fake("uv", FAKE_UV)
        self.run_sh(script=released(INSTALL_SH, self.tmp))
        self.assertIn("tool install --force --python >=3.11 sneck", self.calls())

    # --- upgrading a virtual environment -------------------------------------

    def test_venv_in_the_old_app_folder_moves_to_the_new_one(self):
        old = self.seed_venv(python=True)
        library = self.seed_library()
        out = self.run_sh().stdout
        new = self.share() / "venv"
        self.assert_only_new_venv(new)
        self.assertFalse(old.parent.exists(), "the old environment, Python and app folder go")
        self.assertIn("removing the earlier install", out)
        self.assertTrue(library.is_file())
        self.log.unlink()
        self.run_sh()
        self.assertEqual(len([c for c in self.calls() if c.startswith("pip ")]), 1)

    def test_venv_of_the_old_release_in_the_new_folder_is_upgraded_in_place(self):
        prefix = self.seed_venv("sneck-app")
        out = self.run_sh().stdout
        self.assertIn("replacing the earlier install", out)
        self.assertEqual([c for c in self.calls() if c.startswith("pip ")], [
            f"pip -m pip install --upgrade --disable-pip-version-check --force-reinstall {SOURCE_ARCHIVE}",
            "pip -m pip uninstall -y --disable-pip-version-check skill-control-plane",
        ])
        self.assert_only_new_venv(prefix)

    def test_source_install_with_extra_command_links_keeps_only_sneck(self):
        prefix = self.seed_venv("sneck-app", dist="sneck", commands=(*OLD_COMMANDS, "sneck"))
        checkout = self.tmp / "checkout"
        checkout.mkdir()
        self.run_sh("--from", str(checkout))
        self.assertEqual(self.bin_targets(self.bindir()), {"sneck": str(prefix / "bin/sneck")})
        self.assertFalse((prefix / OLD_RECORD).exists())

    def test_reinstall_after_removing_the_old_package_repairs_a_shared_command(self):
        prefix = self.seed_venv("sneck-app")
        self.run_sh(extra_env={"FAKE_SHARED_COMMAND": "1"})
        self.assertIn("pip -m pip install --upgrade --disable-pip-version-check --force-reinstall --no-deps "
                      + SOURCE_ARCHIVE, self.calls())
        self.assert_only_new_venv(prefix)

    def test_venv_upgrade_stopped_between_steps_is_repaired_by_running_again(self):
        self.seed_venv()
        self.run_sh()
        prefix = self.share() / "venv"
        (prefix / "bin/sneck").unlink()
        self.run_sh()
        self.assert_only_new_venv(prefix)
        self.assertTrue((prefix / "bin/sneck").is_file())

    def test_failed_move_leaves_the_earlier_install_working(self):
        for spec, status in (("failed-install", 23), ("always-broken", 1), ("no-sneck", 1)):
            with self.subTest(spec=spec):
                shutil.rmtree(self.home / ".local", ignore_errors=True)
                old = self.seed_venv(python=True)
                before = self.bin_targets(self.bindir())
                proc = self.run_sh("--from", spec, expect=status)
                self.assertIn("fail", proc.stderr)
                self.assertEqual(self.bin_targets(self.bindir()), before)
                self.assertTrue((old / "bin/skills-mgr").is_file())
                self.assertTrue((old.parent / "python/bin/python3").is_file())
                self.run_sh()
                self.assert_only_new_venv(self.share() / "venv")
                self.assertFalse(old.parent.exists())

    def test_failed_download_reports_that_the_earlier_install_is_still_there(self):
        self.seed_venv()
        proc = self.run_sh("--from", "failed-install", expect=23)
        self.assertIn("the previous version is still installed", proc.stderr)

    def test_tiktoken_is_kept_when_the_environment_moves(self):
        self.seed_venv(extra=("tiktoken",))
        self.run_sh()
        self.assertTrue(any(c.startswith("pip -m pip install") and c.endswith(f"{SOURCE_ARCHIVE} tiktoken") for c in self.calls()))

    def test_unrecorded_old_environment_is_recognised_by_its_launcher(self):
        old = self.seed_venv(record=False)
        self.run_sh()
        self.assert_only_new_venv(self.share() / "venv")
        self.assertFalse(old.exists())

    def test_unproven_old_environment_and_other_peoples_links_are_left_alone(self):
        self.add_fake("python3", FAKE_PYTHON)
        old = self.share(OLD_DIST) / "venv"
        old.mkdir(parents=True)
        (old / "pyvenv.cfg").write_text("home = mine\n", encoding="utf-8")
        python = old.parent / "python"
        python.mkdir()
        (python / OLD_RECORD).write_text(OLD_PYTHON_OWNER, encoding="utf-8")
        self.bindir().mkdir(parents=True)
        (self.bindir() / "skills-mgr").symlink_to("/opt/elsewhere/skills-mgr")
        (self.bindir() / "jackfield").write_text("mine\n", encoding="utf-8")
        self.run_sh()
        self.assertEqual(os.readlink(self.bindir() / "skills-mgr"), "/opt/elsewhere/skills-mgr")
        self.assertEqual((self.bindir() / "jackfield").read_text(encoding="utf-8"), "mine\n")
        self.assertTrue((old / "pyvenv.cfg").is_file())
        self.assertTrue(python.is_dir(), "an environment that stays may be built from it")

    def test_python_that_the_new_environment_is_built_from_is_kept(self):
        old = self.seed_venv(python=True)
        python = old.parent / "python"
        self.run_sh(extra_env={"FAKE_VENV_HOME": str(python / "bin")})
        self.assertTrue((python / "bin/python3").is_file())
        self.assertFalse(old.exists())

    def test_old_environment_still_used_from_another_folder_on_path_is_kept(self):
        custom = self.tmp / "tools"
        old = self.seed_venv(bindir=custom)
        path = f"{self.bin}:{custom}"
        out = self.run_sh(extra_env={"PATH": path}).stdout
        self.assertIn("keeping the earlier install", out)
        self.assertTrue((old / "bin/skills-mgr").is_file())
        self.run_sh("--bin-dir", str(custom), extra_env={"PATH": path})
        self.assert_only_new_venv(self.share() / "venv", custom)
        self.assertFalse(old.exists())

    def test_custom_prefix_is_upgraded_in_place(self):
        prefix = self.home / "my envs/venv"
        self.seed_venv(prefix=prefix, record=False)
        self.run_sh("--prefix", str(prefix))
        self.assert_only_new_venv(prefix)
        self.assertFalse(self.share().joinpath("venv").exists())

    def test_linked_app_folder_is_not_removed_as_the_old_one(self):
        self.seed_venv()
        self.share().symlink_to(self.share(OLD_DIST), target_is_directory=True)
        self.run_sh()
        prefix = self.share() / "venv"
        self.assertTrue((prefix / "bin/sneck").is_file())
        self.assertEqual(self.bin_targets(self.bindir()), {"sneck": str(prefix / "bin/sneck")})

    def test_an_earlier_installer_still_running_blocks_the_move(self):
        old = self.seed_venv()
        lock = old.with_name("venv.skills-manager-lock")
        lock.mkdir()
        (lock / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
        self.assertIn("could not lock", self.run_sh(expect=1).stderr)
        self.assertEqual(self.calls(), [])
        dead = subprocess.Popen(["/bin/sh", "-c", "exit 0"])
        dead.wait()
        (lock / "pid").write_text(f"{dead.pid}\n", encoding="utf-8")
        self.run_sh()
        self.assertFalse(old.parent.exists())

    def test_dry_run_over_an_earlier_install_changes_nothing(self):
        old = self.seed_venv(python=True)
        before = sorted(str(p) for p in self.home.rglob("*"))
        out = self.run_sh("--dry-run").stdout
        self.assertIn("removing the earlier install", out)
        self.assertEqual(sorted(str(p) for p in self.home.rglob("*")), before)
        self.assertEqual(self.calls(), [])
        self.assertTrue(old.exists())

    # --- upgrading uv and pipx -----------------------------------------------

    def assert_only_sneck_tool(self, method: str) -> None:
        tools = self.state / ("uv-tools-dir" if method == "uv" else "pipx-venvs")
        self.assertEqual(self.bin_targets(self.state / f"{method}-bin"),
                         {"sneck": str(tools / "sneck/bin/sneck")})
        self.assertFalse((tools / OLD_DIST).exists())
        self.assertFalse((self.state / f"{method}-tool.{OLD_DIST}").exists())

    def test_uv_upgrade_leaves_only_sneck(self):
        self.add_fake("uv", FAKE_UV)
        self.seed_tool("uv")
        self.run_sh()
        calls = [c for c in self.calls() if c.startswith(("tool install", "tool uninstall"))]
        self.assertEqual(calls, [f"tool install --force --python >=3.11 {SOURCE_ARCHIVE}",
                                 "tool uninstall skill-control-plane"])
        self.assert_only_sneck_tool("uv")

    def test_pipx_upgrade_leaves_only_sneck(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.seed_tool("pipx")
        self.run_sh()
        self.assertIn("uninstall skill-control-plane", self.calls())
        self.assertEqual(sum(c.startswith("install ") for c in self.calls()), 1)
        self.assert_only_sneck_tool("pipx")

    def test_upgrade_puts_back_a_command_the_uninstall_removed(self):
        for method, body, prefix in (("uv", FAKE_UV, "tool install"), ("pipx", FAKE_PIPX, "install ")):
            with self.subTest(method=method):
                self.add_fake(method, body)
                self.seed_tool(method)
                self.log.unlink(missing_ok=True)
                self.run_sh("--method", method, extra_env={"FAKE_SHARED_COMMAND": "1"})
                self.assertEqual(sum(c.startswith(prefix) for c in self.calls()), 2)
                self.assert_only_sneck_tool(method)

    def test_source_tool_install_drops_the_links_it_no_longer_ships(self):
        for method, body in (("uv", FAKE_UV), ("pipx", FAKE_PIPX)):
            with self.subTest(method=method):
                self.add_fake(method, body)
                self.seed_tool(method, "sneck", (*OLD_COMMANDS, "sneck"))
                self.run_sh("--method", method)
                self.assert_only_sneck_tool(method)

    def test_old_tool_is_kept_when_the_new_one_cannot_be_installed(self):
        for method, body in (("uv", FAKE_UV), ("pipx", FAKE_PIPX)):
            for spec, status in (("failed-install", 23), ("no-sneck", 1)):
                with self.subTest(method=method, spec=spec):
                    shutil.rmtree(self.state, ignore_errors=True)
                    self.log.unlink(missing_ok=True)
                    self.add_fake(method, body)
                    bindir = self.seed_tool(method)
                    self.run_sh("--method", method, "--from", spec, expect=status)
                    self.assertFalse(any("uninstall" in c for c in self.calls()))
                    self.assertTrue((bindir / "skills-mgr").is_file())
                    self.assertEqual(os.readlink(bindir / "sneck"), "skills-mgr")

    def test_method_reuse_picks_uv_or_pipx_when_they_hold_the_tool(self):
        self.add_fake("uv", FAKE_UV)
        self.add_fake("pipx", FAKE_PIPX)
        self.seed_tool("pipx")
        self.run_sh()
        self.assertTrue(any(c.startswith("install --force") for c in self.calls()))
        self.assertFalse(any(c.startswith("tool install") for c in self.calls()))

    # --- uninstalling earlier installs ---------------------------------------

    def test_uninstall_removes_earlier_and_current_venv_installs(self):
        current = self.seed_venv("sneck-app", dist="sneck", commands=("sneck",))
        self.bindir().joinpath("sneck").unlink()
        old = self.seed_venv(python=True)
        library = self.seed_library()
        self.assertIn("removed", self.run_sh("--uninstall").stdout)
        self.assertFalse(old.parent.exists())
        self.assertFalse(current.parent.exists())
        self.assertEqual(self.bin_targets(self.bindir()), {})
        self.assertTrue(library.is_file())

    def test_uninstall_removes_an_earlier_tool_install(self):
        for method, body, call in (("uv", FAKE_UV, "tool uninstall skill-control-plane"),
                                   ("pipx", FAKE_PIPX, "uninstall skill-control-plane")):
            with self.subTest(method=method):
                self.add_fake(method, body)
                bindir = self.seed_tool(method)
                self.run_sh("--uninstall")
                self.assertIn(call, self.calls())
                self.assertEqual(self.bin_targets(bindir), {})

    def test_uninstall_removes_the_old_link_when_the_tool_is_already_gone(self):
        self.add_fake("uv", FAKE_UV)
        bindir = self.seed_tool("uv")
        (bindir / "skills-mgr").unlink()
        (self.state / f"uv-tool.{OLD_DIST}").unlink()
        self.assertIn("removed", self.run_sh("--uninstall").stdout)
        self.assertFalse(os.path.lexists(bindir / "sneck"))
        self.assertNotIn("tool uninstall", " ".join(self.calls()))

    def test_uninstall_with_nothing_of_ours_says_so(self):
        self.add_fake("uv", FAKE_UV)
        self.add_fake("pipx", FAKE_PIPX)
        out = self.run_sh("--uninstall").stdout
        self.assertIn("nothing installed by this script was found", out)
        self.assertNotIn("uninstall skill-control-plane", " ".join(self.calls()))

    # --- names ----------------------------------------------------------------

    def test_environment_variables_set_the_defaults(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.add_fake("uv", FAKE_UV)
        prefix, bindir = self.tmp / "env/venv", self.tmp / "env/bin"
        self.run_sh(extra_env={"SNECK_INSTALL_METHOD": "venv", "SNECK_INSTALL_PREFIX": str(prefix),
                               "SNECK_INSTALL_BIN_DIR": str(bindir),
                               "SKILLS_MGR_INSTALL_METHOD": "brew"})
        self.assert_only_new_venv(prefix, bindir)

    def test_next_step_uses_sneck_when_its_bin_dir_is_on_path(self):
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh(extra_env={"PATH": f"{self.bin}:{self.bindir()}"}).stdout
        self.assertEqual(self.next_step_command(out), "sneck webui")
        self.assertNotIn('export PATH="', out)

    def test_spaces_quotes_and_brackets_in_home_work_everywhere(self):
        self.home = self.tmp / "home with space [b] 'q'"
        self.home.mkdir()
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh().stdout
        launcher = self.home / ".local/bin/sneck"
        self.assertTrue(launcher.is_symlink())
        path_line = next(line for line in out.splitlines() if 'export PATH="' in line)
        exported = self.run_printed_command(path_line + '\ncommand -v sneck')
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertEqual(exported.stdout.strip(), str(launcher))
        command = self.next_step_command(out)
        checked = self.run_printed_command(command.replace(" webui", " --version"))
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("sneck 9.9.9", checked.stdout)
        self.run_sh("--uninstall")
        self.assertFalse(os.path.lexists(launcher))

    def test_foreign_sneck_in_venv_bin_is_refused_and_kept(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.bindir().mkdir(parents=True)
        foreign = self.bindir() / "sneck"
        for make, message in ((lambda: foreign.write_text("foreign\n", encoding="utf-8"), "is not a link"),
                              (lambda: foreign.symlink_to(self.tmp / "another-tool"), "different installation")):
            with self.subTest(message=message):
                foreign.unlink(missing_ok=True)
                make()
                self.assertIn(message, self.run_sh(expect=1).stderr)
                self.assertTrue(os.path.lexists(foreign))
        self.assertEqual(self.calls(), [])

    def test_unrelated_sneck_elsewhere_on_path_is_untouched(self):
        self.add_fake("python3", FAKE_PYTHON)
        other = self.state / "other-bin"
        other.mkdir()
        foreign = other / "sneck"
        foreign.write_text("#!/bin/sh\necho other\n", encoding="utf-8")
        foreign.chmod(0o755)
        out = self.run_sh(extra_env={"PATH": f"{self.bin}:{other}"}).stdout
        self.assertIn(str(foreign), out)
        self.assertIn("terminal will run", out)
        self.assertTrue(foreign.exists())
        command = self.next_step_command(out)
        self.assertTrue(command.endswith("/sneck' webui"), command)
        checked = self.run_printed_command(command.replace(" webui", " --version"))
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("sneck 9.9.9", checked.stdout)

    # --- method conflicts and reuse ---------------------------------------

    def test_foreign_sneck_in_uv_bin_switches_to_venv_or_refuses(self):
        self.add_fake("uv", FAKE_UV)
        self.add_fake("python3", FAKE_PYTHON)
        uvbin = self.state / "uv-bin"
        uvbin.mkdir(parents=True)
        foreign = uvbin / "sneck"
        foreign.write_text("other\n", encoding="utf-8")
        out = self.run_sh().stdout
        self.assertIn(str(foreign), out)
        self.assertIn("another program", out)
        self.assertIn("venv", out)
        self.assertFalse(any(c.startswith("tool install") for c in self.calls()))
        self.assertTrue(any(c.startswith("venv ") for c in self.calls()))
        self.assertEqual(foreign.read_text(encoding="utf-8"), "other\n")
        self.log.unlink(missing_ok=True)
        proc = self.run_sh("--method", "uv", expect=1)
        self.assertIn(str(foreign), proc.stderr)
        self.assertIn("another program", proc.stderr)
        self.assertFalse(any(c.startswith("tool install") for c in self.calls()))
        self.assertEqual(foreign.read_text(encoding="utf-8"), "other\n")

    def test_foreign_sneck_in_pipx_bin_switches_to_venv_or_refuses(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.add_fake("python3", FAKE_PYTHON)
        pipxbin = self.state / "pipx-bin"
        pipxbin.mkdir(parents=True)
        foreign = pipxbin / "sneck"
        foreign.write_text("other\n", encoding="utf-8")
        out = self.run_sh().stdout
        self.assertIn(str(foreign), out)
        self.assertIn("another program", out)
        self.assertIn("venv", out)
        self.assertFalse(any(c.startswith("install --force") for c in self.calls()))
        self.assertTrue(any(c.startswith("venv ") for c in self.calls()))
        self.log.unlink(missing_ok=True)
        proc = self.run_sh("--method", "pipx", expect=1)
        self.assertIn(str(foreign), proc.stderr)
        self.assertIn("another program", proc.stderr)
        self.assertFalse(any(c.startswith("install --force") for c in self.calls()))
        self.assertEqual(foreign.read_text(encoding="utf-8"), "other\n")

    def test_foreign_old_names_block_uv_only_while_it_holds_the_package(self):
        self.add_fake("uv", FAKE_UV)
        uvbin = self.state / "uv-bin"
        uvbin.mkdir(parents=True)
        for name in OLD_COMMANDS:
            (uvbin / name).write_text("other\n", encoding="utf-8")
        self.run_sh("--method", "uv")
        for name in OLD_COMMANDS:
            self.assertEqual((uvbin / name).read_text(encoding="utf-8"), "other\n")
        self.log.unlink()
        proc = self.run_sh("--method", "uv", expect=1)
        self.assertIn("another program", proc.stderr)
        self.assertFalse(any(c.startswith("tool install") for c in self.calls()))

    def test_method_reuse_keeps_existing_venv_even_with_uv_present(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        self.add_fake("uv", FAKE_UV)
        self.log.unlink(missing_ok=True)
        self.run_sh()
        self.assertTrue(any(c.startswith("pip -m pip install") for c in self.calls()))
        self.assertFalse(any(c.startswith("tool install") for c in self.calls()))

    def test_explicit_method_wins_over_existing_venv(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        self.add_fake("uv", FAKE_UV)
        self.log.unlink(missing_ok=True)
        self.run_sh("--method", "uv")
        self.assertTrue(any(c.startswith("tool install") for c in self.calls()))
        self.assertFalse(any(c.startswith("venv ") for c in self.calls()))

    # --- broken venv, locks, environment --------------------------------

    def test_broken_venv_is_rebuilt_with_marker_present(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        prefix = self.home / ".local/share/sneck-app/venv"
        marker = prefix / RECORD
        self.assertTrue(marker.is_file())
        (prefix / "bin/python").unlink()
        self.log.unlink(missing_ok=True)
        self.run_sh()
        self.assertTrue(marker.is_file())
        self.assertTrue((prefix / "bin/python").exists())
        self.assertEqual(sum(1 for c in self.calls() if c.startswith("venv ")), 1)
        # Python exists but cannot import pip: rebuild again.
        (prefix / "bin/python").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (prefix / "bin/python").chmod(0o755)
        self.log.unlink(missing_ok=True)
        self.run_sh()
        self.assertTrue(marker.is_file())
        self.assertEqual(sum(1 for c in self.calls() if c.startswith("venv ")), 1)
        self.assertTrue((self.home / ".local/bin/sneck").is_symlink())

    def test_lock_empty_live_and_stale(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.home / ".local/share/sneck-app/venv"
        lock = prefix.with_name("venv.sneck-lock")
        lock.mkdir(parents=True)
        proc = self.run_sh(expect=1)
        self.assertIn("could not lock", proc.stderr)
        self.assertIn(f"rmdir '{lock}'", proc.stderr)
        self.assertTrue(lock.is_dir())
        (lock / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
        proc = self.run_sh(expect=1)
        self.assertIn("could not lock", proc.stderr)
        self.assertIn(str(os.getpid()), proc.stderr)
        dead = subprocess.Popen(["/bin/sh", "-c", "exit 0"])
        dead.wait()
        (lock / "pid").write_text(f"{dead.pid}\n", encoding="utf-8")
        out = self.run_sh().stdout
        self.assertIn("installed:", out)
        self.assertFalse(lock.exists())
        self.assertTrue((self.home / ".local/bin/sneck").is_symlink())

    def test_venv_environment_is_neutralised_but_index_is_kept(self):
        self.add_fake("python3", FAKE_PYTHON)
        env = {
            "PYTHONHOME": "/nonexistent/pythonhome",
            "PYTHONPATH": "/nonexistent/pythonpath",
            "PIP_TARGET": "/nonexistent/target",
            "PIP_PREFIX": "/nonexistent/prefix",
            "PIP_ROOT": "/nonexistent/root",
            "PIP_INDEX_URL": "http://example.invalid/simple",
        }
        self.run_sh(extra_env=env)
        env_lines = [c for c in self.calls() if c.startswith("env ")]
        self.assertTrue(env_lines)
        self.assertIn("PIP_USER=0", env_lines[0])
        self.assertIn("PIP_NO_INPUT=1", env_lines[0])
        self.assertIn("PIP_INDEX_URL=http://example.invalid/simple", env_lines[0])

    # --- self-check and failures -----------------------------------------

    def test_self_check_retries_once_with_force_reinstall_then_fails(self):
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh("--from", "bad-first").stdout
        installs = [c for c in self.calls() if c.startswith("pip -m pip install")]
        self.assertEqual(len(installs), 2, self.calls())
        self.assertIn("--force-reinstall", installs[1])
        self.assertIn("installed:", out)
        self.log.unlink(missing_ok=True)
        proc = self.run_sh("--from", "always-broken", expect=1)
        self.assertIn("self-check", proc.stderr)
        self.assertEqual(
            sum(1 for c in self.calls() if c.startswith("pip -m pip install")), 2
        )

    def test_self_check_accepts_a_missing_index_report_on_an_empty_library(self):
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh("--from", "old-doctor").stdout
        self.assertIn("installed: sneck 1.1.0", out)
        self.assertEqual(
            sum(1 for c in self.calls() if c.startswith("pip -m pip install")), 1
        )

    def test_failed_pip_keeps_status_and_prints_retry_hints(self):
        self.add_fake("python3", FAKE_PYTHON)
        proc = self.run_sh("--from", "failed-install", expect=23)
        self.assertIn("failed", proc.stderr.lower())
        self.assertIn("run the same command again", proc.stderr.lower())
        self.assertIn("offline", proc.stderr.lower())
        self.assertIn("proxy", proc.stderr.lower())

    # --- root check -------------------------------------------------------

    def test_sudo_into_another_users_home_is_refused_but_plain_root_continues(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.add_fake("id", "#!/bin/sh\n[ \"$1\" = -u ] && echo 0\nexit 0\n")
        proc = self.run_sh(extra_env={"SUDO_USER": "someone"}, expect=1)
        self.assertIn("run it again without sudo", proc.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(list(self.home.iterdir()), [])
        out = self.run_sh(extra_env={"SUDO_USER": ""}).stdout
        self.assertIn("running as root", out)
        self.assertTrue((self.home / ".local/bin/sneck").is_symlink())

    # --- Python download --------------------------------------------------

    def _add_platform_fakes(self):
        self.add_fake(
            "uname",
            "#!/bin/sh\ncase \"$1\" in -s) echo Linux ;; -m) echo x86_64 ;; *) exit 1 ;; esac\n",
        )

    def test_python_download_checksum_mismatch_installs_nothing(self):
        self._add_platform_fakes()
        self.add_fake(
            "curl",
            "#!/bin/sh\nout=\"\"; while [ $# -gt 0 ]; do case \"$1\" in -o) out=$2; shift 2 ;; *) shift ;; esac; done; printf bad > \"$out\"; exit 0\n",
        )
        self.add_fake("sha256sum", "#!/bin/sh\necho '0000000000000000000000000000000000000000000000000000000000000000  -'\n")
        self.add_fake("tar", "#!/bin/sh\ntouch \"$FAKE_STATE/tar-ran\"\nexit 0\n")
        data = self.home / ".local/share/sneck-app"
        data.mkdir(parents=True)
        leftover = data / f".python.sneck-tmp.{NO_PID}"
        leftover.mkdir()
        (leftover / "junk").write_text("x", encoding="utf-8")
        proc = self.run_sh(expect=1)
        self.assertIn("checksum", proc.stderr.lower())
        self.assertIn("Python 3.13.18", proc.stdout)
        self.assertIn("python-build-standalone", proc.stdout)
        self.assertIn(str(data / "python"), proc.stdout)
        self.assertFalse((data / "python").exists())
        self.assertFalse(leftover.exists())
        self.assertFalse((self.state / "tar-ran").exists())
        self.assertFalse((self.home / ".local/bin/sneck").exists())

    def test_interrupted_python_download_cleans_up_and_keeps_status(self):
        self._add_platform_fakes()
        self.add_fake("curl", "#!/bin/sh\nexit 23\n")
        self.add_fake("sha256sum", "#!/bin/sh\necho 'x  -'\n")
        data = self.home / ".local/share/sneck-app"
        data.mkdir(parents=True)
        leftover = data / f".python.sneck-tmp.{NO_PID}"
        leftover.mkdir()
        proc = self.run_sh(expect=23)
        self.assertIn("failed", proc.stderr.lower())
        self.assertIn("run the same command again", proc.stderr.lower())
        self.assertIn("offline", proc.stderr.lower())
        self.assertIn("proxy", proc.stderr.lower())
        self.assertFalse(leftover.exists())
        self.assertFalse((data / "python").exists())

    def test_python_download_succeeds_marks_and_uninstalls(self):
        self._add_platform_fakes()
        self.add_fake(
            "curl",
            "#!/bin/sh\nout=\"\"; while [ $# -gt 0 ]; do case \"$1\" in -o) out=$2; shift 2 ;; *) shift ;; esac; done; printf archive > \"$out\"; exit 0\n",
        )
        self.add_fake(
            "sha256sum",
            "#!/bin/sh\necho 'ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7  -'\n",
        )
        source = self.state / "python-source"
        source.write_text(FAKE_PYTHON, encoding="utf-8")
        source.chmod(0o755)
        self.add_fake(
            "tar",
            "#!/bin/sh\ndir=\"\"; while [ $# -gt 0 ]; do case \"$1\" in -C) dir=$2; shift 2 ;; *) shift ;; esac; done; "
            "mkdir -p \"$dir/python/bin\"; cp \"$FAKE_STATE/python-source\" \"$dir/python/bin/python3\"; chmod +x \"$dir/python/bin/python3\"\n",
        )
        data = self.home / ".local/share/sneck-app"
        data.mkdir(parents=True)
        leftover = data / f".python.sneck-tmp.{NO_PID}"
        leftover.mkdir()
        out = self.run_sh().stdout
        pydir = data / "python"
        self.assertIn("downloading Python 3.13.18", out)
        self.assertIn("about 20-32 MB", out)
        self.assertIn("python-build-standalone", out)
        self.assertTrue((pydir / RECORD).is_file())
        self.assertEqual(
            (pydir / RECORD).read_text(encoding="utf-8"),
            "sneck python 1\n",
        )
        self.assertTrue((pydir / "bin/python3").is_file())
        self.assertFalse(leftover.exists())
        self.assertTrue((self.home / ".local/bin/sneck").is_symlink())
        self.run_sh("--uninstall")
        self.assertFalse(pydir.exists())
        self.assertFalse((self.home / ".local/bin/sneck").exists())

    def test_python_download_dry_run_prints_step_and_changes_nothing(self):
        self._add_platform_fakes()
        out = self.run_sh("--dry-run").stdout
        self.assertIn("Python 3.13.18", out)
        self.assertIn("python-build-standalone", out)
        self.assertIn("dry run: nothing was changed", out)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_unknown_platform_gives_clear_error_with_advice(self):
        self.add_fake("uname", "#!/bin/sh\necho SunOS\n")
        proc = self.run_sh(expect=1)
        self.assertIn("unknown", proc.stderr.lower())
        self.assertIn("uv", proc.stderr)
        self.assertEqual([path for path in self.home.rglob("*") if not path.is_dir()], [])

    def test_uninstall_clears_an_interrupted_download_but_keeps_a_chosen_parent(self):
        app = self.home / ".local/share/sneck-app"
        (app / f".python.sneck-tmp.{NO_PID}").mkdir(parents=True)
        (app / f".python.sneck-tmp.{NO_PID}" / "python.tar.gz").write_bytes(b"partial")
        chosen = self.home / "my envs"
        (chosen / "venv").mkdir(parents=True)
        (chosen / "venv" / OLD_RECORD).write_text(OLD_VENV_OWNER, encoding="utf-8")
        self.run_sh("--uninstall", "--method", "venv", "--prefix", str(chosen / "venv"))
        self.assertFalse(app.exists())
        self.assertFalse((chosen / "venv").exists())
        self.assertTrue(chosen.is_dir())

    def test_interrupted_python_swap_is_put_back_and_foreign_folders_stay(self):
        self._add_platform_fakes()
        self.add_fake("curl", "#!/bin/sh\nexit 23\n")
        self.add_fake("sha256sum", "#!/bin/sh\necho 'x  -'\n")
        app = self.home / ".local/share/sneck-app"
        old = app / f".python.sneck-old.{NO_PID}"
        old.mkdir(parents=True)
        (old / RECORD).write_text(self._python_owner(), encoding="utf-8")
        (old / "previous").write_text("only copy", encoding="utf-8")
        for name in (".python.sneck-old.88888888", ".python.sneck-tmp.user", f".python.sneck-tmp.{os.getpid()}"):
            (app / name).mkdir()
        (app / f".python.sneck-tmp.{NO_PID}").mkdir()
        self.run_sh(expect=23)
        self.assertEqual((app / "python/previous").read_text(encoding="utf-8"), "only copy")
        self.assertEqual(sorted(path.name for path in app.glob(".python.sneck-*")), sorted((
            ".python.sneck-old.88888888", ".python.sneck-tmp.user", f".python.sneck-tmp.{os.getpid()}")))

    @staticmethod
    def _python_owner() -> str:
        line = next(line for line in INSTALL_SH.read_text(encoding="utf-8").splitlines()
                    if line.startswith("PYTHON_OWNER="))
        return line.split("=", 1)[1].strip("\"'") + "\n"

    def test_uninstall_keeps_unmarked_python_directory(self):
        pydir = self.home / ".local/share/sneck-app/python"
        pydir.mkdir(parents=True)
        (pydir / "keep.txt").write_text("keep", encoding="utf-8")
        out = self.run_sh("--uninstall").stdout
        self.assertIn("leaving", out)
        self.assertTrue((pydir / "keep.txt").is_file())

    def test_macos_usr_bin_python_is_skipped_without_xcode(self):
        script = self.state / "py-src"
        script.write_text(
            FAKE_PYTHON.replace(
                "-c) exit 0 ;;", "-c) touch \"$FAKE_STATE/py-called\"; exit 0 ;;"
            ),
            encoding="utf-8",
        )
        script.chmod(0o755)
        (self.bin / "python3").symlink_to(script)
        self.add_fake(
            "uname",
            "#!/bin/sh\ncase \"$1\" in -s) echo Darwin ;; -m) echo arm64 ;; *) exit 1 ;; esac\n",
        )
        self.add_fake("readlink", "#!/bin/sh\necho /usr/bin/python3\n")
        self.add_fake("xcode-select", "#!/bin/sh\nexit 1\n")
        proc = self.run_sh(expect=1)
        self.assertIn("no Python 3.11 or newer found", proc.stderr)
        self.assertFalse((self.state / "py-called").exists())
        # Put the real readlink back and let xcode-select succeed.
        (self.bin / "readlink").unlink()
        (self.bin / "readlink").symlink_to(shutil.which("readlink"))
        self.add_fake("xcode-select", "#!/bin/sh\nexit 0\n")
        out = self.run_sh().stdout
        self.assertIn("installed:", out)
        self.assertTrue((self.home / ".local/bin/sneck").is_symlink())

    # --- structure --------------------------------------------------------

    def test_a_cut_short_download_runs_nothing(self):
        # `curl | sh` on a truncated download must not execute half a script.
        self.add_fake("uv", FAKE_UV)
        lines = INSTALL_SH.read_text(encoding="utf-8").rstrip().splitlines()
        env = {"PATH": str(self.bin), "HOME": str(self.home),
               "FAKE_LOG": str(self.log), "FAKE_STATE": str(self.state)}
        subprocess.run(["/bin/sh"], input="\n".join(lines[:-1]) + "\n", env=env,
                       capture_output=True, text=True, timeout=60)
        self.assertEqual(self.calls(), [])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_script_never_pipes_into_another_shell(self):
        text = INSTALL_SH.read_text(encoding="utf-8")
        self.assertNotIn("| sh", text.split("set -eu", 1)[1])

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck_is_clean(self):
        # SC3013 warned about `-ef`. ShellCheck 0.11 dropped it, since POSIX.1-2024
        # specifies the operator; Ubuntu 24.04 still ships 0.9.
        proc = subprocess.run(
            ["shellcheck", "-s", "sh", "-e", "SC3013", str(INSTALL_SH)], capture_output=True, text=True
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class InstallPs1Tests(unittest.TestCase):
    def test_powershell_installer_offers_the_same_options(self):
        text = INSTALL_PS1.read_text(encoding="utf-8")
        for option in ("$Method", "$Version", "$Source", "$From", "$WithTiktoken",
                       "$Prefix", "$DryRun", "$Uninstall"):
            self.assertIn(option, text)
        for method in ("'uv'", "'pipx'", "'venv'"):
            self.assertIn(method, text)

    def test_powershell_installer_never_changes_the_user_environment(self):
        text = INSTALL_PS1.read_text(encoding="utf-8")
        self.assertNotIn("SetEnvironmentVariable", text)
        self.assertNotIn("$PROFILE", text)
        self.assertNotIn("Invoke-Expression", text)


@unittest.skipUnless(POWERSHELL, "PowerShell not installed")
class PowerShellInstallerRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.local_app_data = self.root / "fixture [parent]"
        self.app = self.local_app_data / "sneck-app"
        self.prefix = self.app / "venv"
        self.old_app = self.local_app_data / OLD_DIST
        self.fake_bin = self.root / "fake-bin"
        self.fake_bin.mkdir()
        self.state = self.root / "state"
        self.state.mkdir()
        self.log = self.root / "calls.log"

    def add_fake_python(self, name: str = "python3") -> None:
        _write_exe(self.fake_bin / name, FAKE_PS_PYTHON)

    def env(self, extra: dict | None = None) -> dict:
        env = dict(
            os.environ,
            HOME=str(self.root),
            LOCALAPPDATA=str(self.local_app_data),
            SNECK_INSTALL_PREFIX="",
            SNECK_INSTALL_METHOD="",
            FAKE_LOG=str(self.log),
            FAKE_STATE=str(self.state),
            PATH=str(self.fake_bin) + os.pathsep + os.environ.get("PATH", ""),
        )
        env.update(extra or {})
        return env

    def run_ps(self, *args, expect=0, extra_env=None, script=INSTALL_PS1):
        chosen = any(str(a).startswith("-Method:") for a in args)
        proc = subprocess.run(
            [POWERSHELL, "-NoProfile", "-File", str(script),
             *([] if chosen else ["-Method", "venv"]), *map(str, args)],
            env=self.env(extra_env),
            capture_output=True, text=True, timeout=120,
        )
        # PowerShell colours an error and wraps it at the console width.
        plain = re.sub(r"\x1b\[[0-9;]*m", "", proc.stderr)
        proc.stderr = re.sub(r"\s*\n\s*\|\s*", " ", plain)
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        return proc

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def pip_calls(self) -> list[str]:
        return [line for line in self.calls() if line.startswith("pip ")]

    @staticmethod
    def launcher(target: Path) -> bytes:
        return f'{ALIAS_COMMENT}\r\n@"{target}" %*\r\n'.encode()

    def seed_venv(self, app: Path, *, dist: str = "skill_control_plane",
                  commands: tuple = ("skills-mgr",), python: bool = False) -> Path:
        """What an earlier install.ps1 left: environment, launchers, records."""
        self.add_fake_python()
        prefix = app / "venv"
        app.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(self.fake_bin / "python3"), "-m", "venv", str(prefix)], check=True,
                       env=self.env({"FAKE_LOG": str(self.root / "seed.log")}))
        info = prefix / f"Lib/site-packages/{dist}-1.0.2.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Name: {dist.replace('_', '-')}\n", encoding="utf-8")
        for name in commands:
            _write_exe(prefix / "Scripts" / name, _launcher_text("skills-mgr 1.0.2"))
        if "sneck" not in commands:
            (prefix / "Scripts/sneck.cmd").write_bytes(
                f'{ALIAS_COMMENT}\r\n@"%~dp0skills-mgr.exe" %*\r\n'.encode())
        (prefix / OLD_RECORD).write_bytes(OLD_VENV_OWNER.encode())
        # Real environments on Linux link lib64 to their library folder.
        (prefix / "lib64").symlink_to("Lib", target_is_directory=True)
        (app / "bin").mkdir()
        for name in ("sneck", "skills-mgr"):
            (app / "bin" / f"{name}.cmd").write_bytes(self.launcher(prefix / "Scripts" / name))
        if python:
            (app / "python/bin").mkdir(parents=True)
            _write_exe(app / "python/bin/python3", FAKE_PS_PYTHON)
            (app / "python" / OLD_RECORD).write_bytes(OLD_PYTHON_OWNER.encode())
        return prefix

    def assert_only_new_venv(self) -> None:
        self.assertEqual([p.name for p in (self.app / "bin").iterdir()], ["sneck.cmd"])
        self.assertEqual((self.app / "bin/sneck.cmd").read_bytes(), self.launcher(self.prefix / "Scripts/sneck"))
        self.assertEqual([p.name for p in (self.prefix / "Lib/site-packages").iterdir()],
                         ["sneck-1.1.0.dist-info"])
        self.assertFalse((self.prefix / "Scripts/sneck.cmd").exists())
        self.assertFalse((self.prefix / OLD_RECORD).exists())
        self.assertEqual((self.prefix / RECORD).read_bytes(), b"sneck venv 1\n")

    def test_powershell_dry_run(self):
        proc = self.run_ps("-DryRun")
        self.assertIn("dry run: nothing was changed", proc.stdout)
        self.assertFalse(self.local_app_data.exists())

    def test_powershell_releases_before_1_1_0_are_refused(self):
        wheel = self.root / "skill_control_plane-1.0.2-py3-none-any.whl"
        wheel.write_bytes(b"")
        for args in (("-Version", "1.0.2"), ("-Version", "1.0"), ("-Version", "0.9"),
                     ("-From", "skill-control-plane"), ("-From", wheel)):
            with self.subTest(args=args):
                proc = self.run_ps(*args, expect=1)
                self.assertIn("versions before 1.1.0", proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.local_app_data.exists())

    def test_powershell_never_asks_pypi_for_sneck_before_the_release(self):
        self.assertIn(f"installing {SOURCE_ARCHIVE} with venv", self.run_ps("-DryRun").stdout)
        proc = self.run_ps("-Version", "1.1.0", expect=1)
        self.assertIn("sneck is not on PyPI yet", proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), [])

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_running_again_replaces_a_copy_of_main(self):
        self.add_fake_python()
        self.run_ps()
        self.run_ps()
        installs = [call for call in self.pip_calls() if " install " in call]
        self.assertEqual(len(installs), 2)
        self.assertTrue(all(f"--force-reinstall {SOURCE_ARCHIVE}" in call for call in installs), installs)

    def test_powershell_release_switch_installs_from_pypi(self):
        script = released(INSTALL_PS1, self.root)
        self.assertIn("installing sneck with venv", self.run_ps("-DryRun", script=script).stdout)
        self.assertIn("installing sneck==1.1.0 with venv",
                      self.run_ps("-DryRun", "-Version", "1.1.0", script=script).stdout)

    def test_unrelated_environment_entirely_preserved_on_install_and_uninstall(self):
        self.prefix.mkdir(parents=True)
        (self.prefix / "pyvenv.cfg").write_text("home = unrelated\n", encoding="utf-8")
        (self.prefix / "keep.txt").write_text("keep me", encoding="utf-8")
        self.assertIn("does not belong to Sneck", self.run_ps(expect=1).stderr)
        self.assertIn("leaving", self.run_ps("-Uninstall").stdout)
        self.assertEqual(sorted(path.name for path in self.prefix.iterdir()), ["keep.txt", "pyvenv.cfg"])

    def test_marked_partial_environment_can_be_removed_with_literal_paths(self):
        for name, record, text in (("venv [test]", OLD_RECORD, OLD_VENV_OWNER),
                                   ("venv [new]", RECORD, "sneck venv 1\n")):
            with self.subTest(record=record):
                prefix = self.root / name
                prefix.mkdir()
                (prefix / record).write_bytes(text.encode())
                (prefix / "partial-file").touch()
                neighbor = self.root / name.replace("[test]", "t").replace("[new]", "n")
                neighbor.mkdir()
                result = self.run_ps("-Prefix", prefix, "-Uninstall", "-DryRun")
                self.assertIn("dry run: nothing was changed", result.stdout)
                self.assertTrue(prefix.is_dir())
                self.run_ps("-Prefix", prefix, "-Uninstall")
                self.assertFalse(prefix.exists())
                self.assertTrue(neighbor.is_dir())

    def test_shell_removes_old_dedicated_environment_with_product_metadata(self):
        prefix = self.old_app / "venv"
        scripts = prefix / "Scripts"
        scripts.mkdir(parents=True)
        (scripts / "skills-mgr.exe").touch()
        (prefix / "pyvenv.cfg").write_text("home = legacy\n", encoding="utf-8")
        dist = prefix / "Lib/site-packages/skill_control_plane-1.0.2.dist-info"
        dist.mkdir(parents=True)
        metadata = dist / "METADATA"
        metadata.write_text("Name: different-project\n\nName: skill-control-plane\n", encoding="utf-8")
        self.assertIn("leaving", self.run_ps("-Uninstall").stdout)
        self.assertTrue(prefix.exists())
        metadata.write_text("Name: skill-control-plane\n", encoding="utf-8")
        self.assertIn("removed", self.run_ps("-Uninstall").stdout)
        self.assertFalse(prefix.exists())

    def test_old_custom_environment_with_product_metadata_is_preserved(self):
        custom = self.old_app / "custom"
        scripts = custom / "Scripts"
        scripts.mkdir(parents=True)
        (scripts / "skills-mgr.exe").touch()
        (custom / "pyvenv.cfg").touch()
        metadata = custom / "Lib/site-packages/skill_control_plane-1.0.2.dist-info/METADATA"
        metadata.parent.mkdir(parents=True)
        metadata.write_text("Name: skill-control-plane\n", encoding="utf-8")
        self.assertIn("leaving", self.run_ps("-Prefix", custom, "-Uninstall").stdout)
        self.assertTrue(metadata.is_file())

    def test_linked_venv_prefix_is_never_removed(self):
        self.prefix.parent.mkdir(parents=True)
        target = self.root / "other-env"
        target.mkdir()
        (target / OLD_RECORD).write_bytes(OLD_VENV_OWNER.encode())
        try:
            self.prefix.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        self.assertIn("leaving", self.run_ps("-Uninstall").stdout)
        self.assertIn("not an ordinary directory", self.run_ps(expect=1).stderr)
        self.assertTrue(self.prefix.is_symlink())
        self.assertTrue((target / OLD_RECORD).is_file())

    def test_removing_owned_environment_does_not_remove_link_targets(self):
        self.prefix.mkdir(parents=True)
        (self.prefix / RECORD).write_bytes(b"sneck venv 1\n")
        target = self.root / "external"
        target.mkdir()
        (target / "keep.txt").write_bytes(b"keep")
        try:
            (self.prefix / "linked-data").symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        self.run_ps("-Uninstall")
        self.assertFalse(self.prefix.exists())
        self.assertEqual((target / "keep.txt").read_bytes(), b"keep")

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_venv_creates_one_launcher_then_removes_it(self):
        self.add_fake_python()
        proc = self.run_ps()
        self.assertIn("installed: sneck 9.9.9", proc.stdout)
        self.assert_only_new_venv()
        self.assertIn('$env:Path = "', proc.stdout)
        self.assertIn(str(self.app / "bin"), proc.stdout)
        self.assertIn("next step: run", proc.stdout)
        self.run_ps()
        self.assert_only_new_venv()
        self.assertIn("removed", self.run_ps("-Uninstall").stdout)
        self.assertFalse(self.app.exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_foreign_sneck_cmd_is_refused_and_kept(self):
        bindir = self.app / "bin"
        bindir.mkdir(parents=True)
        foreign = bindir / "sneck.cmd"
        foreign.write_text("foreign\n", encoding="utf-8")
        self.add_fake_python()
        proc = self.run_ps(expect=1)
        self.assertIn("is not Sneck's", proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), [])
        self.run_ps("-Uninstall")
        self.assertEqual(foreign.read_text(encoding="utf-8"), "foreign\n")

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_self_check_retries_once_then_fails_clearly(self):
        self.add_fake_python()
        proc = self.run_ps("-From", "bad-first")
        self.assertIn("installed: sneck 9.9.9", proc.stdout)
        self.assertEqual(len(self.pip_calls()), 2, self.pip_calls())
        self.assertIn("--force-reinstall", self.pip_calls()[1])
        self.run_ps("-Uninstall")
        self.log.unlink()
        proc = self.run_ps("-From", "always-broken", expect=1)
        self.assertIn("self-check", proc.stdout + proc.stderr)
        self.assertEqual(len(self.pip_calls()), 2)
        self.assertFalse((self.app / "bin/sneck.cmd").exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_uninstall_removes_the_launcher_when_venv_is_gone(self):
        self.add_fake_python()
        self.run_ps()
        shutil.rmtree(self.prefix)
        self.assertTrue((self.app / "bin/sneck.cmd").is_file())
        self.assertIn("removed", self.run_ps("-Uninstall").stdout)
        self.assertFalse((self.app / "bin/sneck.cmd").exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_options_work_when_run_as_a_script_block(self):
        # The documented way to pass options; functions there cannot use $script:.
        self.add_fake_python()
        command = f"& ([scriptblock]::Create((Get-Content -Raw '{INSTALL_PS1}'))) -Method venv"
        proc = subprocess.run([POWERSHELL, "-NoProfile", "-Command", command], env=self.env(),
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertRegex(proc.stdout, r"next step: run .*sneck\.cmd")
        self.assert_only_new_venv()

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_environment_variable_chooses_the_prefix(self):
        self.add_fake_python()
        prefix = self.root / "chosen"
        self.run_ps(extra_env={"SNECK_INSTALL_PREFIX": str(prefix)})
        self.assertTrue((prefix / RECORD).is_file())
        self.assertFalse(self.prefix.exists())

    # --- earlier installs ------------------------------------------------

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_moves_an_install_from_the_old_app_folder(self):
        old = self.seed_venv(self.old_app, python=True)
        out = self.run_ps().stdout
        self.assertIn("removing the earlier install", out)
        self.assert_only_new_venv()
        self.assertFalse(self.old_app.exists(), old)

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_dry_run_over_an_earlier_install_changes_nothing(self):
        self.seed_venv(self.old_app, python=True)
        before = sorted(str(p) for p in self.local_app_data.rglob("*"))
        out = self.run_ps("-DryRun").stdout
        self.assertIn("removing the earlier install", out)
        self.assertEqual(sorted(str(p) for p in self.local_app_data.rglob("*")), before)
        self.assertEqual(self.calls(), [])

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_upgrades_an_old_release_in_the_new_folder(self):
        self.seed_venv(self.app)
        out = self.run_ps().stdout
        self.assertIn("replacing the earlier install", out)
        self.assert_only_new_venv()

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_failed_move_leaves_the_earlier_install(self):
        for spec in ("failed-install", "always-broken"):
            with self.subTest(spec=spec):
                shutil.rmtree(self.local_app_data, ignore_errors=True)
                old = self.seed_venv(self.old_app, python=True)
                before = sorted(str(p) for p in self.old_app.rglob("*"))
                self.run_ps("-From", spec, expect=1)
                self.assertEqual(sorted(str(p) for p in self.old_app.rglob("*")), before, old)
                self.run_ps()
                self.assert_only_new_venv()
                self.assertFalse(self.old_app.exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_uninstall_removes_an_earlier_install(self):
        self.seed_venv(self.old_app, python=True)
        self.assertIn("removed", self.run_ps("-Uninstall").stdout)
        self.assertFalse(self.old_app.exists())

    # --- uv and pipx -----------------------------------------------------

    def seed_tool(self, method: str, dist: str, commands: tuple) -> Path:
        _write_exe(self.fake_bin / method, FAKE_PS_UV if method == "uv" else FAKE_PS_PIPX)
        bindir = self.state / f"{method}-bin"
        venv = self.state / f"{method}-venvs" / dist / "bin"
        venv.mkdir(parents=True)
        bindir.mkdir()
        for name in commands:
            _write_exe(bindir / f"{name}.exe", _launcher_text("skills-mgr 1.0.2"))
            (venv / name).touch()
        if "sneck" not in commands:
            (bindir / "sneck.cmd").write_bytes(f'{ALIAS_COMMENT}\r\n@"%~dp0skills-mgr.exe" %*\r\n'.encode())
        listed = "".join(f"- {name}\n" for name in commands) if method == "uv" else ""
        (self.state / f"{method}-tool.{dist}").write_text(f"{dist} v1.0.2\n{listed}", encoding="utf-8")
        return bindir

    @unittest.skipUnless(os.name == "posix", "uses POSIX shell fakes")
    def test_powershell_tool_upgrade_leaves_only_sneck(self):
        for method in ("uv", "pipx"):
            for dist, commands in ((OLD_DIST, ("skills-mgr",)), ("sneck", (*OLD_COMMANDS, "sneck"))):
                with self.subTest(method=method, dist=dist):
                    shutil.rmtree(self.state)
                    self.state.mkdir()
                    bindir = self.seed_tool(method, dist, commands)
                    self.run_ps(f"-Method:{method}")
                    self.assertEqual([p.name for p in bindir.iterdir()], ["sneck.exe"])
                    self.assertEqual([p.name for p in self.state.glob("*-tool.*")], [f"{method}-tool.sneck"])

    @unittest.skipUnless(os.name == "posix", "uses POSIX shell fakes")
    def test_powershell_old_tool_is_kept_when_the_install_fails(self):
        for method in ("uv", "pipx"):
            with self.subTest(method=method):
                shutil.rmtree(self.state)
                self.state.mkdir()
                bindir = self.seed_tool(method, OLD_DIST, ("skills-mgr",))
                self.run_ps(f"-Method:{method}", "-From", "failed-install", expect=1)
                self.assertEqual(sorted(p.name for p in bindir.iterdir()), ["skills-mgr.exe", "sneck.cmd"])

    @unittest.skipUnless(os.name == "posix", "uses POSIX shell fakes")
    def test_powershell_uninstall_removes_the_old_alias_and_dry_run_keeps_it(self):
        for method in ("uv", "pipx"):
            with self.subTest(method=method):
                shutil.rmtree(self.state)
                self.state.mkdir()
                bindir = self.seed_tool(method, OLD_DIST, ("skills-mgr",))
                self.run_ps(f"-Method:{method}", "-Uninstall", "-DryRun")
                self.assertEqual(sorted(p.name for p in bindir.iterdir()), ["skills-mgr.exe", "sneck.cmd"])
                self.run_ps(f"-Method:{method}", "-Uninstall")
                self.assertFalse((bindir / "sneck.cmd").exists())


class NameTests(unittest.TestCase):
    def test_both_installers_agree_on_whether_sneck_is_on_pypi(self):
        shell = re.findall(r"^ON_PYPI=([01])$", INSTALL_SH.read_text(encoding="utf-8"), re.M)
        windows = re.findall(r"^\$OnPyPI = \$(true|false)$", INSTALL_PS1.read_text(encoding="utf-8"), re.M)
        self.assertIn((shell, windows), [(["0"], ["false"]), (["1"], ["true"])])

    def test_earlier_names_appear_only_in_the_labelled_block(self):
        pattern = re.compile(r"jackfield|skills[-_. ]?mgr|skills[-_]?manager|skill[-_]control|SKILLS_MGR",
                             re.IGNORECASE)
        for script in (INSTALL_SH, INSTALL_PS1):
            with self.subTest(script=script.name):
                lines = script.read_text(encoding="utf-8").splitlines()
                start = next(i for i, line in enumerate(lines) if line.startswith("# --- Names used by earlier"))
                end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("# ------"))
                outside = [line for i, line in enumerate(lines) if not start <= i <= end and pattern.search(line)]
                self.assertEqual(outside, [])


if __name__ == "__main__":
    unittest.main()
