#!/usr/bin/env python3
"""Compare public PyPI downloads to the exact artifacts from the release build."""

from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import check_package_data  # noqa: E402  (repository-root module)

PROJECT = "skill-control-plane"
METADATA_LIMIT = 512 * 1024
ARTIFACT_LIMIT = 64 * 1024 * 1024
ATTEMPTS = 5


class VerificationError(ValueError):
    """The release could not be verified."""


class PublicationPending(VerificationError):
    """PyPI has yet to list every expected file."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_limited(url, limit, opener):
    with opener.open(url, timeout=15) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise VerificationError("PyPI response exceeds the expected size")
    return payload


def _local_artifacts(directory, *, require_platform_wheels: bool = False):
    try:
        found = check_package_data.discover_distribution_set(
            directory, require_platform=require_platform_wheels)
    except AssertionError as exc:
        raise VerificationError(str(exc)) from exc
    paths = [found.pure_wheel, *[path for _tag, path in found.platform_wheels], found.sdist]
    result = {}
    for path in paths:
        size = path.stat().st_size
        if not 0 < size <= ARTIFACT_LIMIT:
            raise VerificationError("built artifact size is outside the verification limit")
        with path.open("rb") as artifact:
            digest = hashlib.file_digest(artifact, "sha256").hexdigest()
        result[path.name] = size, digest
    return result


def _release_files(version, expected, opener):
    payload = read_limited(f"https://pypi.org/pypi/{PROJECT}/{quote(version, safe='')}/json", METADATA_LIMIT, opener)
    try:
        obj = json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise VerificationError("invalid PyPI release metadata") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("urls"), list):
        raise VerificationError("PyPI release metadata lacks an artifact list")
    files = {}
    for row in obj["urls"]:
        name = row.get("filename") if isinstance(row, dict) else None
        if not isinstance(name, str) or name not in expected or name in files:
            raise VerificationError("PyPI lists an unexpected or duplicate artifact")
        files[name] = row
    return files


def verify_release(directory: Path, version: str, *, opener=None,
                   require_platform_wheels: bool = False) -> tuple[str, ...]:
    if not re.fullmatch(r"[0-9][A-Za-z0-9.!+-]{0,63}", version):
        raise VerificationError("invalid PyPI release version")
    expected = _local_artifacts(
        directory, require_platform_wheels=require_platform_wheels)
    opener = opener if opener is not None else build_opener(NoRedirect())
    files = _release_files(version, expected, opener)
    if files.keys() != expected.keys():
        raise PublicationPending("PyPI has not yet listed all expected release files")
    for name, (size, digest) in expected.items():
        entry = files[name]
        if entry.get("yanked") is True:
            raise VerificationError(f"PyPI has yanked {name}")
        published_hash = entry.get("digests")
        if (not isinstance(published_hash, dict) or published_hash.get("sha256") != digest
                or entry.get("size") != size):
            raise VerificationError(f"PyPI metadata differs from the tested artifact {name}")
        url = entry.get("url")
        parsed = urlsplit(url) if isinstance(url, str) else None
        if parsed is None or parsed.scheme != "https" or parsed.netloc != "files.pythonhosted.org":
            raise VerificationError("PyPI returned an unexpected download host")
        actual = read_limited(url, size, opener)
        if len(actual) != size or hashlib.sha256(actual).hexdigest() != digest:
            raise VerificationError(f"PyPI download differs from the tested artifact {name}")
    return tuple(expected)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-dir", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--require-platform-wheels", action="store_true")
    args = parser.parse_args(argv)
    for attempt in range(ATTEMPTS):
        try:
            names = verify_release(
                args.dist_dir, args.version,
                require_platform_wheels=args.require_platform_wheels)
        except HTTPError as exc:
            retry = exc.code in {404, 429, 500, 502, 503, 504}
            message = f"PyPI request failed with HTTP {exc.code}"
            exc.close()
        except (PublicationPending, URLError, TimeoutError) as exc:
            retry, message = True, str(exc)
        except (OSError, ValueError, HTTPException) as exc:
            retry, message = False, str(exc)
        else:
            for name in names:
                print(f"PASS: PyPI download matches tested artifact {name}")
            return 0
        if not retry or attempt + 1 == ATTEMPTS:
            print(f"FAIL: {message}", file=sys.stderr)
            return 1
        time.sleep(5)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
