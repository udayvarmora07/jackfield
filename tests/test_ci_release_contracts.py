"""Hermetic contracts for release engineering: CI pins, release workflow, assets.

Stdlib unittest only. No network: every check reads checked-in workflow YAML
and local source/docs facts with deterministic text assertions.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import check_package_data
from skillsmgr import __version__, archive, path_safety, paths

ROOT = Path(__file__).resolve().parent.parent

#: The packaging gate pins the exact upstream Vue payload (SEC-9), so hermetic
#: archive fixtures must carry the real bytes rather than a placeholder.
_VENDORED_VUE = (ROOT / check_package_data.VUE_MEMBER).read_bytes()

# Third-party actions must be pinned to a full commit SHA; first-party actions/*
# and github/* are outside this check. The ref may be a reusable-workflow path,
# and ``uses:`` may sit on the line after ``- name:``, so the dash is optional.
_THIRD_PARTY_PIN_RE = re.compile(
    r"^\s*(?:-\s+)?uses:\s*(?!actions/|github/)"
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^\s@#]+)?)@([^\s#]+)"
)
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_FIXTURE_ARTIFACT_STEM = "skill_control_plane-1.0.2"
_FIXTURE_METADATA = (
    "Metadata-Version: 2.4\n"
    "Name: skill-control-plane\n"
    "Version: 1.0.2\n"
    "License-Expression: MIT\n"
    "License-File: LICENSE\n"
    "\n"
).encode("utf-8")
_FIXTURE_LICENSE = (ROOT / "LICENSE").read_bytes()


def _fixture_artifacts(dist_dir: Path) -> tuple[Path, Path, str]:
    """Return hermetic artifact paths and the matching sdist root."""
    wheel = dist_dir / f"{_FIXTURE_ARTIFACT_STEM}-py3-none-any.whl"
    sdist = dist_dir / f"{_FIXTURE_ARTIFACT_STEM}.tar.gz"
    return wheel, sdist, _FIXTURE_ARTIFACT_STEM + "/"


def _project_identity(pyproject: str) -> tuple[str, str]:
    """Read the project name/version from the [project] table only."""
    project = pyproject.split("[project]", 1)[1].split("\n[", 1)[0]
    name = re.search(r'(?m)^name\s*=\s*"([^"]+)"\s*$', project)
    version = re.search(r'(?m)^version\s*=\s*"([^"]+)"\s*$', project)
    if name is None or version is None:
        raise AssertionError("pyproject [project] name/version is missing")
    return name.group(1), version.group(1)


def _workflow_text(name: str) -> str:
    path = ROOT / ".github" / "workflows" / name
    if not path.is_file():
        raise AssertionError(f"missing workflow: .github/workflows/{name}")
    return path.read_text(encoding="utf-8")


def _third_party_pins(text: str) -> list[tuple[str, str]]:
    pins: list[tuple[str, str]] = []
    for line in text.splitlines():
        match = _THIRD_PARTY_PIN_RE.match(line)
        if match:
            action, ref = match.group(1), match.group(2).split("#", 1)[0].strip()
            pins.append((action, ref))
    return pins


def _all_workflows() -> list[str]:
    names = sorted(p.name for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    if not names:
        raise AssertionError("no workflows found under .github/workflows")
    return names


def _job_ids(text: str) -> list[str]:
    jobs_block = text.split("\n  jobs:", 1)
    scope = jobs_block[1] if len(jobs_block) == 2 else text
    ids = re.findall(r"(?m)^  ([a-z0-9_.-]+):\s*$", scope)
    return ids


class CiWorkflowContractTests(unittest.TestCase):
    def test_ci_has_one_pinned_narrow_ruff_undefined_name_gate(self):
        text = _workflow_text("ci.yml")
        action = "astral-sh/ruff-action@278981a28ce3188b1e39527901f38254bf3aac89"
        self.assertEqual(text.count(action), 1)
        self.assertIn("Ruff action v4.1.0 — reviewed 2026-09-22", text)
        self.assertIn('version: "0.16.8"', text)
        self.assertIn('args: "check --output-format=github"', text)
        # No path list: ruff checks the repository and pyproject's extend-exclude decides scope.
        self.assertNotIn("src:", text)
        self.assertNotIn("--fix", text)
        self.assertNotIn("ruff format", text)

    def test_ruff_configuration_is_exactly_the_pyflakes_family(self):
        # docs/STATIC-ANALYSIS.md: the gate is the Pyflakes family.
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[tool.ruff]\ntarget-version = "py311"', pyproject)
        self.assertIn('select = ["F"]', pyproject)
        self.assertIn('extend-exclude = ["designs/generator-round-7"]', pyproject)
        self.assertEqual(pyproject.count("select = "), 1)
        self.assertNotIn("ruff", pyproject.split("[project]", 1)[1].split("[project.urls]", 1)[0].lower())

    def test_ci_matrix_covers_supported_interpreters(self):
        text = _workflow_text("ci.yml")
        for version in ("3.11", "3.12", "3.13", "3.14"):
            self.assertIn(f'"{version}"', text, f"CI matrix is missing Python {version}")
        self.assertNotIn('"3.10"', text)

    def test_supported_floor_is_python_3_11(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.11"', pyproject)
        self.assertNotIn("Programming Language :: Python :: 3.10", pyproject)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("3.10", readme)

    def test_ci_declares_least_privilege_permissions(self):
        text = _workflow_text("ci.yml")
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\s*$")

    def test_ci_tests_exact_release_artifacts(self):
        text = _workflow_text("ci.yml")
        self.assertIn("artifacts", text)
        self.assertIn("check_package_data.py --dist-dir", text)
        self.assertIn("python3 -m unittest discover -s tests", text)
        self.assertIn("smoke_store.py", text)
        self.assertIn("smoke_web.py", text)

    def test_ci_xplat_job_uses_portable_python_executable(self):
        text = _workflow_text("ci.yml")
        xplat = text.split("\n  xplat:", 1)[1].split("\n  browser:", 1)[0]
        self.assertNotIn("run: python3 -m", xplat)
        self.assertIn("run: python -m compileall -q .", xplat)
        self.assertNotIn("*.py", xplat)
        self.assertIn("run: python -m unittest", xplat)
        self.assertIn('test ! -L "$RUNNER_TEMP/scp-bin/skills-mgr"', xplat)

    def test_ci_xplat_job_runs_the_whole_suite_on_every_supported_os(self):
        text = _workflow_text("ci.yml")
        xplat = text.split("\n  xplat:", 1)[1].split("\n  browser:", 1)[0]
        self.assertIn("run: python -m unittest discover -s tests", xplat)
        for runner in ("ubuntu-latest", "macos-latest", "windows-latest"):
            self.assertIn(runner, xplat)
        self.assertNotIn("tests.test_path_safety", xplat)

    def test_ci_windows_shard_benchmark_is_opt_in_after_full_discovery(self):
        text = _workflow_text("ci.yml")
        dispatch = text.split("\n  workflow_dispatch:", 1)[1].split("\n  push:", 1)[0]
        self.assertRegex(dispatch, r"benchmark_windows_shards:\n(?:[^\n]+\n)*? +type: boolean\n +default: false")
        xplat = text.split("\n  xplat:", 1)[1].split("\n  browser:", 1)[0]
        gate, benchmark = xplat.split("- name: Benchmark two unittest shards on Windows", 1)
        self.assertIn("run: python -m unittest discover -s tests", gate)
        self.assertIn("if: runner.os == 'Windows' && github.event_name == 'workflow_dispatch' && inputs.benchmark_windows_shards", benchmark)
        self.assertIn("run: python tools/parallel_tests.py --shards 2", benchmark)

    def test_ci_runs_the_browser_e2e_suites_that_unittest_cannot_discover(self):
        text = _workflow_text("ci.yml")
        e2e = text.split("\n  e2e:", 1)[1]
        self.assertIn("tools/e2e_v2/run.py", e2e)
        # Playwright comes from a hash-verified lockfile with no install
        # scripts and no browser download; the runner's own Chrome is used.
        self.assertIn("npm ci --ignore-scripts", e2e)
        self.assertNotIn("npm install", e2e)
        lock = (ROOT / "tools" / "e2e_deps" / "package-lock.json").read_text(encoding="utf-8")
        self.assertIn('"integrity": "sha512-', lock)
        package = (ROOT / "tools" / "e2e_deps" / "package.json").read_text(encoding="utf-8")
        self.assertIn('"private": true', package)
        self.assertRegex(package, r'"playwright": "\d+\.\d+\.\d+"')  # exact, not a range

    def test_e2e_suite_runs_a_pinned_axe_core_on_every_page_in_both_themes(self):
        package = (ROOT / "tools" / "e2e_deps" / "package.json").read_text(encoding="utf-8")
        self.assertRegex(package, r'"axe-core": "\d+\.\d+\.\d+"')  # exact, not a range
        lock = (ROOT / "tools" / "e2e_deps" / "package-lock.json").read_text(encoding="utf-8")
        self.assertIn('"node_modules/axe-core"', lock)
        suite = (ROOT / "tools" / "e2e_v2" / "browser.cjs").read_text(encoding="utf-8")
        self.assertIn("require.resolve('axe-core/axe.min.js')", suite)
        self.assertIn("for (const viewport of [DESKTOP, PHONE])", suite)
        self.assertIn("for (const mode of ['light', 'dark'])", suite)
        self.assertIn("'wcag22aa'", suite)
        self.assertIn("assert.deepEqual(found, [], 'axe-core violations", suite)

    def test_firefox_runs_the_same_suite_weekly_and_when_e2e_tooling_changes(self):
        text = _workflow_text("firefox-e2e.yml")
        self.assertRegex(text, r"(?m)^  schedule:\n    - cron: ")
        self.assertIn("      - tools/e2e_v2/**", text)
        self.assertIn("npm ci --ignore-scripts", text)
        self.assertIn("playwright install --with-deps firefox", text)
        self.assertIn("tools/e2e_v2/run.py --browser firefox", text)

    def test_ci_browser_job_runs_harness_and_both_frontend_syntax_checks(self):
        text = _workflow_text("ci.yml")
        browser = text.split("\n  browser:", 1)[1].split("\n  e2e:", 1)[0]
        self.assertIn("python3 browser_harness.py", browser)
        self.assertIn('for f in skillsmgr/webui/*.js; do node --check "$f"; done', browser)

    def test_ci_checks_the_hurl_asset_before_running_contracts_and_retains_failures(self):
        text = _workflow_text("ci.yml")
        http = text.split("\n  http-contracts:", 1)[1].split("\n  e2e:", 1)[0]
        self.assertIn("runs-on: ubuntu-24.04", http)
        self.assertLess(
            http.index("apt-get install -y --no-install-recommends libxml2"),
            http.index("sha256sum --check"),
        )
        self.assertLess(http.index("sha256sum --check"), http.index("tar -xOzf"))
        self.assertLess(http.index("tar -xOzf"), http.index('"$hurl_dir/hurl" --version'))
        self.assertLess(http.index('"$hurl_dir/hurl" --version'), http.index("tools/qa/run_http.py"))
        self.assertIn("tools/qa/summarize.py", http)
        self.assertIn('exit "$status"', http)
        self.assertIn("if: ${{ failure() }}", http)
        self.assertIn("path: ${{ runner.temp }}/http-qa/http-*/junit.xml", http)

    def test_ci_security_fast_job_verifies_its_tools_before_scanning(self):
        text = _workflow_text("ci.yml")
        job = text.split("\n  security-fast:", 1)[1].split("\n  unit:", 1)[0]
        self.assertIn("timeout-minutes:", job)
        self.assertIn("fetch-depth: 0", job)
        self.assertNotIn("permissions:", job)
        self.assertIn("pip install --require-hashes -r requirements-security.txt", job)
        self.assertLess(job.index("--require-hashes -r requirements-security.txt"), job.index("bandit\" -r skillsmgr"))
        self.assertIn("pip-audit\" --strict --require-hashes --disable-pip -r requirements-build.txt", job)
        self.assertIn("for lock in requirements-*.txt; do", job)  # every other lock, new ones included
        self.assertLess(job.index("sha256sum --check"), job.index("tar -xOzf"))
        self.assertLess(job.index("tar -xOzf"), job.index("gitleaks\" git --redact"))
        self.assertIn("gitleaks\" dir --redact", job)
        lock = (ROOT / "requirements-security.txt").read_text(encoding="utf-8")
        self.assertIn("bandit==1.9.4 \\\n", lock)
        pins = [line for line in lock.splitlines() if re.match(r"^[a-z0-9-]+==", line)]
        self.assertTrue(pins)
        for line in pins:
            self.assertTrue(line.endswith(" \\"), f"unhashed pin: {line}")

    def test_property_tests_run_from_their_own_lock_and_never_enter_the_stdlib_suite(self):
        ci = _workflow_text("ci.yml")
        job = ci.split("\n  property:\n", 1)[1].split("\n  adversarial:\n", 1)[0]
        self.assertIn("--require-hashes -r requirements-property.txt", job)
        self.assertIn("HYPOTHESIS_PROFILE: ci", job)
        self.assertIn("unittest discover -s property_tests", job)
        nightly = _workflow_text("property-nightly.yml")
        self.assertIn("HYPOTHESIS_PROFILE: nightly", nightly)
        self.assertRegex(nightly, r"(?m)^  schedule:\n    - cron: ")
        lock = (ROOT / "requirements-property.txt").read_text(encoding="utf-8")
        self.assertRegex(lock, r"(?m)^hypothesis==[0-9.]+ \\$")
        for folder in ("skillsmgr", "tests"):
            for path in (ROOT / folder).rglob("*.py"):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"(?m)^\s*(from|import) hypothesis",
                                    f"{path.relative_to(ROOT)} imports Hypothesis")

    def test_ci_has_separate_named_jobs(self):
        ids = set(_job_ids(_workflow_text("ci.yml")))
        for expected in ("security-fast", "unit", "adversarial", "package", "docs", "browser", "xplat", "e2e", "http-contracts"):
            self.assertIn(expected, ids, f"CI is missing the {expected!r} job")

    def test_ci_typecheck_job_runs_the_ratchet_from_its_own_lock(self):
        job = _workflow_text("ci.yml").split("\n  typecheck:\n", 1)[1].split("\n  coverage:\n", 1)[0]
        self.assertIn("--require-hashes -r requirements-typecheck.txt", job)
        self.assertIn("tools/typecheck.py'", job)
        self.assertNotIn("--update", job)
    def test_ci_perf_gate_compares_pull_requests_with_their_base(self):
        job = _workflow_text("ci.yml").split("\n  perf-gate:\n", 1)[1].split("\n  coverage:\n", 1)[0]
        self.assertIn("if: ${{ github.event_name == 'pull_request' }}", job)
        self.assertIn("fetch-depth: 0", job)
        self.assertIn("BASE_SHA: ${{ github.event.pull_request.base.sha }}", job)
        self.assertIn('benchmarks/perf_gate.py --base "$BASE_SHA"', job)

    def test_ci_coverage_job_enforces_the_configured_floor(self):
        text = _workflow_text("ci.yml")
        job = text.split("\n  coverage:", 1)[1].split("\n  adversarial:", 1)[0]
        self.assertIn("timeout-minutes:", job)
        self.assertIn("pip install --require-hashes -r requirements-coverage.txt", job)
        self.assertLess(job.index("coverage run -m unittest discover -s tests"), job.index("coverage report"))
        self.assertNotIn("--fail-under", job)
        config = (ROOT / ".coveragerc").read_text(encoding="utf-8")
        self.assertRegex(config, r"(?m)^source = skillsmgr$")
        floor = int(re.search(r"(?m)^fail_under = (\d+)$", config).group(1))
        self.assertGreaterEqual(floor, 88, "the coverage floor only moves up")
        lock = (ROOT / "requirements-coverage.txt").read_text(encoding="utf-8")
        self.assertRegex(lock, r"(?m)^coverage==[0-9.]+ \\$")

    def test_third_party_actions_are_pinned_to_shas(self):
        for name in ("ci.yml", "release.yml", "scorecard.yml"):
            pins = _third_party_pins(_workflow_text(name))
            self.assertTrue(pins, f"{name}: the pin check read no third-party action")
        for name in _all_workflows():
            for action, ref in _third_party_pins(_workflow_text(name)):
                self.assertRegex(
                    ref,
                    _SHA_RE,
                    f"{name}: third-party action {action}@{ref} is not pinned to a full commit SHA",
                )

    def test_every_workflow_job_has_a_timeout(self):
        for name in _all_workflows():
            body = _workflow_text(name).split("\njobs:\n", 1)[1]
            for job in re.split(r"(?m)^  (?=[a-z0-9_.-]+:\s*$)", body)[1:]:
                header = job.split("\n    steps:", 1)[0]
                self.assertRegex(header, r"(?m)^    timeout-minutes: \d+$",
                                 f"{name}: job {job.split(':', 1)[0]} has no timeout")

    def test_every_action_reference_is_a_full_commit_sha(self):
        # First-party actions (actions/*, github/*) are pinned too, so a moved
        # tag cannot change what a security-sensitive job runs.
        uses = re.compile(r"^\s*(?:-\s+)?uses:\s*([^\s@#]+)@([^\s#]+)")
        for name in _all_workflows():
            for line in _workflow_text(name).splitlines():
                match = uses.match(line)
                if match:
                    self.assertRegex(match.group(2), _SHA_RE,
                                     f"{name}: {match.group(1)} is not pinned to a commit SHA")

    def test_codeql_scans_python_javascript_and_workflows_without_vendored_code(self):
        text = _workflow_text("codeql.yml")
        self.assertIn("language: [actions, javascript-typescript, python]", text)
        self.assertIn("build-mode: none", text)
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read$")
        self.assertIn("security-events: write", text)
        config = (ROOT / ".github" / "codeql" / "codeql-config.yml").read_text(encoding="utf-8")
        self.assertIn("- skillsmgr/webui/static/vendor", config)

    def test_scorecard_job_keeps_the_shape_its_publisher_accepts(self):
        text = _workflow_text("scorecard.yml")
        self.assertRegex(text, r"(?m)^permissions: read-all$")
        self.assertNotRegex(text, r"(?m)^\s+run:", "Scorecard refuses to publish from a job with run steps")
        self.assertNotRegex(text, r"(?m)^(env|defaults):")
        self.assertIn("publish_results: true", text)
        allowed = {"actions/checkout", "actions/upload-artifact", "ossf/scorecard-action",
                   "github/codeql-action/upload-sarif"}
        used = set(re.findall(r"uses:\s*([^\s@]+)@", text))
        self.assertLessEqual(used, allowed)

    def test_the_release_upload_action_is_inside_the_pin_check(self):
        # It is written as ``- name:`` then ``uses:`` on the next line.
        checked = dict(_third_party_pins(_workflow_text("release.yml")))
        self.assertIn("softprops/action-gh-release", checked)


class MutationWorkflowContractTests(unittest.TestCase):
    def test_mutation_runs_weekly_from_its_own_lock_and_never_on_pull_requests(self):
        text = _workflow_text("mutation.yml")
        self.assertRegex(text, r"(?m)^  schedule:\n    - cron: ")
        self.assertNotIn("pull_request", text)
        self.assertIn("--require-hashes -r requirements-mutation.txt", text)
        self.assertIn("module: [path_safety, web_security, scopes, store]", text)
        self.assertIn("tools/mutation.py \"$MODULE\"", text)
        lock = (ROOT / "requirements-mutation.txt").read_text(encoding="utf-8")
        self.assertRegex(lock, r"(?m)^mutmut==[0-9.]+ \\$")
        for folder in ("skillsmgr", "tests"):
            for path in (ROOT / folder).rglob("*.py"):
                text = path.read_text(encoding="utf-8")
                if "# mutmut generated" in text:
                    continue  # mutmut's own instrumented copy, during a mutation run
                self.assertNotRegex(text, r"(?m)^\s*(from|import) (mutmut|pytest)\b",
                                    f"{path.relative_to(ROOT)} imports a mutation-only tool")


class CrossPlatformContractTests(unittest.TestCase):
    def test_contained_path_enforces_nt_separators_on_all_platforms(self):
        from skillsmgr import path_safety

        with self.assertRaises(ValueError):
            path_safety.contained_path(Path("/tmp/xyz-skills-root"), "a\\b")

    def test_archive_member_backslash_is_always_unsafe(self):
        from skillsmgr import archive

        with self.assertRaises(archive.ArchiveError):
            archive.normalize_member_name("skills\\evil")

    def test_vendored_vue_is_a_required_package_member(self):
        self.assertIn(
            check_package_data.VUE_MEMBER,
            check_package_data.expected_webui_members(),
        )

    def test_package_data_supports_build_once_dist_dir_inspection(self):
        import contextlib
        import io
        import tarfile
        import tempfile
        import zipfile

        members = {
            name: (_VENDORED_VUE if name == check_package_data.VUE_MEMBER else b"asset")
            for name in check_package_data.expected_webui_members()
        }
        for name in (check_package_data.MARKDOWN_MEMBER, check_package_data.MARKDOWN_NOTICES,
                     check_package_data.LUCIDE_NOTICES):
            members[name] = (ROOT / name).read_bytes()
        members.update({
            f"skillsmgr/completions/{name}": (ROOT / "skillsmgr" / "completions" / name).read_bytes()
            for name in ("skills-mgr.bash", "_skills-mgr")
        })
        # A valid artifact also ships the packaged example (audit A8).
        members.update(
            {name: (ROOT / name).read_bytes() for name in check_package_data.expected_example_members()}
        )
        with tempfile.TemporaryDirectory() as directory:
            dist_dir = Path(directory) / "dist"
            dist_dir.mkdir()
            wheel, sdist, sdist_root = _fixture_artifacts(dist_dir)
            wheel_members = {
                **members,
                f"{_FIXTURE_ARTIFACT_STEM}.dist-info/METADATA": _FIXTURE_METADATA,
                f"{_FIXTURE_ARTIFACT_STEM}.dist-info/licenses/LICENSE": _FIXTURE_LICENSE,
            }
            sdist_members = {**members, "PKG-INFO": _FIXTURE_METADATA, "LICENSE": _FIXTURE_LICENSE}
            with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_STORED) as archive:
                for name, data in sorted(wheel_members.items()):
                    archive.writestr(name, data)
            with tarfile.open(sdist, "w:gz") as archive:
                for name, data in sorted(sdist_members.items()):
                    info = tarfile.TarInfo(sdist_root + name)
                    info.size = len(data)
                    info.mtime = 0
                    archive.addfile(info, io.BytesIO(data))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check_package_data.run_check(dist_dir=dist_dir), 0)
            wheel.unlink()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(check_package_data.run_check(dist_dir=dist_dir), 1)

    def test_dist_dir_install_flag_actually_installs_exact_artifacts(self):
        import contextlib
        import io
        import tarfile
        import tempfile
        import zipfile
        from unittest import mock

        members = {
            name: (_VENDORED_VUE if name == check_package_data.VUE_MEMBER else b"asset")
            for name in check_package_data.expected_webui_members()
        }
        for name in (check_package_data.MARKDOWN_MEMBER, check_package_data.MARKDOWN_NOTICES,
                     check_package_data.LUCIDE_NOTICES):
            members[name] = (ROOT / name).read_bytes()
        members.update({
            f"skillsmgr/completions/{name}": (ROOT / "skillsmgr" / "completions" / name).read_bytes()
            for name in ("skills-mgr.bash", "_skills-mgr")
        })
        # A valid artifact also ships the packaged example (audit A8).
        members.update(
            {name: (ROOT / name).read_bytes() for name in check_package_data.expected_example_members()}
        )
        with tempfile.TemporaryDirectory() as directory:
            dist_dir = Path(directory) / "dist"
            dist_dir.mkdir()
            wheel, sdist, sdist_root = _fixture_artifacts(dist_dir)
            wheel_members = {
                **members,
                f"{_FIXTURE_ARTIFACT_STEM}.dist-info/METADATA": _FIXTURE_METADATA,
                f"{_FIXTURE_ARTIFACT_STEM}.dist-info/licenses/LICENSE": _FIXTURE_LICENSE,
            }
            sdist_members = {**members, "PKG-INFO": _FIXTURE_METADATA, "LICENSE": _FIXTURE_LICENSE}
            with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_STORED) as archive:
                for name, data in sorted(wheel_members.items()):
                    archive.writestr(name, data)
            with tarfile.open(sdist, "w:gz") as archive:
                for name, data in sorted(sdist_members.items()):
                    info = tarfile.TarInfo(sdist_root + name)
                    info.size = len(data)
                    info.mtime = 0
                    archive.addfile(info, io.BytesIO(data))
            installed: list[str] = []
            with mock.patch.object(
                check_package_data, "clean_install", side_effect=lambda artifact, root, **kw: installed.append(artifact.name)
            ), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check_package_data.run_check(dist_dir=dist_dir, install=True), 0)
            self.assertEqual(installed, [wheel.name, sdist.name])


class ReleaseWorkflowContractTests(unittest.TestCase):
    def test_release_is_tag_gated_with_protected_environments(self):
        text = _workflow_text("release.yml")
        self.assertIn('"v*"', text)
        self.assertIn("environment: release", text)
        self.assertIn("environment: testpypi", text)

    def test_release_uses_trusted_publishing_without_long_lived_tokens(self):
        text = _workflow_text("release.yml")
        self.assertIn("id-token: write", text)
        self.assertIn("pypa/gh-action-pypi-publish@", text)
        self.assertNotIn("TWINE_PASSWORD", text)
        self.assertNotIn("PYPI_API_TOKEN", text)

    def test_release_validates_tag_before_build_and_publish(self):
        text = _workflow_text("release.yml")
        self.assertIn("Verify release tag matches package version", text)
        self.assertIn('tag != "v" + version', text)
        self.assertLess(text.index("Verify release tag matches package version"), text.index("publish-testpypi:"))

    def test_release_builds_once_tests_exact_artifacts_and_attests(self):
        text = _workflow_text("release.yml")
        self.assertIn("python3 -m build --no-isolation --wheel --sdist --outdir dist", text)
        verify = text.split("\n  verify:\n", 1)[1].split("\n  attest:\n", 1)[0]
        self.assertIn("check_package_data.py --dist-dir dist --install --require-build", verify)
        self.assertIn("tools/verify_ai.py --artifact dist/*.whl", verify)
        self.assertIn("attest-build-provenance", text)
        self.assertIn("test.pypi.org/legacy", text)

    def test_release_writes_attests_and_attaches_an_sbom_outside_dist(self):
        text = _workflow_text("release.yml")
        build = text.split("\n  build:\n", 1)[1].split("\n  verify:\n", 1)[0]
        self.assertLess(build.index("check_package_data.py --dist-dir dist"),
                        build.index("tools/sbom.py --dist-dir dist --out sbom/"))
        attest = text.split("\n  attest:\n", 1)[1].split("\n  publish-testpypi:\n", 1)[0]
        self.assertIn("actions/attest-sbom@", attest)
        self.assertIn("sbom-path: sbom/skill-control-plane.cdx.json", attest)
        release = text.split("\n  github-release:\n", 1)[1]
        self.assertIn("sbom/skill-control-plane.cdx.json", release)
        # gh-action-pypi-publish uploads every file in dist/.
        self.assertNotRegex(text, r"--out dist/")

    def test_release_verifies_exact_upgrade_on_each_platform_before_attesting(self):
        text = _workflow_text("release.yml")
        verify = text.split("\n  verify:\n", 1)[1].split("\n  attest:\n", 1)[0]
        for runner in ("ubuntu-24.04", "ubuntu-24.04-arm", "macos-15-intel",
                       "macos-15", "windows-2025", "windows-11-arm"):
            self.assertIn(runner, verify)
        self.assertIn("needs: gather", verify)
        self.assertIn("runs-on: ${{ matrix.os }}", verify)
        self.assertIn("python -m tools.verify_upgrade --dist-dir dist", verify)
        self.assertNotIn("continue-on-error", verify)
        attest = text.split("\n  attest:\n", 1)[1].split("\n  publish-testpypi:\n", 1)[0]
        self.assertIn("needs: verify", attest)

    def test_manual_release_rehearsal_cannot_attest_or_publish(self):
        text = _workflow_text("release.yml")
        self.assertIn("\n  workflow_dispatch:", text)
        attest = text.split("\n  attest:\n", 1)[1].split("\n  publish-testpypi:\n", 1)[0]
        self.assertIn("if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')", attest)
        testpypi = text.split("\n  publish-testpypi:\n", 1)[1].split("\n  publish-pypi:\n", 1)[0]
        self.assertIn("needs: attest", testpypi)

    def test_release_creates_github_release_and_verifies_post_publish(self):
        text = _workflow_text("release.yml")
        self.assertIn("action-gh-release@", text)
        self.assertIn("tools/verify_published.py --dist-dir dist", text)
        self.assertIn("needs: postpublish-verify", text)
        self.assertNotIn("pip install skills-manager", text)

    def test_release_declares_least_privilege_permissions(self):
        text = _workflow_text("release.yml")
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\s*$")
        self.assertIn("contents: write", text)
        github_release = text.split("\n  github-release:", 1)[1]
        self.assertNotIn("id-token: write", github_release.split("\n  ", 1)[0])


class ReleaseClaimContractTests(unittest.TestCase):
    def test_pypi_claims_confirm_publication_and_install_paths(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("The `skill-control-plane` distribution is available on PyPI", readme)
        self.assertIn("pip install skill-control-plane", readme)
        self.assertIn("pipx install skill-control-plane", readme)
        self.assertIn("Python import package remains `skillsmgr`", readme)
        self.assertNotIn("not on PyPI yet", readme)
        self.assertNotIn("future release", readme)

    def test_pypi_badge_links_to_published_project(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("img.shields.io/pypi/v/skill-control-plane.svg", readme)
        self.assertIn("https://pypi.org/project/skill-control-plane/", readme)

    def test_distribution_metadata_matches_the_published_identity(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        project_name, project_version = _project_identity(pyproject)
        self.assertEqual(project_name, "skill-control-plane")
        self.assertEqual(project_version, __version__)
        project_table = pyproject.split("[project]", 1)[1].split("\n[", 1)[0]
        self.assertIn('license = "MIT"', project_table)
        self.assertIn('license-files = ["LICENSE"]', project_table)
        self.assertNotRegex(project_table, r'(?m)^\s*"License ::')
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8"))
        self.assertIn("skills-mgr =", pyproject)
        self.assertIn('include = ["skillsmgr*"]', pyproject)
        self.assertIn('authors = [{ name = "Sneck contributors" }]', pyproject)
        self.assertNotIn('name = "skills-manager"', pyproject.split("[project.urls]", 1)[0])

    def test_historical_and_internal_skills_manager_names_are_not_mass_replaced(self):
        # The Sneck rename changed the public names only. The
        # pre-rename library folder, the backup format id, the index filename and
        # the threat-model document keep their names, so existing data, backups
        # and links keep working.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("udayvarmora07/jackfield", readme)
        self.assertIn("~/.local/share/skills-manager", readme)
        self.assertIn("skills-manager-threat-model.md", readme)
        self.assertEqual("skills-mgr", archive.new_manifest([], full=False)["app"])
        self.assertEqual("skills-manager.db", path_safety.DB_FILENAME)
        self.assertEqual("skills-manager", paths.LEGACY_MANAGER_DIR)


if __name__ == "__main__":
    unittest.main()
