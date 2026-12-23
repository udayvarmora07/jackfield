"""Hermetic contracts for the native picker wheel release path."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"

MATRIX = (
    ("ubuntu-24.04", "x86_64-unknown-linux-musl", ("manylinux_2_17_x86_64", "musllinux_1_2_x86_64")),
    ("ubuntu-24.04-arm", "aarch64-unknown-linux-musl", ("manylinux_2_17_aarch64", "musllinux_1_2_aarch64")),
    ("macos-15-intel", "x86_64-apple-darwin", ("macosx_10_13_x86_64",)),
    ("macos-15", "aarch64-apple-darwin", ("macosx_11_0_arm64",)),
    ("windows-2025", "x86_64-pc-windows-msvc", ("win_amd64",)),
    ("windows-11-arm", "aarch64-pc-windows-msvc", ("win_arm64",)),
)

# What `vtool -show-build` prints for each kind of version record.
VTOOL_BEFORE_10_14 = """sneck-pick:
Load command 9
      cmd LC_VERSION_MIN_MACOSX
  cmdsize 16
  version {version}
      sdk 15.5
"""
VTOOL_FROM_10_14 = """sneck-pick:
Load command 10
      cmd LC_BUILD_VERSION
  cmdsize 32
 platform MACOS
    minos {version}
      sdk 15.5
   ntools 1
     tool LD
  version 1167.5
"""


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _job(text: str, name: str, next_name: str | None = None) -> str:
    start = text.index(f"\n  {name}:\n")
    if next_name is not None:
        end = text.index(f"\n  {next_name}:\n", start)
        return text[start:end]
    return text[start:]


def _run_blocks(text: str) -> list[str]:
    lines = text.splitlines()
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        match = re.match(r"^(\s*)run:\s*(.*)$", lines[index])
        if match is None:
            index += 1
            continue
        indent = len(match.group(1))
        content = [match.group(2)]
        index += 1
        while index < len(lines):
            nxt = lines[index]
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent:
                break
            content.append(nxt)
            index += 1
        blocks.append("\n".join(content))
    return blocks


class ReleasePlatformContractTests(unittest.TestCase):
    def test_picker_matrix_uses_native_runners_targets_and_tags(self):
        text = _text()
        pick = _job(text, "pick-wheels", "gather")
        self.assertIn("needs: build", pick)
        self.assertIn("fail-fast: false", pick)
        self.assertIn("timeout-minutes:", pick)
        for runner, target, tags in MATRIX:
            with self.subTest(target=target):
                self.assertIn(f"runner: {runner}", pick)
                self.assertIn(f"target: {target}", pick)
                for tag in tags:
                    self.assertIn(tag, pick)
        for target, expected in (("x86_64-apple-darwin", "10.13"),
                                 ("aarch64-apple-darwin", "11.0")):
            with self.subTest(target=target):
                match = re.search(
                    rf"target: {re.escape(target)}\n\s+tags: \"[^\"]+\"\n"
                    rf"\s+macosx_deploy: \"([^\"]+)\"", pick)
                self.assertIsNotNone(match, f"missing deployment target for {target}")
                self.assertEqual(match.group(1), expected)
        self.assertNotIn('macosx_deploy: ""', pick)
        self.assertIn("ubuntu-24.04-arm", pick)
        self.assertIn("macos-15-intel", pick)
        self.assertIn("windows-11-arm", pick)
        self.assertIn("Versioned runner labels", text)

    def test_picker_crate_missing_guard_fails_before_cargo_build(self):
        pick = _job(_text(), "pick-wheels", "gather")
        cargo = pick.index("cargo build --release --locked")
        for path in ("native/sneck-pick/Cargo.toml", "native/sneck-pick/Cargo.lock",
                     "native/sneck-pick/data/NOTICE.md", "native/sneck-pick/data/rankb.bin"):
            with self.subTest(path=path):
                self.assertIn(path, pick)
                self.assertLess(pick.index(path), cargo)
        self.assertIn("missing", pick.lower())
        self.assertNotIn("feat/picker-crate", pick)
        self.assertNotIn("feat/picker-rank-b", pick)

    def test_run_blocks_do_not_expand_template_expressions(self):
        blocks = _run_blocks(_text())
        self.assertTrue(blocks)
        for block in blocks:
            with self.subTest(block=block.splitlines()[0][:80]):
                self.assertNotIn("${{", block)

    def test_rust_toolchain_is_pinned_and_the_build_is_locked(self):
        pick = _job(_text(), "pick-wheels", "gather")
        match = re.search(r"uses:\s*dtolnay/rust-toolchain@([0-9a-f]{40})", pick)
        self.assertIsNotNone(match, "dtolnay/rust-toolchain must be pinned to a commit SHA")
        self.assertRegex(pick, r'toolchain:\s*"\d+\.\d+\.\d+"')
        self.assertIn("targets:", pick)
        self.assertIn("TARGET: ${{ matrix.target }}", pick)
        self.assertIn('cargo build --release --locked --target "$TARGET"', pick)

    def test_build_metadata_is_reproducible_and_rustc_is_pinned(self):
        text = _text()
        build = _job(text, "build", "pick-wheels")
        self.assertIn("SOURCE_DATE_EPOCH", build)
        pick = _job(text, "pick-wheels", "gather")
        self.assertIn("--remap-path-prefix=$GITHUB_WORKSPACE=.", pick)
        self.assertIn("SOURCE_DATE_EPOCH", pick)
        self.assertRegex(pick, r"working-directory:\s*native/sneck-pick\n(?:.*\n){0,8}?\s*run:.*rustc --version",
                         "rustc --version must run in native/sneck-pick")
        gather = _job(text, "gather", "verify")
        self.assertIn("^rustc 1\\.100\\.0 ", gather)

    def test_picker_tests_run_on_every_build_machine_before_the_build(self):
        pick = _job(_text(), "pick-wheels", "gather")
        step = pick.split("- name: Test sneck-pick on this machine\n", 1)[1].split("\n      - ", 1)[0]
        self.assertIn('cargo test --release --locked --no-fail-fast --target "$TARGET"', step)
        self.assertIn("CARGO_TARGET_DIR: ${{ runner.temp }}/", step, "tests must not replace the shipped binary")
        self.assertNotIn("if:", step)
        self.assertNotIn("continue-on-error", step)
        self.assertLess(pick.index("cargo test --release"), pick.index("cargo build --release"))

    def test_macos_minos_is_checked_against_the_wheel_tag(self):
        pick = _job(_text(), "pick-wheels", "gather")
        self.assertIn("vtool -show-build", pick)
        self.assertIn("minos", pick)
        self.assertIn('EXPECTED_MINOS: ${{ matrix.macosx_deploy }}', pick)
        self.assertLess(pick.index("vtool -show-build"), pick.index("tools/build_platform_wheels.py"))
        self.assertLess(pick.index("vtool -show-build"), pick.index("codesign --force -s -"))

    def test_windows_checkouts_keep_the_packed_picker_files_unchanged(self):
        names = ("LICENSE", "native/sneck-pick/data/NOTICE.md", "native/sneck-pick/data/rankb.bin")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".gitattributes").write_bytes((ROOT / ".gitattributes").read_bytes())
            for name in names:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(b"first line\nsecond line\n")
            git = ["git", "-C", folder, "-c", "core.autocrlf=true", "-c", "core.eol=crlf", "-c", "core.safecrlf=false"]
            for command in (["init", "-q"], ["add", "."]):
                subprocess.run([*git, *command], check=True, capture_output=True, timeout=30)
            for name in names:
                (root / name).unlink()
            subprocess.run([*git, "checkout-index", "-f", "-a"], check=True, capture_output=True, timeout=30)
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual((root / name).read_bytes(), b"first line\nsecond line\n")

    @unittest.skipIf(os.name == "nt", "the step runs only on macOS and needs a POSIX shell")
    def test_macos_version_check_reads_both_version_records(self):
        step = _job(_text(), "pick-wheels", "gather").split("- name: Check the macOS binary deployment target\n", 1)[1]
        script = textwrap.dedent(step.split("        run: |\n", 1)[1].split("\n      - name:", 1)[0])
        cases = (
            (VTOOL_BEFORE_10_14.format(version="10.13"), "10.13", 0, "10.13 <= 10.13"),
            (VTOOL_BEFORE_10_14.format(version="10.9"), "10.13", 0, "10.9 <= 10.13"),
            (VTOOL_FROM_10_14.format(version="11.0"), "11.0", 0, "11.0 <= 11.0"),
            (VTOOL_FROM_10_14.format(version="10.15"), "10.13", 1, "10.15 exceeds"),
            ("sneck-pick:\n", "10.13", 1, "could not read"),
        )
        with tempfile.TemporaryDirectory() as folder:
            vtool = Path(folder, "vtool")
            vtool.write_text('#!/bin/sh\nprintf "%s" "$FAKE_VTOOL_OUTPUT"\n', encoding="utf-8")
            vtool.chmod(0o700)
            for output, expected, code, message in cases:
                with self.subTest(message=message):
                    env = {"PATH": f"{folder}{os.pathsep}{os.environ['PATH']}", "TARGET": "x",
                           "EXPECTED_MINOS": expected, "FAKE_VTOOL_OUTPUT": output}
                    done = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=30)
                    self.assertEqual((done.returncode, message in done.stdout + done.stderr), (code, True), done)

    def test_windows_binaries_use_the_static_crt_and_imports_are_checked(self):
        pick = _job(_text(), "pick-wheels", "gather")
        self.assertIn("components: llvm-tools", pick)
        self.assertIn("-C target-feature=+crt-static", pick)
        self.assertIn("RUSTFLAGS", pick)
        self.assertIn("*-pc-windows-msvc", pick)
        self.assertIn("llvm-readobj --coff-imports", pick)
        for dll in ("vcruntime", "msvcp", "api-ms-win-crt"):
            self.assertIn(dll, pick)
        build = pick.index("cargo build --release --locked")
        forge = pick.index("llvm-readobj --coff-imports")
        self.assertLess(build, forge)
        self.assertLess(forge, pick.index("tools/build_platform_wheels.py"))

    def test_each_binary_is_signed_then_run_before_packing(self):
        pick = _job(_text(), "pick-wheels", "gather")
        sign = pick.index("codesign --force -s -")
        version = pick.index('output="$("$binary" --version)"')
        repack = pick.index("tools/build_platform_wheels.py")
        self.assertLess(sign, version)
        self.assertLess(version, repack)
        self.assertIn("sneck-pick", pick)
        self.assertIn("runner.os == 'macOS'", pick)
        self.assertIn("--pure-wheel", pick)
        self.assertIn("--tag", pick)
        self.assertIn("--notice native/sneck-pick/data/NOTICE.md", pick)
        self.assertIn("if-no-files-found: error", pick)

    def test_gather_checks_the_exact_set_before_sbom_attestation_or_upload(self):
        text = _text()
        gather = _job(text, "gather", "verify")
        self.assertIn("needs: [build, pick-wheels]", gather)
        self.assertIn("pattern: pick-*", gather)
        self.assertIn("merge-multiple: true", gather)
        self.assertRegex(gather, r"-ne\s+10|!=?\s*10")
        self.assertLess(gather.index("expected exactly 10 release files"),
                        gather.index("tools/sbom.py --dist-dir dist --out sbom/"))
        self.assertIn("check_package_data.py --dist-dir dist --require-platform-wheels", gather)
        self.assertLess(gather.index("check_package_data.py --dist-dir dist --require-platform-wheels"),
                        gather.index("tools/sbom.py --dist-dir dist --out sbom/"))
        self.assertIn("SOURCE_DATE_EPOCH", gather)
        self.assertIn("pattern: rustc-*", gather)
        self.assertIn("--rustc-version", gather)
        self.assertLess(gather.index("tools/sbom.py --dist-dir dist --out sbom/"),
                        gather.index("name: dist\n"))
        self.assertLess(gather.index("tools/sbom.py --dist-dir dist --out sbom/"),
                        gather.index("name: sbom\n"))
        self.assertIn("rustc --version", _job(text, "pick-wheels", "gather"))

    def test_gather_stages_base_and_platform_wheels_separately_and_hashes_dist(self):
        text = _text()
        build = _job(text, "build", "pick-wheels")
        self.assertIn("outputs:", build)
        self.assertIn("base-artifact-id: ${{ steps.upload-base.outputs.artifact-id }}", build)
        self.assertIn("id: upload-base", build)
        pick = _job(text, "pick-wheels", "gather")
        self.assertIn("artifact-ids: ${{ needs.build.outputs.base-artifact-id }}", pick)
        self.assertNotIn("name: dist-base\n", pick)
        gather = _job(text, "gather", "verify")
        self.assertIn("path: base-dist", gather)
        self.assertIn("path: picked", gather)
        self.assertIn("artifact-ids: ${{ needs.build.outputs.base-artifact-id }}", gather)
        self.assertNotIn("name: dist-base\n", gather)
        self.assertIn("cmp -s", gather)
        self.assertIn("dist.sha256", gather)
        self.assertIn("sha256sum", gather)
        self.assertIn("name: dist-sha256", gather)
        self.assertIn("id: upload-sha256", gather)
        self.assertIn("path: dist.sha256", gather)
        self.assertIn("id: upload-dist", gather)
        self.assertIn("id: upload-sbom", gather)
        for output in ("dist-artifact-id", "sbom-artifact-id", "dist-sha256-artifact-id"):
            self.assertRegex(gather, rf"outputs:\n(?:.*\n)*?\s+{re.escape(output)}:")

    def test_artifact_ids_flow_from_gather_outputs_and_checksum_is_verified(self):
        text = _text()
        chain = (
            ("verify", "attest", "needs.gather.outputs"),
            ("attest", "publish-testpypi", "needs.verify.outputs"),
            ("publish-testpypi", "publish-pypi", "needs.attest.outputs"),
            ("publish-pypi", "github-release", "needs.publish-testpypi.outputs"),
            ("github-release", "postpublish-verify", "needs.postpublish-verify.outputs"),
        )
        for name, next_name, source in chain:
            block = _job(text, name, next_name)
            with self.subTest(job=name):
                self.assertIn("artifact-ids:", block)
                self.assertIn(f"{source}.dist-artifact-id", block)
                self.assertNotIn("name: dist\n", block)
                self.assertNotIn("name: sbom\n", block)
                self.assertNotIn("name: dist-sha256\n", block)
        for name, next_name in (("attest", "publish-testpypi"),
                                ("publish-testpypi", "publish-pypi"),
                                ("publish-pypi", "github-release")):
            block = _job(text, name, next_name)
            with self.subTest(checksum=name):
                self.assertIn("checks/dist.sha256", block)
                self.assertIn("sha256sum --strict -c", block)
                self.assertIn(".dist-sha256-artifact-id", block)
        github = _job(text, "github-release", "postpublish-verify")
        self.assertIn("checks/dist.sha256", github)
        self.assertIn("sha256sum --strict -c", github)
        self.assertLess(github.index("sha256sum --strict -c"),
                        github.index("softprops/action-gh-release"))
        self.assertIn("dist/*.whl", github)
        self.assertIn("dist/*.tar.gz", github)

    def test_build_publishes_only_the_pure_base_artifact(self):
        build = _job(_text(), "build", "pick-wheels")
        self.assertIn("name: dist-base", build)
        self.assertNotIn("name: dist\n", build)
        self.assertIn("check_package_data.py --dist-dir dist", build)
        self.assertIn("cargo", _job(_text(), "pick-wheels", "gather"))

    def test_no_partial_set_can_reach_attestation_or_publication(self):
        text = _text()
        pick = _job(text, "pick-wheels", "gather")
        self.assertIn("uses: actions/upload-artifact@", pick)
        self.assertIn("if-no-files-found: error", pick)
        gather = _job(text, "gather", "verify")
        self.assertIn("uses: actions/upload-artifact@", gather)
        self.assertIn("if-no-files-found: error", gather)
        verify = _job(text, "verify", "attest")
        self.assertIn("needs: gather", verify)
        attest = _job(text, "attest", "publish-testpypi")
        self.assertIn("needs: verify", attest)
        self.assertIn("if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')", attest)
        testpypi = _job(text, "publish-testpypi", "publish-pypi")
        self.assertIn("needs: attest", testpypi)
        pypi = _job(text, "publish-pypi", "github-release")
        self.assertIn("needs: publish-testpypi", pypi)
        postpublish = _job(text, "postpublish-verify")
        self.assertIn("needs: publish-pypi", postpublish)
        self.assertIn("tools/verify_published.py --dist-dir dist", postpublish)
        self.assertNotIn("verify both published", text)
        self.assertIn("verify all published", text)
        self.assertNotIn("runs-on: ubuntu-latest", text)
        self.assertNotIn("runs-on: macos-latest", text)
        self.assertNotIn("runs-on: windows-latest", text)
        for name, next_name in (("pick-wheels", "gather"), ("gather", "verify")):
            with self.subTest(job=name):
                body = _job(text, name, next_name)
                self.assertIn("permissions:\n      contents: read", body)
                self.assertNotIn("id-token: write", body)
                self.assertNotIn("contents: write", body)
                self.assertNotIn("continue-on-error", body)

    def test_verify_keeps_existing_verification_order_and_platform_set(self):
        verify = _job(_text(), "verify", "attest")
        markers = (
            "check_package_data.py --dist-dir dist --install --require-build --require-platform-wheels",
            "tools.verify_upgrade --dist-dir dist",
            "python3 -m unittest discover -s tests",
            "python3 check_docs.py",
            "tools/verify_ai.py --artifact dist/*.whl",
        )
        positions = [verify.index(marker) for marker in markers]
        self.assertEqual(positions, sorted(positions))
        for runner in ("ubuntu-24.04", "ubuntu-24.04-arm", "macos-15-intel",
                       "macos-15", "windows-2025", "windows-11-arm"):
            self.assertIn(runner, verify)

    def test_verify_runs_musllinux_and_manylinux_wheel_containers_by_digest(self):
        verify = _job(_text(), "verify", "attest")
        self.assertIn(
            "alpine:3.21@sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab",
            verify)
        self.assertIn(
            "quay.io/pypa/manylinux2014_x86_64@sha256:"
            "87d00d62fe5a878c2ac82a1b6dd025b930ff665db6204298eff11f5d13cd0c35",
            verify)
        self.assertIn(
            "quay.io/pypa/manylinux2014_aarch64@sha256:"
            "3f24d3bca8d61e80cd0fe38806b5f437115066c743d535629ab5c8fa81c4092c",
            verify)
        self.assertIn("arch: amd64", verify)
        self.assertIn("arch: arm64", verify)
        self.assertIn("linux_arch: x86_64", verify)
        self.assertIn("linux_arch: aarch64", verify)
        for marker in ("docker run", "--platform", "musllinux_1_2", "manylinux_2_17",
                       "sneck-pick --version", "sneck-pick explain", "pdf-tools",
                       "SKILL.md", "claude-code"):
            self.assertIn(marker, verify)
        self.assertNotIn("TODO: verify digest", verify)

    def test_docs_explain_the_shared_static_musl_binary(self):
        docs = (ROOT / "docs" / "17-adoption-and-distribution.md").read_text(encoding="utf-8")
        self.assertIn("static", docs.lower())
        self.assertIn("musl", docs.lower())
        self.assertIn("glibc", docs.lower())
        self.assertIn("Alpine", docs)

    def test_all_actions_in_the_picker_jobs_are_commit_pinned(self):
        text = _text()
        uses = re.compile(r"^\s*(?:-\s+)?uses:\s*([^\s@#]+)@([^\s#]+)", re.M)
        for line in text.splitlines():
            match = uses.match(line)
            if match:
                self.assertRegex(match.group(2), r"^[0-9a-f]{40}$", line)


if __name__ == "__main__":
    unittest.main()
