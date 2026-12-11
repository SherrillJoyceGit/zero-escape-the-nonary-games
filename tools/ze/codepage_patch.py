"""把引擎里硬编码的编码名替换成另一个编码名（等长或更短）。

依据：``skp2gp_dll.dll`` 文件偏移 0x2c16f0 附近有 ASCII 字符串
``Japanese_Japan.932``，与语言/locale 判定代码相邻。若该名称被用于选择
文本编码，改成 ``Chinese_China.936`` 可让日语模式按 GBK 解码中文。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

DEFAULT_BEFORE = b"Japanese_Japan.932"
DEFAULT_AFTER = b"Chinese_China.936"


class CodepagePatchError(ValueError):
    """编码名补丁请求不合法。"""


def find_name(data: bytes, name: bytes) -> list[int]:
    needle = name + b"\x00"
    positions: list[int] = []
    start = 0
    while True:
        position = data.find(needle, start)
        if position < 0:
            return positions
        positions.append(position)
        start = position + 1


def patch_name(data: bytes, before: bytes = DEFAULT_BEFORE, after: bytes = DEFAULT_AFTER) -> tuple[bytes, dict]:
    if not before or not after:
        raise CodepagePatchError("编码名不能为空")
    if len(after) > len(before):
        raise CodepagePatchError("新编码名更长，无法等长覆盖")
    positions = find_name(data, before)
    if len(positions) != 1:
        raise CodepagePatchError(f"{before!r} 出现 {len(positions)} 次，无法自动定位")
    offset = positions[0]
    replacement = after + b"\x00" * (len(before) - len(after)) + b"\x00"
    patched = data[:offset] + replacement + data[offset + len(before) + 1 :]
    if len(patched) != len(data):
        raise CodepagePatchError("补丁改变了文件大小")
    return patched, {
        "offset": offset,
        "before": before.decode("ascii"),
        "after": after.decode("ascii"),
        "occurrences": 1,
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "output_sha256": hashlib.sha256(patched).hexdigest(),
    }


def patch_file(
    source: Path,
    dest: Path,
    before: bytes = DEFAULT_BEFORE,
    after: bytes = DEFAULT_AFTER,
) -> dict:
    source = Path(source)
    dest = Path(dest)
    if dest.exists():
        raise CodepagePatchError(f"输出已存在：{dest}")
    patched, report = patch_name(source.read_bytes(), before, after)
    dest.write_bytes(patched)
    report.update({"source": str(source), "output": str(dest), "bytes": len(patched)})
    return report
