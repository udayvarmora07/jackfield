"""Hermetic tests for tools/sbom.py, the release CycloneDX generator.

Stdlib unittest only. Fixtures are tiny wheel/sdist archives that carry the
real vendored bytes, because the generator refuses any other Vue or
markdown-it bundle.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock
import zipfile

import check_package_data
from tools import sbom

ROOT = Path(__file__).resolve().parent.parent
_STEM = "sneck-9.8.7"
_FONT = sbom.FONTS + "IBMPlexSans-400-latin.woff2"
_OFL = sbom.FONTS + "OFL-IBM-Plex.txt"


def _bundled_files() -> dict[str, bytes]:
    return {
        path: (ROOT / path).read_bytes()
        for path in (check_package_data.VUE_MEMBER, check_package_data.MARKDOWN_MEMBER,
                     check_package_data.MARKDOWN_NOTICES, check_package_data.LUCIDE_NOTICES, _FONT, _OFL)
    }


def _write_dist(dist: Path, wheel_files: dict[str, bytes],
                sdist_files: dict[str, bytes] | None = None) -> None:
    dist.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dist / f"{_STEM}-py3-none-any.whl", "w") as wheel:
        wheel.writestr("sneck/__init__.py", "")
        for path, data in wheel_files.items():
            wheel.writestr(path, data)
    with tarfile.open(dist / f"{_STEM}.tar.gz", "w:gz") as sdist:
        for path, data in (wheel_files if sdist_files is None else sdist_files).items():
            info = tarfile.TarInfo(f"{_STEM}/{path}")
            info.size = len(data)
            sdist.addfile(info, io.BytesIO(data))


class ReleaseSbomTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dist = Path(self._tmp.name) / "dist"

    def tearDown(self):
        self._tmp.cleanup()

    def test_lists_the_bundled_libraries_and_fonts_with_their_shipped_hashes(self):
        files = _bundled_files()
        _write_dist(self.dist, files)
        bom = sbom.build_sbom(self.dist)
        self.assertEqual(bom["bomFormat"], "CycloneDX")
        self.assertEqual(bom["specVersion"], "1.6")
        package = bom["metadata"]["component"]
        self.assertEqual(package["purl"], "pkg:pypi/sneck@9.8.7")
        comments = [ref["comment"] for ref in package["externalReferences"]]
        self.assertEqual(comments, [f"{_STEM}-py3-none-any.whl", f"{_STEM}.tar.gz"])
        by_ref = {c["bom-ref"]: c for c in bom["components"]}
        vue = by_ref[f"pkg:npm/vue@{check_package_data.VUE_VERSION}"]
        self.assertEqual(vue["hashes"][0]["content"], check_package_data.VUE_SHA256)
        markdown = by_ref["pkg:npm/markdown-it@15.0.3"]
        self.assertEqual(markdown["hashes"][0]["content"], check_package_data.MARKDOWN_SHA256)
        contained = {c["name"] for c in markdown["components"]}
        self.assertEqual(contained, {"entities", "linkify-it", "mdurl", "punycode.js", "uc.micro"})
        font = by_ref[f"file:{_FONT}"]
        self.assertEqual(font["licenses"], [{"license": {"id": "OFL-1.1"}}])
        self.assertEqual(bom["dependencies"][0]["dependsOn"], list(by_ref))
        self.assertNotIn("timestamp", bom["metadata"])

    def test_the_lucide_version_is_the_one_the_web_ui_copied(self):
        source = (ROOT / "sneck/webui/ui-core.js").read_text(encoding="utf-8")
        self.assertIn(f"Lucide {check_package_data.LUCIDE_VERSION} (ISC)", source)

    def test_every_vendored_file_the_package_ships_is_described(self):
        files = _bundled_files()
        shipped = (ROOT / sbom.VENDOR).iterdir()
        files.update({sbom.VENDOR + path.name: path.read_bytes() for path in shipped if path.is_file()})
        _write_dist(self.dist, files)
        bom = sbom.build_sbom(self.dist)  # an undescribed file is refused, which would stop a release
        version = check_package_data.LUCIDE_VERSION
        [lucide] = [c for c in bom["components"] if c["name"] == "lucide-static"]
        self.assertEqual(lucide["bom-ref"], f"pkg:npm/lucide-static@{version}")
        self.assertEqual([row["license"]["id"] for row in lucide["licenses"]], ["ISC", "MIT"])

    def test_refuses_icons_without_their_licence(self):
        files = _bundled_files()
        files[check_package_data.LUCIDE_NOTICES] = b"nothing"
        _write_dist(self.dist, files)
        with self.assertRaisesRegex(sbom.SbomError, "Lucide"):
            sbom.build_sbom(self.dist)

    def test_output_is_deterministic_and_dated_only_from_source_date_epoch(self):
        _write_dist(self.dist, _bundled_files())
        self.assertEqual(sbom.build_sbom(self.dist), sbom.build_sbom(self.dist))
        dated = sbom.build_sbom(self.dist, source_date_epoch="1767225600")
        self.assertEqual(dated["metadata"]["timestamp"], "2026-01-01T00:00:00Z")

    def test_refuses_a_vue_bundle_other_than_the_reviewed_upstream_bytes(self):
        files = _bundled_files()
        files[check_package_data.VUE_MEMBER] += b"\n// tampered\n"
        _write_dist(self.dist, files)
        with self.assertRaisesRegex(sbom.SbomError, "Vue differs"):
            sbom.build_sbom(self.dist)

    def test_refuses_artifacts_that_bundle_different_bytes(self):
        files = _bundled_files()
        sdist_files = dict(files)
        sdist_files[_FONT] = b"not the same font"
        _write_dist(self.dist, files, sdist_files)
        with self.assertRaisesRegex(sbom.SbomError, "different bytes.*IBMPlexSans"):
            sbom.build_sbom(self.dist)

    def test_refuses_a_file_only_one_artifact_ships(self):
        files = _bundled_files()
        sdist_files = {k: v for k, v in files.items() if k != _FONT}
        _write_dist(self.dist, files, sdist_files)
        with self.assertRaisesRegex(sbom.SbomError, "different bytes"):
            sbom.build_sbom(self.dist)

    def test_an_unrecognised_vendored_file_needs_an_entry(self):
        files = _bundled_files()
        files[sbom.VENDOR + "new-lib.min.js"] = b"x"
        _write_dist(self.dist, files)
        with self.assertRaisesRegex(sbom.SbomError, "new-lib.min.js"):
            sbom.build_sbom(self.dist)

    def test_requires_exactly_one_wheel_and_one_sdist(self):
        _write_dist(self.dist, _bundled_files())
        (self.dist / "sneck-9.8.6-py3-none-any.whl").write_bytes(b"")
        with self.assertRaisesRegex(sbom.SbomError, "exactly one wheel"):
            sbom.build_sbom(self.dist)

    def test_cli_writes_nothing_and_exits_1_when_it_cannot_describe_the_artifacts(self):
        out = Path(self._tmp.name) / "sbom" / "out.cdx.json"
        self.dist.mkdir()
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code = sbom.main(["--dist-dir", str(self.dist), "--out", str(out)])
        self.assertEqual(code, 1)
        self.assertIn("exactly one wheel", err.getvalue())
        self.assertFalse(out.exists())

    def test_cli_reports_a_malformed_source_date_epoch_cleanly(self):
        _write_dist(self.dist, _bundled_files())
        out = Path(self._tmp.name) / "out.cdx.json"
        with mock.patch.dict("os.environ", {"SOURCE_DATE_EPOCH": "yesterday"}), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(sbom.main(["--dist-dir", str(self.dist), "--out", str(out)]), 1)
        self.assertIn("sbom:", err.getvalue())
        self.assertFalse(out.exists())

    def test_cli_writes_sorted_json(self):
        _write_dist(self.dist, _bundled_files())
        out = Path(self._tmp.name) / "sbom" / "out.cdx.json"
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(sbom.main(["--dist-dir", str(self.dist), "--out", str(out)]), 0)
        text = out.read_text(encoding="utf-8")
        self.assertEqual(text, json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    unittest.main()
