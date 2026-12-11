"""把引擎按系统语言选择日语的分支改成中文系统也命中。

依据：``skp2gp_dll.dll`` 在文件偏移 0xb7b28 附近调用
``GetUserDefaultLocaleName``，把结果与 UTF-16 字符串 ``ja-JP`` 比较。
把该字符串等长改为 ``zh-CN``，中文系统即被当作日语环境处理；改回即可还原。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

NEEDLE = "ja-JP".encode("utf-16le")
REPLACEMENT = "zh-CN".encode("utf-16le")
TERMINATOR = b"\x00\x00"


class LocalePatchError(ValueError):
    """语言补丁请求不合法。"""


def find_locale_strings(data: bytes) -> list[int]:
    positions: list[int] = []
    start = 0
    while True:
        position = data.find(NEEDLE, start)
        if position < 0:
            return positions
        positions.append(position)
        start = position + 1


def patch_locale(data: bytes, offset: int | None = None) -> tuple[bytes, dict]:
    """把 UTF-16 ``ja-JP`` 换成等长 ``zh-CN``。

    未指定 ``offset`` 时要求全文只出现一次，避免误改。
    """
    positions = find_locale_strings(data)
    if offset is None:
        if len(positions) != 1:
            raise LocalePatchError(
                "ja-JP 出现 %d 次，无法自动定位；请用 offset 指定" % len(positions)
            )
        offset = positions[0]
    if offset not in positions:
        raise LocalePatchError(f"偏移 {offset} 处不是 UTF-16 ja-JP")
    if not data.startswith(TERMINATOR, offset + len(NEEDLE)):
        raise LocalePatchError("ja-JP 后没有 UTF-16 终止符")
    patched = bytearray(data)
    patched[offset : offset + len(REPLACEMENT)] = REPLACEMENT
    changed = [i for i in range(len(NEEDLE)) if NEEDLE[i] != REPLACEMENT[i]]
    if len(changed) != 4:
        raise LocalePatchError("替换长度或内容异常")
    result = bytes(patched)
    if len(result) != len(data):
        raise LocalePatchError("补丁改变了文件大小")
    return result, {
        "offset": offset,
        "before": NEEDLE.decode("utf-16le"),
        "after": REPLACEMENT.decode("utf-16le"),
        "changed_bytes": len(changed),
        "occurrences": len(positions),
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "output_sha256": hashlib.sha256(result).hexdigest(),
    }


def patch_file(source: Path, dest: Path, offset: int | None = None) -> dict:
    source = Path(source)
    dest = Path(dest)
    if dest.exists():
        raise LocalePatchError(f"输出已存在：{dest}")
    data = source.read_bytes()
    patched, report = patch_locale(data, offset)
    dest.write_bytes(patched)
    report.update({"source": str(source), "output": str(dest), "bytes": len(patched)})
    return report
