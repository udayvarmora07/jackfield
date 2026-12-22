"""Choose between the compiled web page and its sources.

``webui/compiled/`` is written by ``tools/webui_build/build.mjs``. It is used
only while its manifest matches every source and every compiled file, so an
edited source shows up on the next reload and a partial copy is never served.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from .file_reads import read_regular_file

COMPILED = "compiled"
MANIFEST = "manifest.json"
_MAX_FILE_BYTES = 8 * 1024 * 1024
_MAX_FILES = 200


def _digest(path: Path) -> str:
    # A checkout that rewrote line endings still holds the same source.
    body = read_regular_file(path, _MAX_FILE_BYTES).replace(b"\r\n", b"\n")
    return hashlib.sha256(body).hexdigest()


def _recorded(webui: Path) -> dict[Path, str]:
    """Every file the manifest names, with its recorded digest."""
    try:
        manifest = json.loads(read_regular_file(webui / COMPILED / MANIFEST, _MAX_FILE_BYTES))
    except RecursionError:
        raise ValueError("unreadable manifest") from None
    inputs, outputs = manifest["inputs"], manifest["outputs"]
    if manifest["version"] != 1 or "index.html" not in inputs or "index.html" not in outputs:
        raise ValueError("unknown manifest")
    if len(inputs) + len(outputs) > _MAX_FILES:
        raise ValueError("too many files")
    return {
        **{webui / name: digest for name, digest in inputs.items()},
        **{webui / COMPILED / name: digest for name, digest in outputs.items()},
    }


def _stamps(paths) -> tuple:
    stats = [os.stat(path) for path in paths]
    return tuple((s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) for s in stats)


class CompiledPage:
    """Remembers one verdict and re-checks it whenever a file's stamp changes."""

    def __init__(self, webui: Path) -> None:
        self._webui = webui
        self._lock = threading.Lock()
        self._paths: list[Path] = []
        self._seen: tuple | None = None
        self._current = False

    def index(self) -> Path | None:
        """The compiled page, or ``None`` when the sources must be served."""
        with self._lock:
            try:
                if self._seen is None or self._seen != _stamps(self._paths):
                    self._check()
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self._seen, self._current = None, False
            return self._webui / COMPILED / "index.html" if self._current else None

    def _check(self) -> None:
        recorded = _recorded(self._webui)
        self._paths = [self._webui / COMPILED / MANIFEST, *recorded]
        seen = _stamps(self._paths)
        self._current = all(_digest(path) == digest for path, digest in recorded.items())
        self._seen = seen
