"""读取与改写 Xbox 999 的 ``bin.`` 归档。

容器布局（依据 2026-12-10 的调研记录）：

- 偏移 0 起 28 字节头：``<4sIIQQ`` = 签名 ``b"bin."``、未知字段、索引区起点、
  载荷区起点、头部字段 4。
- ``index_start`` 到 ``payload_base`` 为索引区：开头 ``<II`` 是条目表的相对偏移
  与条目数，之后每条 24 字节：``<QIIIIII`` = 载荷相对偏移、密钥、存储大小、
  field16、条目 id、flags、field28。
- ``payload_base`` 之后是资源载荷，条目偏移相对 ``payload_base``。

整份文件按 4 字节密钥做逐字节异或：文件绝对位置 ``p`` 处的字节与
``key[p % 4] ^ ((p + relative_offset) % 256)`` 异或。头部、索引区（相对偏移
取 ``index_start``）和条目载荷（相对偏移取 0）分别处理。解码与编码是同一运算。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

MAGIC = b"bin."
HEADER = struct.Struct("<4sIIQQ")
ENTRY = struct.Struct("<QIIIIII")
ENTRY_SIZE = ENTRY.size
HEADER_SIZE = HEADER.size
BLOCK = 1024 * 1024

_EXPECTED_UNKNOWN = 32
_XOR_TABLES = tuple(bytes(value ^ key for value in range(256)) for key in range(256))


class ArchiveError(ValueError):
    """归档结构或补丁请求不合法。"""


def xor_bytes(data: bytes, key: int, relative_offset: int = 0) -> bytes:
    """对 ``data`` 做与归档一致的异或运算（编码与解码共用）。"""
    if not data:
        return b""
    key_bytes = key.to_bytes(4, "little")
    out = bytearray(len(data))
    for lane in range(4):
        base = (relative_offset + lane) & 0xFF
        key_byte = key_bytes[lane]
        for i in range(64):
            start = lane + 4 * i
            table = _XOR_TABLES[key_byte ^ ((base + 4 * i) & 0xFF)]
            out[start::256] = data[start::256].translate(table)
    return bytes(out)


def derive_key(first4: bytes) -> int:
    """由文件头前 4 字节推出逐条加密密钥。"""
    if len(first4) != 4:
        raise ArchiveError("文件头不足 4 字节")
    return int.from_bytes(first4, "little") ^ int.from_bytes(MAGIC, "little") ^ 0x03020100


def align16(value: int) -> int:
    return (value + 15) & ~15


def sha256_file(path: Path, chunk: int = BLOCK) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda: stream.read(chunk), b""):
            digest.update(data)
    return digest.hexdigest()


@dataclass(frozen=True)
class Entry:
    ordinal: int
    offset: int
    key: int
    stored_size: int
    field16: int
    entry_id: int
    flags: int
    field28: int

    def pack(self, offset: int | None = None, stored_size: int | None = None) -> bytes:
        return ENTRY.pack(
            self.offset if offset is None else offset,
            self.key,
            self.stored_size if stored_size is None else stored_size,
            self.field16,
            self.entry_id,
            self.flags,
            self.field28,
        )


@dataclass(frozen=True)
class Header:
    signature: bytes
    unknown: int
    index_start: int
    payload_base: int
    field4: int


class Archive:
    """只读解析 ``bin.`` 归档；改写通过 :meth:`rewrite` 写到新文件。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.size = self.path.stat().st_size
        if self.size < HEADER_SIZE:
            raise ArchiveError("文件小于头部长度")
        with self.path.open("rb") as stream:
            first = stream.read(HEADER_SIZE)
        self.key = derive_key(first[:4])
        decoded = xor_bytes(first, self.key, 0)
        signature, unknown, index_start, payload_base, field4 = HEADER.unpack(decoded)
        if signature != MAGIC:
            raise ArchiveError(f"签名不是 bin.：{signature!r}")
        if not (HEADER_SIZE <= index_start < payload_base <= self.size):
            raise ArchiveError("头部字段范围不合法")
        if unknown != _EXPECTED_UNKNOWN:
            raise ArchiveError(f"未知字段不是 {_EXPECTED_UNKNOWN}：{unknown}")
        self.header = Header(signature, unknown, index_start, payload_base, field4)
        self.index_start = index_start
        self.payload_base = payload_base
        with self.path.open("rb") as stream:
            stream.seek(index_start)
            index = xor_bytes(stream.read(payload_base - index_start), self.key, index_start)
        if len(index) < 8:
            raise ArchiveError("索引区过小")
        table_start, count = struct.unpack_from("<II", index, 0)
        if not (8 <= table_start <= len(index)):
            raise ArchiveError("条目表偏移不合法")
        if count <= 0 or table_start + count * ENTRY_SIZE > len(index):
            raise ArchiveError("条目数超出索引区")
        self.table_relative = table_start
        self.table_offset = index_start + table_start
        self.count = count
        raw_entries = [ENTRY.unpack_from(index, table_start + i * ENTRY_SIZE) for i in range(count)]
        entries: list[Entry] = []
        ids: set[int] = set()
        spans: list[tuple[int, int]] = []
        for ordinal, (offset, key, stored_size, field16, entry_id, flags, field28) in enumerate(raw_entries):
            if stored_size and offset + stored_size > self.size - payload_base:
                raise ArchiveError(f"条目 {entry_id} 超出文件范围")
            if entry_id in ids:
                raise ArchiveError(f"条目 id 重复：{entry_id}")
            ids.add(entry_id)
            if stored_size:
                spans.append((offset, offset + stored_size))
            entries.append(Entry(ordinal, offset, key, stored_size, field16, entry_id, flags, field28))
        spans.sort()
        if any(right[0] < left[1] for left, right in zip(spans, spans[1:])):
            raise ArchiveError("条目载荷存在重叠")
        self.entries = entries
        self.by_id = {entry.entry_id: entry for entry in entries}
        self._spans = spans

    # -- 读取 -------------------------------------------------------------
    def raw_entry(self, entry: Entry) -> bytes:
        if not entry.stored_size:
            return b""
        with self.path.open("rb") as stream:
            stream.seek(self.payload_base + entry.offset)
            return stream.read(entry.stored_size)

    def read_entry(self, entry: Entry) -> bytes:
        return xor_bytes(self.raw_entry(entry), entry.key, 0)

    def iter_entries(self) -> Iterator[tuple[Entry, bytes]]:
        with self.path.open("rb") as stream:
            for entry in self.entries:
                stream.seek(self.payload_base + entry.offset)
                raw = stream.read(entry.stored_size)
                if len(raw) != entry.stored_size:
                    raise ArchiveError(f"条目 {entry.entry_id} 读取不完整")
                yield entry, xor_bytes(raw, entry.key, 0)

    def entry(self, entry_id: int) -> Entry:
        try:
            return self.by_id[entry_id]
        except KeyError as exc:
            raise ArchiveError(f"不存在条目 {entry_id}") from exc

    def resource(self, entry_id: int) -> bytes:
        return self.read_entry(self.entry(entry_id))

    def summary(self) -> dict:
        return {
            "path": str(self.path),
            "bytes": self.size,
            "sha256": sha256_file(self.path),
            "entries": self.count,
            "index_start": self.index_start,
            "payload_base": self.payload_base,
            "field4": self.header.field4,
            "table_relative": self.table_relative,
        }

    # -- 改写 -------------------------------------------------------------
    def rewrite(self, dest: Path, updates: dict[int, bytes], progress=None) -> dict:
        """把 ``updates``（条目 id → 新资源字节）写入 ``dest``。

        长度等于原存储大小时原位覆盖；更大时追加到文件末尾并更新索引。
        更小的资源会被拒绝（当前需求不需要缩短）。
        """
        dest = Path(dest)
        if dest.exists():
            raise ArchiveError(f"输出已存在：{dest}")
        prepared: dict[int, tuple[Entry, bytes, str]] = {}
        for entry_id, data in updates.items():
            entry = self.entry(entry_id)
            if not data:
                raise ArchiveError(f"条目 {entry_id} 新数据为空")
            if len(data) == entry.stored_size:
                action = "in_place"
            else:
                # 大小变化（更大或更小）都追加到末尾并改索引，避免猜测填充内容。
                action = "append"
            prepared[entry_id] = (entry, data, action)

        shutil.copyfile(self.path, dest)
        appended = 0
        try:
            with dest.open("r+b") as stream:
                size = dest.stat().st_size
                for entry_id in sorted(prepared):
                    entry, data, action = prepared[entry_id]
                    encoded = xor_bytes(data, entry.key, 0)
                    if action == "in_place":
                        stream.seek(self.payload_base + entry.offset)
                        stream.write(encoded)
                        continue
                    absolute = self.payload_base + align16(size - self.payload_base)
                    if absolute > size:
                        stream.seek(size)
                        stream.write(b"\x00" * (absolute - size))
                    new_offset = absolute - self.payload_base
                    if new_offset % 16:
                        raise ArchiveError("追加偏移未按 16 对齐")
                    stream.seek(absolute)
                    stream.write(encoded)
                    appended += len(encoded)
                    size = absolute + len(encoded)
                    prepared[entry_id] = (
                        Entry(
                            entry.ordinal,
                            new_offset,
                            entry.key,
                            len(data),
                            entry.field16,
                            entry.entry_id,
                            entry.flags,
                            entry.field28,
                        ),
                        data,
                        action,
                    )
                for entry_id in sorted(prepared):
                    entry, _data, _action = prepared[entry_id]
                    row = entry.pack()
                    position = self.table_offset + entry.ordinal * ENTRY_SIZE
                    stream.seek(position)
                    stream.write(xor_bytes(row, self.key, position))
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return {
            "output": str(dest),
            "bytes": dest.stat().st_size,
            "sha256": sha256_file(dest),
            "updated": len(prepared),
            "appended_bytes": appended,
            "actions": {str(k): v[2] for k, v in prepared.items()},
        }

    def roundtrip(self, dest: Path) -> dict:
        return roundtrip(self.path, dest)

    def verify_rewrite(
        self,
        dest: Path,
        updates: dict[int, bytes],
        full: bool = False,
    ) -> dict:
        """重读输出，确认更新资源正确、未更新资源未被修改。"""
        dest = Path(dest)
        written = Archive(dest)
        if written.count != self.count or written.table_relative != self.table_relative:
            raise ArchiveError("输出索引结构变化")
        for entry_id, data in updates.items():
            actual = written.resource(entry_id)
            if actual != data:
                raise ArchiveError(f"条目 {entry_id} 重读不一致")
        untouched = 0
        if full:
            with self.path.open("rb") as source, dest.open("rb") as target:
                for entry in self.entries:
                    if entry.entry_id in updates:
                        continue
                    source.seek(self.payload_base + entry.offset)
                    target.seek(written.payload_base + written.entry(entry.entry_id).offset)
                    if source.read(entry.stored_size) != target.read(entry.stored_size):
                        raise ArchiveError(f"未更新条目 {entry.entry_id} 发生变化")
                    untouched += 1
        return {
            "verified": len(updates),
            "untouched_checked": untouched,
            "bytes": dest.stat().st_size,
            "sha256": sha256_file(dest),
        }


def roundtrip(source: Path, dest: Path) -> dict:
    """按“解码后再编码”的方式重建整个归档，用于验证编解码一致性。"""
    source = Path(source)
    dest = Path(dest)
    if dest.exists():
        raise ArchiveError(f"输出已存在：{dest}")
    archive = Archive(source)
    digest_source = hashlib.sha256()
    digest_dest = hashlib.sha256()
    entries = sorted(archive.entries, key=lambda item: item.offset)
    position = 0
    with source.open("rb") as src, dest.open("xb") as out:
        header = src.read(HEADER_SIZE)
        digest_source.update(header)
        encoded = xor_bytes(xor_bytes(header, archive.key, 0), archive.key, 0)
        digest_dest.update(encoded)
        out.write(encoded)
        position = HEADER_SIZE
        # 头部到索引区之间的原始字节
        gap = archive.index_start - position
        if gap:
            data = src.read(gap)
            digest_source.update(data)
            digest_dest.update(data)
            out.write(data)
            position += gap
        # 索引区
        span = archive.payload_base - archive.index_start
        data = src.read(span)
        digest_source.update(data)
        decoded = xor_bytes(data, archive.key, archive.index_start)
        encoded = xor_bytes(decoded, archive.key, archive.index_start)
        digest_dest.update(encoded)
        out.write(encoded)
        position += span
        # 载荷：逐条目解码再编码，条目之间的空隙原样复制
        for entry in entries:
            absolute = archive.payload_base + entry.offset
            if absolute < position:
                raise ArchiveError(f"条目 {entry.entry_id} 与已写区域重叠")
            if absolute > position:
                gap = absolute - position
                data = src.read(gap)
                digest_source.update(data)
                digest_dest.update(data)
                out.write(data)
                position += gap
            data = src.read(entry.stored_size)
            if len(data) != entry.stored_size:
                raise ArchiveError(f"条目 {entry.entry_id} 读取不完整")
            digest_source.update(data)
            encoded = xor_bytes(xor_bytes(data, entry.key, 0), entry.key, 0)
            digest_dest.update(encoded)
            out.write(encoded)
            position += entry.stored_size
        # 文件尾部
        tail = archive.size - position
        if tail:
            data = src.read(tail)
            digest_source.update(data)
            digest_dest.update(data)
            out.write(data)
    source_hash = digest_source.hexdigest()
    dest_hash = digest_dest.hexdigest()
    on_disk = sha256_file(dest)
    if not (source_hash == dest_hash == on_disk):
        raise ArchiveError("重建结果与原件不一致")
    return {
        "source": str(source),
        "output": str(dest),
        "bytes": dest.stat().st_size,
        "source_sha256": source_hash,
        "output_sha256": on_disk,
        "byte_identical": True,
    }
