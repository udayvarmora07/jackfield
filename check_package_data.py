#!/usr/bin/env python3
"""Verify that built distributions contain the complete web UI.

This repository check intentionally has no third-party Python imports.  It uses
``python -m build`` when that optional build tool is available, inspects the
fresh wheel and sdist in a temporary directory, and can optionally install each
artifact into a fresh temporary virtual environment.  Missing build tooling is
reported as ``UNAVAILABLE`` rather than being mistaken for a passing packaging
check.  ``--require-build`` turns that report into a non-zero exit status for
release jobs that require packaging coverage.

Independently of the build tool, the check verifies that the checked-in Vue and
markdown-it bundles match the recorded upstream artifacts. These scripts run
same-origin with access to every local REST endpoint.
"""

from __future__ import annotations

import argparse
import base64
import csv
from email.parser import BytesParser
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from typing import Mapping


ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_platform_wheels as platform_wheels  # noqa: E402

PLATFORM_TAGS = {item.tag: item for item in platform_wheels.PLATFORM_TAGS}
EXPECTED_PLATFORM_WHEEL_TAGS = tuple(item.tag for item in platform_wheels.PLATFORM_TAGS)
WEBUI_ROOT = Path("skillsmgr") / "webui"
VUE_MEMBER = "skillsmgr/webui/static/vendor/vue.global.prod.js"
MARKDOWN_MEMBER = "skillsmgr/webui/static/vendor/markdown-it.umd.min.js"
MARKDOWN_NOTICES = "skillsmgr/webui/static/vendor/markdown-it-LICENSES.txt"
#: Lucide (ISC) icon shapes are copied into the web UI; the licence notice must travel with them.
LUCIDE_VERSION = "1.91.0"
LUCIDE_NOTICES = "skillsmgr/webui/static/vendor/lucide-LICENSE.txt"
MARKDOWN_SHA256 = "391f2aa638e75e6c7859d0a5c5650ef0956722a45998f17e05b83bc655778e1e"
EXAMPLES_ROOT = Path("skillsmgr") / "examples"
COMPLETION_FILES = ("skills-mgr.bash", "_skills-mgr")
PICKER_NOTICE = "native/sneck-pick/data/NOTICE.md"
PICKER_DATA = "native/sneck-pick/data/rankb.bin"
PICKER_DATA_SHA_RE = re.compile(r"`rankb\.bin`\s*\(SHA-256\s*`([0-9a-fA-F]{64})`")

# The probe runs as installed code, with no source checkout on sys.path.
INSTALL_PROBE = """
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import skillsmgr

root = Path(skillsmgr.__file__).parent
assert root.is_relative_to(Path(sys.prefix)), root
assert version('skill-control-plane') == skillsmgr.__version__
vue = root / 'webui/static/vendor/vue.global.prod.js'
skill = root / 'examples/sneck-management/SKILL.md'
assert vue.is_file() and vue.stat().st_size > 0, vue
assert skill.is_file() and skill.read_bytes().startswith(b'---'), skill
completion = root / 'completions'
assert all((completion / name).is_file() and (completion / name).stat().st_size
           for name in ('skills-mgr.bash', '_skills-mgr')), completion
fonts = root / 'webui/static/fonts'
faces = sorted(fonts.glob('*.woff2'))
assert len(faces) >= 8 and all(face.stat().st_size > 1000 for face in faces), faces
assert (fonts / 'OFL-IBM-Plex.txt').is_file(), 'IBM Plex licence is missing'
tokens = (root / 'webui/tokens.css').read_text(encoding='utf-8')
assert all('static/fonts/' + face.name in tokens for face in faces), 'tokens.css must load all vendored faces'
assert tokens.count('unicode-range:') >= len(faces), 'fonts must declare their Unicode ranges'
assert all((root / 'webui' / name).is_file() for name in ('system.css', 'layout.css')), 'Paper styles are missing'
icons = [root / 'webui' / name for name in ('favicon.svg', 'favicon.ico', 'apple-touch-icon.png')]
assert all(icon.is_file() and icon.stat().st_size > 0 for icon in icons), 'a browser or phone icon was not shipped'
html = (root / 'webui/index.html').read_text(encoding='utf-8')
scripts = re.findall(r'<script src="([^"]+)"', html)
assert scripts and all((root / 'webui' / name).is_file() for name in scripts), 'index.html loads a script that was not shipped'
from skillsmgr.compiled_ui import CompiledPage
assert CompiledPage(root / 'webui').index(), 'the compiled web page is missing or does not match its sources'

with tempfile.TemporaryDirectory(dir=Path.cwd()) as data:
    def cli(*args):
        result = subprocess.run(
            [sys.executable, '-I', '-m', 'skillsmgr', '--data-dir', data, *args],
            capture_output=True, timeout=20,
        )
        assert result.returncode == 0, result.stderr.decode('utf-8', 'replace')
        return result.stdout

    created = json.loads(cli('create', 'release-probe', '-d', 'Release fixture',
                             '--body', 'Synthetic recovery marker.', '--json'))
    directory = Path(created['path'])
    assert directory.is_relative_to(Path(data).resolve()), directory
    document = directory / 'SKILL.md'
    companion = directory / 'references' / 'example.txt'
    companion.parent.mkdir()
    companion.write_bytes(b'Packaged recovery fixture.')
    expected = {file: file.read_bytes() for file in (document, companion)}
    cli('remove', 'release-probe', '--trash')
    assert not directory.exists(), directory
    cli('restore', 'release-probe')
    assert all(file.read_bytes() == previous for file, previous in expected.items())
"""

#: SEC-9: the vendored bundle runs same-origin with access to every local REST endpoint and
#: cannot be reviewed by its diff, so the exact upstream artifact is recorded here. Bumping
#: Vue means updating all four values together.
VUE_VERSION = "3.5.13"
VUE_UPSTREAM_URL = "https://unpkg.com/vue@3.5.13/dist/vue.global.prod.js"
VUE_SHA256 = "c459ba7cc8db65c982589fa5d64c7ff478877e8e5b0fd75683207cec6a4e89e8"
VUE_SIZE = 157924


class BuildUnavailable(RuntimeError):
    """The optional package build tool cannot be run in this environment."""


class BuildFailed(RuntimeError):
    """The build tool ran but failed to produce distributions."""


_ARCHIVE_ERRORS = (OSError, EOFError, zipfile.BadZipFile, tarfile.TarError, UnicodeError)


@dataclass(frozen=True)
class ArchiveReport:

    path: Path
    kind: str
    webui_members: tuple[str, ...]
    vue_size: int
    license_expression: str = ""
    license_files: tuple[str, ...] = ()
    example_members: tuple[str, ...] = ()
    platform_tag: str = ""
    picker_member: str = ""


@dataclass(frozen=True)
class DistributionSet:
    directory: Path
    dist_name: str
    version: str
    pure_wheel: Path
    platform_wheels: tuple[tuple[str, Path], ...]
    sdist: Path


def verify_vendored_vue(payload: bytes, *, source: str) -> int:
    """Returns the payload size; raises ``AssertionError`` when the bytes differ (SEC-9)."""

    digest = hashlib.sha256(payload).hexdigest()
    if digest != VUE_SHA256:
        raise AssertionError(
            f"{source}: vendored Vue payload does not match the recorded upstream artifact "
            f"{VUE_UPSTREAM_URL} (expected sha256 {VUE_SHA256}, got {digest}); a deliberate "
            "vendor bump must update VUE_VERSION/VUE_UPSTREAM_URL/VUE_SHA256/VUE_SIZE in "
            "check_package_data.py in the same commit"
        )
    if VUE_VERSION.encode("ascii") not in payload:
        raise AssertionError(
            f"{source}: vendored Vue payload does not embed the recorded version {VUE_VERSION}"
        )
    if len(payload) != VUE_SIZE:
        raise AssertionError(
            f"{source}: vendored Vue payload is {len(payload)} bytes, recorded size is {VUE_SIZE}"
        )
    return len(payload)


def verify_vendored_bundle(project_root: Path = ROOT) -> int:

    path = project_root / VUE_MEMBER
    if not path.is_file():
        raise AssertionError(f"missing vendored Vue source file: {VUE_MEMBER}")
    return verify_vendored_vue(path.read_bytes(), source=VUE_MEMBER)


def verify_vendored_markdown(payload: bytes, *, source: str) -> None:
    if hashlib.sha256(payload).hexdigest() != MARKDOWN_SHA256:
        raise AssertionError(f"{source}: missing or altered markdown-it 15.0.3 browser bundle")


def expected_webui_members(project_root: Path = ROOT) -> tuple[str, ...]:

    webui = project_root / WEBUI_ROOT
    if not webui.is_dir():
        raise AssertionError(f"missing web UI source directory: {webui}")
    files = sorted(
        "skillsmgr/webui/" + path.relative_to(webui).as_posix()
        for path in webui.rglob("*")
        if path.is_file()
    )
    if VUE_MEMBER not in files:
        raise AssertionError(f"missing vendored Vue source file: {VUE_MEMBER}")
    return tuple(files)


def expected_example_members(project_root: Path = ROOT) -> tuple[str, ...]:

    examples = project_root / EXAMPLES_ROOT
    if not examples.is_dir():
        raise AssertionError(f"missing packaged example directory: {examples}")
    return tuple(
        sorted(
            EXAMPLES_ROOT.joinpath(path.relative_to(examples)).as_posix()
            for path in examples.rglob("*")
            if path.is_file()
        )
    )


#: Bound on frontmatter lines, so a pathological example cannot turn the gate into a file reader.
_MAX_FRONTMATTER_LINES = 64


def _frontmatter_name(text: str) -> str | None:
    """``None`` when the block is absent, unterminated within the bound, or declares no name."""

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:_MAX_FRONTMATTER_LINES]:
        if line.strip() == "---":
            break
        key, separator, value = line.partition(":")
        if separator and key.strip() == "name":
            return value.strip().strip("'\"") or None
    return None


def example_document_error(member: str, payload: bytes) -> str | None:
    """Only ``SKILL.md`` documents are loadable. The rule is deliberately local:
    ``skillsmgr.validator`` stays the authority, and importing the package under inspection
    would couple the gate to the code it packages.
    """

    if PurePosixPath(member).name != "SKILL.md":
        return None
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        return f"{member} is not valid UTF-8: {exc}"
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return f"{member} declares no frontmatter block"
    name = _frontmatter_name(text)
    if not name:
        return f"{member} declares no frontmatter name"
    directory = PurePosixPath(member).parent.name
    if name != directory:
        return f"{member} frontmatter name {name!r} does not match its directory {directory!r}"
    return None


def verify_example_documents(
    files: Mapping[str, bytes], project_root: Path, source: str
) -> tuple[str, ...]:

    expected = expected_example_members(project_root)
    prefix = EXAMPLES_ROOT.as_posix() + "/"
    actual = tuple(sorted(name for name in files if name.startswith(prefix)))
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        unexpected = sorted(set(actual) - set(expected))
        details = []
        if missing:
            details.append(f"missing={missing}")
        if unexpected:
            details.append(f"unexpected={unexpected}")
        raise AssertionError(f"{source} example package-data mismatch: " + "; ".join(details))
    for name in expected:
        try:
            source_bytes = (project_root / name).read_bytes()
        except OSError as exc:
            raise AssertionError(f"cannot read repository example source {name}: {exc}") from exc
        if files[name] != source_bytes:
            raise AssertionError(f"{source} packaged example {name} differs from the repository source")
        problem = example_document_error(name, source_bytes)
        if problem:
            raise AssertionError(f"{source} packaged example is unusable: {problem}")
    return actual


def _canonical_member(name: str, kind: str) -> str | None:
    """Every regular sdist member is kept with its ``<name>-<version>/`` root removed, so
    non-``skillsmgr/`` members reach the forbidden-member policy (SEC-13).
    """

    name = PurePosixPath(name).as_posix()
    if kind == "wheel":
        return name
    _root, sep, rest = name.partition("/")
    return rest if sep else name


def _unsafe_member_name(name: str) -> bool:
    return platform_wheels.unsafe_member_name(name)


def _record_member_name(source: str, canonical: str, seen: set[str],
                        seen_casefold: dict[str, str], seen_nfc: dict[str, str]) -> None:
    if canonical in seen:
        raise AssertionError(f"{source}: duplicate archive member: {canonical}")
    folded, normalized = platform_wheels.member_collision_keys(canonical)
    if folded in seen_casefold:
        raise AssertionError(
            f"{source}: archive member name collision: {canonical!r} and {seen_casefold[folded]!r}")
    if normalized in seen_nfc:
        raise AssertionError(
            f"{source}: archive member name collision: {canonical!r} and {seen_nfc[normalized]!r}")
    seen.add(canonical)
    seen_casefold[folded] = canonical
    seen_nfc[normalized] = canonical


def _read_archive(path: Path) -> tuple[str, Mapping[str, bytes], Mapping[str, int]]:
    if path.name.endswith(".whl"):
        kind = "wheel"
        with zipfile.ZipFile(path) as archive:
            files: dict[str, bytes] = {}
            modes: dict[str, int] = {}
            seen: set[str] = set()
            seen_casefold: dict[str, str] = {}
            seen_nfc: dict[str, str] = {}
            for info in archive.infolist():
                if info.filename.endswith("/"):
                    if _unsafe_member_name(info.filename):
                        raise AssertionError(f"{path.name}: unsafe archive member name: {info.filename!r}")
                    continue
                if _unsafe_member_name(info.filename):
                    raise AssertionError(f"{path.name}: unsafe archive member name: {info.filename!r}")
                canonical = _canonical_member(info.filename, kind)
                if canonical is None:
                    continue
                _record_member_name(path.name, canonical, seen, seen_casefold, seen_nfc)
                files[canonical] = archive.read(info)
                modes[canonical] = (info.external_attr >> 16) & 0xFFFF
    elif path.name.endswith(".tar.gz") or path.name.endswith(".tar.bz2") or path.name.endswith(".tar.xz"):
        kind = "sdist"
        with tarfile.open(path, mode="r:*") as archive:
            files = {}
            modes = {}
            seen = set()
            seen_casefold = {}
            seen_nfc = {}
            for member in archive.getmembers():
                if _unsafe_member_name(member.name):
                    raise AssertionError(f"{path.name}: unsafe archive member name: {member.name!r}")
                if not member.isfile():
                    continue
                canonical = _canonical_member(member.name, kind)
                if canonical is None:
                    continue
                _record_member_name(path.name, canonical, seen, seen_casefold, seen_nfc)
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise AssertionError(f"cannot read archive member: {member.name}")
                files[canonical] = extracted.read()
                modes[canonical] = member.mode
    else:
        raise AssertionError(f"unsupported distribution archive: {path.name}")
    return kind, files, modes


def read_archive_files(path: Path) -> tuple[str, Mapping[str, bytes]]:
    kind, files, _modes = _read_archive(path)
    return kind, files


def parse_wheel_filename(name: str) -> tuple[str, str, str]:
    """Return (distribution, version, tag) for a wheel filename, rejecting odd shapes."""
    if not name.endswith(".whl") or name.count("-") != 4:
        raise AssertionError(f"malformed wheel filename: {name}")
    dist, version, python, abi, platform = name[:-4].split("-")
    if not re.fullmatch(r"[A-Za-z0-9_]+", dist) or not re.fullmatch(r"[A-Za-z0-9.!+_]+", version):
        raise AssertionError(f"malformed wheel filename: {name}")
    if not python or not abi or not platform:
        raise AssertionError(f"malformed wheel filename: {name}")
    return dist, version, f"{python}-{abi}-{platform}"


def _wheel_platform(name: str) -> tuple[str, str, str, str]:
    dist, version, tag = parse_wheel_filename(name)
    if not tag.startswith("py3-none-"):
        raise AssertionError(f"{name}: unsupported wheel tag {tag}")
    platform = tag[len("py3-none-"):]
    if platform != "any" and platform not in PLATFORM_TAGS:
        raise AssertionError(f"{name}: unexpected wheel tag {tag}")
    return dist, version, platform, tag


def discover_distribution_set(directory: Path, *, require_platform: bool = False) -> DistributionSet:
    """Find exactly one sdist, one pure wheel and either zero or all platform wheels."""
    directory = Path(directory)
    if not directory.is_dir():
        raise AssertionError(f"artifact directory does not exist: {directory}")
    wheels: list[Path] = []
    sdists: list[Path] = []
    unexpected: list[str] = []
    for path in sorted(directory.iterdir(), key=lambda item: item.name):
        if path.is_file() and path.name.endswith(".whl"):
            wheels.append(path)
        elif path.is_file() and path.name.endswith((".tar.gz", ".tar.bz2", ".tar.xz")):
            sdists.append(path)
        else:
            unexpected.append(path.name)
    if unexpected:
        raise AssertionError(
            f"{directory}: unexpected file(s) in artifact set: {', '.join(unexpected)}")
    if len(sdists) != 1:
        raise AssertionError(
            f"{directory}: expected exactly one wheel set and one sdist, found {len(sdists)} sdist(s)")
    sdist = sdists[0]
    suffix = next(item for item in (".tar.gz", ".tar.bz2", ".tar.xz") if sdist.name.endswith(item))
    stem = sdist.name[:-len(suffix)]
    dist_name, separator, version = stem.rpartition("-")
    if not separator or not re.fullmatch(r"[A-Za-z0-9_]+", dist_name) or not re.fullmatch(
            r"[A-Za-z0-9.!+_]+", version):
        raise AssertionError(f"{sdist.name}: not a valid distribution sdist name")
    pure: list[Path] = []
    platforms: dict[str, Path] = {}
    for wheel in wheels:
        wheel_dist, wheel_version, platform, tag = _wheel_platform(wheel.name)
        if wheel_dist != dist_name or wheel_version != version:
            raise AssertionError(
                f"{wheel.name}: unexpected wheel in the release set "
                f"(expected exactly one wheel per tag for {sdist.name})")
        if platform == "any":
            pure.append(wheel)
        else:
            if platform in platforms:
                raise AssertionError(f"{wheel.name}: duplicate platform wheel for tag {platform}")
            platforms[platform] = wheel
    if len(pure) != 1:
        raise AssertionError(
            f"{directory}: expected exactly one wheel with Tag py3-none-any and the platform set, "
            f"found {len(pure)} pure wheel(s)")
    missing = [tag for tag in EXPECTED_PLATFORM_WHEEL_TAGS if tag not in platforms]
    if missing and (platforms or require_platform):
        raise AssertionError(f"{directory}: missing platform wheel(s): {', '.join(missing)}")
    ordered = tuple((tag, platforms[tag]) for tag in EXPECTED_PLATFORM_WHEEL_TAGS if tag in platforms)
    return DistributionSet(directory, dist_name, version, pure[0], ordered, sdist)


#: BUG-13: member shapes that must never appear in a published artifact.
_FORBIDDEN_MEMBER_PARTS = (
    "tests/",
    "docs/",
    ".git/",
    ".github/",
    "build/",
    "dist/",
    "__pycache__/",
    ".mypy_cache/",
    ".ruff_cache/",
    ".pytest_cache/",
)
_FORBIDDEN_MEMBER_SUFFIXES = (".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".env", ".pem", ".key")
_FORBIDDEN_MEMBER_NAMES = (".env", ".netrc", ".secrets")


def unexpected_members(files: Mapping[str, bytes]) -> list[str]:
    offenders: list[str] = []
    for name in files:
        lowered = name.lower()
        parts = lowered.split("/")
        if any(part in lowered for part in _FORBIDDEN_MEMBER_PARTS):
            offenders.append(name)
            continue
        if lowered.endswith(_FORBIDDEN_MEMBER_SUFFIXES):
            offenders.append(name)
            continue
        if parts[-1] in _FORBIDDEN_MEMBER_NAMES or "target" in parts[:-1]:
            offenders.append(name)
    return sorted(offenders)


def _metadata_member(files: Mapping[str, bytes], kind: str, source: str) -> str:
    if kind == "wheel":
        candidates = sorted(name for name in files if name.endswith(".dist-info/METADATA"))
    else:
        candidates = sorted(name for name in files if name == "PKG-INFO")
    if len(candidates) != 1:
        raise AssertionError(
            f"{source} must contain exactly one core metadata file; found {candidates}"
        )
    return candidates[0]


def _license_members(files: Mapping[str, bytes], kind: str, declared: str) -> list[str]:
    if kind == "sdist":
        return [declared] if declared in files else []
    suffix = f".dist-info/licenses/{declared}"
    return sorted(name for name in files if name.endswith(suffix))


def verify_license_metadata(
    files: Mapping[str, bytes], kind: str, project_root: Path, source: str, *,
    expect_notice: bool = False,
) -> tuple[str, tuple[str, ...]]:
    license_path = project_root / "LICENSE"
    if not license_path.is_file():
        raise AssertionError("repository LICENSE file is missing")
    try:
        license_bytes = license_path.read_bytes()
        license_bytes.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise AssertionError(f"repository LICENSE must be readable UTF-8: {exc}") from exc

    metadata_name = _metadata_member(files, kind, source)
    metadata = BytesParser().parsebytes(files[metadata_name])
    expression = metadata.get("License-Expression")
    if expression != "MIT":
        raise AssertionError(f"{source} must declare License-Expression: MIT, got {expression!r}")
    declared = tuple(metadata.get_all("License-File") or ())
    expected_declared = ("LICENSE", "NOTICE.md") if expect_notice else ("LICENSE",)
    if declared != expected_declared:
        expected_text = "License-File: LICENSE" + (
            " and NOTICE.md" if expect_notice else "")
        raise AssertionError(f"{source} must declare {expected_text}, got {declared!r}")
    legacy = [value for value in metadata.get_all("Classifier") or () if value.startswith("License ::")]
    if legacy:
        raise AssertionError(f"{source} contains deprecated license classifier(s): {legacy}")
    members = []
    for filename in expected_declared:
        candidates = _license_members(files, kind, filename)
        if len(candidates) != 1:
            raise AssertionError(
                f"{source} is missing its declared {filename} artifact member")
        member = candidates[0]
        if filename == "LICENSE":
            if files[member] != license_bytes:
                raise AssertionError(f"{source} LICENSE bytes differ from the repository LICENSE")
        else:
            try:
                notice_text = files[member].decode("utf-8")
            except UnicodeError as exc:
                raise AssertionError(f"{source}: {member} is not valid UTF-8: {exc}") from exc
            if not PICKER_DATA_SHA_RE.search(notice_text):
                raise AssertionError(
                    f"{source}: {member} does not record the rankb.bin SHA-256")
        members.append(member)
    return expression, tuple(members)


def verify_picker_data(path: Path, files: Mapping[str, bytes], *, required: bool) -> None:
    present = [name for name in (PICKER_NOTICE, PICKER_DATA) if name in files]
    if not present:
        if required:
            raise AssertionError(
                f"{path.name}: sdist is missing {PICKER_DATA} and {PICKER_NOTICE}")
        return
    missing = [name for name in (PICKER_NOTICE, PICKER_DATA) if name not in files]
    if missing:
        raise AssertionError(
            f"{path.name}: sdist is missing {' and '.join(missing)}")
    try:
        notice_text = files[PICKER_NOTICE].decode("utf-8")
    except UnicodeError as exc:
        raise AssertionError(f"{path.name}: {PICKER_NOTICE} is not valid UTF-8: {exc}") from exc
    match = PICKER_DATA_SHA_RE.search(notice_text)
    if match is None:
        raise AssertionError(
            f"{path.name}: {PICKER_NOTICE} does not record the rankb.bin SHA-256")
    expected = match.group(1).lower()
    actual = hashlib.sha256(files[PICKER_DATA]).hexdigest()
    if actual != expected:
        raise AssertionError(
            f"{path.name}: {PICKER_DATA} SHA-256 {actual} differs from "
            f"{PICKER_NOTICE} {expected}")


def _reject_picker_members(path: Path, files: Mapping[str, bytes]) -> None:
    for name in sorted(files):
        if ".data/scripts/" in name or name.rsplit("/", 1)[-1] in ("sneck-pick", "sneck-pick.exe"):
            raise AssertionError(
                f"{path.name}: must not ship a picker binary or script member: {name}")


def _record_digest(data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return "sha256=" + digest


def verify_wheel_record(path: Path, files: Mapping[str, bytes]) -> None:
    candidates = sorted(name for name in files if name.endswith(".dist-info/RECORD"))
    if len(candidates) != 1:
        raise AssertionError(f"{path.name}: wheel must contain exactly one RECORD, found {candidates}")
    record_name = candidates[0]
    try:
        raw = files[record_name].decode("utf-8")
    except UnicodeError as exc:
        raise AssertionError(f"{path.name}: RECORD is not valid UTF-8: {exc}") from exc
    try:
        rows = list(csv.reader(io.StringIO(raw)))
    except csv.Error as exc:
        raise AssertionError(f"{path.name}: malformed RECORD: {exc}") from exc
    entries: dict[str, tuple[str, str]] = {}
    for row in rows:
        if len(row) != 3 or not row[0]:
            raise AssertionError(f"{path.name}: malformed RECORD row: {row!r}")
        name, digest, size = row
        if name in entries:
            raise AssertionError(f"{path.name}: duplicate RECORD entry: {name}")
        entries[name] = (digest, size)
    if record_name not in entries:
        raise AssertionError(f"{path.name}: RECORD does not list itself")
    for name, (digest, size) in entries.items():
        if name == record_name:
            if digest or size:
                raise AssertionError(f"{path.name}: RECORD must not hash itself")
            continue
        if name not in files:
            raise AssertionError(f"{path.name}: RECORD lists a missing member: {name}")
        if not digest.startswith("sha256="):
            raise AssertionError(f"{path.name}: RECORD hash for {name} is not sha256")
        if str(len(files[name])) != size:
            raise AssertionError(f"{path.name}: RECORD size differs for {name}")
        if _record_digest(files[name]) != digest:
            raise AssertionError(f"{path.name}: RECORD hash differs for {name}")
    omitted = sorted(set(files) - set(entries))
    if omitted:
        raise AssertionError(f"{path.name}: RECORD omits member(s): {', '.join(omitted[:5])}")


def _verify_platform_wheel(path: Path, platform: str, files: Mapping[str, bytes],
                           modes: Mapping[str, int]) -> str:
    dist, version, _platform, _tag = _wheel_platform(path.name)
    stem = f"{dist}-{version}.dist-info"
    wheel_name = f"{stem}/WHEEL"
    if wheel_name not in files:
        raise AssertionError(f"{path.name}: platform wheel is missing {wheel_name}")
    message = BytesParser().parsebytes(files[wheel_name])
    expected_keys = ["wheel-version", "generator", "root-is-purelib", "tag"]
    if [key.lower() for key in message.keys()] != expected_keys:
        raise AssertionError(f"{path.name}: WHEEL header keys differ: {list(message.keys())}")
    if message.get("Wheel-Version") != "1.0":
        raise AssertionError(f"{path.name}: WHEEL must declare Wheel-Version: 1.0")
    if not (message.get("Generator") or "").strip():
        raise AssertionError(f"{path.name}: WHEEL must declare a Generator")
    if message.get("Root-Is-Purelib") != "true":
        raise AssertionError(f"{path.name}: WHEEL must declare Root-Is-Purelib: true")
    tags = message.get_all("Tag") or []
    if tags != [f"py3-none-{platform}"]:
        raise AssertionError(f"{path.name}: WHEEL Tag lines differ: {tags}")
    tag_object = PLATFORM_TAGS[platform]
    notice_member = f"{stem}/licenses/NOTICE.md"
    if notice_member not in files:
        raise AssertionError(f"{path.name}: platform wheel is missing {notice_member}")
    binary_member = f"{dist}-{version}.data/scripts/{tag_object.binary_name}"
    scripts = sorted(name for name in files if ".data/scripts/" in name)
    if scripts != [binary_member]:
        if binary_member not in files:
            raise AssertionError(f"{path.name}: platform wheel is missing {binary_member}")
        raise AssertionError(f"{path.name}: unexpected .data/scripts member(s): {scripts}")
    mode = modes.get(binary_member, 0)
    if stat.S_IFMT(mode) not in (0, stat.S_IFREG) or (mode & 0o111) != 0o111:
        raise AssertionError(
            f"{path.name}: {binary_member} is not executable (mode {oct(mode)})")
    try:
        platform_wheels.validate_binary_bytes(files[binary_member], tag_object)
    except platform_wheels.PlatformWheelError as exc:
        raise AssertionError(f"{path.name}: {exc}") from exc
    verify_wheel_record(path, files)
    return binary_member


def _canonical_distribution_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def _verify_metadata_identity(files: Mapping[str, bytes], kind: str, path: Path) -> None:
    if kind == "wheel":
        dist_name, version, _tag = parse_wheel_filename(path.name)
    else:
        suffix = next(item for item in (".tar.gz", ".tar.bz2", ".tar.xz")
                      if path.name.endswith(item))
        dist_name, separator, version = path.name[:-len(suffix)].rpartition("-")
        if not separator:
            raise AssertionError(f"{path.name}: malformed sdist filename")
    metadata = BytesParser().parsebytes(files[_metadata_member(files, kind, path.name)])
    name = metadata.get("Name")
    meta_version = metadata.get("Version")
    if not name or _canonical_distribution_name(name) != _canonical_distribution_name(dist_name):
        raise AssertionError(
            f"{path.name}: METADATA Name {name!r} does not match distribution {dist_name!r}")
    if not meta_version or meta_version.strip() != version:
        raise AssertionError(
            f"{path.name}: METADATA Version {meta_version!r} does not match version {version!r}")


def _detect_host_libc() -> str:
    name, _version = platform.libc_ver()
    if name:
        return name.lower()
    try:
        if Path("/lib").is_dir() and any(Path("/lib").glob("ld-musl-*.so.1")):
            return "musl"
    except OSError:
        pass
    return "glibc"


def host_platform_tag(platform_name: str | None = None, machine: str | None = None,
                      libc: tuple[str, str] | None = None) -> str | None:
    """Return the exact wheel platform tag expected for this host, if supported."""
    platform_name = sys.platform if platform_name is None else platform_name
    machine = (platform.machine() if machine is None else machine).lower()
    if platform_name.startswith("win"):
        if machine in ("amd64", "x86_64"):
            return "win_amd64"
        if machine in ("arm64", "aarch64"):
            return "win_arm64"
        return None
    if platform_name == "darwin":
        if machine in ("arm64", "aarch64"):
            return "macosx_11_0_arm64"
        if machine in ("x86_64", "amd64"):
            return "macosx_10_13_x86_64"
        return None
    if platform_name.startswith("linux"):
        if machine in ("x86_64", "amd64"):
            arch = "x86_64"
        elif machine in ("aarch64", "arm64"):
            arch = "aarch64"
        else:
            return None
        libc_name = (libc[0] if libc is not None else _detect_host_libc()).lower()
        if libc_name == "musl":
            return f"musllinux_1_2_{arch}"
        if not libc_name or libc_name.startswith("glibc"):
            return f"manylinux_2_17_{arch}"
    return None


def _verify_pure_wheel_metadata(path: Path, files: Mapping[str, bytes]) -> None:
    if any(name.endswith(".dist-info/licenses/NOTICE.md") for name in files):
        raise AssertionError(f"{path.name}: pure wheel must not include platform NOTICE.md")
    wheels = sorted(name for name in files if name.endswith(".dist-info/WHEEL"))
    if len(wheels) > 1:
        raise AssertionError(f"{path.name}: multiple WHEEL files: {wheels}")
    if wheels:
        message = BytesParser().parsebytes(files[wheels[0]])
        if message.get("Root-Is-Purelib") != "true":
            raise AssertionError(f"{path.name}: pure wheel must declare Root-Is-Purelib: true")
        if (message.get_all("Tag") or []) != ["py3-none-any"]:
            raise AssertionError(f"{path.name}: pure wheel must carry only Tag: py3-none-any")
    if any(name.endswith(".dist-info/RECORD") for name in files):
        verify_wheel_record(path, files)


def _strip_notice_license_line(metadata: bytes, source: str) -> bytes:
    try:
        lines = metadata.decode("utf-8").splitlines(keepends=True)
    except UnicodeError as exc:
        raise AssertionError(f"{source}: METADATA is not valid UTF-8: {exc}") from exc
    kept = []
    removed = 0
    for line in lines:
        if line.rstrip("\r\n").strip().lower() == "license-file: notice.md":
            removed += 1
            continue
        kept.append(line)
    if removed != 1:
        raise AssertionError(
            f"{source}: platform wheel METADATA must add exactly one License-File: NOTICE.md")
    return "".join(kept).encode("utf-8")


def verify_wheel_relative_to_pure(pure_path: Path, platform_path: Path) -> tuple[str, str]:
    _kind, pure_files, pure_modes = _read_archive(pure_path)
    _kind, platform_files, platform_modes = _read_archive(platform_path)
    dist, version, platform, _tag = _wheel_platform(platform_path.name)
    if platform == "any":
        raise AssertionError(f"{platform_path.name}: not a platform wheel")
    tag_object = PLATFORM_TAGS[platform]
    stem = f"{dist}-{version}.dist-info"
    wheel_member = f"{stem}/WHEEL"
    record_member = f"{stem}/RECORD"
    metadata_member = f"{stem}/METADATA"
    notice_member = f"{stem}/licenses/NOTICE.md"
    binary_member = f"{dist}-{version}.data/scripts/{tag_object.binary_name}"
    if notice_member not in platform_files:
        raise AssertionError(f"{platform_path.name}: platform wheel is missing {notice_member}")
    if notice_member in pure_files:
        raise AssertionError(f"{pure_path.name}: pure wheel must not include {notice_member}")
    pure_common = set(pure_files) - {wheel_member, record_member, metadata_member}
    platform_common = set(platform_files) - {
        wheel_member, record_member, metadata_member, notice_member, binary_member,
    }
    if pure_common != platform_common:
        missing = sorted(pure_common - platform_common)
        unexpected = sorted(platform_common - pure_common)
        raise AssertionError(
            f"{platform_path.name}: platform wheel differs from pure wheel: "
            f"missing={missing} unexpected={unexpected}")
    for name in sorted(pure_common):
        if pure_files[name] != platform_files[name]:
            raise AssertionError(
                f"{platform_path.name}: platform wheel payload differs from pure wheel at {name}")
        if pure_modes.get(name, 0) != platform_modes.get(name, 0):
            raise AssertionError(
                f"{platform_path.name}: platform wheel mode differs from pure wheel at {name}")
    pure_metadata = pure_files.get(metadata_member)
    platform_metadata = platform_files.get(metadata_member)
    if pure_metadata is None or platform_metadata is None:
        raise AssertionError(f"{platform_path.name}: missing METADATA for comparison")
    stripped = _strip_notice_license_line(platform_metadata, platform_path.name)
    if stripped != pure_metadata:
        raise AssertionError(
            f"{platform_path.name}: platform wheel METADATA differs from pure wheel "
            "beyond License-File: NOTICE.md")
    return platform, binary_member


def _verify_platform_notices(sdist: Path, platform_wheels: list[Path]) -> None:
    _kind, sdist_files, _modes = _read_archive(sdist)
    expected = sdist_files.get(PICKER_NOTICE)
    if expected is None:
        raise AssertionError(f"{sdist.name}: missing {PICKER_NOTICE}")
    for platform_wheel in platform_wheels:
        _kind, files, _modes = _read_archive(platform_wheel)
        dist, version, _platform, _tag = _wheel_platform(platform_wheel.name)
        member = f"{dist}-{version}.dist-info/licenses/NOTICE.md"
        if files.get(member) != expected:
            raise AssertionError(
                f"{platform_wheel.name}: platform wheel notice differs from {PICKER_NOTICE} in the sdist")


def inspect_archive(path: Path, project_root: Path = ROOT, *,
                    require_picker_data: bool = False) -> ArchiveReport:

    kind, files, modes = _read_archive(path)
    platform = ""
    if kind == "wheel":
        _dist, _version, platform, _tag = _wheel_platform(path.name)
    offenders = unexpected_members(files)
    if offenders:
        raise AssertionError(
            f"{path.name} ships members that must never be published: "
            + ", ".join(offenders[:5])
            + (f" (+{len(offenders) - 5} more)" if len(offenders) > 5 else "")
        )
    expected = expected_webui_members(project_root)
    actual = tuple(sorted(name for name in files if name.startswith("skillsmgr/webui/")))
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        unexpected = sorted(set(actual) - set(expected))
        details = []
        if missing:
            details.append(f"missing={missing}")
        if unexpected:
            details.append(f"unexpected={unexpected}")
        raise AssertionError(f"{path.name} web UI package-data mismatch: " + "; ".join(details))
    completion_members = {f"skillsmgr/completions/{name}" for name in COMPLETION_FILES}
    if {name for name in files if name.startswith("skillsmgr/completions/")} != completion_members:
        raise AssertionError(f"{path.name} completion package-data members differ from expected")
    for name in COMPLETION_FILES:
        member = f"skillsmgr/completions/{name}"
        source = project_root / member
        if not source.is_file() or files.get(member) != source.read_bytes():
            raise AssertionError(f"{path.name} missing or altered completion package data: {member}")
    vue = files.get(VUE_MEMBER, b"")
    if not vue:
        raise AssertionError(f"{path.name} contains no vendored Vue payload: {VUE_MEMBER}")
    vue_size = verify_vendored_vue(vue, source=path.name)
    verify_vendored_markdown(files.get(MARKDOWN_MEMBER, b""), source=path.name)
    notices = project_root / MARKDOWN_NOTICES
    if not notices.is_file() or files.get(MARKDOWN_NOTICES) != notices.read_bytes():
        raise AssertionError(f"{path.name}: missing or altered markdown-it license notices")
    lucide = project_root / LUCIDE_NOTICES
    if not lucide.is_file() or files.get(LUCIDE_NOTICES) != lucide.read_bytes():
        raise AssertionError(f"{path.name}: missing or altered Lucide license notice")
    expect_notice = kind == "wheel" and platform != "any"
    license_expression, license_files = verify_license_metadata(
        files, kind, project_root, path.name, expect_notice=expect_notice)
    _verify_metadata_identity(files, kind, path)
    example_members = verify_example_documents(files, project_root, path.name)
    picker_member = ""
    if expect_notice:
        picker_member = _verify_platform_wheel(path, platform, files, modes)
    else:
        _reject_picker_members(path, files)
        if kind == "wheel":
            _verify_pure_wheel_metadata(path, files)
        else:
            verify_picker_data(path, files, required=require_picker_data)
    return ArchiveReport(path, kind, actual, vue_size, license_expression, license_files,
                         example_members, "" if platform == "any" else platform, picker_member)


def _build_error(result: subprocess.CompletedProcess[str]) -> RuntimeError:
    output = (result.stderr + "\n" + result.stdout).strip()
    if "No module named build" in output or "No module named 'build'" in output:
        return BuildUnavailable("python -m build is unavailable (install the optional 'build' tool)")
    return BuildFailed(f"python -m build failed with exit {result.returncode}:\n{output}")


def build_distributions(project_root: Path, output_dir: Path, python: str = sys.executable) -> tuple[Path, Path]:

    output_dir.mkdir(parents=True, exist_ok=True)
    if any(output_dir.iterdir()):
        raise ValueError(f"build output directory must be empty: {output_dir}")
    result = subprocess.run(
        [python, "-m", "build", "--wheel", "--sdist", "--outdir", str(output_dir)],
        cwd=project_root,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise _build_error(result)
    wheels = sorted(output_dir.glob("*.whl"))
    sdists = sorted(output_dir.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise BuildFailed(
            f"expected exactly one wheel and one sdist, found {len(wheels)} wheel(s) and {len(sdists)} sdist(s)"
        )
    return wheels[0], sdists[0]


def _venv_python(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def create_install_venv(venv_dir: Path, *, env: Mapping[str, str]) -> Path:
    """Bootstrap from the real interpreter so a launcher symlink supplies no home path."""
    try:
        interpreter = Path(sys.executable).resolve(strict=True)
        result = subprocess.run(
            [str(interpreter), "-I", "-X", "utf8", "-m", "venv", "--clear", str(venv_dir)],
            cwd=venv_dir.parent, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        raise BuildUnavailable(f"cannot create isolated virtualenv: {exc}") from exc
    if result.returncode:
        details = (result.stderr or result.stdout).strip()
        raise BuildUnavailable(f"cannot create isolated virtualenv (exit {result.returncode}): {details}")
    return _venv_python(venv_dir)


def clean_install(artifact: Path, temporary_root: Path, *, wheelhouse: Path | None = None) -> Path:

    venv_dir = temporary_root / (artifact.stem.replace(".", "-") + "-venv")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PIP_CONFIG_FILE"] = os.devnull
    python = create_install_venv(venv_dir, env=env)
    pip = [str(python), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "install"]
    if not artifact.name.endswith(".whl"):
        source = (["--index-url", "https://pypi.org/simple"] if wheelhouse is None else
                  ["--no-index", "--find-links", str(wheelhouse)])
        bootstrap = subprocess.run(
            [*pip, *source, "--only-binary=:all:", "--require-hashes", "--no-deps",
             "-r", str(ROOT / "requirements-build.txt")],
            cwd=temporary_root,
            env=env,
            capture_output=True,
            text=True,
        )
        if bootstrap.returncode:
            output = (bootstrap.stderr + "\n" + bootstrap.stdout).strip()
            raise BuildFailed(
                f"could not install the locked build toolchain for {artifact.name}:\n{output}"
            )
    result = subprocess.run(
        [*pip, "--no-index", "--no-deps", "--no-build-isolation", str(artifact)],
        cwd=temporary_root,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        output = (result.stderr + "\n" + result.stdout).strip()
        if "No module named" in output or "No matching distribution" in output:
            raise BuildUnavailable(f"isolated install tooling unavailable for {artifact.name}: {output}")
        raise BuildFailed(f"isolated install failed for {artifact.name}:\n{output}")
    probe_result = subprocess.run(
        [str(python), "-I", "-c", INSTALL_PROBE], cwd=temporary_root, env=env, capture_output=True, text=True
    )
    if probe_result.returncode:
        raise AssertionError(f"clean install probe failed for {artifact.name}: {probe_result.stderr.strip()}")
    return python


def run_check(project_root: Path = ROOT, *, install: bool = False, require_build: bool = False,
              dist_dir: Path | None = None, wheelhouse: Path | None = None,
              require_platform_wheels: bool = False) -> int:
    """When *dist_dir* is given, the pure wheel, sdist and platform wheel set already
    in it are inspected instead of invoking ``python -m build``. Only ``--require-build``
    makes unavailable tooling non-zero.
    """

    try:
        size = verify_vendored_bundle(project_root)
        markdown = project_root / MARKDOWN_MEMBER
        verify_vendored_markdown(markdown.read_bytes() if markdown.is_file() else b"", source=MARKDOWN_MEMBER)
        notices = project_root / MARKDOWN_NOTICES
        if not notices.is_file() or not notices.stat().st_size:
            raise AssertionError(f"missing or empty license notices: {MARKDOWN_NOTICES}")
        lucide = project_root / LUCIDE_NOTICES
        if not lucide.is_file() or b"ISC License" not in lucide.read_bytes():
            raise AssertionError(f"missing or altered Lucide license notice: {LUCIDE_NOTICES}")
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(
        f"PASS: vendored Vue {VUE_VERSION} matches {VUE_UPSTREAM_URL} "
        f"(sha256 {VUE_SHA256}; {size} bytes)"
    )

    if dist_dir is not None:
        # Resolve first: `clean_install` runs pip in a temporary cwd, where a relative path breaks.
        dist_dir = Path(dist_dir).resolve()
        try:
            distribution = discover_distribution_set(
                dist_dir, require_platform=require_platform_wheels)
        except AssertionError as exc:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1
        wheels = [distribution.pure_wheel, *[path for _tag, path in distribution.platform_wheels]]
        return _verify_artifacts(
            wheels, distribution.sdist, project_root=project_root, install=install,
            require_build=require_build, wheelhouse=wheelhouse,
        )
    if require_platform_wheels:
        print("FAIL: --require-platform-wheels needs --dist-dir with built artifacts", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="skillsmgr-package-check-") as temp:
        output_dir = Path(temp) / "dist"
        try:
            wheel, sdist = build_distributions(project_root, output_dir)
        except BuildUnavailable as exc:
            print(f"UNAVAILABLE: {exc}")
            print("Package-data coverage was not verified; no existing dist/ artifact was used.")
            return 2 if require_build else 0
        except (BuildFailed, AssertionError, ValueError) as exc:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1
        return _verify_artifacts(
            [wheel], sdist, project_root=project_root, install=install,
            require_build=require_build, wheelhouse=wheelhouse,
        )


def verify_platform_picker_hook(binary: Path, *, timeout: int = 30) -> None:
    """Exercise the installed native hook's suggestion and repeat suppression."""
    skill = (
        "---\n"
        "name: pdf-tools\n"
        "description: Make PDF files from documents\n"
        "---\n"
        "pdf pages rendering\n"
    ).encode("utf-8")
    expected = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                "The installed skill `pdf-tools` may help with this task. "
                "If it fits, load it before starting; otherwise ignore this note."
            ),
        },
    }
    with tempfile.TemporaryDirectory(prefix="skillsmgr-picker-hook-") as temp:
        root = Path(temp)
        home = root / "home"
        data = root / "data"
        configs = (root / "claude-config", root / "codex-home")
        home.mkdir()
        for config in configs:
            skill_dir = config / "skills" / "pdf-tools"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_bytes(skill)
        env = os.environ.copy()
        for key in ("SNECK_PICK_DEBUG", "SNECK_PICK_OFF", "HOME", "USERPROFILE",
                    "CLAUDE_CONFIG_DIR", "CODEX_HOME", "SNECK_DATA",
                    "JACKFIELD_DATA", "SKILLS_MANAGER_DATA"):
            env.pop(key, None)
        env.update({
            "HOME": str(home),
            "USERPROFILE": str(home),
            "CLAUDE_CONFIG_DIR": str(configs[0]),
            "CODEX_HOME": str(configs[1]),
            "SNECK_DATA": str(data),
        })

        def run(agent: str, session: str, label: str):
            payload = json.dumps(
                {"prompt": "make a pdf", "session_id": session}).encode("utf-8")
            try:
                result = subprocess.run(
                    [str(binary), "hook", "--agent", agent, "--data", str(data)],
                    input=payload, capture_output=True, timeout=timeout, env=env, cwd=root,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise AssertionError(
                    f"{binary.name}: {agent} hook {label} could not run: {exc}") from exc
            if result.returncode != 0 or result.stderr:
                raise AssertionError(
                    f"{binary.name}: {agent} hook {label} exited {result.returncode} "
                    f"with stderr {result.stderr!r}")
            return result.stdout

        def check_suggestion(agent: str, stdout: bytes, label: str) -> None:
            if not stdout.endswith(b"\n") or stdout.count(b"\n") != 1:
                raise AssertionError(
                    f"{binary.name}: {agent} hook {label} did not return one JSON line: {stdout!r}")
            try:
                parsed = json.loads(stdout.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise AssertionError(
                    f"{binary.name}: {agent} hook {label} returned invalid JSON: {stdout!r}") from exc
            if parsed != expected:
                raise AssertionError(
                    f"{binary.name}: {agent} hook {label} returned unexpected hook JSON: {parsed!r}")

        for agent, prefix in (("claude-code", "release-claude"),
                              ("codex", "release-codex")):
            first = run(agent, f"{prefix}-1", "first prompt")
            check_suggestion(agent, first, "first prompt")
            repeat = run(agent, f"{prefix}-1", "repeated same-session prompt")
            if repeat:
                raise AssertionError(
                    f"{binary.name}: {agent} hook recorded repeat was not silent; "
                    f"repeat-suppression recording failed: {repeat!r}")
            other = run(agent, f"{prefix}-2", "new-session prompt")
            check_suggestion(agent, other, "new-session prompt")


def _verify_artifacts(wheels, sdist: Path, *, project_root: Path, install: bool,
                      require_build: bool, wheelhouse: Path | None) -> int:
    wheel_list = [wheels] if isinstance(wheels, (str, Path)) else list(wheels)
    try:
        reports = [inspect_archive(wheel, project_root) for wheel in wheel_list]
        reports.append(inspect_archive(sdist, project_root))
        if wheel_list[1:]:
            _kind, sdist_files, _modes = _read_archive(sdist)
            verify_picker_data(sdist, sdist_files, required=True)
        for platform_wheel in wheel_list[1:]:
            verify_wheel_relative_to_pure(wheel_list[0], platform_wheel)
        if wheel_list[1:]:
            _verify_platform_notices(sdist, wheel_list[1:])
    except (AssertionError, *_ARCHIVE_ERRORS) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for report in reports:
        tag = f" {report.platform_tag}" if report.platform_tag else ""
        print(
            f"PASS: {report.kind}{tag} {report.path.name} ({len(report.webui_members)} web UI files; "
            f"{len(report.example_members)} example files; "
            f"Vue {report.vue_size} bytes; {report.license_expression} license)"
        )
    if not install:
        return 0
    with tempfile.TemporaryDirectory(prefix="skillsmgr-package-install-") as temp:
        try:
            for artifact in (wheel_list[0], sdist):
                clean_install(artifact, Path(temp), wheelhouse=wheelhouse)
                print(f"PASS: clean install {artifact.name}")
            platform_by_tag = {
                _wheel_platform(path.name)[2]: path for path in wheel_list[1:]
            }
            if platform_by_tag:
                host_tag = host_platform_tag()
                platform_wheel = platform_by_tag.get(host_tag) if host_tag else None
                if platform_wheel is None:
                    print(f"SKIP: no platform wheel for host tag {host_tag!r}")
                else:
                    python = clean_install(platform_wheel, Path(temp), wheelhouse=wheelhouse)
                    print(f"PASS: clean install {platform_wheel.name}")
                    binary = python.parent / PLATFORM_TAGS[host_tag].binary_name
                    result = subprocess.run(
                        [str(binary), "--version"],
                        capture_output=True, text=True, timeout=30,
                    )
                    output = result.stdout.strip()
                    if result.returncode != 0:
                        raise AssertionError(
                            f"{platform_wheel.name}: {binary.name} --version exited "
                            f"{result.returncode}: {result.stderr.strip()}")
                    if not re.match(r"^sneck-pick \S+", output):
                        raise AssertionError(
                            f"{platform_wheel.name}: unexpected sneck-pick --version output: {output!r}")
                    print(f"PASS: {binary.name} --version ({output})")
                    verify_platform_picker_hook(binary)
                    print(f"PASS: {binary.name} hook suggests, suppresses repeat, suggests new session")
        except (BuildUnavailable, BuildFailed, AssertionError) as exc:
            print(f"UNAVAILABLE: {exc}" if isinstance(exc, BuildUnavailable) else f"FAIL: {exc}", file=sys.stderr)
            return 2 if isinstance(exc, BuildUnavailable) and not require_build else 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--install", action="store_true", help="also install wheel and sdist into fresh temporary venvs")
    parser.add_argument("--wheelhouse", type=Path, help="local wheels for the pinned sdist toolchain (offline)")
    parser.add_argument("--require-build", action="store_true", help="return 2 when optional build tooling is unavailable")
    parser.add_argument(
        "--require-platform-wheels",
        action="store_true",
        help="require the complete set of platform wheels in --dist-dir",
    )
    parser.add_argument(
        "--dist-dir",
        type=Path,
        default=None,
        help="inspect built artifacts in DIR (pure wheel, platform set and sdist) instead of building",
    )
    args = parser.parse_args(argv)
    if args.wheelhouse is not None and not args.install:
        parser.error("--wheelhouse requires --install")
    wheelhouse = args.wheelhouse.resolve() if args.wheelhouse is not None else None
    return run_check(args.project_root.resolve(), install=args.install, require_build=args.require_build,
                     dist_dir=args.dist_dir, wheelhouse=wheelhouse,
                     require_platform_wheels=args.require_platform_wheels)


if __name__ == "__main__":
    raise SystemExit(main())
