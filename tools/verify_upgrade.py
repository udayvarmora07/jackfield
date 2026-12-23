#!/usr/bin/env python3
"""Rehearse a published-to-candidate upgrade on disposable skills."""

from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import build_opener

from check_package_data import (
    EXPECTED_PLATFORM_WHEEL_TAGS,
    PLATFORM_TAGS,
    create_install_venv,
    parse_wheel_filename,
)
from .verify_published import PROJECT, VerificationError, NoRedirect, read_limited

# Oldest tested upgrade baseline for the 1.1 series. PyPI 1.0.2, 2026-11-21.
# Its library lives in ``<base>/skills-manager``; the upgrade moves it to ``<base>/sneck``.
BASELINE_VERSION = "1.0.2"
# 1.0.2 was published under the earlier package name.
BASELINE_PROJECT = "skill-control-plane"
BASELINE_MODULE = "skillsmgr"
BASELINE_NAME = f"skill_control_plane-{BASELINE_VERSION}-py3-none-any.whl"
BASELINE_URL = (
    "https://files.pythonhosted.org/packages/3a/f4/"
    "5a629ca1a0b5541cb14608a8dca5cdc7d3de56e3b60196ab1952429e434e/"
    + BASELINE_NAME
)
BASELINE_SHA256 = "db2c07bb51a98e9993228ac551376a590a68eaedb478789c087674246e188a83"
BASELINE_SIZE = 380_909
DOWNLOAD_ATTEMPTS = 3
ACTIVE = "active-fixture"
DISABLED = "disabled-fixture"
TRASHED = "trashed-fixture"
TEMPLATE = "upgrade-fixture"


def _download_baseline() -> bytes:
    opener = build_opener(NoRedirect())
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            return read_limited(BASELINE_URL, BASELINE_SIZE, opener)
        except HTTPError as exc:
            exc.close()
            message = f"baseline download failed with HTTP {exc.code}"
            if exc.code not in {408, 429, 500, 502, 503, 504}:
                raise VerificationError(message) from exc
        except (URLError, TimeoutError, HTTPException) as exc:
            message = f"baseline download failed: {exc}"
        if attempt + 1 < DOWNLOAD_ATTEMPTS:
            time.sleep(attempt + 1)
    raise VerificationError(message)


def _baseline_bytes(local_wheel: Path | None) -> bytes:
    if local_wheel is None:
        payload = _download_baseline()
    else:
        with local_wheel.open("rb") as stream:
            payload = stream.read(BASELINE_SIZE + 1)
    if len(payload) != BASELINE_SIZE or hashlib.sha256(payload).hexdigest() != BASELINE_SHA256:
        raise VerificationError("the baseline wheel does not match the pinned PyPI artifact")
    return payload


def _candidate_wheel(dist_dir: Path) -> tuple[Path, str]:
    directory = dist_dir.resolve()
    wheels = sorted(
        (path for path in directory.glob("*.whl") if path.is_file()),
        key=lambda path: path.name,
    )
    pure: list[tuple[Path, str]] = []
    platforms: dict[str, Path] = {}
    for wheel in wheels:
        try:
            dist, version, tag = parse_wheel_filename(wheel.name)
        except AssertionError as exc:
            raise VerificationError(str(exc)) from exc
        if dist != PROJECT.replace("-", "_") or not tag.startswith("py3-none-"):
            raise VerificationError(f"{wheel.name}: unexpected wheel in the artifact directory")
        platform = tag[len("py3-none-"):]
        if platform == "any":
            pure.append((wheel, version))
        elif platform in PLATFORM_TAGS:
            if platform in platforms:
                raise VerificationError(f"{wheel.name}: duplicate platform wheel for tag {platform}")
            platforms[platform] = wheel
        else:
            raise VerificationError(f"{wheel.name}: unexpected platform wheel tag {tag}")
    if len(pure) != 1:
        raise VerificationError(
            "expected exactly one wheel with Tag py3-none-any and the platform set "
            f"in the artifact directory, found {len(pure)} pure wheel(s)")
    missing = [tag for tag in EXPECTED_PLATFORM_WHEEL_TAGS if tag not in platforms]
    if missing and platforms:
        raise VerificationError(f"missing platform wheel(s): {', '.join(missing)}")
    candidate, version = pure[0]
    if version == BASELINE_VERSION:
        raise VerificationError("the candidate wheel must differ from the baseline release")
    return candidate.resolve(), version


def _run(python: Path, root: Path, env: dict, *args: str) -> str:
    result = subprocess.run(
        [str(python), "-I", "-X", "utf8", *args], cwd=root, env=env,
        capture_output=True, timeout=60,
    )
    if result.returncode:
        details = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        raise VerificationError(f"command failed ({result.returncode}): {' '.join(args)}\n{details}")
    return result.stdout.decode("utf-8")


def _install(python: Path, root: Path, env: dict, wheel: Path, project: str, version: str) -> None:
    # Both names ship the same commands, so an upgrade removes the other package
    # first, as the installers and the README do.
    other = BASELINE_PROJECT if project == PROJECT else PROJECT
    _run(python, root, env, "-m", "pip", "--isolated", "--disable-pip-version-check",
         "uninstall", "--yes", other)
    _run(python, root, env, "-m", "pip", "--isolated", "--disable-pip-version-check",
         "install", "--no-index", "--no-deps", "--force-reinstall", str(wheel))
    actual = _run(python, root, env, "-c",
                  "from importlib.metadata import distributions, version; "
                  f"print(version({project!r})); "
                  f"print(sum(d.metadata['Name'] == {other!r} for d in distributions()))").split()
    if actual != [version, "0"]:
        raise VerificationError(
            f"expected only {project} {version}, found {project} {actual[:1]} and {other} {actual[1:]}")


def _cli(python: Path, root: Path, env: dict, data: Path, *args: str, module: str = "sneck") -> str:
    return _run(python, root, env, "-m", module, "--data-dir", str(data), *args)


def _seed(python: Path, root: Path, env: dict, data: Path, archive: Path) -> None:
    old = {"module": BASELINE_MODULE}
    for name in (ACTIVE, DISABLED, TRASHED):
        _cli(python, root, env, data, "create", name, "-d", f"{name} description",
             "--body", f"{name} body", **old)
        asset = _library(data) / "skills" / name / "references" / "fixture.bin"
        asset.parent.mkdir()
        asset.write_bytes(name.encode("ascii") + b"\x00\xff\r\n")
    _cli(python, root, env, data, "disable", DISABLED, **old)
    _cli(python, root, env, data, "remove", TRASHED, "--trash", **old)
    _cli(python, root, env, data, "templates", "new", TEMPLATE, "--body", "Synthetic template.", **old)
    _cli(python, root, env, data, "export", "--full", "--dest", str(archive), **old)
    if not archive.is_file():
        raise VerificationError("the baseline export did not create an archive")


def _library(data: Path) -> Path:
    """The manager directory under ``data``: ``sneck``, else the baseline's ``skills-manager``."""
    for name in ("sneck", "skills-manager"):
        if (data / name).exists():
            return data / name
    return data / "sneck"


def _contents(data: Path) -> dict[str, bytes]:
    library = _library(data)
    return {item.relative_to(library).as_posix(): item.read_bytes()
            for folder in ("skills", "trash", "templates")
            for item in (library / folder).rglob("*") if item.is_file()}


def _check_library(python: Path, root: Path, env: dict, data: Path, expected: dict,
                   module: str = "sneck") -> None:
    try:
        rows = {row["name"]: bool(row["disabled"])
                for row in json.loads(_cli(python, root, env, data, "list", "--json", module=module))}
        trashed = {row["name"] for row in json.loads(
            _cli(python, root, env, data, "trash", "list", "--json", module=module))}
        templates = json.loads(_cli(python, root, env, data, "templates", "list", "--json", module=module))
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise VerificationError("listing returned invalid library, trash, or template records") from exc
    if rows != {ACTIVE: False, DISABLED: True} or trashed != {TRASHED} or templates != [TEMPLATE]:
        raise VerificationError("the active, disabled, trashed, or template state changed")
    if expected != _contents(data):
        raise VerificationError("the library documents, supporting files, or template bytes changed")


def _check_moved(data: Path) -> None:
    """The library moved to ``sneck``, and the old path still leads to it."""
    moved, earlier = data / "sneck", data / "skills-manager"
    if moved.is_symlink() or not moved.is_dir():
        raise VerificationError("the upgrade did not move the existing library to sneck")
    if not earlier.is_symlink() or earlier.resolve() != moved.resolve():
        raise VerificationError("the old library path does not lead to the moved library")


def verify_upgrade(dist_dir: Path, local_wheel: Path | None = None) -> None:
    candidate, version = _candidate_wheel(dist_dir)
    baseline = _baseline_bytes(local_wheel)
    env = os.environ.copy()
    env["PIP_CONFIG_FILE"] = os.devnull
    with tempfile.TemporaryDirectory(prefix="sneck-upgrade-") as temporary:
        root = Path(temporary).resolve()
        old_wheel = root / BASELINE_NAME
        old_wheel.write_bytes(baseline)
        python = create_install_venv(root / "venv", env=env)
        data, restored, archive = root / "existing", root / "restored", root / "before.tar.gz"
        data.mkdir(mode=0o700)
        restored.mkdir(mode=0o700)
        _install(python, root, env, old_wheel, BASELINE_PROJECT, BASELINE_VERSION)
        _seed(python, root, env, data, archive)
        expected = _contents(data)
        if len(expected) != 7:
            raise VerificationError("the baseline fixture is missing a document, supporting file, or template")
        _install(python, root, env, candidate, PROJECT, version)
        _check_library(python, root, env, data, expected)
        _check_moved(data)
        _cli(python, root, env, restored, "import", str(archive), "--full")
        _check_library(python, root, env, restored, expected)
        print(f"PASS: {BASELINE_VERSION} to {version} preserved an existing library and restored its full backup")
        _install(python, root, env, old_wheel, BASELINE_PROJECT, BASELINE_VERSION)
        # The index was renamed with the library, so the old release starts an
        # empty one; the documented step back is to rebuild it from the files.
        _cli(python, root, env, data, "db", "rebuild", module=BASELINE_MODULE)
        _check_library(python, root, env, data, expected, module=BASELINE_MODULE)
        print(f"PASS: {BASELINE_VERSION} reopened the original library after reinstall and db rebuild")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-dir", required=True, type=Path)
    parser.add_argument("--baseline-wheel", type=Path, help="local copy of the pinned public wheel")
    args = parser.parse_args(argv)
    try:
        verify_upgrade(args.dist_dir, args.baseline_wheel)
    except (OSError, RuntimeError, ValueError, HTTPException, subprocess.SubprocessError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
