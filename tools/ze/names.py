"""按 NUL 分隔的文本表做等长中文替换。

用于物品名等“固定长度文本槽”：中文译名编码后不足原长度时用空格补齐，
不改变资源长度和内部偏移；找不到任何名字或译名超长时拒绝执行。
"""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_ENCODING = "cp932"


class NamePatchError(ValueError):
    """物品名替换请求不合法。"""


def _encode(value: str, encoding: str) -> bytes:
    try:
        return value.encode(encoding)
    except UnicodeEncodeError as exc:
        raise NamePatchError(f"无法用 {encoding} 编码：{value!r}") from exc


def replace_names(
    data: bytes,
    mapping: dict[str, str],
    encoding: str = DEFAULT_ENCODING,
) -> bytes:
    """把 NUL 分隔文本表中的日文名替换为等长中文名。

    文本表元素可能是 ``^名字``（带前缀）或裸名字；只做整段匹配，
    避免把 ``ドライバー`` 误替换进 ``精密ドライバー``。
    """
    if not mapping:
        raise NamePatchError("映射为空")
    encoded: dict[bytes, bytes] = {}
    for source, target in mapping.items():
        source_bytes = _encode(source, encoding)
        target_bytes = _encode(target, encoding)
        if len(target_bytes) > len(source_bytes):
            raise NamePatchError(
                f"译名过长：{source!r} 为 {len(source_bytes)} 字节，{target!r} 为 {len(target_bytes)} 字节"
            )
        if b"\x00" in target_bytes:
            raise NamePatchError("译名不能包含 NUL")
        encoded[source_bytes] = target_bytes + b" " * (len(source_bytes) - len(target_bytes))

    parts = data.split(b"\x00")
    replaced = 0
    for index, part in enumerate(parts):
        prefix = b""
        body = part
        if part.startswith(b"^"):
            prefix, body = b"^", part[1:]
        replacement = encoded.get(body)
        if replacement is not None:
            parts[index] = prefix + replacement
            replaced += 1
    if replaced == 0:
        raise NamePatchError("资源中没有找到任何待替换名字")
    result = b"\x00".join(parts)
    if len(result) != len(data):
        raise NamePatchError("替换后资源长度变化")
    return result


def load_mapping(path: Path, encoding: str = DEFAULT_ENCODING) -> dict[str, str]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not payload:
        raise NamePatchError("映射文件必须是 {日文: 中文} 对象")
    mapping: dict[str, str] = {}
    for source, target in payload.items():
        if not isinstance(source, str) or not isinstance(target, str) or not source or not target:
            raise NamePatchError("映射文件包含非法条目")
        _encode(source, encoding)
        _encode(target, encoding)
        mapping[source] = target
    return mapping
