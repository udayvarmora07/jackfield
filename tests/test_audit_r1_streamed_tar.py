"""Tar caps apply while reading, not after ``getmembers()``.

The tests pin a bounded cost (peak traced memory and wall-clock) rather than a
mechanism, so they hold however the walk is implemented.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import bz2
import gzip
import io
import lzma
import shutil
import tarfile
import tempfile
import time
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

from sneck import archive as archive_module
from sneck.store import Store, StoreError

PEAK_BUDGET = 12 * 1024 * 1024  # bytes of traced allocation during the import
TIME_BUDGET = 10.0  # seconds; generous for slow CI runners


def _dir_header(name: str) -> bytes:
    info = tarfile.TarInfo(name)
    info.type = tarfile.DIRTYPE
    info.mode = 0o755
    return info.tobuf(tarfile.USTAR_FORMAT)


class StreamedTarCaps(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r1-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = Store(self.tmp / "data")
        self.store.init_db()

    def _measure(self, archive: Path) -> tuple[Exception | None, int, float]:
        tracemalloc.start()
        started = time.monotonic()
        error: Exception | None = None
        try:
            self.store.import_(archive)
        except Exception as exc:  # noqa: BLE001 - the type is asserted by callers
            error = exc
        elapsed = time.monotonic() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return error, peak, elapsed

    def test_many_headers_stop_at_the_member_cap(self) -> None:
        archive = self.tmp / "many.tar.bz2"
        with bz2.open(archive, "wb", compresslevel=9) as out:
            out.write(_dir_header("skills/"))
            for index in range(40_000):
                out.write(_dir_header(f"skills/s{index}/"))
            out.write(b"\0" * 1024)
        self.assertLess(archive.stat().st_size, 512 * 1024)
        error, peak, elapsed = self._measure(archive)
        self.assertIsInstance(error, StoreError)
        self.assertIn("too many members", str(error))
        self.assertLess(peak, PEAK_BUDGET, f"peak traced memory {peak} bytes")
        self.assertLess(elapsed, TIME_BUDGET)

    def test_oversized_pax_header_is_refused_before_it_is_read(self) -> None:
        archive = self.tmp / "pax.tar.gz"
        payload = 64 * 1024 * 1024
        info = tarfile.TarInfo("pax")
        info.type = tarfile.XHDTYPE
        info.size = payload
        chunk = b"\0" * (1024 * 1024)
        with gzip.open(archive, "wb", compresslevel=1) as out:
            out.write(info.tobuf(tarfile.USTAR_FORMAT))
            for _ in range(payload // len(chunk)):
                out.write(chunk)
            out.write(b"\0" * 1024)
        error, peak, elapsed = self._measure(archive)
        self.assertIsInstance(error, StoreError)
        self.assertLess(peak, PEAK_BUDGET, f"peak traced memory {peak} bytes")
        self.assertLess(elapsed, TIME_BUDGET)

    def test_extension_size_is_checked_before_initial_or_nested_payload_reads(self) -> None:
        # The nested case is reached during iteration and recursively through
        # a small PAX header; newer tarfile versions bypass fromtarfile there.
        small_pax = tarfile.TarInfo("pax")
        small_pax.type = tarfile.XHDTYPE
        record = b"13 comment=x\n"
        small_pax.size = len(record)
        nested = (_dir_header("skills/") + small_pax.tobuf(tarfile.USTAR_FORMAT)
                  + record.ljust(512, b"\0"))
        path = self.tmp / "header.tar"
        for prefix in (b"", nested):
            for kind in (tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE,
                         tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK):
                with self.subTest(nested=bool(prefix), kind=kind):
                    info = tarfile.TarInfo("extension")
                    info.type = kind
                    info.size = 64 * 1024 * 1024
                    data = prefix + info.tobuf(tarfile.USTAR_FORMAT)
                    path.write_bytes(data)
                    raw = io.BytesIO(data)
                    with patch.object(archive_module, "_open_decompressed", return_value=raw):
                        with self.assertRaisesRegex(archive_module.ArchiveError, "decompressed size"):
                            with archive_module.open_tar(path) as tar:
                                list(tar)
                    self.assertTrue(raw.closed)

    def test_valid_pax_and_gnu_long_names_still_import(self) -> None:
        self.store.create("alpha", "Use when testing extended tar names.")
        companion = "skills/alpha/" + "é" * 70 + ".txt"
        (self.store.data_dir / companion).write_bytes(b"kept")
        exported = self.store.export(self.tmp / "out.tar.gz")
        for fmt in (tarfile.PAX_FORMAT, tarfile.GNU_FORMAT):
            with self.subTest(format=fmt):
                path = self.tmp / f"long-{fmt}.tar"
                with tarfile.open(exported, "r:gz") as source, tarfile.open(path, "w", format=fmt) as out:
                    for member in source:
                        member.pax_headers = {}
                        body = source.extractfile(member) if member.isfile() else None
                        try:
                            out.addfile(member, body)
                        finally:
                            if body is not None:
                                body.close()
                target = Store(self.tmp / f"long-data-{fmt}")
                target.init_db()
                self.assertEqual(target.import_(path)["imported"], ["alpha"])
                self.assertEqual((target.skills_dir / companion.removeprefix("skills/")).read_bytes(), b"kept")

    def test_corrupt_compressed_archives_are_a_clean_store_error(self) -> None:
        payload = _dir_header("skills/") + b"\0" * 1024
        for filename, data in (
            ("bad.tar.bz2", bz2.compress(payload)[:20] + b"\xff" * 64),
            ("bad.tar.xz", lzma.compress(payload)[:16] + b"\x00" * 64),
        ):
            with self.subTest(filename=filename):
                archive = self.tmp / filename
                archive.write_bytes(data)
                with self.assertRaises(StoreError):
                    self.store.import_(archive)

    def test_valid_exports_still_import_in_every_compression(self) -> None:
        self.store.create("alpha", "Use when testing streamed tar imports.")
        exported = self.store.export(self.tmp / "out.tar.gz")
        plain = gzip.decompress(Path(exported).read_bytes())
        variants = {
            "plain.tar": plain,
            "copy.tar.gz": gzip.compress(plain),
            "copy.tar.bz2": bz2.compress(plain),
            "copy.tar.xz": lzma.compress(plain),
        }
        for filename, data in variants.items():
            with self.subTest(filename=filename):
                target = Store(self.tmp / f"data-{filename}")
                target.init_db()
                path = self.tmp / filename
                path.write_bytes(data)
                result = target.import_(path)
                self.assertEqual(result["imported"], ["alpha"])
                self.assertEqual(target.get("alpha")["name"], "alpha")

if __name__ == "__main__":
    unittest.main()
