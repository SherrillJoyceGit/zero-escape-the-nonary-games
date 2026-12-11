"""读取汉化包中的块状归档补丁（``<offset>.patch``）。

汉化包安装器载荷里，每个目标文件被切成 128 KiB 块，块文件以目标文件内的绝对
偏移命名；缺失或空块表示该区域不改。块集合包含 ``p_o``（旧）与 ``p_n``（新）。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from .archive import HEADER, ENTRY, ArchiveError, Entry, derive_key, xor_bytes

BLOCK = 131072


@dataclass(frozen=True)
class PatchHeader:
    index_start: int
    payload_base: int
    count: int
    table: int


class BlockSet:
    """一个块集合（例如 ``p_n``）。"""

    def __init__(self, directory: Path):
        self.directory = Path(directory)
        if not self.directory.is_dir():
            raise ArchiveError(f"块目录不存在：{self.directory}")
        self.blocks = {
            int(path.stem): path.read_bytes()
            for path in self.directory.glob("*.patch")
        }
        if not self.blocks:
            raise ArchiveError(f"块目录为空：{self.directory}")
        first = self.blocks[min(self.blocks)]
        if len(first) < HEADER.size:
            raise ArchiveError("首个块不足头部长度")
        self.key = derive_key(first[:4])
        signature, unknown, index_start, payload_base, field4 = HEADER.unpack(
            xor_bytes(first[: HEADER.size], self.key, 0)
        )
        if signature != b"bin.":
            raise ArchiveError(f"块集合不是 bin. 归档：{signature!r}")
        if not (32 <= index_start < payload_base):
            raise ArchiveError("块集合头部字段不合法")
        self.index_start = index_start
        self.payload_base = payload_base
        self.field4 = field4
        head = self.read(index_start, 8)
        if head is None:
            raise ArchiveError("索引区头部缺失")
        table_relative, count = struct.unpack("<II", xor_bytes(head, self.key, index_start))
        self.table = index_start + table_relative
        self.count = count
        self.header = PatchHeader(index_start, payload_base, count, self.table)

    def read(self, offset: int, size: int) -> bytes | None:
        parts: list[bytes] = []
        while size:
            block, start = divmod(offset, BLOCK)
            span = min(size, BLOCK - start)
            chunk = self.blocks.get(block * BLOCK, b"")
            if start + span > len(chunk):
                return None
            parts.append(chunk[start : start + span])
            offset += span
            size -= span
        return b"".join(parts)

    def rows(self) -> Iterator[tuple[int, Entry]]:
        for ordinal in range(self.count):
            position = self.table + ordinal * ENTRY.size
            raw = self.read(position, ENTRY.size)
            if raw is None:
                continue
            offset, key, stored_size, field16, entry_id, flags, field28 = ENTRY.unpack(
                xor_bytes(raw, self.key, position)
            )
            yield ordinal, Entry(ordinal, offset, key, stored_size, field16, entry_id, flags, field28)

    def resource(self, row: Entry) -> bytes | None:
        if not row.stored_size:
            return b""
        raw = self.read(self.payload_base + row.offset, row.stored_size)
        if raw is None:
            return None
        return xor_bytes(raw, row.key, 0)
