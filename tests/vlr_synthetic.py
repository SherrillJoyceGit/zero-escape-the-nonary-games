"""VLR 合成资源，供单元测试使用（不含任何游戏数据）。"""

from __future__ import annotations

import io
import struct
import zipfile
from pathlib import Path
from typing import Iterable, Sequence

from tests.synthetic import build_archive, split_blocks

LUA_HEADER = b"\x1bLua" + bytes([0x51, 0, 1, 4, 4, 4, 8, 0])


def lua_chunk(source: bytes, strings: Sequence[bytes], code: bytes = b"") -> bytes:
    """构造一个最小的 Lua 5.1 字节码块（无调试信息）。"""
    if len(code) % 4:
        raise ValueError("code 必须是 4 字节对齐")
    body = bytearray(LUA_HEADER)
    body += struct.pack("<I", len(source)) + source
    body += struct.pack("<II", 0, 0)  # linedefined / lastlinedefined
    body += bytes([0, 0, 0, 2])  # nups / numparams / is_vararg / maxstacksize
    body += struct.pack("<I", len(code) // 4) + code
    body += struct.pack("<I", len(strings))
    for value in strings:
        body += b"\x04" + struct.pack("<I", len(value)) + value
    body += struct.pack("<I", 0)  # prototypes
    return bytes(body)


def fot_font(
    codepoints: Iterable[int],
    *,
    name: bytes = b"FOT-RodinCattleya Pro",
    magic: int = 0x39,
    tail: bytes = b"\x00" * 16,
) -> bytes:
    codes = list(codepoints)
    body = bytearray()
    body += struct.pack("<III", magic, len(codes), len(name))
    body += name
    body += struct.pack("<I", 2) + b"DB"
    for index, code in enumerate(codes):
        body += struct.pack("<II", index, code)
    body += tail
    return bytes(body)


def skp2_font(style: bytes = b"Italic", tail: bytes = b"\x00" * 16) -> bytes:
    """构造 0x79/SKP2 容器头，用于类型变化测试。"""
    body = bytearray()
    body += struct.pack("<III", 0x79, 1, 4) + b"SKP2"
    body += struct.pack("<I", len(style)) + style
    body += tail
    return bytes(body)


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return output.getvalue()


def dds(payload: bytes = b"\x00" * 32) -> bytes:
    return b"DDS " + struct.pack("<I", 124) + payload


def archive_with(path: Path, resources: Sequence[tuple[int, bytes, int]]) -> Path:
    return build_archive(path, resources, index_start=64, payload_base=4096)


def blocksets(root: Path, old: Path, new: Path) -> tuple[Path, Path]:
    return split_blocks(old, root / "p_o"), split_blocks(new, root / "p_n")
