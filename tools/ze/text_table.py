"""按等长字节串替换资源内的日文文本（保留控制码与结构）。"""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_ENCODING = "cp932"


class TextTableError(ValueError):
    """文本替换请求不合法。"""


def replace_strings(
    data: bytes,
    mapping: dict[str, str],
    encoding: str = DEFAULT_ENCODING,
) -> bytes:
    """把资源中的整段日文替换为等长中文（空格补齐）。

    ``mapping`` 的键必须与资源中的原始字节完全一致；只做整段替换，
    不会误改其他包含相同片段的字符串。
    """
    if not mapping:
        raise TextTableError("映射为空")
    encoded: dict[bytes, bytes] = {}
    for source, target in mapping.items():
        try:
            source_bytes = source.encode(encoding)
            target_bytes = target.encode(encoding)
        except UnicodeEncodeError as exc:
            raise TextTableError(f"无法用 {encoding} 编码：{source!r} / {target!r}") from exc
        if len(target_bytes) > len(source_bytes):
            raise TextTableError(
                f"译名过长：{source!r} 为 {len(source_bytes)} 字节，{target!r} 为 {len(target_bytes)} 字节"
            )
        if b"\x00" in target_bytes:
            raise TextTableError("译名不能包含 NUL")
        encoded[source_bytes] = target_bytes + b" " * (len(source_bytes) - len(target_bytes))

    result = data
    for source_bytes in sorted(encoded, key=len, reverse=True):
        if source_bytes not in result:
            raise TextTableError(f"资源中找不到原文：{source_bytes[:40]!r}")
        result = result.replace(source_bytes, encoded[source_bytes])
    if len(result) != len(data):
        raise TextTableError("替换后资源长度变化")
    return result


def load_text_map(path: Path, encoding: str = DEFAULT_ENCODING) -> dict[int, dict[str, str]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not payload:
        raise TextTableError("文本映射必须是 {entry_id: {日文: 中文}} 对象")
    result: dict[int, dict[str, str]] = {}
    for entry_id, mapping in payload.items():
        try:
            key = int(entry_id)
        except (TypeError, ValueError) as exc:
            raise TextTableError(f"非法条目 id：{entry_id!r}") from exc
        if not isinstance(mapping, dict) or not mapping:
            raise TextTableError(f"条目 {entry_id} 的映射为空")
        for source, target in mapping.items():
            if not isinstance(source, str) or not isinstance(target, str) or not source or not target:
                raise TextTableError(f"条目 {entry_id} 包含非法映射")
            try:
                source.encode(encoding)
                target.encode(encoding)
            except UnicodeEncodeError as exc:
                raise TextTableError(f"条目 {entry_id} 含无法编码的文本") from exc
        result[key] = mapping
    return result
