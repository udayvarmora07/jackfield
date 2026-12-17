#!/usr/bin/env python3
"""Write a CycloneDX SBOM for the exact release artifacts.

The package has no runtime dependencies, so its software bill of materials is
the third-party code and fonts it bundles: the vendored Vue and markdown-it
browser bundles (with the libraries markdown-it's bundle contains), the Lucide
icon shapes copied into the web UI and the IBM Plex font files. A generic scanner reads package manifests and finds none of
them, so this script records the bytes as they ship in the wheel, checks that
the sdist ships the same bytes, and refuses to describe a Vue or markdown-it
bundle that differs from the reviewed upstream artifact (SEC-9).

Usage: python3 tools/sbom.py --dist-dir dist --out sbom/NAME.cdx.json

Stdlib only. The output is deterministic for the same artifacts; set
SOURCE_DATE_EPOCH to add a metadata timestamp.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
import uuid
import zipfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import check_package_data  # noqa: E402  (repository-root module)

PROJECT = "skill-control-plane"
SPEC_VERSION = "1.6"
VENDOR = "skillsmgr/webui/static/vendor/"
FONTS = "skillsmgr/webui/static/fonts/"
MEMBER_LIMIT = 16 * 1024 * 1024
_NOTICE_RE = re.compile(r"^([A-Za-z0-9._-]+) (\d+\.\d+\.\d+) \(([A-Za-z0-9.-]+)\)$")
_VUE_HEADER_RE = re.compile(rb"\* vue v(\d+\.\d+\.\d+)\n")
_SERIAL_NAMESPACE = uuid.UUID("6f1c9a52-6a0f-4f53-9d43-2d1f3b0c7e11")


class SbomError(ValueError):
    """The artifacts cannot be described faithfully."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifacts(dist_dir: Path) -> tuple[Path, Path, str]:
    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise SbomError(f"{dist_dir}: expected exactly one wheel and one sdist, "
                        f"found {len(wheels)} and {len(sdists)}")
    wheel, sdist = wheels[0], sdists[0]
    stem = sdist.name[: -len(".tar.gz")]
    name, _, version = stem.rpartition("-")
    if name != PROJECT.replace("-", "_") or not version:
        raise SbomError(f"{sdist.name}: not a {PROJECT} sdist")
    if not wheel.name.startswith(f"{name}-{version}-"):
        raise SbomError(f"{wheel.name}: version does not match {sdist.name}")
    return wheel, sdist, version


def _bundled(path: str) -> bool:
    return path.startswith((VENDOR, FONTS)) and not path.endswith("/")


def _wheel_members(wheel: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with zipfile.ZipFile(wheel) as archive:
        for info in archive.infolist():
            if _bundled(info.filename):
                if info.file_size > MEMBER_LIMIT:
                    raise SbomError(f"{info.filename}: larger than {MEMBER_LIMIT} bytes")
                found[info.filename] = archive.read(info)
    return found


def _sdist_members(sdist: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with tarfile.open(sdist, "r:gz") as archive:
        for member in archive.getmembers():
            parts = PurePosixPath(member.name).parts
            path = "/".join(parts[1:])
            if not member.isfile() or not _bundled(path):
                continue
            if member.size > MEMBER_LIMIT:
                raise SbomError(f"{member.name}: larger than {MEMBER_LIMIT} bytes")
            handle = archive.extractfile(member)
            if handle is None:
                raise SbomError(f"{member.name}: unreadable")
            found[path] = handle.read()
    return found


def _hash(data: bytes) -> list[dict[str, str]]:
    return [{"alg": "SHA-256", "content": _sha256(data)}]


def _license(spdx_id: str) -> list[dict[str, dict[str, str]]]:
    return [{"license": {"id": spdx_id}}]


def _vue(members: dict[str, bytes]) -> dict:
    data = members.get(check_package_data.VUE_MEMBER)
    if data is None:
        raise SbomError(f"wheel is missing {check_package_data.VUE_MEMBER}")
    if _sha256(data) != check_package_data.VUE_SHA256:
        raise SbomError("vendored Vue differs from the reviewed upstream artifact")
    header = _VUE_HEADER_RE.search(data[:200])
    version = check_package_data.VUE_VERSION
    if header is None or header.group(1).decode() != version:
        raise SbomError(f"vendored Vue header does not name version {version}")
    return {
        "type": "library",
        "bom-ref": f"pkg:npm/vue@{version}",
        "name": "vue",
        "version": version,
        "purl": f"pkg:npm/vue@{version}",
        "licenses": _license("MIT"),
        "hashes": _hash(data),
        "externalReferences": [
            {"type": "distribution", "url": check_package_data.VUE_UPSTREAM_URL},
        ],
        "properties": [{"name": "jackfield:path", "value": check_package_data.VUE_MEMBER}],
    }


def _markdown_it(members: dict[str, bytes]) -> dict:
    data = members.get(check_package_data.MARKDOWN_MEMBER)
    notices = members.get(check_package_data.MARKDOWN_NOTICES)
    if data is None or notices is None:
        raise SbomError("wheel is missing the markdown-it bundle or its notices")
    if _sha256(data) != check_package_data.MARKDOWN_SHA256:
        raise SbomError("vendored markdown-it differs from the reviewed upstream artifact")
    libraries = []
    for line in notices.decode("utf-8").splitlines():
        match = _NOTICE_RE.match(line.strip())
        if match:
            libraries.append(match.groups())
    if not libraries or libraries[0][0] != "markdown-it":
        raise SbomError("markdown-it notices do not start with the markdown-it entry")
    (_, version, spdx_id), contained = libraries[0], libraries[1:]
    return {
        "type": "library",
        "bom-ref": f"pkg:npm/markdown-it@{version}",
        "name": "markdown-it",
        "version": version,
        "purl": f"pkg:npm/markdown-it@{version}",
        "licenses": _license(spdx_id),
        "hashes": _hash(data),
        "properties": [{"name": "jackfield:path", "value": check_package_data.MARKDOWN_MEMBER}],
        "components": [
            {
                "type": "library",
                "bom-ref": f"pkg:npm/{name}@{lib_version}",
                "name": name,
                "version": lib_version,
                "purl": f"pkg:npm/{name}@{lib_version}",
                "licenses": _license(lib_spdx),
            }
            for name, lib_version, lib_spdx in contained
        ],
    }


def _lucide(members: dict[str, bytes]) -> dict:
    """The icons are copied into the scripts and styles, so only their notice is a file of its own."""
    notice = members.get(check_package_data.LUCIDE_NOTICES, b"")
    # Lucide is ISC; the shapes it took from Feather stay MIT.
    if b"ISC License" not in notice or b"The MIT License (MIT)" not in notice:
        raise SbomError("wheel ships Lucide icons without their licence notice")
    version = check_package_data.LUCIDE_VERSION
    return {
        "type": "library",
        "bom-ref": f"pkg:npm/lucide-static@{version}",
        "name": "lucide-static",
        "version": version,
        "purl": f"pkg:npm/lucide-static@{version}",
        "licenses": _license("ISC") + _license("MIT"),
        "properties": [{"name": "jackfield:path", "value": check_package_data.LUCIDE_NOTICES}],
    }


def _fonts(members: dict[str, bytes]) -> list[dict]:
    fonts = sorted(path for path in members if path.endswith(".woff2"))
    if not fonts:
        raise SbomError("wheel ships no bundled fonts")
    if FONTS + "OFL-IBM-Plex.txt" not in members:
        raise SbomError("wheel ships fonts without the IBM Plex licence")
    return [
        {
            "type": "file",
            "bom-ref": f"file:{path}",
            "group": "IBM Plex",
            "name": PurePosixPath(path).name,
            "supplier": {"name": "IBM Corp."},
            "licenses": _license("OFL-1.1"),
            "hashes": _hash(members[path]),
            "properties": [{"name": "jackfield:path", "value": path}],
        }
        for path in fonts
    ]


def build_sbom(dist_dir: Path, *, source_date_epoch: str | None = None) -> dict:
    wheel, sdist, version = _artifacts(dist_dir)
    members = _wheel_members(wheel)
    sdist_members = _sdist_members(sdist)
    if members != sdist_members:
        differing = sorted(set(members) ^ set(sdist_members)) or sorted(
            path for path in members if members[path] != sdist_members[path])
        raise SbomError(f"wheel and sdist bundle different bytes: {', '.join(differing[:5])}")
    known = {check_package_data.VUE_MEMBER, check_package_data.MARKDOWN_MEMBER,
             check_package_data.MARKDOWN_NOTICES, check_package_data.LUCIDE_NOTICES}
    unknown = sorted(path for path in members
                     if path.startswith(VENDOR) and path not in known)
    if unknown:
        raise SbomError(f"unrecognised vendored files need an SBOM entry: {', '.join(unknown)}")
    wheel_bytes, sdist_bytes = wheel.read_bytes(), sdist.read_bytes()
    components = [_vue(members), _markdown_it(members), _lucide(members), *_fonts(members)]
    package_ref = f"pkg:pypi/{PROJECT}@{version}"
    serial = uuid.uuid5(_SERIAL_NAMESPACE, _sha256(wheel_bytes) + _sha256(sdist_bytes))
    metadata: dict = {
        "tools": {"components": [{"type": "application", "name": "jackfield tools/sbom.py"}]},
        "component": {
            "type": "application",
            "bom-ref": package_ref,
            "name": PROJECT,
            "version": version,
            "purl": package_ref,
            "licenses": _license("MIT"),
            "externalReferences": [
                {
                    "type": "distribution",
                    "url": f"https://pypi.org/project/{PROJECT}/{version}/",
                    "comment": artifact.name,
                    "hashes": _hash(data),
                }
                for artifact, data in ((wheel, wheel_bytes), (sdist, sdist_bytes))
            ],
        },
    }
    if source_date_epoch:
        stamp = datetime.datetime.fromtimestamp(int(source_date_epoch), datetime.timezone.utc)
        metadata["timestamp"] = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SPEC_VERSION,
        "serialNumber": serial.urn,
        "version": 1,
        "metadata": metadata,
        "components": components,
        "dependencies": [
            {"ref": package_ref, "dependsOn": [c["bom-ref"] for c in components]},
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        sbom = build_sbom(args.dist_dir, source_date_epoch=os.environ.get("SOURCE_DATE_EPOCH"))
    except (ValueError, OSError, zipfile.BadZipFile, tarfile.TarError) as exc:
        print(f"sbom: {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"sbom: wrote {args.out} ({len(sbom['components'])} components)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
