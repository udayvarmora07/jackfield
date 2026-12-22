"""Contracts for the one-command installers (`install.sh`, `install.ps1`).

The shell installer is run for real under `/bin/sh` with a sandboxed PATH:
fake `uv`, `pipx` and `python3` executables record the arguments they were
given, so every branch is exercised offline and nothing touches the network
or the real home directory. A real install from this checkout is done by the
cross-platform CI job (`.github/workflows/ci.yml`, job `xplat`).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = ROOT / "install.sh"
INSTALL_PS1 = ROOT / "install.ps1"
POWERSHELL = shutil.which(os.environ.get("SNECK_TEST_POWERSHELL", "pwsh"))

# The only host programs install.sh may rely on besides the fakes.
HOST_TOOLS = (
    "sh", "sed", "dirname", "mkdir", "rmdir", "ln", "readlink", "grep", "id", "rm", "cat", "cmp",
    "uname", "ls", "mktemp", "chmod", "mv", "tar",
)
# Needed by the fakes below, not by install.sh.
FAKE_TOOLS = ("cp", "touch")

FAKE_LAUNCHER = """#!/bin/sh
case "$*" in
    --version) echo "skills-mgr 9.9.9" ;;
    *) exit 0 ;;
esac
"""

# Both fakes keep one tool per package, as the real programs do. Releases up to
# 1.0.2 are called skill-control-plane and ship only `skills-mgr`.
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
        case "$spec" in
            *skill-control-plane*|*skill_control_plane*) dist=skill-control-plane; names=skills-mgr ;;
            *) dist=sneck; names="jackfield skills-mgr sneck" ;;
        esac
        tool="$FAKE_STATE/uv-tools-dir/$dist/bin"
        mkdir -p "$FAKE_STATE/uv-bin" "$tool"
        printf '%s v1.0.0\\n' "$dist" > "$FAKE_STATE/uv-tool.$dist"
        for name in $names; do
            printf '#!/bin/sh\\ncase "$*" in --version) echo "skills-mgr 9.9.9" ;; *) exit 0 ;; esac\\n' > "$tool/$name"
            chmod +x "$tool/$name"
            rm -f "$FAKE_STATE/uv-bin/$name"
            ln -s "$tool/$name" "$FAKE_STATE/uv-bin/$name"
            printf -- '- %s\\n' "$name" >> "$FAKE_STATE/uv-tool.$dist"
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
        case "$spec" in
            *skill-control-plane*|*skill_control_plane*) dist=skill-control-plane; names=skills-mgr ;;
            *) dist=sneck; names="jackfield skills-mgr sneck" ;;
        esac
        tool="$FAKE_STATE/pipx-venvs/$dist/bin"
        mkdir -p "$FAKE_STATE/pipx-bin" "$tool"
        printf '%s 1.0.0\\n' "$dist" > "$FAKE_STATE/pipx-tool.$dist"
        for name in $names; do
            printf '#!/bin/sh\\ncase "$*" in --version) echo "skills-mgr 9.9.9" ;; *) exit 0 ;; esac\\n' > "$tool/$name"
            chmod +x "$tool/$name"
            rm -f "$FAKE_STATE/pipx-bin/$name"
            ln -s "$tool/$name" "$FAKE_STATE/pipx-bin/$name"
        done
        ;;
    "inject "*) : ;;
    "uninstall "*)
        # The real pipx removes only links that still point into that package.
        # Where it copies launchers instead, it removes them by name.
        if [ -n "$FAKE_PIPX_BY_NAME" ]; then
            rm -f "$FAKE_STATE/pipx-bin/skills-mgr"
        fi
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
# holds the commands and `$site` the installed package records. A spec that
# names skill-control-plane ships only `skills-mgr`, like the published 1.0.2.
FAKE_PIP = r"""printf 'pip %s\n' "$*" >> "$FAKE_LOG"
case "$*" in *failed-install*) exit 23 ;; esac
make_launcher() {
    printf '#!/bin/sh\ncase "$*" in --version) echo "skills-mgr 9.9.9" ;; *) exit 0 ;; esac\n' > "$1"
    chmod +x "$1"
}
make_broken() {
    printf '#!/bin/sh\nexit 1\n' > "$1"
    chmod +x "$1"
}
spec=""
for arg in "$@"; do [ "$arg" = tiktoken ] || spec=$arg; done
if [ "$3" = uninstall ]; then
    # Like pip, removing either package removes the commands it shares.
    case "$spec" in
        sneck) rm -rf "$site"/sneck-*.dist-info; rm -f "$dir/sneck" "$dir/jackfield" ;;
        *) rm -rf "$site"/skill_control_plane-*.dist-info ;;
    esac
    rm -f "$dir/skills-mgr"
    exit 0
fi
case "$spec" in
    *skill-control-plane*|*skill_control_plane*) dist=skill-control-plane; record=skill_control_plane-1.0.2 ;;
    *) dist=sneck; record=sneck-1.1.0 ;;
esac
# Like pip, a package asked for by name that is already installed is left alone.
case "$*" in
    *--force-reinstall*) : ;;
    *) case "$spec" in
           sneck|sneck==*|skill-control-plane|skill-control-plane==*)
               [ ! -d "$site/$record.dist-info" ] || exit 0 ;;
       esac ;;
esac
mkdir -p "$site/$record.dist-info"
printf 'Metadata-Version: 2.1\nName: %s\n' "$dist" > "$site/$record.dist-info/METADATA"
"""

# A python3 that is "3.12": answers the version probe, creates a fake venv
# whose pip records its arguments, and publishes a launcher without replacing it.
FAKE_PYTHON = r"""#!/bin/sh
case "$1" in
    -c) exit 0 ;;
    -I) ln -s "$4" "$5"; exit $? ;;
    -m)
        if [ "$2" = venv ]; then
            [ -f "$3.skills-manager-lock/pid" ] || { echo "lock pid missing" >&2; exit 9; }
            mkdir -p "$3/bin"
            printf 'home = fake\n' > "$3/pyvenv.cfg"
            cat > "$3/bin/python" <<'PY'
#!/bin/sh
case "$1" in
    -c) exit 0 ;;
esac
dir=$(dirname "$0")
site=$(dirname "$dir")/lib/python3.12/site-packages
""" + FAKE_PIP + r"""make_legacy_doctor() {
    printf '#!/bin/sh\ncase "$*" in\n  --version) echo "skills-mgr 1.0.2" ;;\n  *doctor*) printf "issues found:\\n  repair: the skill index /tmp/x/skills-manager.db is missing or unusable; rebuild it\\n"; exit 1 ;;\n  *) exit 0 ;;\nesac\n' > "$1"
    chmod +x "$1"
}
case "$*" in
    *always-broken*) make_broken "$dir/skills-mgr" ;;
    *legacy-doctor*) make_legacy_doctor "$dir/skills-mgr" ;;
    *bad-first*)
        case "$*" in
            *--force-reinstall*) make_launcher "$dir/skills-mgr" ;;
            *) make_broken "$dir/skills-mgr" ;;
        esac ;;
    *)
        make_launcher "$dir/skills-mgr"
        case "$spec" in
            sneck|sneck==*|*real-sneck*)
                make_launcher "$dir/sneck"
                make_launcher "$dir/jackfield"
                ;;
        esac ;;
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
    *always-broken*) make_broken "$dir/skills-mgr" ;;
    *bad-first*)
        case "$*" in
            *--force-reinstall*) make_launcher "$dir/skills-mgr" ;;
            *) make_broken "$dir/skills-mgr" ;;
        esac ;;
    *)
        make_launcher "$dir/skills-mgr"
        case "$spec" in
            sneck|sneck==*|*real-sneck*)
                make_launcher "$dir/sneck"
                make_launcher "$dir/jackfield"
                ;;
        esac ;;
esac
PY
            chmod +x "$3/Scripts/python"
            printf 'venv %s\n' "$3" >> "$FAKE_LOG"
            exit 0
        fi ;;
esac
exit 1
"""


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
               umask: int = -1) -> subprocess.CompletedProcess:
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
            ["/bin/sh", str(INSTALL_SH), *args],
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
        self.run_sh("--version", "1.0.2", "--with-tiktoken")
        self.assertIn(
            "tool install --force --python >=3.11 --with tiktoken skill-control-plane==1.0.2",
            self.calls(),
        )
        self.assertFalse(any(c.startswith("install") for c in self.calls()), "pipx must not run")

    def test_pipx_is_used_when_uv_is_absent(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh("--with-tiktoken")
        calls = self.calls()
        self.assertIn(
            f"install --force --python {self.bin / 'python3'} sneck", calls
        )
        self.assertIn("inject sneck tiktoken", calls)

    def test_venv_install_links_a_working_command(self):
        self.add_fake("python3", FAKE_PYTHON)
        startup_files = (".bashrc", ".zshrc", ".profile", ".bash_profile")
        for name in startup_files:
            (self.home / name).write_text("# mine\n", encoding="utf-8")
        out = self.run_sh("--source").stdout
        prefix = self.home / ".local/share/sneck-app/venv"
        link = self.home / ".local/bin/skills-mgr"
        self.assertIn(f"venv {prefix}", self.calls())
        self.assertTrue(
            any(c.startswith("pip -m pip install") and c.endswith("main.tar.gz") for c in self.calls()),
            self.calls(),
        )
        self.assertTrue(link.is_symlink())
        self.assertEqual(Path(os.readlink(link)), prefix / "bin/skills-mgr")
        self.assertIn("installed: skills-mgr 9.9.9", out)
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
        self.assertTrue((bindir / "skills-mgr").is_symlink())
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

    def test_existing_regular_file_at_link_path_is_not_replaced(self):
        self.add_fake("python3", FAKE_PYTHON)
        bindir = self.home / ".local/bin"
        bindir.mkdir(parents=True)
        (bindir / "skills-mgr").write_text("someone else's", encoding="utf-8")
        proc = self.run_sh(expect=1)
        self.assertIn("is not a link", proc.stderr)
        self.assertEqual((bindir / "skills-mgr").read_text(encoding="utf-8"), "someone else's")
        self.assertEqual(self.calls(), [])

    def test_install_preserves_a_foreign_symlink_even_when_dangling(self):
        self.add_fake("python3", FAKE_PYTHON)
        bindir = self.home / ".local/bin"
        bindir.mkdir(parents=True)
        link = bindir / "skills-mgr"
        link.symlink_to(self.tmp / "another-tool")
        proc = self.run_sh(expect=1)
        self.assertIn("points to a different installation", proc.stderr)
        self.assertEqual(os.readlink(link), str(self.tmp / "another-tool"))
        self.assertEqual(self.calls(), [])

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
        self.assertFalse(os.path.lexists(self.home / ".local/bin/skills-mgr"))
        self.assertTrue((data / "SKILL.md").exists())

    def test_legacy_virtualenv_with_its_launcher_can_still_be_upgraded_and_removed(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.home / ".local/share/sneck-app/venv"
        link = self.home / ".local/bin/skills-mgr"
        self.run_sh()
        (prefix / ".skills-manager-install").unlink(missing_ok=True)
        self.run_sh()
        self.assertTrue((prefix / ".skills-manager-install").is_file())
        (prefix / ".skills-manager-install").unlink()
        self.run_sh("--uninstall")
        self.assertFalse(prefix.exists())
        self.assertFalse(os.path.lexists(link))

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
        link = self.home / ".local/bin/skills-mgr"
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
        (self.home / ".local/bin/skills-mgr").unlink()
        self.run_sh("--uninstall")
        self.assertFalse(prefix.exists())

    def test_failed_dependency_install_can_be_retried_in_the_owned_prefix(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.home / ".local/share/sneck-app/venv"
        launcher = self.home / ".local/bin/skills-mgr"
        self.run_sh("--from", "failed-install", expect=23)
        self.assertTrue((prefix / ".skills-manager-install").is_file())
        self.assertFalse(os.path.lexists(launcher))
        self.assertFalse(prefix.with_name("venv.skills-manager-lock").exists())
        self.run_sh()
        self.assertTrue(launcher.is_symlink())

    def test_locked_virtualenv_refuses_a_second_install_or_uninstall(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        prefix = self.home / ".local/share/sneck-app/venv"
        prefix.with_name("venv.skills-manager-lock").mkdir()
        previous = self.calls()
        for args in ((), ("--uninstall",)):
            with self.subTest(args=args):
                self.assertIn("could not lock", self.run_sh(*args, expect=1).stderr)
        self.assertTrue((prefix / ".skills-manager-install").is_file())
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
        (bindir / "skills-mgr").symlink_to("/opt/elsewhere/skills-mgr")
        out = self.run_sh("--uninstall").stdout
        self.assertIn("leaving", out)
        self.assertTrue((bindir / "skills-mgr").is_symlink())

    def test_uninstall_uses_uv_and_pipx_only_when_they_hold_the_tool(self):
        self.add_fake("uv", FAKE_UV)
        self.add_fake("pipx", FAKE_PIPX)
        out = self.run_sh("--uninstall").stdout
        self.assertIn("nothing installed by this script was found", out)
        self.assertNotIn("tool uninstall skill-control-plane", self.calls())
        (self.state / "uv-tool.skill-control-plane").write_text("skill-control-plane v1.0.2\n- skills-mgr\n", encoding="utf-8")
        (self.state / "pipx-tool.skill-control-plane").write_text("skill-control-plane 1.0.2\n", encoding="utf-8")
        self.run_sh("--uninstall")
        self.assertIn("tool uninstall skill-control-plane", self.calls())
        self.assertIn("uninstall skill-control-plane", self.calls())

    # --- replacing skill-control-plane with sneck -------------------------

    def bin_targets(self, folder: Path) -> dict[str, str]:
        return {p.name: os.readlink(p) for p in sorted(folder.iterdir()) if p.is_symlink()}

    def test_uv_upgrade_removes_the_old_tool_and_restores_every_command(self):
        self.add_fake("uv", FAKE_UV)
        self.run_sh("--version", "1.0.2")
        self.log.unlink()
        self.run_sh()
        calls = [c for c in self.calls() if c.startswith(("tool install", "tool uninstall"))]
        self.assertEqual(calls, [
            "tool install --force --python >=3.11 sneck",
            "tool uninstall skill-control-plane",
            "tool install --force --python >=3.11 sneck",
        ])
        tool = self.state / "uv-tools-dir/sneck/bin"
        self.assertEqual(self.bin_targets(self.state / "uv-bin"),
                         {name: str(tool / name) for name in ("jackfield", "skills-mgr", "sneck")})
        self.assertFalse((self.state / "uv-tools-dir/skill-control-plane").exists())
        self.assertFalse((self.state / "uv-tool.skill-control-plane").exists())

    def test_uv_keeps_the_old_tool_when_the_new_one_cannot_be_installed(self):
        self.add_fake("uv", FAKE_UV)
        self.run_sh("--version", "1.0.2")
        before = self.bin_targets(self.state / "uv-bin")
        self.run_sh("--from", "failed-install", expect=23)
        self.assertNotIn("tool uninstall skill-control-plane", self.calls())
        self.assertEqual(self.bin_targets(self.state / "uv-bin"), before)

    def test_pipx_upgrade_leaves_only_the_new_package(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.run_sh("--version", "1.0.2")
        self.log.unlink()
        self.run_sh()
        self.assertIn("uninstall skill-control-plane", self.calls())
        # The commands survive the uninstall, so nothing is installed twice.
        self.assertEqual(sum(c.startswith("install ") for c in self.calls()), 1)
        self.assertFalse((self.state / "pipx-tool.skill-control-plane").exists())
        venv = self.state / "pipx-venvs/sneck/bin"
        self.assertEqual(self.bin_targets(self.state / "pipx-bin"),
                         {name: str(venv / name) for name in ("jackfield", "skills-mgr", "sneck")})

    def test_pipx_upgrade_puts_back_a_command_the_uninstall_removed(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.run_sh("--version", "1.0.2")
        self.log.unlink()
        self.run_sh(extra_env={"FAKE_PIPX_BY_NAME": "1"})
        self.assertEqual(sum(c.startswith("install ") for c in self.calls()), 2)
        venv = self.state / "pipx-venvs/sneck/bin"
        self.assertEqual(self.bin_targets(self.state / "pipx-bin"),
                         {name: str(venv / name) for name in ("jackfield", "skills-mgr", "sneck")})

    def installed_records(self, prefix: Path) -> list[str]:
        return sorted(p.name for p in prefix.glob("lib/python*/site-packages/*.dist-info"))

    def old_venv_install(self) -> Path:
        """What the earlier installer left: skill-control-plane in its own folder."""
        app = self.home / ".local/share/skill-control-plane"
        self.add_fake("python3", FAKE_PYTHON)
        app.mkdir(parents=True)
        self.run_sh("--version", "1.0.2")
        prefix = app / "venv"
        self.assertEqual(self.installed_records(prefix), ["skill_control_plane-1.0.2.dist-info"])
        self.log.unlink()
        return prefix

    def test_venv_upgrade_stays_in_the_old_folder_with_one_package(self):
        prefix = self.old_venv_install()
        out = self.run_sh().stdout
        self.assertIn("replacing the earlier skill-control-plane install", out)
        self.assertEqual(self.installed_records(prefix), ["sneck-1.1.0.dist-info"])
        pip = [c for c in self.calls() if c.startswith("pip ")]
        self.assertEqual(pip, [
            "pip -m pip install --upgrade --disable-pip-version-check sneck",
            "pip -m pip uninstall -y --disable-pip-version-check skill-control-plane",
            "pip -m pip install --force-reinstall --no-deps --disable-pip-version-check sneck",
        ])
        links = self.bin_targets(self.home / ".local/bin")
        self.assertEqual(links, {name: str(prefix / "bin" / name)
                                 for name in ("jackfield", "skills-mgr", "sneck")})
        # A second run has nothing left to replace.
        self.log.unlink()
        self.run_sh()
        self.assertEqual(len([c for c in self.calls() if c.startswith("pip ")]), 1)
        self.assertFalse((self.home / ".local/share/sneck-app").exists())
        self.assertFalse((self.home / ".local/share/sneck").exists())

    def test_venv_upgrade_stopped_between_steps_is_repaired_by_running_again(self):
        prefix = self.old_venv_install()
        self.run_sh()
        # As if the run had stopped after removing the old package's commands.
        for name in ("jackfield", "skills-mgr", "sneck"):
            (prefix / "bin" / name).unlink()
        self.log.unlink()
        self.run_sh()
        self.assertIn("pip -m pip install --force-reinstall --no-deps --disable-pip-version-check sneck",
                      self.calls())
        for name in ("jackfield", "skills-mgr", "sneck"):
            self.assertTrue((prefix / "bin" / name).is_file(), name)

    def test_older_release_can_be_installed_again_after_sneck(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        prefix = self.home / ".local/share/sneck-app/venv"
        self.run_sh("--version", "1.0.2")
        self.assertEqual(self.installed_records(prefix), ["skill_control_plane-1.0.2.dist-info"])
        bindir = self.home / ".local/bin"
        self.assertEqual(os.readlink(bindir / "sneck"), "skills-mgr")
        self.assertFalse(os.path.lexists(bindir / "jackfield"))

    def test_uninstall_removes_installs_of_both_names(self):
        prefix = self.old_venv_install()
        new = self.home / ".local/share/sneck-app/venv"
        new.mkdir(parents=True)
        (new / "pyvenv.cfg").write_text("home = fake\n", encoding="utf-8")
        (new / ".skills-manager-install").write_text("skill-control-plane venv 1\n", encoding="utf-8")
        self.run_sh("--uninstall")
        self.assertFalse(prefix.exists())
        self.assertFalse(new.exists())
        self.assertFalse(os.path.lexists(self.home / ".local/bin/skills-mgr"))

    # --- sneck alias and command names ------------------------------------

    def test_venv_creates_relative_sneck_alias_and_removes_it(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh("--version", "1.0.2")
        bindir = self.home / ".local/bin"
        alias = bindir / "sneck"
        self.assertTrue(alias.is_symlink())
        self.assertEqual(os.readlink(alias), "skills-mgr")
        self.assertIn("skills-mgr 9.9.9", subprocess.run(
            [str(alias), "--version"], capture_output=True, text=True, timeout=30
        ).stdout)
        out = self.run_sh("--uninstall").stdout
        self.assertIn("removed", out)
        self.assertFalse(os.path.lexists(alias))
        self.assertFalse(os.path.lexists(bindir / "skills-mgr"))

    def test_venv_upgrade_swaps_alias_for_real_links(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh("--version", "1.0.2")
        bindir = self.home / ".local/bin"
        prefix = self.home / ".local/share/sneck-app/venv"
        self.assertEqual(os.readlink(bindir / "sneck"), "skills-mgr")
        self.run_sh("--from", "real-sneck")
        self.assertTrue((prefix / "bin/sneck").is_file())
        self.assertEqual(os.readlink(bindir / "sneck"), str(prefix / "bin/sneck"))
        self.assertEqual(os.readlink(bindir / "jackfield"), str(prefix / "bin/jackfield"))
        self.run_sh("--uninstall")
        for name in ("sneck", "skills-mgr", "jackfield"):
            self.assertFalse(os.path.lexists(bindir / name))

    def test_running_twice_keeps_the_alias_and_the_venv(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh("--version", "1.0.2")
        out = self.run_sh("--version", "1.0.2").stdout
        alias = self.home / ".local/bin/sneck"
        self.assertTrue(alias.is_symlink())
        self.assertEqual(os.readlink(alias), "skills-mgr")
        self.assertIn("installed:", out)
        self.assertEqual(sum(1 for c in self.calls() if c.startswith("venv ")), 1)

    def test_next_step_uses_sneck_when_its_bin_dir_is_on_path(self):
        self.add_fake("python3", FAKE_PYTHON)
        bindir = self.home / ".local/bin"
        out = self.run_sh(extra_env={"PATH": f"{self.bin}:{bindir}"}).stdout
        self.assertEqual(self.next_step_command(out), "sneck webui")
        self.assertNotIn('export PATH="', out)

    def test_next_step_uses_skills_mgr_when_sneck_is_foreign_on_path(self):
        self.add_fake("python3", FAKE_PYTHON)
        bindir = self.home / ".local/bin"
        bindir.mkdir(parents=True)
        foreign = bindir / "sneck"
        foreign.write_text("#!/bin/sh\necho other\n", encoding="utf-8")
        foreign.chmod(0o755)
        out = self.run_sh(extra_env={"PATH": f"{self.bin}:{bindir}"}).stdout
        self.assertEqual(self.next_step_command(out), "skills-mgr webui")
        self.assertIn(str(foreign), out)
        self.assertIn("terminal will run", out)
        self.assertEqual(foreign.read_text(encoding="utf-8"), "#!/bin/sh\necho other\n")

    def test_spaces_quotes_and_brackets_in_home_work_everywhere(self):
        self.home = self.tmp / "home with space [b] 'q'"
        self.home.mkdir()
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh().stdout
        launcher = self.home / ".local/bin/skills-mgr"
        self.assertTrue(launcher.is_symlink())
        self.assertTrue((self.home / ".local/bin/sneck").is_symlink())
        path_line = next(line for line in out.splitlines() if 'export PATH="' in line)
        exported = self.run_printed_command(path_line + '\ncommand -v skills-mgr')
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertEqual(exported.stdout.strip(), str(launcher))
        command = self.next_step_command(out)
        checked = self.run_printed_command(command.replace(" webui", " --version"))
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("skills-mgr 9.9.9", checked.stdout)
        self.run_sh("--uninstall")
        self.assertFalse(os.path.lexists(launcher))
        self.assertFalse(os.path.lexists(launcher.with_name("sneck")))

    def test_foreign_sneck_in_venv_bin_is_warned_and_skipped(self):
        self.add_fake("python3", FAKE_PYTHON)
        bindir = self.home / ".local/bin"
        bindir.mkdir(parents=True)
        foreign = bindir / "sneck"
        foreign.write_text("foreign\n", encoding="utf-8")
        out = self.run_sh(extra_env={"PATH": f"{self.bin}:{bindir}"}).stdout
        self.assertIn(str(foreign), out)
        self.assertIn("another program", out)
        self.assertIn("run skills-mgr", out)
        self.assertEqual(foreign.read_text(encoding="utf-8"), "foreign\n")
        self.assertTrue((bindir / "skills-mgr").is_symlink())
        self.assertEqual(self.next_step_command(out), "skills-mgr webui")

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
        self.assertIn("skills-mgr 9.9.9", checked.stdout)

    # --- method conflicts and reuse ---------------------------------------

    def test_uv_alias_made_and_uninstall_removes_it_when_tool_is_gone(self):
        self.add_fake("uv", FAKE_UV)
        self.run_sh("--version", "1.0.2")
        uvbin = self.state / "uv-bin"
        alias = uvbin / "sneck"
        self.assertTrue(alias.is_symlink())
        self.assertEqual(os.readlink(alias), "skills-mgr")
        (uvbin / "skills-mgr").unlink()
        (self.state / "uv-tool.skill-control-plane").unlink()
        self.log.unlink(missing_ok=True)
        out = self.run_sh("--uninstall").stdout
        self.assertIn("removed", out)
        self.assertFalse(os.path.lexists(alias))
        self.assertNotIn("tool uninstall", " ".join(self.calls()))

    def test_pipx_alias_made_and_uninstall_removes_it_when_tool_is_gone(self):
        self.add_fake("pipx", FAKE_PIPX)
        self.run_sh("--version", "1.0.2")
        pipxbin = self.state / "pipx-bin"
        alias = pipxbin / "sneck"
        self.assertTrue(alias.is_symlink())
        self.assertEqual(os.readlink(alias), "skills-mgr")
        (pipxbin / "skills-mgr").unlink()
        (self.state / "pipx-tool.skill-control-plane").unlink()
        self.log.unlink(missing_ok=True)
        out = self.run_sh("--uninstall").stdout
        self.assertIn("removed", out)
        self.assertFalse(os.path.lexists(alias))
        self.assertNotIn("uninstall skill-control-plane", " ".join(self.calls()))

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

    def test_each_foreign_command_name_blocks_explicit_uv(self):
        self.add_fake("uv", FAKE_UV)
        for name in ("sneck", "skills-mgr", "jackfield"):
            with self.subTest(name=name):
                uvbin = self.state / "uv-bin"
                if uvbin.exists():
                    shutil.rmtree(uvbin)
                uvbin.mkdir(parents=True)
                foreign = uvbin / name
                foreign.write_text("other\n", encoding="utf-8")
                self.log.unlink(missing_ok=True)
                proc = self.run_sh("--method", "uv", expect=1)
                self.assertIn(str(foreign), proc.stderr)
                self.assertFalse(any(c.startswith("tool install") for c in self.calls()))
                self.assertEqual(foreign.read_text(encoding="utf-8"), "other\n")

    def test_method_reuse_keeps_existing_venv_even_with_uv_present(self):
        self.add_fake("python3", FAKE_PYTHON)
        self.run_sh()
        self.add_fake("uv", FAKE_UV)
        self.log.unlink(missing_ok=True)
        self.run_sh()
        self.assertTrue(any(c.startswith("pip -m pip install") for c in self.calls()))
        self.assertFalse(any(c.startswith("tool install") for c in self.calls()))

    def test_method_reuse_picks_uv_or_pipx_when_they_hold_the_tool(self):
        self.add_fake("uv", FAKE_UV)
        self.add_fake("pipx", FAKE_PIPX)
        self.add_fake("python3", FAKE_PYTHON)
        (self.state / "uv-tool.skill-control-plane").write_text("skill-control-plane v1.0.2\n- skills-mgr\n", encoding="utf-8")
        self.run_sh()
        self.assertTrue(any(c.startswith("tool install") for c in self.calls()))
        self.assertFalse(any(c.startswith("venv ") for c in self.calls()))
        # pipx holds it, uv does not
        self.log.unlink(missing_ok=True)
        for held in self.state.glob("uv-tool.*"):
            held.unlink()
        (self.state / "pipx-tool.skill-control-plane").write_text("skill-control-plane 1.0.2\n", encoding="utf-8")
        self.run_sh()
        self.assertTrue(any(c.startswith("install --force") for c in self.calls()))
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
        marker = prefix / ".skills-manager-install"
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
        self.assertTrue((self.home / ".local/bin/skills-mgr").is_symlink())

    def test_lock_empty_live_and_stale(self):
        self.add_fake("python3", FAKE_PYTHON)
        prefix = self.home / ".local/share/skill-control-plane/venv"
        lock = prefix.with_name("venv.skills-manager-lock")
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
        self.assertTrue((self.home / ".local/bin/skills-mgr").is_symlink())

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

    def test_self_check_accepts_old_doctor_on_an_empty_library(self):
        self.add_fake("python3", FAKE_PYTHON)
        out = self.run_sh("--from", "legacy-doctor").stdout
        self.assertIn("installed: skills-mgr 1.0.2", out)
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
        self.assertTrue((self.home / ".local/bin/skills-mgr").is_symlink())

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
        data = self.home / ".local/share/skill-control-plane"
        data.mkdir(parents=True)
        leftover = data / ".python.sneck-tmp.999"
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
        self.assertFalse((self.home / ".local/bin/skills-mgr").exists())

    def test_interrupted_python_download_cleans_up_and_keeps_status(self):
        self._add_platform_fakes()
        self.add_fake("curl", "#!/bin/sh\nexit 23\n")
        self.add_fake("sha256sum", "#!/bin/sh\necho 'x  -'\n")
        data = self.home / ".local/share/skill-control-plane"
        data.mkdir(parents=True)
        leftover = data / ".python.sneck-tmp.42"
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
        data = self.home / ".local/share/skill-control-plane"
        data.mkdir(parents=True)
        leftover = data / ".python.sneck-tmp.7"
        leftover.mkdir()
        out = self.run_sh().stdout
        pydir = data / "python"
        self.assertIn("downloading Python 3.13.18", out)
        self.assertIn("about 20-32 MB", out)
        self.assertIn("python-build-standalone", out)
        self.assertTrue((pydir / ".skills-manager-install").is_file())
        self.assertEqual(
            (pydir / ".skills-manager-install").read_text(encoding="utf-8"),
            "skill-control-plane python 1\n",
        )
        self.assertTrue((pydir / "bin/python3").is_file())
        self.assertFalse(leftover.exists())
        self.assertTrue((self.home / ".local/bin/skills-mgr").is_symlink())
        self.run_sh("--uninstall")
        self.assertFalse(pydir.exists())
        self.assertFalse((self.home / ".local/bin/skills-mgr").exists())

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
        app = self.home / ".local/share/skill-control-plane"
        (app / ".python.sneck-tmp.123").mkdir(parents=True)
        (app / ".python.sneck-tmp.123" / "python.tar.gz").write_bytes(b"partial")
        chosen = self.home / "my envs"
        (chosen / "venv").mkdir(parents=True)
        (chosen / "venv" / ".skills-manager-install").write_bytes(b"skill-control-plane venv 1\n")
        self.run_sh("--uninstall", "--method", "venv", "--prefix", str(chosen / "venv"))
        self.assertFalse(app.exists())
        self.assertFalse((chosen / "venv").exists())
        self.assertTrue(chosen.is_dir())

    def test_interrupted_python_swap_is_put_back_and_foreign_folders_stay(self):
        self._add_platform_fakes()
        self.add_fake("curl", "#!/bin/sh\nexit 23\n")
        self.add_fake("sha256sum", "#!/bin/sh\necho 'x  -'\n")
        app = self.home / ".local/share/skill-control-plane"
        old = app / ".python.sneck-old.99999999"
        old.mkdir(parents=True)
        (old / ".skills-manager-install").write_text(self._python_owner(), encoding="utf-8")
        (old / "previous").write_text("only copy", encoding="utf-8")
        for name in (".python.sneck-old.88888888", ".python.sneck-tmp.user", f".python.sneck-tmp.{os.getpid()}"):
            (app / name).mkdir()
        (app / ".python.sneck-tmp.99999999").mkdir()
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
        pydir = self.home / ".local/share/skill-control-plane/python"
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
        self.assertTrue((self.home / ".local/bin/skills-mgr").is_symlink())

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
        proc = subprocess.run(
            ["shellcheck", "-s", "sh", str(INSTALL_SH)], capture_output=True, text=True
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
        self.prefix = self.local_app_data / "sneck-app" / "venv"
        self.fake_bin = self.root / "fake-bin"
        self.fake_bin.mkdir()
        self.log = self.root / "calls.log"

    def add_fake_python(self, name: str = "python3") -> None:
        _write_exe(self.fake_bin / name, FAKE_PS_PYTHON)

    def run_ps(self, *args, expect=0, extra_env=None):
        env = dict(
            os.environ,
            LOCALAPPDATA=str(self.local_app_data),
            SKILLS_MGR_INSTALL_PREFIX="",
            FAKE_LOG=str(self.log),
            PATH=str(self.fake_bin) + os.pathsep + os.environ.get("PATH", ""),
        )
        if extra_env:
            env.update(extra_env)
        proc = subprocess.run(
            [POWERSHELL, "-NoProfile", "-File", str(INSTALL_PS1),
             *([] if "-Method:uv" in args else ["-Method", "venv"]), *map(str, args)],
            env=env,
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        return proc

    def test_powershell_dry_run(self):
        proc = self.run_ps("-DryRun")
        self.assertIn("dry run: nothing was changed", proc.stdout)
        self.assertFalse(self.local_app_data.exists())

    def test_unrelated_environment_entirely_preserved_on_install_and_uninstall(self):
        self.prefix.mkdir(parents=True)
        (self.prefix / "pyvenv.cfg").write_text("home = unrelated\n", encoding="utf-8")
        (self.prefix / "keep.txt").write_text("keep me", encoding="utf-8")
        self.assertIn("does not belong to Sneck", self.run_ps(expect=1).stderr)
        self.assertIn("leaving", self.run_ps("-Uninstall").stdout)
        self.assertEqual(sorted(path.name for path in self.prefix.iterdir()), ["keep.txt", "pyvenv.cfg"])

    def test_marked_partial_environment_can_be_removed_with_literal_paths(self):
        prefix = self.root / "venv [test]"
        prefix.mkdir()
        (prefix / ".skills-manager-install").write_bytes(b"skill-control-plane venv 1\n")
        (prefix / "partial-file").touch()
        neighbor = self.root / "venv t"
        neighbor.mkdir()
        result = self.run_ps("-Prefix", prefix, "-Uninstall", "-DryRun")
        self.assertIn("dry run: nothing was changed", result.stdout)
        self.assertTrue(prefix.is_dir())
        self.run_ps("-Prefix", prefix, "-Uninstall")
        self.assertFalse(prefix.exists())
        self.assertTrue(neighbor.is_dir())

    def test_shell_removes_old_dedicated_environment_with_product_metadata(self):
        self.prefix = self.local_app_data / "skill-control-plane" / "venv"
        scripts = self.prefix / "Scripts"
        scripts.mkdir(parents=True)
        (scripts / "skills-mgr.exe").touch()
        (self.prefix / "pyvenv.cfg").write_text("home = legacy\n", encoding="utf-8")
        dist = self.prefix / "Lib/site-packages/skill_control_plane-1.0.2.dist-info"
        dist.mkdir(parents=True)
        metadata = dist / "METADATA"
        metadata.write_text("Name: different-project\n\nName: skill-control-plane\n", encoding="utf-8")
        self.assertIn("leaving", self.run_ps("-Uninstall").stdout)
        self.assertTrue(self.prefix.exists())
        metadata.write_text("Name: skill-control-plane\n", encoding="utf-8")
        self.assertIn("removed", self.run_ps("-Uninstall").stdout)
        self.assertFalse(self.prefix.exists())

    def test_old_custom_environment_with_product_metadata_is_preserved(self):
        custom = self.local_app_data / "skill-control-plane" / "custom"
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
        (target / ".skills-manager-install").write_bytes(b"skill-control-plane venv 1\n")
        try:
            self.prefix.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        self.assertIn("leaving", self.run_ps("-Uninstall").stdout)
        self.assertIn("not an ordinary directory", self.run_ps(expect=1).stderr)
        self.assertTrue(self.prefix.is_symlink())
        self.assertTrue((target / ".skills-manager-install").is_file())

    def test_removing_owned_environment_does_not_remove_link_targets(self):
        self.prefix.mkdir(parents=True)
        (self.prefix / ".skills-manager-install").write_bytes(b"skill-control-plane venv 1\n")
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
    def test_powershell_venv_creates_alias_and_bin_launchers_then_removes_them(self):
        self.add_fake_python()
        proc = self.run_ps("-Version", "1.0.2")
        self.assertIn("installed: skills-mgr 9.9.9", proc.stdout)
        scripts = self.prefix / "Scripts"
        alias = scripts / "sneck.cmd"
        self.assertEqual(
            alias.read_text(encoding="utf-8").splitlines(),
            ["@rem Created by the Sneck installer.", '@"%~dp0skills-mgr.exe" %*'],
        )
        bindir = self.local_app_data / "sneck-app" / "bin"
        skills_launcher = bindir / "skills-mgr.cmd"
        sneck_launcher = bindir / "sneck.cmd"
        self.assertTrue(skills_launcher.is_file())
        self.assertTrue(sneck_launcher.is_file())
        skills_lines = skills_launcher.read_text(encoding="utf-8").splitlines()
        self.assertEqual(skills_lines[0], "@rem Created by the Sneck installer.")
        self.assertIn("Scripts/skills-mgr", skills_lines[1])
        self.assertIn('$env:Path = "', proc.stdout)
        self.assertIn(str(bindir), proc.stdout)
        self.assertIn("next step: run", proc.stdout)
        self.assertIn("webui", proc.stdout)
        self.run_ps("-Version", "1.0.2")
        self.assertTrue(alias.is_file())
        out = self.run_ps("-Uninstall").stdout
        self.assertIn("removed", out)
        self.assertFalse(self.prefix.exists())
        self.assertFalse(alias.exists())
        self.assertFalse(skills_launcher.exists())
        self.assertFalse(sneck_launcher.exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_foreign_sneck_cmd_is_warned_and_kept(self):
        bindir = self.local_app_data / "sneck-app" / "bin"
        bindir.mkdir(parents=True)
        foreign = bindir / "sneck.cmd"
        foreign.write_text("foreign\n", encoding="utf-8")
        self.add_fake_python()
        out = self.run_ps().stdout
        self.assertIn(str(foreign), out)
        self.assertIn("another program", out)
        self.assertIn("skills-mgr", out)
        self.assertEqual(foreign.read_text(encoding="utf-8"), "foreign\n")
        self.assertTrue((bindir / "skills-mgr.cmd").is_file())
        self.run_ps("-Uninstall")
        self.assertTrue(foreign.exists())
        self.assertFalse((bindir / "skills-mgr.cmd").exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_upgrade_swaps_scripts_alias_for_real_launcher(self):
        self.add_fake_python()
        self.run_ps("-Version", "1.0.2")
        scripts = self.prefix / "Scripts"
        alias = scripts / "sneck.cmd"
        self.assertTrue(alias.is_file())
        self.run_ps("-From", "real-sneck")
        self.assertFalse(alias.exists())
        self.assertTrue((scripts / "sneck").is_file())
        self.assertTrue((scripts / "jackfield").is_file())
        bindir = self.local_app_data / "sneck-app" / "bin"
        self.assertTrue((bindir / "sneck.cmd").is_file())
        self.run_ps("-Uninstall")
        self.assertFalse((bindir / "sneck.cmd").exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_self_check_retries_once_then_fails_clearly(self):
        self.add_fake_python()
        proc = self.run_ps("-From", "bad-first")
        self.assertIn("installed: skills-mgr 9.9.9", proc.stdout)
        pip_lines = [line for line in self.log.read_text(encoding="utf-8").splitlines() if line.startswith("pip ")]
        self.assertEqual(len(pip_lines), 2, pip_lines)
        self.assertIn("--force-reinstall", pip_lines[1])
        self.log.unlink(missing_ok=True)
        proc = self.run_ps("-From", "always-broken", expect=1)
        self.assertIn("self-check", proc.stdout + proc.stderr)
        pip_lines = [line for line in self.log.read_text(encoding="utf-8").splitlines() if line.startswith("pip ")]
        self.assertEqual(len(pip_lines), 2)

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_uninstall_removes_bin_launchers_when_venv_is_gone(self):
        self.add_fake_python()
        self.run_ps()
        shutil.rmtree(self.prefix)
        bindir = self.local_app_data / "sneck-app" / "bin"
        self.assertTrue((bindir / "sneck.cmd").is_file())
        out = self.run_ps("-Uninstall").stdout
        self.assertIn("removed", out)
        self.assertFalse((bindir / "sneck.cmd").exists())
        self.assertFalse((bindir / "skills-mgr.cmd").exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_options_work_when_run_as_a_script_block(self):
        # The documented way to pass options; functions there cannot use $script:.
        bindir = self.local_app_data / "sneck-app" / "bin"
        bindir.mkdir(parents=True)
        foreign = bindir / "sneck.cmd"
        foreign.write_text("foreign\n", encoding="utf-8")
        self.add_fake_python()
        env = dict(os.environ, LOCALAPPDATA=str(self.local_app_data), SKILLS_MGR_INSTALL_PREFIX="",
                   FAKE_LOG=str(self.log),
                   PATH=str(self.fake_bin) + os.pathsep + os.environ.get("PATH", ""))
        command = f"& ([scriptblock]::Create((Get-Content -Raw '{INSTALL_PS1}'))) -Method venv"
        proc = subprocess.run([POWERSHELL, "-NoProfile", "-Command", command], env=env,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertRegex(proc.stdout, r"next step: run .*skills-mgr")
        self.assertEqual(foreign.read_text(encoding="utf-8"), "foreign\n")

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake uv")
    def test_powershell_uv_alias_goes_to_uvs_folder_and_dry_run_keeps_it(self):
        tool_bin = self.root / "uv bin"
        tool_bin.mkdir()
        _write_exe(self.fake_bin / "uv", f"""#!/bin/sh
case "$*" in
  "tool dir --bin") echo "{tool_bin}" ;;
  "tool dir") echo "{self.root / 'uv tools'}" ;;
  "tool list") [ ! -e "{tool_bin}/skills-mgr" ] || printf 'skill-control-plane v1.0.2\\n- skills-mgr\\n' ;;
  "tool install"*) printf '#!/bin/sh\\necho skills-mgr 9.9.9\\n' > "{tool_bin}/skills-mgr"
                   chmod +x "{tool_bin}/skills-mgr" ;;
  "tool uninstall"*) rm -f "{tool_bin}/skills-mgr" ;;
esac
""")
        self.run_ps("-Method:uv")
        alias = tool_bin / "sneck.cmd"
        self.assertTrue(alias.is_file())
        self.run_ps("-Method:uv", "-Uninstall", "-DryRun")
        self.assertTrue(alias.is_file())
        self.assertTrue((tool_bin / "skills-mgr").is_file())
        self.run_ps("-Method:uv", "-Uninstall")
        self.assertFalse(alias.exists())


    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake Python")
    def test_powershell_upgrade_replaces_the_old_package_in_its_own_folder(self):
        old = self.local_app_data / "skill-control-plane"
        old.mkdir(parents=True)
        self.add_fake_python()
        self.run_ps("-Version", "1.0.2")
        site = old / "venv/Lib/site-packages"
        self.assertEqual([p.name for p in site.iterdir()], ["skill_control_plane-1.0.2.dist-info"])
        self.log.unlink()
        out = self.run_ps().stdout
        self.assertIn("replacing the earlier skill-control-plane install", out)
        self.assertEqual([p.name for p in site.iterdir()], ["sneck-1.1.0.dist-info"])
        for name in ("jackfield", "skills-mgr", "sneck"):
            self.assertTrue((old / "venv/Scripts" / name).is_file(), name)
        self.assertFalse((old / "venv/Scripts/sneck.cmd").exists())
        self.assertTrue((old / "bin/sneck.cmd").is_file())
        self.assertFalse((self.local_app_data / "sneck-app").exists())
        self.run_ps("-Uninstall")
        self.assertFalse((old / "venv").exists())

    @unittest.skipUnless(os.name == "posix", "uses a POSIX shell fake uv")
    def test_powershell_uv_upgrade_reinstalls_after_removing_the_old_tool(self):
        tool_bin = self.root / "uv bin"
        tool_bin.mkdir()
        held = self.root / "held"
        held.mkdir()
        (held / "skill-control-plane").touch()
        _write_exe(self.fake_bin / "uv", f"""#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_LOG"
case "$1 $2" in
  "tool dir") if [ "${{3:-}}" = --bin ]; then echo "{tool_bin}"; else echo "{self.root / 'uv tools'}"; fi ;;
  "tool list") for name in "{held}"/*; do [ -e "$name" ] && printf '%s v1\\n' "${{name##*/}}"; done ;;
  "tool install") : > "{held}/sneck"
                  printf '#!/bin/sh\\necho skills-mgr 9.9.9\\n' > "{tool_bin}/skills-mgr"
                  chmod +x "{tool_bin}/skills-mgr" ;;
  "tool uninstall") rm -f "{held}/$3" "{tool_bin}/skills-mgr" ;;
esac
exit 0
""")
        self.run_ps("-Method:uv")
        calls = [c for c in self.log.read_text(encoding="utf-8").splitlines()
                 if c.startswith(("tool install", "tool uninstall"))]
        self.assertEqual(calls, [
            "tool install --force --python >=3.11 sneck",
            "tool uninstall skill-control-plane",
            "tool install --force --python >=3.11 sneck",
        ])
        self.assertTrue((tool_bin / "skills-mgr").is_file())


if __name__ == "__main__":
    unittest.main()
