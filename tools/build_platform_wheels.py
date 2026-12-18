#!/usr/bin/env python3
"""Pack a finished native picker binary into platform wheels.

The pure wheel is built once by the pinned Python build toolchain. This
stdlib-only tool copies its payload, adds ``<dist>.data/scripts/sneck-pick``
(``.exe`` on Windows) with the executable bit set, rewrites WHEEL and RECORD,
and writes deterministic archives driven by ``SOURCE_DATE_EPOCH``. It reads the
ELF, Mach-O or PE header and refuses a binary whose format or processor does
not match the requested tag; a musllinux tag also requires a statically linked
ELF.
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from email.parser import BytesParser
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import tempfile
import unicodedata
import zipfile
import zlib

GENERATOR = "sneck-build-platform-wheels"
WHEEL_VERSION = "1.0"
COMPRESS_LEVEL = 9
DEFAULT_EPOCH = 315532800  # 1980-01-01T00:00:00Z, the ZIP epoch floor.
MAX_MEMBER_BYTES = 128 * 1024 * 1024


class PlatformWheelError(ValueError):
    """A platform wheel cannot be built from the given inputs."""


@dataclass(frozen=True)
class PlatformTag:
    tag: str
    wheel_tag: str
    family: str
    machine: int
    libc: str
    binary_name: str


def _tag(tag: str, family: str, machine: int, libc: str, *, exe: bool = False) -> PlatformTag:
    return PlatformTag(tag, f"py3-none-{tag}", family, machine, libc,
                       "sneck-pick.exe" if exe else "sneck-pick")


PLATFORM_TAGS = (
    _tag("manylinux_2_17_x86_64", "elf", 62, "glibc"),
    _tag("musllinux_1_2_x86_64", "elf", 62, "musl"),
    _tag("manylinux_2_17_aarch64", "elf", 183, "glibc"),
    _tag("musllinux_1_2_aarch64", "elf", 183, "musl"),
    _tag("macosx_10_13_x86_64", "macho", 0x01000007, "darwin"),
    _tag("macosx_11_0_arm64", "macho", 0x0100000C, "darwin"),
    _tag("win_amd64", "pe", 0x8664, "windows", exe=True),
    _tag("win_arm64", "pe", 0xAA64, "windows", exe=True),
)
PLATFORMS = {item.tag: item for item in PLATFORM_TAGS}

_ELF_MACHINES = {62: "x86_64", 183: "aarch64"}
_MACHO_MACHINES = {0x01000007: "x86_64", 0x0100000C: "arm64"}
_MACHO_SUBTYPES = {0x01000007: (3,), 0x0100000C: (0, 1)}
_PE_MACHINES = {0x8664: "amd64", 0xAA64: "arm64"}
_WINDOWS_RESERVED_STEMS = {"con", "prn", "aux", "nul", "conin$", "conout$"}
_PURE_WHEEL_RE = re.compile(
    r"^(?P<dist>[A-Za-z0-9_]+)-(?P<version>[A-Za-z0-9.!+_]+)-py3-none-any\.whl$"
)


def unsafe_member_name(name: str) -> bool:
    """Reject traversal, Windows-unsafe parts and platform-ambiguous names."""
    raw = name[:-1] if name.endswith("/") else name
    if not raw or "\x00" in raw or "\\" in raw:
        return True
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        return True
    if any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return True
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return True
    for part in parts:
        if part.endswith((".", " ")):
            return True
        stem = part.split(".", 1)[0].casefold()
        if stem in _WINDOWS_RESERVED_STEMS or re.fullmatch(r"(com|lpt)[1-9]", stem):
            return True
    return PurePosixPath(raw).as_posix() != raw


def member_collision_keys(name: str) -> tuple[str, str]:
    return name.casefold(), unicodedata.normalize("NFC", name)


def normalize_tag(raw: str) -> PlatformTag:
    """Accept either ``manylinux_2_17_x86_64`` or the full ``py3-none-...`` tag."""
    if not isinstance(raw, str):
        raise PlatformWheelError(f"unknown platform tag: {raw!r}")
    value = raw.strip()
    if value.startswith("py3-none-"):
        value = value[len("py3-none-"):]
    item = PLATFORMS.get(value)
    if item is None:
        raise PlatformWheelError(f"unknown platform tag: {raw!r}")
    return item


def _normalize_tags(tags: str | list[str] | tuple[str, ...]) -> tuple[PlatformTag, ...]:
    values = [tags] if isinstance(tags, str) else list(tags)
    if not values:
        raise PlatformWheelError("at least one platform tag is required")
    result = []
    seen = set()
    for raw in values:
        item = normalize_tag(raw)
        if item.tag in seen:
            raise PlatformWheelError(f"duplicate platform tag: {raw!r}")
        seen.add(item.tag)
        result.append(item)
    return tuple(result)


def _read_at(stream: io.BufferedIOBase | io.BytesIO, offset: int, size: int,
             total: int, label: str) -> bytes:
    if offset < 0 or size < 0 or offset + size > total:
        raise PlatformWheelError(f"truncated {label} header")
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise PlatformWheelError(f"truncated {label} header")
    return data


def _validate_elf(stream, total: int, item: PlatformTag) -> None:
    if total < 64:
        raise PlatformWheelError(f"truncated ELF header for {item.wheel_tag}")
    ident = _read_at(stream, 0, 16, total, "ELF")
    if ident[:4] != b"\x7fELF":
        raise PlatformWheelError(f"binary is not an ELF executable for {item.wheel_tag}")
    if ident[4] != 2:
        raise PlatformWheelError(f"ELF executable is not 64-bit for {item.wheel_tag}")
    if ident[5] != 1:
        raise PlatformWheelError(f"ELF endianness does not match {item.wheel_tag}")
    header = _read_at(stream, 0, 64, total, "ELF")
    e_type, e_machine = struct.unpack_from("<HH", header, 16)
    if e_type not in (2, 3):
        raise PlatformWheelError(f"ELF file is not an executable for {item.wheel_tag}")
    if e_machine != item.machine:
        actual = _ELF_MACHINES.get(e_machine, str(e_machine))
        raise PlatformWheelError(
            f"ELF processor {actual} does not match tag {item.wheel_tag}")
    e_phoff = struct.unpack_from("<Q", header, 32)[0]
    e_phentsize = struct.unpack_from("<H", header, 54)[0]
    e_phnum = struct.unpack_from("<H", header, 56)[0]
    if e_phnum == 0 or e_phnum > 4096 or e_phentsize < 56:
        raise PlatformWheelError(f"malformed or truncated ELF program headers for {item.wheel_tag}")
    table_size = e_phnum * e_phentsize
    if e_phoff + table_size > total:
        raise PlatformWheelError(f"truncated ELF program header table for {item.wheel_tag}")
    table = _read_at(stream, e_phoff, table_size, total, "ELF program header")
    has_interp = False
    dynamic = None
    for index in range(e_phnum):
        block = table[index * e_phentsize:(index + 1) * e_phentsize]
        p_type = struct.unpack_from("<I", block, 0)[0]
        if p_type == 3:
            has_interp = True
        elif p_type == 2:
            p_offset, _p_vaddr, _p_paddr, p_filesz = struct.unpack_from("<QQQQ", block, 8)
            dynamic = (p_offset, p_filesz)
    if has_interp:
        raise PlatformWheelError(
            "ELF executable is dynamically linked; platform wheels require a static binary")
    if dynamic is not None:
        offset, size = dynamic
        if size > 64 * 1024 * 1024 or offset + size > total:
            raise PlatformWheelError(f"truncated ELF dynamic section for {item.wheel_tag}")
        section = _read_at(stream, offset, size, total, "ELF dynamic")
        for position in range(0, len(section) - 15, 16):
            d_tag = struct.unpack_from("<Q", section, position)[0]
            if d_tag == 0:
                break
            if d_tag == 1:
                raise PlatformWheelError(
                    "ELF executable is dynamically linked; platform wheels require a static binary")


def _macho_subtype_ok(cpu_type: int, subtype: int) -> bool:
    allowed = _MACHO_SUBTYPES.get(cpu_type)
    return allowed is None or (subtype & 0x00FFFFFF) in allowed


def _validate_macho(stream, total: int, item: PlatformTag) -> None:
    if total < 4:
        raise PlatformWheelError(f"truncated Mach-O header for {item.wheel_tag}")
    magic = _read_at(stream, 0, 4, total, "Mach-O")
    if magic == b"\xcf\xfa\xed\xfe":
        if total < 32:
            raise PlatformWheelError(f"truncated Mach-O header for {item.wheel_tag}")
        header = _read_at(stream, 0, 32, total, "Mach-O")
        cpu_type = struct.unpack_from("<I", header, 4)[0]
        subtype = struct.unpack_from("<I", header, 8)[0]
        if cpu_type != item.machine:
            actual = _MACHO_MACHINES.get(cpu_type, hex(cpu_type))
            raise PlatformWheelError(
                f"Mach-O processor {actual} does not match tag {item.wheel_tag}")
        if not _macho_subtype_ok(cpu_type, subtype):
            raise PlatformWheelError(
                f"Mach-O processor subtype {subtype} does not match tag {item.wheel_tag}")
        return
    if magic == b"\xce\xfa\xed\xfe":
        raise PlatformWheelError(f"32-bit Mach-O executable is not supported for {item.wheel_tag}")
    if magic in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
        entry_size = 20 if magic == b"\xca\xfe\xba\xbe" else 32
        if total < 8:
            raise PlatformWheelError(f"truncated Mach-O fat header for {item.wheel_tag}")
        head = _read_at(stream, 0, 8, total, "Mach-O")
        count = struct.unpack_from(">I", head, 4)[0]
        if count == 0 or count > 32 or 8 + count * entry_size > total:
            raise PlatformWheelError(f"truncated Mach-O fat header for {item.wheel_tag}")
        table = _read_at(stream, 8, count * entry_size, total, "Mach-O fat")
        cpus = []
        for index in range(count):
            offset = index * entry_size
            cpu_type = struct.unpack_from(">I", table, offset)[0]
            subtype = struct.unpack_from(">I", table, offset + 4)[0]
            if cpu_type in _MACHO_SUBTYPES and not _macho_subtype_ok(cpu_type, subtype):
                raise PlatformWheelError(
                    f"Mach-O processor subtype {subtype} does not match tag {item.wheel_tag}")
            cpus.append(cpu_type)
        if item.machine not in cpus:
            raise PlatformWheelError(
                f"Mach-O processor does not match tag {item.wheel_tag}")
        return
    raise PlatformWheelError(f"binary is not a Mach-O executable for {item.wheel_tag}")


def _validate_pe(stream, total: int, item: PlatformTag) -> None:
    if total < 64:
        raise PlatformWheelError(f"truncated PE header for {item.wheel_tag}")
    dos = _read_at(stream, 0, 64, total, "PE")
    if dos[:2] != b"MZ":
        raise PlatformWheelError(f"binary is not a PE executable for {item.wheel_tag}")
    pe_offset = struct.unpack_from("<I", dos, 0x3C)[0]
    if pe_offset < 0x40 or pe_offset + 24 > total:
        raise PlatformWheelError(f"truncated PE header for {item.wheel_tag}")
    head = _read_at(stream, pe_offset, 24, total, "PE")
    if head[:4] != b"PE\0\0":
        raise PlatformWheelError(f"binary is not a PE executable for {item.wheel_tag}")
    machine, _sections, _stamp, _ptr, _numsym, optional_size = struct.unpack_from(
        "<HHIIIH", head, 4)
    if machine != item.machine:
        actual = _PE_MACHINES.get(machine, hex(machine))
        raise PlatformWheelError(
            f"PE processor {actual} does not match tag {item.wheel_tag}")
    if optional_size < 2:
        raise PlatformWheelError(
            f"truncated PE header (optional header too small) for {item.wheel_tag}")
    if pe_offset + 26 > total:
        raise PlatformWheelError(f"truncated PE header for {item.wheel_tag}")
    optional = _read_at(stream, pe_offset + 24, 2, total, "PE")
    if struct.unpack_from("<H", optional, 0)[0] != 0x20B:
        raise PlatformWheelError(
            f"PE executable is not 64-bit (PE32+) for {item.wheel_tag}")


def validate_binary(tag: str | PlatformTag, path: str | os.PathLike[str] | Path) -> None:
    item = tag if isinstance(tag, PlatformTag) else normalize_tag(tag)
    validate_binary_bytes(_read_binary(Path(path)), item)


def validate_binary_bytes(data: bytes, tag: str | PlatformTag) -> None:
    item = tag if isinstance(tag, PlatformTag) else normalize_tag(tag)
    if not data:
        raise PlatformWheelError("binary is empty")
    if len(data) > MAX_MEMBER_BYTES:
        raise PlatformWheelError(f"binary is larger than {MAX_MEMBER_BYTES} bytes")
    _validate_header(io.BytesIO(data), len(data), item)


def _validate_header(stream, total: int, item: PlatformTag) -> None:
    if item.family == "elf":
        _validate_elf(stream, total, item)
    elif item.family == "macho":
        _validate_macho(stream, total, item)
    elif item.family == "pe":
        _validate_pe(stream, total, item)
    else:
        raise PlatformWheelError(f"unknown binary family for {item.wheel_tag}")


def _validate_member_name(name: str, *, directory: bool = False) -> str:
    if unsafe_member_name(name):
        raise PlatformWheelError(f"unsafe wheel member name: {name!r}")
    raw = name[:-1] if directory and name.endswith("/") else name
    return raw if not directory else raw + "/"


@dataclass(frozen=True)
class _PureWheel:
    path: Path
    dist: str
    version: str
    dist_info: str
    members: tuple[tuple[str, zipfile.ZipInfo, int], ...]
    wheel_member: str
    record_member: str


def _read_pure_wheel(path: Path) -> _PureWheel:
    if not path.is_file():
        raise PlatformWheelError(f"pure wheel is missing: {path}")
    match = _PURE_WHEEL_RE.match(path.name)
    if match is None:
        raise PlatformWheelError(
            f"pure wheel name must be <dist>-<version>-py3-none-any.whl: {path.name}")
    dist, version = match.group("dist"), match.group("version")
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise PlatformWheelError(f"cannot read pure wheel {path}: {exc}") from exc
    with archive:
        seen = set()
        seen_casefold: dict[str, str] = {}
        seen_nfc: dict[str, str] = {}
        members = []
        for info in archive.infolist():
            if info.is_dir() or info.filename.endswith("/"):
                _validate_member_name(info.filename, directory=True)
                continue
            name = _validate_member_name(info.filename)
            if name in seen:
                raise PlatformWheelError(f"wheel contains duplicate member: {name}")
            folded, normalized = member_collision_keys(name)
            if folded in seen_casefold:
                raise PlatformWheelError(
                    f"wheel member name collision: {name!r} and {seen_casefold[folded]!r}")
            if normalized in seen_nfc:
                raise PlatformWheelError(
                    f"wheel member name collision: {name!r} and {seen_nfc[normalized]!r}")
            seen.add(name)
            seen_casefold[folded] = name
            seen_nfc[normalized] = name
            mode = (info.external_attr >> 16) & 0xFFFF
            file_type = stat.S_IFMT(mode)
            if file_type not in (0, stat.S_IFREG):
                raise PlatformWheelError(f"wheel member is not a regular file: {name}")
            if ".data/scripts/" in name or name.endswith("/sneck-pick") or name.endswith("/sneck-pick.exe"):
                raise PlatformWheelError(
                    f"pure wheel already holds a binary or script member: {name}")
            if name.endswith(".dist-info/licenses/NOTICE.md"):
                raise PlatformWheelError(
                    f"pure wheel already holds a platform notice member: {name}")
            if info.file_size > MAX_MEMBER_BYTES:
                raise PlatformWheelError(f"wheel member is too large: {name}")
            members.append((name, info, mode or 0o100644))
        dist_infos = sorted({
            name.split("/", 1)[0] for name in seen if name.endswith(".dist-info/METADATA")
        })
        if len(dist_infos) != 1:
            raise PlatformWheelError(f"pure wheel must hold exactly one dist-info: {path.name}")
        dist_info = dist_infos[0][:-len(".dist-info")]
        if dist_info != f"{dist}-{version}":
            raise PlatformWheelError(
                f"pure wheel dist-info {dist_infos[0]} does not match filename {path.name}")
        wheel_member = f"{dist_info}.dist-info/WHEEL"
        record_member = f"{dist_info}.dist-info/RECORD"
        for required in (f"{dist_info}.dist-info/METADATA", wheel_member, record_member):
            if required not in seen:
                raise PlatformWheelError(f"pure wheel is missing {required}")
        wheel_info = next(info for name, info, _mode in members if name == wheel_member)
        if wheel_info.file_size > 1024 * 1024:
            raise PlatformWheelError(f"pure wheel WHEEL is too large: {path.name}")
        wheel_data = archive.read(wheel_member)
        message = BytesParser().parsebytes(wheel_data)
        if message.get("Root-Is-Purelib") != "true":
            raise PlatformWheelError(f"pure wheel must declare Root-Is-Purelib: true: {path.name}")
        if (message.get_all("Tag") or []) != ["py3-none-any"]:
            raise PlatformWheelError(f"pure wheel must carry only Tag: py3-none-any: {path.name}")
        return _PureWheel(path, dist, version, dist_info, tuple(members),
                          wheel_member, record_member)


def _zip_date_time() -> tuple[int, int, int, int, int, int]:
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    if raw is None or raw == "":
        epoch = DEFAULT_EPOCH
    else:
        try:
            epoch = int(raw)
        except (TypeError, ValueError) as exc:
            raise PlatformWheelError("SOURCE_DATE_EPOCH must be an integer") from exc
        if epoch < 0:
            raise PlatformWheelError("SOURCE_DATE_EPOCH must not be negative")
    try:
        stamp = datetime.fromtimestamp(max(epoch, DEFAULT_EPOCH), timezone.utc)
    except (OverflowError, OSError, ValueError) as exc:
        raise PlatformWheelError(f"SOURCE_DATE_EPOCH is out of range: {raw}") from exc
    if stamp.year > 2107:
        stamp = datetime(2107, 12, 31, 23, 59, 58, tzinfo=timezone.utc)
    return (stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute,
            stamp.second - (stamp.second % 2))


def _record_digest(data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return "sha256=" + digest


def _csv_field(value: str) -> str:
    if any(char in value for char in ',"\r\n'):
        return '"' + value.replace('"', '""') + '"'
    return value


def _wheel_text(tags: tuple[PlatformTag, ...]) -> bytes:
    lines = [
        f"Wheel-Version: {WHEEL_VERSION}",
        f"Generator: {GENERATOR}",
        # The Python payload stays in purelib, so it lands where the pure wheel
        # puts it even on systems whose purelib and platlib directories differ.
        # The only platform-specific member lives in .data/scripts, which
        # installers map to the scripts directory independently of this field.
        "Root-Is-Purelib: true",
        *(f"Tag: {item.wheel_tag}" for item in tags),
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _read_binary(path: Path) -> bytes:
    if not path.is_file():
        raise PlatformWheelError(f"binary is missing or not a regular file: {path}")
    with path.open("rb") as stream:
        data = stream.read(MAX_MEMBER_BYTES + 1)
    if not data:
        raise PlatformWheelError(f"binary is empty: {path}")
    if len(data) > MAX_MEMBER_BYTES:
        raise PlatformWheelError(f"binary is larger than {MAX_MEMBER_BYTES} bytes: {path}")
    return data


def _read_notice(path: str | os.PathLike[str] | Path | None) -> bytes | None:
    if path is None:
        return None
    source = Path(path)
    if not source.is_file():
        raise PlatformWheelError(f"notice is missing or not a regular file: {source}")
    with source.open("rb") as stream:
        data = stream.read(16 * 1024 * 1024 + 1)
    if not data:
        raise PlatformWheelError(f"notice is empty: {source}")
    if len(data) > 16 * 1024 * 1024:
        raise PlatformWheelError(f"notice is larger than 16 MiB: {source}")
    try:
        data.decode("utf-8")
    except UnicodeError as exc:
        raise PlatformWheelError(f"notice is not valid UTF-8: {exc}") from exc
    return data


def _add_notice_license_file(metadata: bytes, source: str) -> bytes:
    message = BytesParser().parsebytes(metadata)
    if message.get("Metadata-Version") != "2.4":
        raise PlatformWheelError(
            f"{source}: pure wheel METADATA must declare Metadata-Version: 2.4")
    try:
        text = metadata.decode("utf-8")
    except UnicodeError as exc:
        raise PlatformWheelError(f"{source}: pure wheel METADATA is not UTF-8") from exc
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(newline)
    try:
        blank = lines.index("")
    except ValueError as exc:
        raise PlatformWheelError(f"{source}: pure wheel METADATA has no header terminator") from exc
    header = lines[:blank]
    for line in header:
        if ":" in line:
            key, value = line.split(":", 1)
            if key.strip().lower() == "license-file" and value.strip().lower() == "notice.md":
                raise PlatformWheelError(f"{source}: pure wheel METADATA already declares License-File: NOTICE.md")
    insert_at = blank
    for index, line in enumerate(header):
        if ":" in line and line.split(":", 1)[0].strip().lower() == "license-file":
            insert_at = index + 1
    lines.insert(insert_at, "License-File: NOTICE.md")
    return newline.join(lines).encode("utf-8")


def _write_wheel(out: Path, pure: _PureWheel, binary: bytes,
                 tags: tuple[PlatformTag, ...], date_time: tuple[int, int, int, int, int, int],
                 notice: bytes | None = None) -> None:
    binary_names = {item.binary_name for item in tags}
    if len(binary_names) != 1:
        raise PlatformWheelError("one binary cannot serve both Windows and Unix tags")
    binary_name = binary_names.pop()
    binary_member = f"{pure.dist_info}.data/scripts/{binary_name}"
    metadata_member = f"{pure.dist_info}.dist-info/METADATA"
    notice_member = f"{pure.dist_info}.dist-info/licenses/NOTICE.md"
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(pure.path) as archive:
        for name, info, mode in pure.members:
            if name in (pure.wheel_member, pure.record_member):
                continue
            if info.file_size > MAX_MEMBER_BYTES:
                raise PlatformWheelError(f"wheel member is too large: {name}")
            entries[name] = (archive.read(info), mode)
    entries[pure.wheel_member] = (_wheel_text(tags), 0o100644)
    if notice is not None:
        if metadata_member not in entries:
            raise PlatformWheelError(f"pure wheel is missing {metadata_member}")
        metadata, metadata_mode = entries[metadata_member]
        entries[metadata_member] = (
            _add_notice_license_file(metadata, pure.path.name), metadata_mode)
        entries[notice_member] = (notice, 0o100644)
    entries[binary_member] = (binary, 0o100755)
    record_lines = []
    for name in sorted(entries):
        data, _mode = entries[name]
        record_lines.append(f"{_csv_field(name)},{_record_digest(data)},{len(data)}")
    record_lines.append(f"{_csv_field(pure.record_member)},,")
    entries[pure.record_member] = (("\n".join(record_lines) + "\n").encode("utf-8"), 0o100644)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=COMPRESS_LEVEL) as archive:
        for name in sorted(entries):
            data, mode = entries[name]
            info = zipfile.ZipInfo(name, date_time=date_time)
            info.create_system = 3
            info.external_attr = mode << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED,
                             compresslevel=COMPRESS_LEVEL)


def _write_atomic(out: Path, pure: _PureWheel, binary: bytes,
                  tags: tuple[PlatformTag, ...],
                  date_time: tuple[int, int, int, int, int, int],
                  source_binary: Path, notice: bytes | None = None,
                  source_notice: Path | None = None) -> Path:
    if out.is_dir():
        raise PlatformWheelError(f"output path is a directory: {out}")
    try:
        out_resolved = out.resolve()
        if out_resolved == pure.path.resolve():
            raise PlatformWheelError("output path must not overwrite the pure wheel")
        if out_resolved == source_binary.resolve():
            raise PlatformWheelError("output path must not overwrite the binary")
        if source_notice is not None and out_resolved == source_notice.resolve():
            raise PlatformWheelError("output path must not overwrite the notice")
    except OSError:
        pass
    out.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=out.parent)
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        _write_wheel(temp_path, pure, binary, tags, date_time, notice)
        os.replace(temp_path, out)
    except BaseException:
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise
    return out


def build_platform_wheel(pure_wheel: str | os.PathLike[str] | Path,
                         binary: str | os.PathLike[str] | Path,
                         tags: str | list[str] | tuple[str, ...],
                         out: str | os.PathLike[str] | Path,
                         notice: str | os.PathLike[str] | Path | None = None) -> Path:
    """Write one platform wheel for *tags* to *out*."""
    tag_list = _normalize_tags(tags)
    source = Path(binary)
    binary_bytes = _read_binary(source)
    for item in tag_list:
        validate_binary_bytes(binary_bytes, item)
    pure = _read_pure_wheel(Path(pure_wheel))
    notice_bytes = _read_notice(notice)
    return _write_atomic(Path(out), pure, binary_bytes, tag_list, _zip_date_time(), source,
                         notice_bytes, Path(notice) if notice is not None else None)


def build_platform_wheels(pure_wheel: str | os.PathLike[str] | Path,
                          binary: str | os.PathLike[str] | Path,
                          tags: str | list[str] | tuple[str, ...],
                          out_dir: str | os.PathLike[str] | Path,
                          notice: str | os.PathLike[str] | Path | None = None) -> list[Path]:
    """Write one wheel per tag into *out_dir* using the pure wheel name prefix."""
    tag_list = _normalize_tags(tags)
    source = Path(binary)
    binary_bytes = _read_binary(source)
    for item in tag_list:
        validate_binary_bytes(binary_bytes, item)
    pure = _read_pure_wheel(Path(pure_wheel))
    notice_bytes = _read_notice(notice)
    date_time = _zip_date_time()
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    prefix = pure.path.name[:-len("-any.whl")]
    written = []
    for item in tag_list:
        out = directory / f"{prefix}-{item.tag}.whl"
        written.append(_write_atomic(out, pure, binary_bytes, (item,), date_time, source,
                                     notice_bytes, Path(notice) if notice is not None else None))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pure-wheel", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--notice", type=Path,
                        help="third-party notice file, installed as .dist-info/licenses/NOTICE.md")
    parser.add_argument("--tag", action="append", nargs="+", required=True,
                        help="platform tag portion or full py3-none-<tag>; repeat for several")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--out-dir", type=Path)
    args = parser.parse_args(argv)
    tags = [tag for group in args.tag for tag in group]
    try:
        if args.out is not None:
            paths = [build_platform_wheel(
                args.pure_wheel, args.binary, tags, args.out, notice=args.notice)]
        else:
            paths = build_platform_wheels(
                args.pure_wheel, args.binary, tags, args.out_dir, notice=args.notice)
    except (PlatformWheelError, OSError, zipfile.BadZipFile,
            zlib.error, EOFError, RuntimeError) as exc:
        print(f"build_platform_wheels: {exc}", file=sys.stderr)
        return 1
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
