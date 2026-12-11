"""生成与应用紧凑的二进制增量补丁。

补丁格式（全部小端）::

    magic         8 字节  b"ZEPATCH1"
    source sha256 32 字节
    target sha256 32 字节
    target size   uint64
    block size    uint32
    chunk count   uint32
    chunks        (offset uint64, length uint32, bytes) ...

目标文件必须不小于源文件；尾部多出的部分作为一个块写入。
"""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

MAGIC = b"ZEPATCH1"
HEADER = struct.Struct("<8s32s32sQII")
CHUNK = struct.Struct("<QI")
DEFAULT_BLOCK = 64 * 1024


class DeltaError(ValueError):
    """增量补丁请求不合法。"""


def sha256_file(path: Path, chunk: int = 4 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda: stream.read(chunk), b""):
            digest.update(data)
    return digest.hexdigest()


def make_patch(
    source: Path,
    target: Path,
    output: Path,
    block: int = DEFAULT_BLOCK,
) -> dict:
    source = Path(source)
    target = Path(target)
    output = Path(output)
    if block <= 0:
        raise DeltaError("块大小必须为正")
    source_size = source.stat().st_size
    target_size = target.stat().st_size
    if target_size < source_size:
        raise DeltaError("目标文件小于源文件，当前不支持截断")
    chunks: list[tuple[int, bytes]] = []
    with source.open("rb") as src, target.open("rb") as tgt:
        offset = 0
        while offset < source_size:
            length = min(block, source_size - offset)
            a = src.read(length)
            b = tgt.read(length)
            if a != b:
                chunks.append((offset, b))
            offset += length
        if target_size > source_size:
            tgt.seek(source_size)
            tail = tgt.read(target_size - source_size)
            if len(tail) != target_size - source_size:
                raise DeltaError("读取目标文件尾部失败")
            chunks.append((source_size, tail))
    source_hash = sha256_file(source)
    target_hash = sha256_file(target)
    with output.open("wb") as out:
        out.write(HEADER.pack(MAGIC, bytes.fromhex(source_hash), bytes.fromhex(target_hash), target_size, block, len(chunks)))
        for offset, data in chunks:
            out.write(CHUNK.pack(offset, len(data)))
            out.write(data)
    return {
        "patch": str(output),
        "bytes": output.stat().st_size,
        "chunks": len(chunks),
        "changed_bytes": sum(len(data) for _offset, data in chunks),
        "source_sha256": source_hash,
        "target_sha256": target_hash,
        "source_size": source_size,
        "target_size": target_size,
    }


def read_header(patch: Path) -> dict:
    with Path(patch).open("rb") as stream:
        raw = stream.read(HEADER.size)
    if len(raw) != HEADER.size:
        raise DeltaError("补丁过短")
    magic, source_hash, target_hash, target_size, block, count = HEADER.unpack(raw)
    if magic != MAGIC:
        raise DeltaError("补丁格式不匹配")
    return {
        "source_sha256": source_hash.hex(),
        "target_sha256": target_hash.hex(),
        "target_size": target_size,
        "block_size": block,
        "chunks": count,
    }


def apply_patch(source: Path, patch: Path, output: Path | None = None) -> dict:
    """把补丁应用到 ``source``（写入 ``output`` 或原地）。测试用。"""
    source = Path(source)
    patch = Path(patch)
    if output is None:
        output = source
    if sha256_file(source) != read_header(patch)["source_sha256"]:
        raise DeltaError("源文件指纹与补丁不匹配")
    target_size = read_header(patch)["target_size"]
    with output.open("r+b" if output.exists() else "wb") as out:
        with patch.open("rb") as stream:
            raw = stream.read(HEADER.size)
            _m, _s, expected, target_size, _b, count = HEADER.unpack(raw)
            for _ in range(count):
                chunk_header = stream.read(CHUNK.size)
                if len(chunk_header) != CHUNK.size:
                    raise DeltaError("补丁块头不完整")
                offset, length = CHUNK.unpack(chunk_header)
                data = stream.read(length)
                if len(data) != length:
                    raise DeltaError("补丁块数据不完整")
                out.seek(offset)
                out.write(data)
        out.truncate(target_size)
        out.flush()
    if sha256_file(output) != expected.hex():
        raise DeltaError("应用后指纹与补丁目标不匹配")
    return {"target": str(output), "sha256": expected.hex(), "bytes": target_size}
