"""合成 ``bin.`` 归档与块补丁，供单元测试使用（不含任何游戏数据）。"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Sequence

from tools.ze.archive import ENTRY, HEADER, MAGIC, align16, xor_bytes


def build_archive(
    path: Path,
    resources: Sequence[tuple[int, bytes, int]],
    *,
    key: int = 0x11223344,
    index_start: int = 64,
    payload_base: int = 4096,
    unknown: int = 32,
    field4: int | None = None,
) -> Path:
    """``resources`` 为 ``(entry_id, data, entry_key)`` 列表。"""
    path = Path(path)
    count = len(resources)
    table_start = 8
    index_length = table_start + count * ENTRY.size
    if index_start < HEADER.size or index_start + index_length > payload_base:
        raise ValueError("索引区放不下")

    offsets: list[int] = []
    position = 0
    encoded_blobs: list[bytes] = []
    for _entry_id, data, entry_key in resources:
        position = align16(position)
        offsets.append(position)
        encoded_blobs.append(xor_bytes(data, entry_key, 0))
        position += len(data)

    header_plain = HEADER.pack(
        MAGIC,
        unknown,
        index_start,
        payload_base,
        payload_base if field4 is None else field4,
    )
    header_encoded = xor_bytes(header_plain, key, 0)

    index_plain = bytearray(payload_base - index_start)
    struct.pack_into("<II", index_plain, 0, table_start, count)
    for index, (entry_id, data, entry_key) in enumerate(resources):
        struct.pack_into(
            "<QIIIIII",
            index_plain,
            table_start + index * ENTRY.size,
            offsets[index],
            entry_key,
            len(data),
            0,
            entry_id,
            0,
            0,
        )
    index_encoded = xor_bytes(bytes(index_plain), key, index_start)

    body = bytearray(payload_base + position)
    body[0 : HEADER.size] = header_encoded
    body[index_start:payload_base] = index_encoded
    for index, blob in enumerate(encoded_blobs):
        start = payload_base + offsets[index]
        body[start : start + len(blob)] = blob
    path.write_bytes(bytes(body))
    return path


def split_blocks(source: Path, directory: Path, block_size: int = 131072) -> Path:
    """把整个文件切成 ``<offset>.patch`` 块目录，便于测试块补丁读取。"""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    data = Path(source).read_bytes()
    for offset in range(0, len(data), block_size):
        chunk = data[offset : offset + block_size]
        if chunk:
            (directory / f"{offset}.patch").write_bytes(chunk)
    return directory
