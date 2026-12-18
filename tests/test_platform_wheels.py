"""Offline tests for platform wheels, the native picker binary and release sets.

The fixtures write synthetic ELF, Mach-O and PE headers so the suite never
needs Rust, a real compiler or a native host. All archive checks use real
repository bytes for the packaged data they verify (SEC-9).
"""

from __future__ import annotations

import base64
import csv
import email.parser
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import check_package_data
from tools import build_platform_wheels, sbom, verify_published, verify_upgrade

ROOT = Path(__file__).resolve().parent.parent
BUILDER = ROOT / "tools" / "build_platform_wheels.py"
_VENDORED_VUE = (ROOT / check_package_data.VUE_MEMBER).read_bytes()
_LICENSE = (ROOT / "LICENSE").read_bytes()
_METADATA = (
    b"Metadata-Version: 2.4\n"
    b"Name: skill-control-plane\n"
    b"Version: 1.0.1\n"
    b"License-Expression: MIT\n"
    b"License-File: LICENSE\n"
    b"\n"
)
_PURE_WHEEL = "skill_control_plane-1.0.1-py3-none-any.whl"
_SDIST = "skill_control_plane-1.0.1.tar.gz"
_SDIST_ROOT = "skill_control_plane-1.0.1/"
_CRATE_VERSION = "0.9.0"
_PICKER_DATA = b"synthetic rankB tables payload for tests\n"
_PICKER_DATA_SHA = hashlib.sha256(_PICKER_DATA).hexdigest()
_PICKER_NOTICE = (
    "# Notices for the data embedded in `rankb.bin`\n\n"
    f"`rankb.bin` (SHA-256\n`{_PICKER_DATA_SHA}`,\n{len(_PICKER_DATA)} bytes)\n"
).encode("utf-8")
_PICKER_NOTICE_MEMBER = "skill_control_plane-1.0.1.dist-info/licenses/NOTICE.md"
_SDIST_NOTICE = "native/sneck-pick/data/NOTICE.md"
_SDIST_DATA = "native/sneck-pick/data/rankb.bin"
_PLATFORM_ORDER = (
    "manylinux_2_17_x86_64",
    "musllinux_1_2_x86_64",
    "manylinux_2_17_aarch64",
    "musllinux_1_2_aarch64",
    "macosx_10_13_x86_64",
    "macosx_11_0_arm64",
    "win_amd64",
    "win_arm64",
)


def make_elf(machine: int = 62, *, interp: bool = False, dynamic: bool = False,
             needed: bool = False, truncate: int | None = None) -> bytes:
    """Build a minimal ELF64 little-endian header with optional program headers."""
    entries = [(1, 0, 0, 0, 0)]  # PT_LOAD: type, flags, offset, filesz, memsz
    if interp:
        entries.append((3, 4, 0, 0, 0))  # PT_INTERP
    dynamic_entries = b""
    if dynamic or needed:
        payload = b""
        if needed:
            payload += struct.pack("<QQ", 1, 1)  # DT_NEEDED
        payload += struct.pack("<QQ", 0, 0)  # DT_NULL
        dynamic_entries = payload
        dynamic_offset = 64 + 56 * (len(entries) + 1)
        entries.append((2, 6, dynamic_offset, len(payload), len(payload)))  # PT_DYNAMIC
    phnum = len(entries)
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2  # ELFCLASS64
    header[5] = 1  # little endian
    header[6] = 1  # version
    struct.pack_into("<HHI", header, 16, 3, machine, 1)
    struct.pack_into("<QQQ", header, 24, 0, 64, 0)
    struct.pack_into("<IHHHHHH", header, 48, 0, 64, 56, phnum, 0, 0, 0)
    phdrs = bytearray()
    for kind, flags, offset, filesz, memsz in entries:
        block = bytearray(56)
        struct.pack_into("<II", block, 0, kind, flags)
        struct.pack_into("<QQQQQQ", block, 8, offset, 0, 0, filesz, memsz, 8)
        phdrs += block
    data = bytes(header) + bytes(phdrs) + dynamic_entries
    return data if truncate is None else data[:truncate]


def make_macho(cpu_type: int = 0x01000007, *, subtype: int | None = None,
               truncate: int | None = None) -> bytes:
    if subtype is None:
        subtype = 3 if cpu_type == 0x01000007 else 0
    data = struct.pack("<IIIIIIII", 0xFEEDFACF, cpu_type, subtype, 2, 0, 0, 0, 0)
    return data if truncate is None else data[:truncate]


def make_fat_macho(cpu_type: int = 0x0100000C, *, subtype: int = 0,
                   fat64: bool = False, truncate: int | None = None) -> bytes:
    magic = 0xCAFEBABF if fat64 else 0xCAFEBABE
    entry = (struct.pack(">IIQQII", cpu_type, subtype, 0, 0, 0, 0) if fat64
             else struct.pack(">IIIII", cpu_type, subtype, 0, 0, 0))
    data = struct.pack(">II", magic, 1) + entry
    return data if truncate is None else data[:truncate]


def make_pe(machine: int = 0x8664, *, optional_size: int = 0xF0,
            truncate: int | None = None) -> bytes:
    data = bytearray(0x100)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 0x84, machine, 0, 0, 0, 0, optional_size, 0x22)
    struct.pack_into("<H", data, 0x98, 0x20B)
    return bytes(data) if truncate is None else bytes(data[:truncate])


def platform_binary(tag: str) -> bytes:
    if tag in ("manylinux_2_17_x86_64", "musllinux_1_2_x86_64"):
        return make_elf(62)
    if tag in ("manylinux_2_17_aarch64", "musllinux_1_2_aarch64"):
        return make_elf(183)
    if tag == "macosx_10_13_x86_64":
        return make_macho(0x01000007)
    if tag == "macosx_11_0_arm64":
        return make_macho(0x0100000C)
    if tag == "win_amd64":
        return make_pe(0x8664)
    if tag == "win_arm64":
        return make_pe(0xAA64)
    raise AssertionError(tag)


def record_digest(data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return "sha256=" + digest


def wheel_members() -> dict[str, bytes]:
    members = {"skillsmgr/__init__.py": b"# synthetic package\n"}
    members.update({
        name: (_VENDORED_VUE if name == check_package_data.VUE_MEMBER else b"asset")
        for name in check_package_data.expected_webui_members()
    })
    for name in (check_package_data.MARKDOWN_MEMBER, check_package_data.MARKDOWN_NOTICES,
                 check_package_data.LUCIDE_NOTICES):
        members[name] = (ROOT / name).read_bytes()
    for name in ("skills-mgr.bash", "_skills-mgr"):
        path = ROOT / "skillsmgr" / "completions" / name
        members[f"skillsmgr/completions/{name}"] = path.read_bytes()
    root = ROOT / "skillsmgr" / "examples"
    members.update({
        (Path("skillsmgr") / "examples" / path.relative_to(root)).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*")) if path.is_file()
    })
    return members


def sdist_members() -> dict[str, bytes]:
    members = {_SDIST_ROOT + name: data for name, data in wheel_members().items()}
    members[_SDIST_ROOT + "PKG-INFO"] = _METADATA
    members[_SDIST_ROOT + "LICENSE"] = _LICENSE
    members[_SDIST_ROOT + "native/sneck-pick/Cargo.toml"] = (
        f'[package]\nname = "sneck-pick"\nversion = "{_CRATE_VERSION}"\n'.encode()
    )
    members[_SDIST_ROOT + "native/sneck-pick/Cargo.lock"] = b"version = 3\n"
    members[_SDIST_ROOT + "native/sneck-pick/src/main.rs"] = b"fn main() {}\n"
    members[_SDIST_ROOT + _SDIST_NOTICE] = _PICKER_NOTICE
    members[_SDIST_ROOT + _SDIST_DATA] = _PICKER_DATA
    return members


def pure_wheel_members() -> dict[str, bytes]:
    stem = "skill_control_plane-1.0.1.dist-info"
    members = dict(wheel_members())
    members[f"{stem}/METADATA"] = _METADATA
    members[f"{stem}/licenses/LICENSE"] = _LICENSE
    members[f"{stem}/WHEEL"] = (
        b"Wheel-Version: 1.0\nGenerator: setuptools (84.1.0)\n"
        b"Root-Is-Purelib: true\nTag: py3-none-any\n\n"
    )
    record = [f"{name},{record_digest(data)},{len(data)}" for name, data in sorted(members.items())]
    record.append(f"{stem}/RECORD,,")
    members[f"{stem}/RECORD"] = ("\n".join(record) + "\n").encode()
    return members


def write_zip(path: Path, members: dict[str, bytes], *, modes: dict[str, int] | None = None,
              timestamp: tuple[int, int, int, int, int, int] = (2026, 1, 1, 0, 0, 0)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=timestamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            mode = (modes or {}).get(name, 0o100644)
            info.external_attr = mode << 16
            archive.writestr(info, data)
    return path


def write_sdist(path: Path, members: dict[str, bytes] | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, "w:gz") as archive:
        for name, data in sorted((members or sdist_members()).items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 0
            archive.addfile(info, io.BytesIO(data))
    return path


def write_pure_wheel(path: Path, members: dict[str, bytes] | None = None) -> Path:
    return write_zip(path, pure_wheel_members() if members is None else members)


def write_binary(root: Path, tag: str, data: bytes | None = None) -> Path:
    path = root / f"sneck-pick-{tag}"
    path.write_bytes(platform_binary(tag) if data is None else data)
    return path


def build_wheel(pure: Path, binary: Path, tag: str, out: Path, *,
                notice: Path | bytes | None = b"default") -> Path:
    if notice == b"default":
        with tempfile.TemporaryDirectory() as temp:
            notice_path = Path(temp) / "NOTICE.md"
            notice_path.write_bytes(_PICKER_NOTICE)
            return build_platform_wheels.build_platform_wheel(
                pure, binary, [tag], out, notice=notice_path)
    if isinstance(notice, bytes):
        with tempfile.TemporaryDirectory() as temp:
            notice_path = Path(temp) / "NOTICE.md"
            notice_path.write_bytes(notice)
            return build_platform_wheels.build_platform_wheel(
                pure, binary, [tag], out, notice=notice_path)
    if notice is None:
        return build_platform_wheels.build_platform_wheel(pure, binary, [tag], out)
    return build_platform_wheels.build_platform_wheel(pure, binary, [tag], out, notice=notice)


def read_wheel(path: Path) -> tuple[dict[str, bytes], dict[str, zipfile.ZipInfo]]:
    files: dict[str, bytes] = {}
    infos: dict[str, zipfile.ZipInfo] = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.filename.endswith("/"):
                continue
            files[info.filename] = archive.read(info)
            infos[info.filename] = info
    return files, infos


def rewrite_zip(path: Path, mutate) -> None:
    files, infos = read_wheel(path)
    changed = dict(files)
    result = mutate(changed, dict(infos))
    entries = changed if result is None else result
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=infos.get(name, zipfile.ZipInfo("x", (2026, 1, 1, 0, 0, 0))).date_time)
            info.create_system = 3
            old = infos.get(name)
            if isinstance(data, tuple):
                data, mode = data
            else:
                mode = (old.external_attr >> 16) if old is not None else 0o100644
            info.external_attr = mode << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)


def refresh_record(path: Path) -> None:
    files, _infos = read_wheel(path)
    names = [name for name in files if name.endswith(".dist-info/RECORD")]
    record = names[0]
    lines = [
        f"{name},{record_digest(files[name])},{len(files[name])}"
        for name in sorted(files) if name != record
    ]
    lines.append(f"{record},,")
    payload = ("\n".join(lines) + "\n").encode()

    def mutate(changed, _infos):
        changed[record] = payload

    rewrite_zip(path, mutate)


def release_dist(root: Path, tags: tuple[str, ...] = _PLATFORM_ORDER, *,
                 include_sdist: bool = True) -> dict[str, Path]:
    root.mkdir(parents=True, exist_ok=True)
    pure = write_pure_wheel(root / _PURE_WHEEL)
    sdist = write_sdist(root / _SDIST) if include_sdist else root / _SDIST
    bin_dir = root.parent / f".{root.name}-bins"
    bin_dir.mkdir(exist_ok=True)
    paths = {"pure": pure, "sdist": sdist}
    for tag in tags:
        binary = write_binary(bin_dir, tag)
        out = root / f"skill_control_plane-1.0.1-py3-none-{tag}.whl"
        build_wheel(pure, binary, tag, out)
        paths[tag] = out
    return paths


class PlatformBinaryHeaderTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)
        self.pure = write_pure_wheel(self.root / _PURE_WHEEL)

    def test_refuses_wrong_architecture_or_format_for_a_tag(self):
        cases = (
            ("manylinux_2_17_aarch64", make_elf(62)),
            ("musllinux_1_2_aarch64", make_elf(62)),
            ("macosx_11_0_arm64", make_macho(0x01000007)),
            ("macosx_10_13_x86_64", make_elf(62)),
            ("win_amd64", make_pe(0xAA64)),
            ("win_arm64", make_macho(0x0100000C)),
        )
        for index, (tag, payload) in enumerate(cases):
            with self.subTest(tag=tag):
                binary = self.root / f"binary-{index}"
                binary.write_bytes(payload)
                out = self.root / f"out-{index}.whl"
                with self.assertRaises((build_platform_wheels.PlatformWheelError, ValueError)):
                    build_wheel(self.pure, binary, tag, out)
                self.assertFalse(out.exists())

    def test_refuses_unknown_tags(self):
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        for tag in ("linux_x86_64", "musllinux_1_1_x86_64", "cp312-cp312-manylinux_2_17_x86_64"):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, "unknown platform tag"):
                build_wheel(self.pure, binary, tag, self.root / "out.whl")

    def test_refuses_truncated_headers(self):
        cases = (
            ("manylinux_2_17_x86_64", make_elf(62, truncate=10), "ELF"),
            ("manylinux_2_17_x86_64", make_elf(62, truncate=80), "ELF"),
            ("macosx_11_0_arm64", make_macho(0x0100000C, truncate=2), "Mach-O"),
            ("win_amd64", make_pe(0x8664, truncate=0x90), "PE"),
            ("win_amd64", b"MZ" + b"\0" * 62, "PE"),
        )
        for index, (tag, payload, word) in enumerate(cases):
            with self.subTest(index=index):
                binary = self.root / f"truncated-{index}"
                binary.write_bytes(payload)
                out = self.root / f"truncated-{index}.whl"
                with self.assertRaises((ValueError, OSError)) as caught:
                    build_wheel(self.pure, binary, tag, out)
                self.assertIn(word, str(caught.exception))
                self.assertFalse(out.exists())

    def test_refuses_dynamic_elf_for_both_linux_tags(self):
        dynamic = write_binary(self.root, "dynamic", make_elf(62, interp=True))
        for tag in ("musllinux_1_2_x86_64", "manylinux_2_17_x86_64"):
            with self.subTest(tag=tag):
                out = self.root / f"{tag}.whl"
                with self.assertRaisesRegex(ValueError, "dynamically linked"):
                    build_wheel(self.pure, dynamic, tag, out)
                self.assertFalse(out.exists())

    def test_linux_refuses_dt_needed_but_accepts_static_pie(self):
        needed = write_binary(self.root, "needed", make_elf(62, needed=True))
        for tag in ("musllinux_1_2_x86_64", "manylinux_2_17_x86_64"):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, "dynamically linked"):
                build_wheel(self.pure, needed, tag, self.root / f"needed-{tag}.whl")
        static_pie = write_binary(self.root, "static-pie", make_elf(62, dynamic=True))
        for tag in ("musllinux_1_2_x86_64", "manylinux_2_17_x86_64"):
            with self.subTest(tag=tag):
                out = self.root / f"static-{tag}.whl"
                build_wheel(self.pure, static_pie, tag, out)
                self.assertTrue(out.is_file())

    def test_macho_subtypes_and_pe_optional_header_size_are_checked(self):
        for tag, cpu, subtype in (
            ("macosx_11_0_arm64", 0x0100000C, 0),
            ("macosx_11_0_arm64", 0x0100000C, 1),
            ("macosx_10_13_x86_64", 0x01000007, 3),
        ):
            with self.subTest(tag=tag, subtype=subtype):
                binary = write_binary(self.root, f"macho-{subtype}",
                                      make_macho(cpu, subtype=subtype))
                out = self.root / f"macho-{subtype}-{tag}.whl"
                build_wheel(self.pure, binary, tag, out)
                self.assertTrue(out.is_file())
        for tag, cpu, subtype in (
            ("macosx_11_0_arm64", 0x0100000C, 2),
            ("macosx_10_13_x86_64", 0x01000007, 0),
        ):
            with self.subTest(tag=tag, subtype=subtype):
                binary = write_binary(self.root, f"bad-macho-{subtype}",
                                      make_macho(cpu, subtype=subtype))
                out = self.root / f"bad-macho-{subtype}.whl"
                with self.assertRaisesRegex(ValueError, "Mach-O"):
                    build_wheel(self.pure, binary, tag, out)
                self.assertFalse(out.exists())
        fat = write_binary(self.root, "fat-arm",
                           make_fat_macho(0x0100000C, subtype=1))
        build_wheel(self.pure, fat, "macosx_11_0_arm64", self.root / "fat-ok.whl")
        bad_fat = write_binary(self.root, "bad-fat-arm",
                               make_fat_macho(0x0100000C, subtype=2))
        with self.assertRaisesRegex(ValueError, "Mach-O"):
            build_wheel(self.pure, bad_fat, "macosx_11_0_arm64", self.root / "fat-bad.whl")
        bad_fat64 = write_binary(self.root, "bad-fat-x86",
                                 make_fat_macho(0x01000007, subtype=0, fat64=True))
        with self.assertRaisesRegex(ValueError, "Mach-O"):
            build_wheel(self.pure, bad_fat64, "macosx_10_13_x86_64", self.root / "fat64-bad.whl")
        for optional_size in (0, 1):
            with self.subTest(optional_size=optional_size):
                binary = write_binary(self.root, f"pe-opt-{optional_size}",
                                      make_pe(0x8664, optional_size=optional_size))
                out = self.root / f"pe-opt-{optional_size}.whl"
                with self.assertRaisesRegex(ValueError, "PE"):
                    build_wheel(self.pure, binary, "win_amd64", out)
                self.assertFalse(out.exists())

    def test_refuses_a_wheel_that_already_holds_a_binary(self):
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        platform = build_wheel(self.pure, binary, "manylinux_2_17_x86_64", self.root / "platform.whl")
        with self.assertRaisesRegex(ValueError, "already holds|already contains|pure"):
            build_wheel(platform, binary, "manylinux_2_17_x86_64", self.root / "again.whl")
        self.assertFalse((self.root / "again.whl").exists())
        members = pure_wheel_members()
        members["skill_control_plane-1.0.1.data/scripts/sneck-pick"] = b"binary"
        contaminated = write_zip(self.root / _PURE_WHEEL, members)
        with self.assertRaisesRegex(ValueError, "already holds|already contains|scripts"):
            build_wheel(contaminated, binary, "manylinux_2_17_x86_64", self.root / "third.whl")
        self.assertFalse((self.root / "third.whl").exists())

    def test_refuses_path_traversal_and_unsafe_member_names(self):
        unsafe = (
            "../evil",
            "/absolute",
            "a/../../b",
            "skillsmgr\\evil",
            "C:/evil",
            "a//b",
            "a/./b",
            "bad\x00name",
            "skillsmgr/CON",
            "skillsmgr/con.txt",
            "skillsmgr/NUL.tar",
            "skillsmgr/COM1.log",
            "skillsmgr/LPT9",
            "skillsmgr/trailing.",
            "skillsmgr/trailing ",
        )
        for index, bad in enumerate(unsafe):
            with self.subTest(name=bad):
                members = pure_wheel_members()
                members[bad] = b"payload"
                wheel = write_zip(self.root / f"unsafe-{index}.whl", members)
                out = self.root / f"unsafe-{index}-out.whl"
                with self.assertRaisesRegex(ValueError, "unsafe|path|member"):
                    build_wheel(wheel, write_binary(self.root, "manylinux_2_17_x86_64"),
                                "manylinux_2_17_x86_64", out)
                self.assertFalse(out.exists())

    def test_refuses_casefold_and_nfc_member_name_collisions(self):
        for label, extra in (
            ("casefold", "skillsmgr/webui/INDEX.html"),
            ("nfc", "skillsmgr/webui/cafe\u0301.css"),
        ):
            with self.subTest(label=label):
                members = pure_wheel_members()
                if label == "nfc":
                    members["skillsmgr/webui/caf\u00e9.css"] = b"asset"
                members[extra] = b"asset"
                wheel = write_zip(self.root / f"collision-{label}.whl", members)
                out = self.root / f"collision-{label}-out.whl"
                with self.assertRaisesRegex(ValueError, "collision"):
                    build_wheel(wheel, write_binary(self.root, "manylinux_2_17_x86_64"),
                                "manylinux_2_17_x86_64", out)
                self.assertFalse(out.exists())

    def test_refuses_output_that_would_overwrite_the_input_wheel(self):
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        before = self.pure.read_bytes()
        with self.assertRaises(ValueError):
            build_wheel(self.pure, binary, "manylinux_2_17_x86_64", self.pure)
        self.assertEqual(self.pure.read_bytes(), before)


class PlatformWheelOutputTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)
        self.pure = write_pure_wheel(self.root / _PURE_WHEEL)

    def test_wheel_metadata_is_spec_valid_for_email_parser(self):
        original_pure = self.pure.read_bytes()
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        out = build_wheel(self.pure, binary, "manylinux_2_17_x86_64", self.root / "platform.whl")
        files, infos = read_wheel(out)
        stem = "skill_control_plane-1.0.1.dist-info"
        self.assertEqual(self.pure.read_bytes(), original_pure)
        pure_files, _ = read_wheel(self.pure)
        self.assertNotIn(_PICKER_NOTICE_MEMBER, pure_files)
        self.assertEqual(files[_PICKER_NOTICE_MEMBER], _PICKER_NOTICE)
        self.assertEqual(infos[_PICKER_NOTICE_MEMBER].external_attr >> 16, 0o100644)
        metadata = email.parser.BytesParser().parsebytes(files[f"{stem}/METADATA"])
        self.assertEqual(metadata.get_all("License-File"), ["LICENSE", "NOTICE.md"])
        self.assertIn(b"License-File: NOTICE.md\n", files[f"{stem}/METADATA"])
        raw = files[f"{stem}/WHEEL"]
        self.assertEqual(
            raw.splitlines(),
            [
                b"Wheel-Version: 1.0",
                b"Generator: sneck-build-platform-wheels",
                b"Root-Is-Purelib: true",
                b"Tag: py3-none-manylinux_2_17_x86_64",
            ],
        )
        parsed = email.parser.BytesParser().parsebytes(raw)
        self.assertEqual(parsed.defects, [])
        self.assertEqual(
            parsed.keys(),
            ["Wheel-Version", "Generator", "Root-Is-Purelib", "Tag"],
        )
        self.assertEqual(parsed.get("Wheel-Version"), "1.0")
        self.assertEqual(parsed.get("Root-Is-Purelib"), "true")
        self.assertEqual(parsed.get_all("Tag"), ["py3-none-manylinux_2_17_x86_64"])
        member = "skill_control_plane-1.0.1.data/scripts/sneck-pick"
        self.assertEqual(files[member], binary.read_bytes())
        self.assertEqual(infos[member].external_attr >> 16, 0o100755)
        record = files[f"{stem}/RECORD"].decode("utf-8").splitlines()
        rows = {row[0]: row for row in csv.reader(record)}
        self.assertEqual(set(rows), set(files))
        self.assertEqual(rows[f"{stem}/RECORD"][1:], ["", ""])
        for name, data in files.items():
            if name == f"{stem}/RECORD":
                continue
            self.assertEqual(rows[name][1], record_digest(data))
            self.assertEqual(rows[name][2], str(len(data)))

    def test_multiple_tags_write_one_tag_line_each(self):
        binary = write_binary(self.root, "static-x86", make_elf(62))
        out = self.root / "multi.whl"
        build_platform_wheels.build_platform_wheel(
            self.pure, binary, ["manylinux_2_17_x86_64", "musllinux_1_2_x86_64"], out)
        files, _ = read_wheel(out)
        raw = files["skill_control_plane-1.0.1.dist-info/WHEEL"]
        parsed = email.parser.BytesParser().parsebytes(raw)
        self.assertEqual(
            parsed.keys(),
            ["Wheel-Version", "Generator", "Root-Is-Purelib", "Tag", "Tag"],
        )
        self.assertEqual(parsed.get_all("Tag"), [
            "py3-none-manylinux_2_17_x86_64",
            "py3-none-musllinux_1_2_x86_64",
        ])
        self.assertNotIn(b"\n\n", raw)

    def test_out_dir_derives_one_filename_per_tag_and_windows_uses_exe(self):
        out_dir = self.root / "dist"
        for tag in ("win_amd64", "win_arm64"):
            binary = write_binary(self.root, tag)
            build_platform_wheels.build_platform_wheels(
                self.pure, binary, [tag], out_dir)
        for tag in ("win_amd64", "win_arm64"):
            path = out_dir / f"skill_control_plane-1.0.1-py3-none-{tag}.whl"
            self.assertTrue(path.is_file(), path)
            files, infos = read_wheel(path)
            member = "skill_control_plane-1.0.1.data/scripts/sneck-pick.exe"
            self.assertIn(member, files)
            self.assertNotIn("skill_control_plane-1.0.1.data/scripts/sneck-pick", files)
            self.assertEqual(infos[member].external_attr >> 16, 0o100755)
            parsed = email.parser.BytesParser().parsebytes(
                files["skill_control_plane-1.0.1.dist-info/WHEEL"])
            self.assertEqual(parsed.get_all("Tag"), [f"py3-none-{tag}"])

    def test_repeated_run_is_byte_identical_and_uses_source_date_epoch(self):
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        first = self.root / "first.whl"
        second = self.root / "second.whl"
        env = mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "1767225600"})
        with env:
            build_wheel(self.pure, binary, "manylinux_2_17_x86_64", first)
            build_wheel(self.pure, binary, "manylinux_2_17_x86_64", second)
            build_wheel(self.pure, binary, "manylinux_2_17_x86_64", first)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(first) as archive:
            for info in archive.infolist():
                self.assertEqual(info.date_time, (2026, 1, 1, 0, 0, 0))
                self.assertEqual(info.create_system, 3)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SOURCE_DATE_EPOCH", None)
            third = self.root / "third.whl"
            fourth = self.root / "fourth.whl"
            build_wheel(self.pure, binary, "manylinux_2_17_x86_64", third)
            build_wheel(self.pure, binary, "manylinux_2_17_x86_64", fourth)
        self.assertEqual(third.read_bytes(), fourth.read_bytes())
        with zipfile.ZipFile(third) as archive:
            self.assertEqual(archive.infolist()[0].date_time, (1980, 1, 1, 0, 0, 0))

    def test_invalid_source_date_epoch_is_clean_failure(self):
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        out = self.root / "bad-epoch.whl"
        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "yesterday"}):
            with self.assertRaises(ValueError):
                build_wheel(self.pure, binary, "manylinux_2_17_x86_64", out)
        self.assertFalse(out.exists())

    def test_cli_packs_and_fails_cleanly_on_bad_binary(self):
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        out = self.root / "cli.whl"
        result = subprocess.run(
            [sys.executable, str(BUILDER), "--pure-wheel", str(self.pure),
             "--binary", str(binary), "--tag", "manylinux_2_17_x86_64", "--out", str(out)],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(out.is_file())
        bad = self.root / "wrong-arch"
        bad.write_bytes(make_elf(183))
        bad_out = self.root / "bad.whl"
        result = subprocess.run(
            [sys.executable, str(BUILDER), "--pure-wheel", str(self.pure),
             "--binary", str(bad), "--tag", "manylinux_2_17_x86_64", "--out", str(bad_out)],
            capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match", result.stderr)
        self.assertFalse(bad_out.exists())

    def test_cli_reports_zip_decompression_failures_cleanly(self):
        import zlib
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        for exception in (zlib.error("corrupt stream"), EOFError("short read"),
                          RuntimeError("bad encrypted member")):
            with self.subTest(exception=type(exception).__name__):
                stderr = io.StringIO()
                with mock.patch.object(build_platform_wheels, "build_platform_wheel",
                                       side_effect=exception), redirect_stderr(stderr):
                    code = build_platform_wheels.main([
                        "--pure-wheel", str(self.pure), "--binary", str(binary),
                        "--tag", "manylinux_2_17_x86_64", "--out", str(self.root / "out.whl"),
                    ])
                self.assertEqual(code, 1)
                self.assertIn("build_platform_wheels:", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())


class MultiWheelGateTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)

    def test_full_set_passes_and_missing_extra_duplicate_fail(self):
        dist = self.root / "dist"
        paths = release_dist(dist)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 0)
        missing = paths["win_arm64"]
        missing.unlink()
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("missing", stderr.getvalue().lower())
        paths["win_arm64"] = build_wheel(
            paths["pure"], write_binary(self.root, "win_arm64"), "win_arm64",
            dist / "skill_control_plane-1.0.1-py3-none-win_arm64.whl")
        extra = dist / "skill_control_plane-1.0.1-py3-none-linux_x86_64.whl"
        extra.write_bytes(b"extra")
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("unexpected", stderr.getvalue().lower())
        extra.unlink()
        duplicate = self.root / "duplicate"
        duplicate.mkdir()
        write_pure_wheel(duplicate / _PURE_WHEEL)
        write_pure_wheel(duplicate / "skill_control_plane-1.0.1-py3-none-any-copy.whl")
        write_sdist(duplicate / _SDIST)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=duplicate, require_platform_wheels=True), 1)
        self.assertIn("wheel", stderr.getvalue().lower())

    def test_pure_only_still_passes_unless_platform_wheels_are_required(self):
        dist = self.root / "pure-only"
        release_dist(dist, tags=())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(dist_dir=dist), 0)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("missing", stderr.getvalue().lower())

    def test_platform_wheel_runs_every_existing_security_check(self):
        dist = self.root / "dist"
        release_dist(dist)
        platform = dist / "skill_control_plane-1.0.1-py3-none-win_amd64.whl"
        cases = (
            ("forbidden", lambda files, infos: files.update({"tests/test_store.py": b"x"}), "must never be published"),
            ("vue", lambda files, infos: files.update({check_package_data.VUE_MEMBER: b"/* altered */"}), "sha256"),
            ("markdown", lambda files, infos: files.update({check_package_data.MARKDOWN_MEMBER: b"altered"}), "markdown-it"),
            ("license", lambda files, infos: files.update({"skill_control_plane-1.0.1.dist-info/licenses/LICENSE": b"wrong"}), "LICENSE"),
            ("example", lambda files, infos: files.update({"skillsmgr/examples/sneck-management/SKILL.md": b"tampered"}), "differs from the repository source"),
        )
        for label, mutate, reason in cases:
            with self.subTest(label):
                directory = self.root / label
                directory.mkdir()
                copy = directory / platform.name
                copy.write_bytes(platform.read_bytes())
                rewrite_zip(copy, mutate)
                with self.assertRaisesRegex(AssertionError, reason):
                    check_package_data.inspect_archive(copy)
        # A platform wheel whose common payload differs from the pure wheel is
        # caught only by the whole-set comparison.
        restore = platform.read_bytes()
        rewrite_zip(platform, lambda files, infos: files.update({"skillsmgr/webui/index.html": b"different"}))
        refresh_record(platform)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("differ", stderr.getvalue().lower())
        platform.write_bytes(restore)

    def test_platform_wheel_rejects_missing_executable_bit_and_tampered_record(self):
        pure = write_pure_wheel(self.root / _PURE_WHEEL)
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        wheel_name = "skill_control_plane-1.0.1-py3-none-manylinux_2_17_x86_64.whl"
        wheel = self.root / wheel_name
        build_wheel(pure, binary, "manylinux_2_17_x86_64", wheel)
        member = "skill_control_plane-1.0.1.data/scripts/sneck-pick"

        def copy_named(label):
            directory = self.root / label
            directory.mkdir()
            path = directory / wheel_name
            path.write_bytes(wheel.read_bytes())
            return path

        def strip_exec(files, infos):
            files[member] = (files[member], 0o100644)
            return files

        no_exec = copy_named("no-exec")
        rewrite_zip(no_exec, strip_exec)
        with self.assertRaisesRegex(AssertionError, "executable"):
            check_package_data.inspect_archive(no_exec)

        def tamper_record(files, infos):
            name = "skill_control_plane-1.0.1.dist-info/RECORD"
            lines = files[name].decode().splitlines()
            first = lines[0].split(",")
            first[1] = "sha256=" + base64.urlsafe_b64encode(b"\0" * 32).rstrip(b"=").decode()
            lines[0] = ",".join(first)
            files[name] = ("\n".join(lines) + "\n").encode()
            return files

        bad_record = copy_named("bad-record")
        rewrite_zip(bad_record, tamper_record)
        with self.assertRaisesRegex(AssertionError, "(?i)record"):
            check_package_data.inspect_archive(bad_record)

        def wrong_tag(files, infos):
            name = "skill_control_plane-1.0.1.dist-info/WHEEL"
            files[name] = b"Wheel-Version: 1.0\nGenerator: sneck-build-platform-wheels\nRoot-Is-Purelib: true\n\nTag: py3-none-manylinux_2_17_x86_64\n"
            return files

        bad_wheel = copy_named("bad-wheel")
        rewrite_zip(bad_wheel, wrong_tag)
        with self.assertRaises(AssertionError):
            check_package_data.inspect_archive(bad_wheel)

        def wrong_binary(files, infos):
            files[member] = (make_elf(183), 0o100755)
            return files

        bad_binary = copy_named("bad-binary")
        rewrite_zip(bad_binary, wrong_binary)
        with self.assertRaisesRegex(AssertionError, "does not match|processor|architecture"):
            check_package_data.inspect_archive(bad_binary)

    def test_platform_wheel_must_not_add_or_drop_other_members(self):
        dist = self.root / "dist"
        paths = release_dist(dist)
        platform = paths["manylinux_2_17_x86_64"]
        original = platform.read_bytes()
        rewrite_zip(platform, lambda files, infos: (files.update({"skillsmgr/evil.py": b"x"}), files)[1])
        refresh_record(platform)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("unexpected", stderr.getvalue().lower())
        platform.write_bytes(original)
        rewrite_zip(platform, lambda files, infos: (files.pop("skillsmgr/webui/index.html"), files)[1])
        with self.assertRaises(AssertionError):
            check_package_data.inspect_archive(platform)
        platform.write_bytes(original)
        rewrite_zip(platform, lambda files, infos: files.update({"skillsmgr/__init__.py": b"changed"}))
        refresh_record(platform)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("differ", stderr.getvalue().lower())
        platform.write_bytes(original)

    def test_pure_wheel_tampered_record_and_unsafe_members_fail(self):
        members = pure_wheel_members()
        record = "skill_control_plane-1.0.1.dist-info/RECORD"
        lines = members[record].decode().splitlines()
        first = lines[0].split(",")
        first[1] = "sha256=" + base64.urlsafe_b64encode(b"\0" * 32).rstrip(b"=").decode()
        lines[0] = ",".join(first)
        members[record] = ("\n".join(lines) + "\n").encode()
        wheel = write_zip(self.root / _PURE_WHEEL, members)
        with self.assertRaisesRegex(AssertionError, "(?i)record"):
            check_package_data.inspect_archive(wheel)
        unsafe_members = pure_wheel_members()
        unsafe_members["../escape"] = b"x"
        unsafe = write_zip(self.root / "skill_control_plane-1.0.1-py3-none-any.whl", unsafe_members)
        with self.assertRaisesRegex(AssertionError, "unsafe"):
            check_package_data.read_archive_files(unsafe)

    def test_gate_rejects_unsafe_or_colliding_names_and_metadata_mismatch(self):
        for index, bad in enumerate((
            "skillsmgr/CON", "skillsmgr/name.", "skillsmgr/name ", "skillsmgr/NUL.txt",
        )):
            members = pure_wheel_members()
            members[bad] = b"x"
            wheel = write_zip(self.root / f"bad-name-{index}" / _PURE_WHEEL, members)
            with self.subTest(name=bad), self.assertRaisesRegex(AssertionError, "unsafe"):
                check_package_data.inspect_archive(wheel)
        for label, extra in (
            ("casefold", "skillsmgr/webui/INDEX.html"),
            ("nfc", "skillsmgr/webui/cafe\u0301.css"),
        ):
            members = pure_wheel_members()
            if label == "nfc":
                members["skillsmgr/webui/caf\u00e9.css"] = b"asset"
            members[extra] = b"asset"
            wheel = write_zip(self.root / f"collision-{label}" / _PURE_WHEEL, members)
            with self.subTest(label=label), self.assertRaisesRegex(AssertionError, "collision"):
                check_package_data.inspect_archive(wheel)
        wrong_name = pure_wheel_members()
        wrong_name.pop("skill_control_plane-1.0.1.dist-info/RECORD")
        wrong_name["skill_control_plane-1.0.1.dist-info/METADATA"] = _METADATA.replace(
            b"Name: skill-control-plane", b"Name: other-package")
        wheel = write_zip(self.root / "wrong-name" / _PURE_WHEEL, wrong_name)
        with self.assertRaisesRegex(AssertionError, "METADATA|Name"):
            check_package_data.inspect_archive(wheel)
        wrong_version = pure_wheel_members()
        wrong_version.pop("skill_control_plane-1.0.1.dist-info/RECORD")
        wrong_version["skill_control_plane-1.0.1.dist-info/METADATA"] = _METADATA.replace(
            b"Version: 1.0.1", b"Version: 9.9.9")
        wheel = write_zip(self.root / "wrong-version" / _PURE_WHEEL, wrong_version)
        with self.assertRaisesRegex(AssertionError, "METADATA|Version"):
            check_package_data.inspect_archive(wheel)
        sdist = sdist_members()
        sdist[_SDIST_ROOT + "PKG-INFO"] = _METADATA.replace(
            b"Version: 1.0.1", b"Version: 9.9.9")
        path = write_sdist(self.root / "wrong-sdist" / _SDIST, sdist)
        with self.assertRaisesRegex(AssertionError, "METADATA|Version"):
            check_package_data.inspect_archive(path)

    def test_platform_notice_is_required_and_must_match_the_sdist_notice(self):
        pure = write_pure_wheel(self.root / "base" / _PURE_WHEEL)
        binary = write_binary(self.root, "manylinux_2_17_x86_64")
        wheel_name = "skill_control_plane-1.0.1-py3-none-manylinux_2_17_x86_64.whl"

        def named(label):
            directory = self.root / label
            directory.mkdir()
            return directory / wheel_name

        no_notice = named("no-notice")
        build_wheel(pure, binary, "manylinux_2_17_x86_64", no_notice, notice=None)
        self.assertNotIn(_PICKER_NOTICE_MEMBER, read_wheel(no_notice)[0])
        with self.assertRaisesRegex(AssertionError, "NOTICE|License-File"):
            check_package_data.inspect_archive(no_notice)

        missing = named("missing-notice")
        missing.write_bytes(no_notice.read_bytes())
        with self.assertRaisesRegex(AssertionError, "NOTICE|License-File"):
            check_package_data.inspect_archive(missing)

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "NOTICE.md"
            path.write_bytes(_PICKER_NOTICE)
            good_path = named("good")
            build_platform_wheels.build_platform_wheel(
                pure, binary, ["manylinux_2_17_x86_64"], good_path, notice=path)
        missing_path = self.root / "no-such-notice.md"
        bad = named("bad-notice-path")
        with self.assertRaisesRegex(ValueError, "notice|NOTICE"):
            build_platform_wheels.build_platform_wheel(
                pure, binary, ["manylinux_2_17_x86_64"], bad, notice=missing_path)
        self.assertFalse(bad.exists())

        dist = self.root / "dist"
        paths = release_dist(dist)
        platform = paths["manylinux_2_17_x86_64"]
        rewrite_zip(platform, lambda files, infos: files.update(
            {_PICKER_NOTICE_MEMBER: _PICKER_NOTICE + b"\nchanged\n"}))
        refresh_record(platform)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("notice", stderr.getvalue().lower())
        rewrite_zip(platform, lambda files, infos: (files.pop(_PICKER_NOTICE_MEMBER), files)[1])
        refresh_record(platform)
        with self.assertRaisesRegex(AssertionError, "NOTICE|License-File"):
            check_package_data.inspect_archive(platform)

        pure_members = pure_wheel_members()
        pure_members.pop("skill_control_plane-1.0.1.dist-info/RECORD")
        pure_members[_PICKER_NOTICE_MEMBER] = _PICKER_NOTICE
        contaminated = write_zip(self.root / "pure-notice" / _PURE_WHEEL, pure_members)
        with self.assertRaisesRegex(AssertionError, "NOTICE|pure"):
            check_package_data.inspect_archive(contaminated)

    def test_sdist_picker_data_blob_must_match_notice_hash_when_platform_wheels_exist(self):
        dist = self.root / "dist"
        paths = release_dist(dist)
        original = sdist_members()

        def replace_sdist(members):
            paths["sdist"].unlink()
            write_sdist(paths["sdist"], members)

        tampered = dict(original)
        tampered[_SDIST_ROOT + _SDIST_DATA] = _PICKER_DATA + b"tampered"
        replace_sdist(tampered)
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, require_platform_wheels=True), 1)
        self.assertIn("sha-256", stderr.getvalue().lower())
        for label, name in (("missing-blob", _SDIST_DATA), ("missing-notice", _SDIST_NOTICE)):
            with self.subTest(label=label):
                members = {key: value for key, value in original.items()
                           if not key.endswith(name)}
                replace_sdist(members)
                stderr = io.StringIO()
                with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
                    self.assertEqual(check_package_data.run_check(
                        dist_dir=dist, require_platform_wheels=True), 1)
                self.assertIn("missing", stderr.getvalue().lower())
        pure_only = self.root / "pure-only"
        release_dist(pure_only, tags=())
        members = {key: value for key, value in original.items()
                   if not key.endswith((_SDIST_DATA, _SDIST_NOTICE))}
        (pure_only / _SDIST).unlink()
        write_sdist(pure_only / _SDIST, members)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(dist_dir=pure_only), 0)

    def test_host_platform_tag_matches_expected_runner_tags(self):
        cases = (
            ("linux", "x86_64", ("glibc", "2.39"), "manylinux_2_17_x86_64"),
            ("linux", "aarch64", ("glibc", "2.39"), "manylinux_2_17_aarch64"),
            ("linux", "x86_64", ("musl", "1.2.5"), "musllinux_1_2_x86_64"),
            ("linux", "aarch64", ("musl", "1.2.5"), "musllinux_1_2_aarch64"),
            ("darwin", "arm64", None, "macosx_11_0_arm64"),
            ("darwin", "x86_64", None, "macosx_10_13_x86_64"),
            ("win32", "AMD64", None, "win_amd64"),
            ("win32", "ARM64", None, "win_arm64"),
            ("linux", "riscv64", ("glibc", "2.39"), None),
        )
        for platform_name, machine, libc, expected in cases:
            with self.subTest(platform=platform_name, machine=machine, libc=libc):
                self.assertEqual(
                    check_package_data.host_platform_tag(platform_name, machine, libc),
                    expected)

    def test_install_also_installs_host_platform_wheel_and_checks_version(self):
        dist = self.root / "dist"
        paths = release_dist(dist)
        installed = []

        def fake_clean(artifact, root, **kwargs):
            installed.append(artifact.name)
            return Path(root) / "fake-venv" / "bin" / "python"

        completed = subprocess.CompletedProcess([], 0, "sneck-pick 1.0.1\n", "")
        stderr = io.StringIO()
        with mock.patch.object(check_package_data, "host_platform_tag",
                               return_value="manylinux_2_17_x86_64"), \
                mock.patch.object(check_package_data, "clean_install", side_effect=fake_clean), \
                mock.patch.object(check_package_data.subprocess, "run", return_value=completed) as run, \
                mock.patch.object(check_package_data, "verify_platform_picker_hook") as hook, \
                redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            code = check_package_data.run_check(dist_dir=dist, install=True,
                                                require_platform_wheels=True)
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertEqual(installed, [
            paths["pure"].name, paths["sdist"].name,
            "skill_control_plane-1.0.1-py3-none-manylinux_2_17_x86_64.whl",
        ])
        command = run.call_args.args[0]
        self.assertEqual(Path(command[0]).name, "sneck-pick")
        self.assertEqual(command[1:], ["--version"])
        self.assertEqual(run.call_args.kwargs["capture_output"], True)
        hook.assert_called_once()
        self.assertEqual(hook.call_args.args[0].name, "sneck-pick")

        failed = subprocess.CompletedProcess([], 1, "wrong\n", "boom")
        with mock.patch.object(check_package_data, "host_platform_tag",
                               return_value="manylinux_2_17_x86_64"), \
                mock.patch.object(check_package_data, "clean_install", side_effect=fake_clean), \
                mock.patch.object(check_package_data.subprocess, "run", return_value=failed), \
                mock.patch.object(check_package_data, "verify_platform_picker_hook") as hook, \
                redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(
                dist_dir=dist, install=True, require_platform_wheels=True), 1)
        hook.assert_not_called()

    def test_platform_hook_runtime_exercises_agents_recording_and_isolation(self):
        context = (
            "The installed skill `pdf-tools` may help with this task. "
            "If it fits, load it before starting; otherwise ignore this note."
        )
        suggestion = json.dumps(
            {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                    "additionalContext": context}},
            separators=(",", ":"),
        ).encode("utf-8") + b"\n"
        calls = []
        seen = {}

        def fake_run(argv, *, input, capture_output, timeout, env, **kwargs):
            self.assertTrue(capture_output)
            self.assertEqual(timeout, 30)
            self.assertNotIn("SNECK_PICK_DEBUG", env)
            self.assertNotIn("SNECK_PICK_OFF", env)
            self.assertNotIn("JACKFIELD_DATA", env)
            self.assertNotIn("SKILLS_MANAGER_DATA", env)
            self.assertEqual(env["HOME"], env["USERPROFILE"])
            self.assertNotEqual(env["HOME"], os.environ.get("HOME"))
            for key in ("HOME", "USERPROFILE", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "SNECK_DATA"):
                self.assertTrue(Path(env[key]).is_absolute(), key)
            self.assertFalse((Path(env["HOME"]) / ".claude").exists())
            for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
                skill = Path(env[key]) / "skills" / "pdf-tools" / "SKILL.md"
                self.assertTrue(skill.is_file(), skill)
                self.assertIn("name: pdf-tools", skill.read_text(encoding="utf-8"))
            payload = json.loads(input.decode("utf-8"))
            self.assertEqual(payload["prompt"], "make a pdf")
            agent = argv[argv.index("--agent") + 1]
            self.assertEqual(argv[:4], [str(Path("sneck-pick")), "hook", "--agent", agent])
            key = (agent, payload["session_id"])
            seen[key] = seen.get(key, 0) + 1
            stdout = suggestion if seen[key] == 1 else b""
            calls.append((agent, payload["session_id"], seen[key]))
            return subprocess.CompletedProcess(argv, 0, stdout, b"")

        with mock.patch.dict(os.environ, {
                "SNECK_PICK_DEBUG": "1", "SNECK_PICK_OFF": "1",
                "JACKFIELD_DATA": "/real/jackfield", "SKILLS_MANAGER_DATA": "/real/old"}):
            with mock.patch.object(check_package_data.subprocess, "run", side_effect=fake_run) as run:
                check_package_data.verify_platform_picker_hook(Path("sneck-pick"))
        self.assertEqual(run.call_count, 6)
        for agent in ("claude-code", "codex"):
            agent_calls = [entry for entry in calls if entry[0] == agent]
            self.assertEqual(len(agent_calls), 3)
            self.assertEqual(len({entry[1] for entry in agent_calls}), 2)
            self.assertEqual(agent_calls[0][1], agent_calls[1][1])
            self.assertEqual(agent_calls[0][2], 1)
            self.assertEqual(agent_calls[1][2], 2)
            self.assertEqual(agent_calls[2][2], 1)

    def test_platform_hook_runtime_reports_broken_recording_and_bad_output(self):
        context = (
            "The installed skill `pdf-tools` may help with this task. "
            "If it fits, load it before starting; otherwise ignore this note."
        )
        suggestion = json.dumps(
            {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                    "additionalContext": context}},
            separators=(",", ":"),
        ).encode("utf-8") + b"\n"

        def always_suggest(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, suggestion, b"")

        with mock.patch.object(check_package_data.subprocess, "run", side_effect=always_suggest):
            with self.assertRaisesRegex(AssertionError, "repeat-suppression recording failed"):
                check_package_data.verify_platform_picker_hook(Path("sneck-pick"))

        def wrong_json(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, b"{}\n", b"")

        with mock.patch.object(check_package_data.subprocess, "run", side_effect=wrong_json):
            with self.assertRaisesRegex(AssertionError, "unexpected hook JSON"):
                check_package_data.verify_platform_picker_hook(Path("sneck-pick"))

        def noisy(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, suggestion, b"warning\n")

        with mock.patch.object(check_package_data.subprocess, "run", side_effect=noisy):
            with self.assertRaisesRegex(AssertionError, "stderr"):
                check_package_data.verify_platform_picker_hook(Path("sneck-pick"))

    def test_pure_wheel_install_does_not_run_platform_hook(self):
        dist = self.root / "pure-only"
        release_dist(dist, tags=())

        def fake_clean(artifact, root, **kwargs):
            return Path(root) / "fake-venv" / "bin" / "python"

        with mock.patch.object(check_package_data, "clean_install", side_effect=fake_clean), \
                mock.patch.object(check_package_data, "verify_platform_picker_hook") as hook, \
                mock.patch.object(check_package_data.subprocess, "run") as run, \
                redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(check_package_data.run_check(dist_dir=dist, install=True), 0)
        hook.assert_not_called()
        run.assert_not_called()

    def test_pure_wheel_and_sdist_must_not_ship_a_picker_binary(self):
        stem = "skill_control_plane-1.0.1"
        members = pure_wheel_members()
        members[f"{stem}.data/scripts/sneck-pick"] = b"binary"
        wheel = write_zip(self.root / _PURE_WHEEL, members)
        with self.assertRaisesRegex(AssertionError, "binary|picker|scripts"):
            check_package_data.inspect_archive(wheel)
        targets = sdist_members()
        targets[_SDIST_ROOT + "native/sneck-pick/target/release/sneck-pick"] = b"binary"
        sdist = write_sdist(self.root / _SDIST, targets)
        with self.assertRaisesRegex(AssertionError, "must never be published"):
            check_package_data.inspect_archive(sdist)
        crate = sdist_members()
        crate[_SDIST_ROOT + "native/sneck-pick/sneck-pick"] = b"binary"
        sdist = write_sdist(self.root / _SDIST, crate)
        with self.assertRaisesRegex(AssertionError, "binary|picker"):
            check_package_data.inspect_archive(sdist)


class MultiWheelSbomTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)

    def test_sbom_lists_all_artifacts_and_crate_hashes(self):
        dist = self.root / "dist"
        release_dist(dist)
        rustc = "rustc 1.100.0 (abc123 2026-12-01)"
        bom = sbom.build_sbom(dist, require_platform_wheels=True, rustc_version=rustc)
        refs = bom["metadata"]["component"]["externalReferences"]
        comments = [ref["comment"] for ref in refs]
        expected = [_PURE_WHEEL, *[
            f"skill_control_plane-1.0.1-py3-none-{tag}.whl" for tag in _PLATFORM_ORDER
        ], _SDIST]
        self.assertEqual(comments, expected)
        by_ref = {component["bom-ref"]: component for component in bom["components"]}
        crate = by_ref[f"pkg:cargo/sneck-pick@{_CRATE_VERSION}"]
        self.assertEqual(crate["name"], "sneck-pick")
        self.assertEqual(crate["version"], _CRATE_VERSION)
        props = {item["name"]: item["value"] for item in crate["properties"]}
        self.assertEqual(props["sneck-pick:rustc-version"], rustc)
        data_components = [c for c in bom["components"] if c.get("name") == "rankb.bin"]
        self.assertEqual(len(data_components), 1)
        data_component = data_components[0]
        self.assertEqual(data_component["type"], "data")
        self.assertEqual(data_component["hashes"], [{"alg": "SHA-256", "content": _PICKER_DATA_SHA}])
        self.assertEqual(
            [entry["license"]["id"] for entry in data_component["licenses"]],
            ["MIT", "ODC-By-1.0", "PSF-2.0"],
        )
        data_props = {item["name"]: item["value"] for item in data_component["properties"]}
        self.assertEqual(data_props["jackfield:path"], _SDIST_DATA)
        self.assertIn(data_component["bom-ref"],
                      bom["dependencies"][0]["dependsOn"])
        for tag in _PLATFORM_ORDER:
            member = (
                "skill_control_plane-1.0.1.data/scripts/sneck-pick.exe"
                if tag.startswith("win_") else
                "skill_control_plane-1.0.1.data/scripts/sneck-pick"
            )
            digest = hashlib.sha256(platform_binary(tag)).hexdigest()
            self.assertIn(digest, props[f"sneck-pick:binary:{tag}"])
            self.assertIn(member, props[f"sneck-pick:binary:{tag}"])
        self.assertEqual(bom["dependencies"][0]["dependsOn"], [c["bom-ref"] for c in bom["components"]])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sbom.main([
                "--dist-dir", str(dist), "--out", str(self.root / "sbom.json"),
                "--require-platform-wheels", "--rustc-version", rustc,
            ]), 0)
        self.assertEqual(json.loads((self.root / "sbom.json").read_text())["components"],
                         json.loads(json.dumps(bom["components"])))

    def test_sbom_requires_picker_data_in_sdist_when_platform_wheels_exist(self):
        dist = self.root / "dist"
        release_dist(dist)
        original = sdist_members()
        for label, name in (("missing-blob", _SDIST_DATA), ("missing-notice", _SDIST_NOTICE)):
            with self.subTest(label=label):
                members = {key: value for key, value in original.items()
                           if not key.endswith(name)}
                (dist / _SDIST).unlink()
                write_sdist(dist / _SDIST, members)
                with self.assertRaisesRegex(sbom.SbomError, "rankb|NOTICE|data"):
                    sbom.build_sbom(dist, require_platform_wheels=True)

    def test_sbom_requires_crate_version_in_sdist_when_platform_wheels_exist(self):
        dist = self.root / "dist"
        release_dist(dist)
        members = sdist_members()
        missing = {name: data for name, data in members.items()
                   if not name.endswith("native/sneck-pick/Cargo.toml")}
        (dist / _SDIST).unlink()
        write_sdist(dist / _SDIST, missing)
        with self.assertRaisesRegex(sbom.SbomError, "Cargo.toml|crate"):
            sbom.build_sbom(dist, require_platform_wheels=True)
        pure_only = self.root / "pure"
        release_dist(pure_only, tags=())
        (pure_only / _SDIST).unlink()
        write_sdist(pure_only / _SDIST, missing)
        bom = sbom.build_sbom(pure_only)
        self.assertNotIn("sneck-pick", [c["name"] for c in bom["components"]])

    def test_sbom_rejects_missing_extra_or_duplicate_platform_wheels(self):
        dist = self.root / "dist"
        paths = release_dist(dist)
        paths["win_amd64"].unlink()
        with self.assertRaisesRegex(sbom.SbomError, "missing"):
            sbom.build_sbom(dist)
        paths["win_amd64"] = build_wheel(
            paths["pure"], write_binary(self.root, "win_amd64"), "win_amd64",
            dist / "skill_control_plane-1.0.1-py3-none-win_amd64.whl")
        extra = dist / "skill_control_plane-1.0.1-py3-none-any-copy.whl"
        extra.write_bytes(b"extra")
        with self.assertRaises(sbom.SbomError):
            sbom.build_sbom(dist)
        extra.unlink()
        pure_only = self.root / "pure"
        release_dist(pure_only, tags=())
        with self.assertRaisesRegex(sbom.SbomError, "missing"):
            sbom.build_sbom(pure_only, require_platform_wheels=True)


class PublishedMultiWheelTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()
        self.files = {}
        names = [_PURE_WHEEL, *[
            f"skill_control_plane-1.0.1-py3-none-{tag}.whl" for tag in _PLATFORM_ORDER
        ], _SDIST]
        for index, name in enumerate(names):
            data = f"artifact-{index}".encode()
            (self.dist / name).write_bytes(data)
            self.files[name] = data
        self.rows = [
            {"filename": name, "size": len(data),
             "digests": {"sha256": hashlib.sha256(data).hexdigest()},
             "url": "https://files.pythonhosted.org/packages/" + name}
            for name, data in self.files.items()
        ]
        self.metadata_url = "https://pypi.org/pypi/skill-control-plane/1.0.1/json"
        self.opener = mock.Mock()

    def prepare(self):
        responses = {self.metadata_url: json.dumps({"urls": self.rows}).encode()}
        responses.update({row["url"]: self.files[row["filename"]] for row in self.rows})
        self.opener.open.side_effect = lambda url, timeout: io.BytesIO(responses[url])

    def test_verifies_every_release_file(self):
        self.prepare()
        result = verify_published.verify_release(
            self.dist, "1.0.1", require_platform_wheels=True, opener=self.opener)
        self.assertEqual(result, tuple(self.files))
        self.assertEqual(len(self.opener.open.call_args_list), len(self.files) + 1)

    def test_rejects_missing_extra_duplicate_or_unexpected_files(self):
        self.prepare()
        removed = self.files.pop("skill_control_plane-1.0.1-py3-none-win_arm64.whl")
        (self.dist / "skill_control_plane-1.0.1-py3-none-win_arm64.whl").unlink()
        with self.assertRaisesRegex(verify_published.VerificationError, "missing"):
            verify_published.verify_release(self.dist, "1.0.1", opener=self.opener)
        (self.dist / "skill_control_plane-1.0.1-py3-none-win_arm64.whl").write_bytes(removed)
        self.files["skill_control_plane-1.0.1-py3-none-win_arm64.whl"] = removed
        extra = self.dist / "skill_control_plane-1.0.1-py3-none-linux_x86_64.whl"
        extra.write_bytes(b"extra")
        with self.assertRaisesRegex(verify_published.VerificationError, "unexpected"):
            verify_published.verify_release(self.dist, "1.0.1", opener=self.opener)
        extra.unlink()
        notes = self.dist / "notes.txt"
        notes.write_bytes(b"extra")
        with self.assertRaisesRegex(verify_published.VerificationError, "unexpected"):
            verify_published.verify_release(self.dist, "1.0.1", opener=self.opener)
        notes.unlink()

    def test_pure_only_requires_the_flag_for_release_set(self):
        pure_dist = self.root / "pure"
        pure_dist.mkdir()
        for name in (_PURE_WHEEL, _SDIST):
            (pure_dist / name).write_bytes(self.files[name])
        with self.assertRaisesRegex(verify_published.VerificationError, "missing"):
            verify_published.verify_release(
                pure_dist, "1.0.1", require_platform_wheels=True, opener=self.opener)

    def test_rejects_duplicate_pypi_rows(self):
        self.rows.append(dict(self.rows[0]))
        self.prepare()
        with self.assertRaisesRegex(verify_published.VerificationError, "duplicate"):
            verify_published.verify_release(self.dist, "1.0.1", opener=self.opener)


class VerifyUpgradeMultiWheelTests(unittest.TestCase):
    def test_candidate_selection_uses_pure_wheel_and_checks_exact_set(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = Path(directory)
            paths = release_dist(dist)
            candidate, version = verify_upgrade._candidate_wheel(dist)
            self.assertEqual(candidate, paths["pure"].resolve())
            self.assertEqual(version, "1.0.1")
            paths["win_amd64"].unlink()
            with self.assertRaisesRegex(verify_upgrade.VerificationError, "missing"):
                verify_upgrade._candidate_wheel(dist)


class VerifyAiMultiWheelTests(unittest.TestCase):
    def test_assertion_inside_install_probe_is_a_clean_failure(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "verify_ai_platform_assertion", ROOT / "tools" / "verify_ai.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            wheel = write_pure_wheel(Path(directory) / _PURE_WHEEL)
            stderr = io.StringIO()
            with mock.patch.object(module, "_install_and_probe",
                                   side_effect=AssertionError("probe failed")), \
                    redirect_stderr(stderr):
                self.assertFalse(module.check_artifact(wheel))
            self.assertIn("failed", stderr.getvalue())

    def test_selects_pure_wheel_only_from_the_exact_release_set(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "verify_ai_platform_contract", ROOT / "tools" / "verify_ai.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        tags = (
            "any", "manylinux_2_17_x86_64", "musllinux_1_2_x86_64",
            "manylinux_2_17_aarch64", "musllinux_1_2_aarch64",
            "macosx_10_13_x86_64", "macosx_11_0_arm64", "win_amd64", "win_arm64",
        )
        wheels = [
            Path(f"skill_control_plane-1.0.1-py3-none-{tag}.whl") for tag in tags
        ]
        self.assertEqual(module._select_release_wheels(wheels), wheels[0])
        with self.assertRaisesRegex(ValueError, "missing"):
            module._select_release_wheels(wheels[:-1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            module._select_release_wheels([*wheels, wheels[0]])
        with self.assertRaisesRegex(ValueError, "unexpected"):
            module._select_release_wheels([*wheels, Path(
                "skill_control_plane-1.0.1-py3-none-linux_x86_64.whl")])


class ManifestContractTests(unittest.TestCase):
    def test_manifest_includes_crate_sources_and_prunes_target(self):
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        directives = [
            line.strip() for line in manifest.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("graft native", directives)
        self.assertIn("prune native/sneck-pick/target", directives)
        self.assertIn("prune native/sneck-pick/tests", directives)
        self.assertIn("prune tests", directives)


if __name__ == "__main__":
    unittest.main()
