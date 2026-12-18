"""CSP, upload staging, release workflow, build toolchain pins and vendored bundle integrity."""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import tempfile
import threading
import tomllib
import unittest
import zipfile
from pathlib import Path

import check_package_data


ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
_VENDORED_VUE = (ROOT / check_package_data.VUE_MEMBER).read_bytes()


def _workflow_text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _job_blocks(text: str) -> dict[str, str]:
    """Split a workflow into ``job id -> job body`` blocks."""

    starts = [(match.group(1), match.start()) for match in re.finditer(r"(?m)^  ([A-Za-z0-9_-]+):\s*$", text)]
    blocks: dict[str, str] = {}
    for index, (name, start) in enumerate(starts):
        end = starts[index + 1][1] if index + 1 < len(starts) else len(text)
        blocks[name] = text[start:end]
    return blocks


class BatchFiveCase(unittest.TestCase):
    """Base: fresh HOME + data root per test, no environment leakage."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self._old = {key: os.environ.get(key) for key in ("HOME", "SKILLS_MANAGER_DATA")}
        os.environ["HOME"] = str(self.home)
        os.environ["SKILLS_MANAGER_DATA"] = str(self.base / "data")
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, old in self._old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    @classmethod
    def _serve(cls, store):
        from skillsmgr import webapp

        server = webapp.WebAppServer(store, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def _store(self):
        from skillsmgr.store import Store

        store = Store()
        store.init_db()
        store.create("demo", "A demo skill for HTTP tests.")
        return store

    def _live_server(self):
        server, thread = self._serve(self._store())
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def _request(self, port, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        payload = response.read()
        response_headers = {key.lower(): value for key, value in response.getheaders()}
        conn.close()
        return response.status, payload, response_headers


SKILL_DOCUMENT = b"---\nname: staged-skill\ndescription: A staged upload skill.\n---\nbody\n"


class ContentSecurityPolicyTests(BatchFiveCase):
    def test_every_routed_response_carries_the_form_action_denial(self):
        server = self._live_server()
        for method, path in (("GET", "/"), ("GET", "/api/skills"), ("GET", "/api/nope"), ("OPTIONS", "/api/skills")):
            with self.subTest(method=method, path=path):
                _, _, headers = self._request(server.port, method, path)
                self.assertIn("form-action 'none'", headers.get("content-security-policy", ""))

    def test_script_src_allows_eval_for_the_in_dom_template_but_never_inline(self):
        # The vendored Vue build compiles the in-DOM template with ``Function``.
        server = self._live_server()
        _, _, headers = self._request(server.port, "GET", "/")
        csp = headers["content-security-policy"]
        script_src = next(part.strip() for part in csp.split(";") if part.strip().startswith("script-src"))
        self.assertIn("'unsafe-eval'", script_src)
        self.assertNotIn("'unsafe-inline'", script_src)


class UploadStagingTests(BatchFiveCase):
    @staticmethod
    def _multipart(parts, boundary="batch5boundary"):
        body = b""
        for name, content in parts:
            body += (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="files"; filename="{name}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8") + content + b"\r\n"
        body += f"--{boundary}--\r\n".encode("utf-8")
        return body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}

    def _upload(self, parts):
        server = self._live_server()
        body, headers = self._multipart(parts)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            status, payload, _ = self._request(server.port, "PUT", "/api/import", body, headers)
        return status, payload, stderr.getvalue()

    def test_a_directory_named_like_an_uploaded_file_is_a_clean_400(self):
        status, payload, stderr = self._upload(
            [("a/b/SKILL.md", SKILL_DOCUMENT), ("a", b"collision")]
        )
        self.assertEqual(status, 400)
        message = json.loads(payload)["error"]
        self.assertIn("share the name", message)
        self.assertIn("'a'", message)
        self.assertNotIn("IsADirectory", message)
        self.assertNotIn("webui internal error", stderr)

    def test_a_file_named_like_an_uploaded_directory_is_a_clean_400(self):
        status, payload, stderr = self._upload(
            [("a", b"collision"), ("a/b/SKILL.md", SKILL_DOCUMENT)]
        )
        self.assertEqual(status, 400)
        message = json.loads(payload)["error"]
        self.assertIn("share the name", message)
        self.assertIn("'a'", message)
        self.assertNotIn("NotADirectory", message)
        self.assertNotIn("webui internal error", stderr)

    def test_a_nul_byte_filename_reports_an_actionable_error(self):
        status, payload, stderr = self._upload(
            [("bad\x00name/SKILL.md", SKILL_DOCUMENT), ("good/SKILL.md", SKILL_DOCUMENT)]
        )
        self.assertEqual(status, 400)
        message = json.loads(payload)["error"]
        self.assertIn("NUL", message)
        self.assertNotEqual(message, "embedded null byte")
        self.assertNotIn("webui internal error", stderr)


class ReleaseWorkflowSplitTests(unittest.TestCase):
    def test_no_write_capable_job_executes_a_distribution_fetched_from_an_index(self):
        jobs = _job_blocks(_workflow_text("release.yml"))
        writers = [name for name, body in jobs.items() if "contents: write" in body]
        self.assertTrue(writers, "the release workflow must still have a contents: write job")
        for name in writers:
            with self.subTest(job=name):
                body = jobs[name]
                self.assertNotIn("skill-control-plane==", body)
                for line in body.splitlines():
                    if "pip install" in line:
                        self.assertIn(
                            "--no-index",
                            line,
                            f"{name}: a write-capable job may only install local artifacts",
                        )

    def test_post_publish_pypi_verification_runs_without_a_write_token(self):
        jobs = _job_blocks(_workflow_text("release.yml"))
        holders = [name for name, body in jobs.items() if "tools/verify_published.py" in body]
        self.assertEqual(holders, ["postpublish-verify"])
        body = jobs["postpublish-verify"]
        self.assertIn("contents: read", body)
        self.assertNotIn("contents: write", body)
        self.assertNotIn("id-token: write", body)
        self.assertNotIn("pip install", body)
        self.assertIn("needs: publish-pypi", body)
        self.assertIn("needs: postpublish-verify", jobs["github-release"])
        self.assertIn("sha256sum --strict -c", jobs["github-release"])
        self.assertNotIn("pip install", jobs["github-release"])
        self.assertNotIn("skill-control-plane==", jobs["github-release"])


def _build_requires() -> list[str]:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["build-system"]["requires"]


def _lock_requirements(text: str) -> list[tuple[str, list[str]]]:
    requirements: list[tuple[str, list[str]]] = []
    for line in text.replace("\\\n", " ").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        hashes = [field.split("=", 1)[1] for field in fields[1:] if field.startswith("--hash=")]
        requirements.append((fields[0], hashes))
    return requirements


class BuildToolchainPinTests(unittest.TestCase):
    def test_the_build_backend_is_pinned_to_an_exact_version(self):
        specs = _build_requires()
        self.assertTrue(specs, "[build-system] requires is empty")
        for requirement in specs:
            with self.subTest(requirement=requirement):
                self.assertRegex(requirement, r"^[A-Za-z0-9_.-]+==\d[\w.]*$")

    def test_the_build_toolchain_lock_pins_versions_and_hashes(self):
        lock = ROOT / "requirements-build.txt"
        self.assertTrue(lock.is_file(), "the build toolchain lock file must exist")
        text = lock.read_text(encoding="utf-8")
        requirements = _lock_requirements(text)
        self.assertTrue(requirements)
        names = set()
        for spec, hashes in requirements:
            self.assertRegex(spec, r"^[A-Za-z0-9_.-]+==\d[\w.]*$")
            self.assertTrue(hashes, f"{spec} has no hash")
            for digest in hashes:
                self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")
            names.add(spec.split("==", 1)[0].lower())
        self.assertIn("setuptools", names)
        self.assertIn("build", names)

        for backend in _build_requires():
            self.assertIn(backend, text, "the lock must pin the same backend as pyproject.toml")

    def test_the_workflows_install_and_use_the_lock(self):
        for name in ("ci.yml", "release.yml"):
            text = _workflow_text(name)
            with self.subTest(workflow=name):
                self.assertIn("--require-hashes -r requirements-build.txt", text)
                self.assertIn("--no-isolation", text)
                self.assertIn("python3 -m build --no-isolation --wheel --sdist --outdir dist", text)


class VendoredBundleIntegrityTests(unittest.TestCase):
    def test_the_shipped_bundle_matches_the_recorded_upstream_artifact(self):
        payload = (ROOT / check_package_data.VUE_MEMBER).read_bytes()
        self.assertEqual(hashlib.sha256(payload).hexdigest(), check_package_data.VUE_SHA256)
        self.assertEqual(len(payload), check_package_data.VUE_SIZE)
        self.assertIn(check_package_data.VUE_VERSION, check_package_data.VUE_UPSTREAM_URL)
        check_package_data.verify_vendored_bundle(ROOT)

    def test_a_tampered_archive_member_is_rejected(self):
        members = {
            name: (b"/* compromised bundle */" if name == check_package_data.VUE_MEMBER else b"asset")
            for name in check_package_data.expected_webui_members()
        }
        members.update({
            f"skillsmgr/completions/{name}": (ROOT / "skillsmgr" / "completions" / name).read_bytes()
            for name in ("skills-mgr.bash", "_skills-mgr")
        })
        with tempfile.TemporaryDirectory() as directory:
            wheel = Path(directory) / "skill_control_plane-1.0.1-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_STORED) as archive:
                for name, data in sorted(members.items()):
                    archive.writestr(name, data)
            with self.assertRaises(AssertionError) as ctx:
                check_package_data.inspect_archive(wheel)
            self.assertIn("sha256", str(ctx.exception))

    def test_the_packaging_gate_fails_when_the_source_bundle_is_tampered(self):
        # The gate must check the source tree too, because it reports
        # UNAVAILABLE (no optional build tooling) in the default local run.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / check_package_data.VUE_MEMBER).parent.mkdir(parents=True)
            (root / check_package_data.VUE_MEMBER).write_bytes(b"/* compromised bundle */")
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                status = check_package_data.run_check(project_root=root)
            self.assertEqual(status, 1)
            self.assertIn("sha256", stderr.getvalue())

    def test_gitattributes_keeps_the_bundle_byte_stable(self):
        lines = [
            line.strip()
            for line in (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn(f"{check_package_data.VUE_MEMBER} -text", lines)


class SdistMemberVisibilityTests(unittest.TestCase):
    @staticmethod
    def _sdist(root: Path, members: dict[str, bytes]) -> Path:
        import tarfile

        path = root / "skill_control_plane-1.0.1.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            for name, data in sorted(members.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                archive.addfile(info, io.BytesIO(data))
        return path

    def test_a_non_package_sdist_member_is_no_longer_invisible(self):
        members = {
            name: (_VENDORED_VUE if name == check_package_data.VUE_MEMBER else b"asset")
            for name in check_package_data.expected_webui_members()
        }
        members.update({
            f"skillsmgr/completions/{name}": (ROOT / "skillsmgr" / "completions" / name).read_bytes()
            for name in ("skills-mgr.bash", "_skills-mgr")
        })
        members["skill_control_plane-1.0.1/tests/test_store.py"] = b"# test"
        with tempfile.TemporaryDirectory() as directory:
            sdist = self._sdist(Path(directory), members)
            kind, files = check_package_data.read_archive_files(sdist)
            self.assertEqual(kind, "sdist")
            self.assertIn("tests/test_store.py", files)
            with self.assertRaises(AssertionError) as ctx:
                check_package_data.inspect_archive(sdist)
            self.assertIn("tests/test_store.py", str(ctx.exception))

    def test_the_sdist_is_configured_not_to_ship_the_test_suite(self):
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        directives = [
            line.strip()
            for line in manifest.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("prune tests", directives)


if __name__ == "__main__":
    unittest.main()
