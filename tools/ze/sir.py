"""SIR1 资源中的 Talk 文本记录定位与等长替换。

Talk 记录形如 ``MessageId\\x00Talk\\x00Speaker\\x00Text\\x00``，文本是字节串，
按具体资源语言的代码页解释。等长替换不移动后续数据，可用于最小显示实验。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator

TALK = re.compile(rb"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]{2,79})\x00Talk\x00([^\x00]*)\x00([^\x00]*)\x00")
NARRATION = re.compile(rb"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]{2,79})\x00Narration\x00\x00([^\x00]*)\x00")


class TextPatchError(ValueError):
    """文本替换请求不合法。"""


@dataclass(frozen=True)
class TalkRecord:
    message_id: bytes
    speaker: bytes
    text: bytes
    start: int
    end: int


@dataclass(frozen=True)
class NarrationRecord:
    message_id: bytes
    text: bytes
    start: int
    end: int


def iter_talk(data: bytes) -> Iterator[TalkRecord]:
    for match in TALK.finditer(data):
        message, speaker, text = match.groups()
        yield TalkRecord(message, speaker, text, match.start(3), match.end(3))


def iter_narration(data: bytes) -> Iterator[NarrationRecord]:
    for match in NARRATION.finditer(data):
        message, text = match.groups()
        yield NarrationRecord(message, text, match.start(2), match.end(2))


def _needle(message_id: str | bytes) -> bytes:
    return message_id.encode("ascii") if isinstance(message_id, str) else message_id


def find_text(data: bytes, kind: str, message_id: str | bytes) -> bytes:
    needle = _needle(message_id)
    if kind == "talk":
        records = [record for record in iter_talk(data) if record.message_id == needle]
    elif kind == "narration":
        records = [record for record in iter_narration(data) if record.message_id == needle]
    else:
        raise TextPatchError(f"未知记录类型：{kind}")
    if not records:
        raise TextPatchError(f"找不到 {kind} 消息 {needle!r}")
    if len(records) > 1:
        raise TextPatchError(f"{kind} 消息 {needle!r} 出现 {len(records)} 次")
    return records[0].text


def replace_text(data: bytes, kind: str, message_id: str | bytes, text: bytes) -> bytes:
    needle = _needle(message_id)
    if kind == "talk":
        records = [record for record in iter_talk(data) if record.message_id == needle]
    elif kind == "narration":
        records = [record for record in iter_narration(data) if record.message_id == needle]
    else:
        raise TextPatchError(f"未知记录类型：{kind}")
    if not records:
        raise TextPatchError(f"找不到 {kind} 消息 {needle!r}")
    if len(records) > 1:
        raise TextPatchError(f"{kind} 消息 {needle!r} 出现 {len(records)} 次")
    record = records[0]
    if len(text) != len(record.text):
        raise TextPatchError(
            f"新文本 {len(text)} 字节，原文本 {len(record.text)} 字节；当前只支持等长替换"
        )
    if b"\x00" in text:
        raise TextPatchError("新文本不能包含 NUL")
    return data[: record.start] + text + data[record.end :]


def find_talk(data: bytes, message_id: str | bytes) -> TalkRecord:
    needle = _needle(message_id)
    matches = [record for record in iter_talk(data) if record.message_id == needle]
    if not matches:
        raise TextPatchError(f"找不到消息 {needle!r}")
    if len(matches) > 1:
        raise TextPatchError(f"消息 {needle!r} 出现 {len(matches)} 次")
    return matches[0]


def replace_talk_text(data: bytes, message_id: str | bytes, text: bytes) -> bytes:
    """把指定消息的文本替换为等长字节串。"""
    return replace_text(data, "talk", message_id, text)


def replace_talk_text_utf8(data: bytes, message_id: str | bytes, text: str, encoding: str) -> bytes:
    """按给定代码页编码后等长替换。"""
    try:
        encoded = text.encode(encoding)
    except UnicodeEncodeError as exc:
        raise TextPatchError(f"文本无法用 {encoding} 编码：{exc}") from exc
    return replace_talk_text(data, message_id, encoded)
