"""Virtue's Last Reward（VLR）Xbox 中文资源移植。

与 999 的差异（依据 2026-12-12 的只读调研）：

- 目标归档是日语数据 ``ze2_data_jp.bin``，不是 999 的 ``ze1_data.bin``；
- 文本是 UTF-8 的 Lua 5.1 字节码，去掉源码路径后可与 Xbox 逐字节比较；
- 字体是 ``FOT-RodinCattleya Pro`` / ``SKP2`` 自定义容器；
- 界面图片是 ZIP，需要按本地文件头解析并用新 DDS 重建；
- 安装器里的 ``pl_o``/``pl_n`` 是 Steam 专用 .NET 启动器，Xbox 不可用。

本模块只做资源搬运，不重新翻译，也不修改游戏目录；写操作都要求显式输出路径。
"""

from __future__ import annotations

import hashlib
import io
import json
import struct
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .archive import Archive, Entry, sha256_file, xor_bytes
from .steam_patch import BlockSet

SCHEMA = 1
LUA_MAGIC = b"\x1bLua"
DDS_MAGIC = b"DDS "
ZIP_MAGIC = b"PK\x03\x04"
FONT_MAGICS = (0x39, 0x79)
FONT_NAME_PREFIXES = (b"FOT-", b"SKP2")
FONT_VERSION = 2
FONT_TAG = b"DB"
FONT_MAX_BUILD_DIFF = 16
FONT_BUILD_WINDOW = 64
DEFAULT_MAX_RESOURCE = 32 * 1024 * 1024
LUA_ALLOW_DRIFT_DEFAULT: tuple[int, ...] = ()


class VlrError(ValueError):
    """VLR 资源或计划不合法。"""


# ---------------------------------------------------------------------------
# Lua 5.1 字节码
# ---------------------------------------------------------------------------


def _u32(data: bytes, offset: int) -> int:
    if offset + 4 > len(data):
        raise VlrError("Lua 字节码读取越界")
    return struct.unpack_from("<I", data, offset)[0]


def lua_source(data: bytes) -> bytes:
    """返回 Lua 5.1 字节码的源码路径（含结尾 NUL）。"""
    if len(data) < 16 or data[:4] != LUA_MAGIC:
        raise VlrError("不是 Lua 5.1 字节码")
    size = _u32(data, 12)
    end = 16 + size
    if end > len(data):
        raise VlrError("Lua 源码长度越界")
    return data[16:end]


def lua_rest(data: bytes) -> bytes:
    """去掉源码路径后的 Lua 字节码（含调试信息），用于跨平台比较。

    汉化包与 Xbox 的差异只应来自构建机源码路径；去掉该字段后应逐字节一致。
    """
    source = lua_source(data)
    return data[16 + len(source) :]


def _lua_walk(data: bytes, pos: int, out: list[bytes]) -> int:
    """解析一个函数原型直到嵌套原型结束；不解析调试信息。

    游戏使用的 Lua 5.1 构建把行号表按 4 字节整数保存，与标准 ``luac`` 的
    单字节行号不同；字符串常量与可执行内容都在原型区，跳过调试信息即可。
    """
    size = _u32(data, pos)
    pos += 4 + size  # source
    pos += 8  # linedefined / lastlinedefined
    pos += 4  # nups / numparams / is_vararg / maxstacksize
    code_count = _u32(data, pos)
    pos += 4 + code_count * 4
    const_count = _u32(data, pos)
    pos += 4
    for _ in range(const_count):
        kind = data[pos]
        pos += 1
        if kind == 0:  # nil
            continue
        if kind == 1:  # boolean
            pos += 1
            continue
        if kind == 3:  # number
            pos += 8
            continue
        if kind == 4:  # string
            length = _u32(data, pos)
            pos += 4
            out.append(data[pos : pos + length])
            pos += length
            continue
        raise VlrError(f"未知 Lua 常量类型：{kind}")
    proto_count = _u32(data, pos)
    pos += 4
    for _ in range(proto_count):
        pos = _lua_walk(data, pos, out)
    return pos


def lua_strings(data: bytes) -> list[bytes]:
    """解析 Lua 5.1 字节码中的字符串常量（含嵌套函数）。"""
    if len(data) < 12 or data[:4] != LUA_MAGIC:
        raise VlrError("不是 Lua 5.1 字节码")
    out: list[bytes] = []
    _lua_walk(data, 12, out)
    return out


def lua_body(data: bytes) -> bytes:
    """返回源码路径之后、调试信息之前的可执行内容（代码/常量/原型）。"""
    source = lua_source(data)
    out: list[bytes] = []
    end = _lua_walk(data, 12, out)
    return data[16 + len(source) : end]


def lua_text(data: bytes) -> str:
    """把 Lua 字符串常量解码为 UTF-8 文本（忽略无法解码的常量）。"""
    parts: list[str] = []
    for raw in lua_strings(data):
        try:
            parts.append(raw.decode("utf-8"))
        except UnicodeDecodeError:
            continue
    return "".join(parts)


# ---------------------------------------------------------------------------
# FOT 字体容器
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FontInfo:
    magic: int
    count: int
    name: bytes
    version: int
    tag: bytes
    table_end: int
    codepoints: tuple[int, ...]

    @property
    def name_text(self) -> str:
        return self.name.decode("utf-8", "replace")


def parse_font(data: bytes) -> FontInfo:
    """解析 FOT/SKP2 字体容器头与 cmap 表。"""
    if len(data) < 18:
        raise VlrError("字体容器过短")
    magic, count, name_len = struct.unpack_from("<III", data, 0)
    if magic not in FONT_MAGICS:
        raise VlrError(f"字体容器标识不匹配：0x{magic:x}")
    name_end = 12 + name_len
    if name_len == 0 or name_end + 6 > len(data):
        raise VlrError("字体名称越界")
    name = data[12:name_end]
    if not name.startswith(FONT_NAME_PREFIXES):
        raise VlrError(f"未知字体名称：{name!r}")
    version = struct.unpack_from("<I", data, name_end)[0]
    tag = data[name_end + 4 : name_end + 6]
    if version != FONT_VERSION or tag != FONT_TAG:
        raise VlrError(f"字体版本不匹配：version={version} tag={tag!r}")
    table_end = name_end + 6 + count * 8
    if table_end > len(data):
        raise VlrError("字体 cmap 表越界")
    codepoints: list[int] = []
    for index in range(count):
        _glyph, code = struct.unpack_from("<II", data, name_end + 6 + index * 8)
        if 0x20 <= code <= 0x10FFFF:
            codepoints.append(code)
    return FontInfo(magic, count, name, version, tag, table_end, tuple(codepoints))


def _small_diff(a: bytes, b: bytes, limit: int = FONT_MAX_BUILD_DIFF) -> bool:
    if len(a) != len(b):
        return False
    return sum(1 for left, right in zip(a, b) if left != right) <= limit


def _is_skp2(data: bytes) -> bool:
    return data[:4] == b"\x79\x00\x00\x00"


def font_gate(old: bytes, xbox: bytes, new: bytes) -> tuple[bool, str]:
    """判断旧字体与 Xbox 字体是否足够一致，从而可以移植新字体。

    0x39 是 FOT 容器（名称 + 版本 + cmap）；0x79 是 SKP2 容器（名称后跟样式名），
    两者头结构不同。汉化包把 0x79 斜体槽替换成 0x39 常规字体，因此需要单独放行。
    """
    if old == xbox:
        return True, "字体与 Xbox 一致"
    if _is_skp2(old) and _is_skp2(xbox) and _small_diff(old, xbox):
        return True, "SKP2 字体仅构建标识不同"
    try:
        old_info = parse_font(old)
        xbox_info = parse_font(xbox)
    except VlrError:
        old_info = xbox_info = None
    if old_info is not None and xbox_info is not None:
        if (
            old_info.magic == xbox_info.magic
            and old_info.count == xbox_info.count
            and old_info.name == xbox_info.name
            and old_info.version == xbox_info.version
            and old_info.tag == xbox_info.tag
            and old_info.table_end == xbox_info.table_end
            and old[: old_info.table_end] == xbox[: xbox_info.table_end]
        ):
            tail_old = old[old_info.table_end :]
            tail_xbox = xbox[xbox_info.table_end :]
            diffs = [
                index
                for index, (left, right) in enumerate(zip(tail_old, tail_xbox))
                if left != right
            ]
            if len(tail_old) == len(tail_xbox) and len(diffs) <= FONT_MAX_BUILD_DIFF:
                if all(index < FONT_BUILD_WINDOW for index in diffs):
                    return True, "字体 cmap 一致，仅构建标识不同"
    try:
        parse_font(new)
    except VlrError:
        return False, "新字体容器不合法"
    if _is_skp2(old) and _is_skp2(xbox) and len(old) == len(xbox) and _small_diff(old, xbox):
        return True, "字体类型由 SKP2 转为 FOT，构建标识不同"
    return False, "字体容器与 Xbox 不一致"


def font_coverage(fonts: Iterable[bytes]) -> set[int]:
    """返回字体容器 cmap 覆盖的 Unicode 码位并集。"""
    covered: set[int] = set()
    for data in fonts:
        info = parse_font(data)
        covered.update(info.codepoints)
    return covered


# ---------------------------------------------------------------------------
# ZIP（本地文件头）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ZipEntry:
    name: str
    method: int
    crc32: int
    compressed_size: int
    uncompressed_size: int
    data: bytes
    is_dir: bool

    def plain(self) -> bytes:
        if self.is_dir:
            return b""
        if self.method == 0:
            return self.data
        if self.method == 8:
            import zlib

            return zlib.decompress(self.data, -15)
        raise VlrError(f"不支持的 ZIP 压缩方法：{self.method}")


def parse_zip_local(data: bytes) -> list[ZipEntry]:
    """解析 ZIP 的本地文件头（不依赖中央目录）。

    汉化包里的新 ZIP 由补丁工具写出，中央目录不可靠；本地头足够还原图片。
    """
    if data[:4] != ZIP_MAGIC:
        raise VlrError("不是 ZIP 本地文件头")
    entries: list[ZipEntry] = []
    pos = 0
    while pos + 4 <= len(data) and data[pos : pos + 4] == ZIP_MAGIC:
        if pos + 30 > len(data):
            raise VlrError("ZIP 本地头越界")
        (
            _sig,
            _version,
            flags,
            method,
            _time,
            _date,
            crc32,
            comp_size,
            uncomp_size,
            name_len,
            extra_len,
        ) = struct.unpack_from("<IHHHHHIIIHH", data, pos)
        name_start = pos + 30
        name_end = name_start + name_len
        data_start = name_end + extra_len
        data_end = data_start + comp_size
        if data_end > len(data):
            raise VlrError("ZIP 条目数据越界")
        name = data[name_start:name_end].decode("utf-8", "replace")
        entries.append(
            ZipEntry(
                name=name,
                method=method,
                crc32=crc32,
                compressed_size=comp_size,
                uncompressed_size=uncomp_size,
                data=data[data_start:data_end],
                is_dir=name.endswith("/"),
            )
        )
        pos = data_end
        if flags & 0x08:
            # 数据描述符：本地头里的尺寸可能为 0，无法可靠定位；直接停止。
            break
    return entries


def rebuild_zip(entries: Iterable[ZipEntry]) -> bytes:
    """用新条目数据重建标准 ZIP（deflate，固定时间戳，不含目录条目）。"""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for entry in entries:
            if entry.is_dir:
                continue
            info = zipfile.ZipInfo(entry.name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, entry.plain())
    return output.getvalue()


# ---------------------------------------------------------------------------
# 计划
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VlrDecision:
    ordinal: int
    key: int
    steam_id: int
    xbox_id: int | None
    kind: str
    action: str
    reason: str
    old_size: int
    new_size: int
    xbox_size: int
    sha256: str
    rebuilt: bytes | None = None

    def as_dict(self) -> dict:
        return {
            "ordinal": self.ordinal,
            "key": f"{self.key:08x}",
            "steam_id": self.steam_id,
            "xbox_id": self.xbox_id,
            "kind": self.kind,
            "action": self.action,
            "reason": self.reason,
            "old_size": self.old_size,
            "new_size": self.new_size,
            "xbox_size": self.xbox_size,
            "sha256": self.sha256,
        }


def _signature(data: bytes) -> str:
    head = data[:4]
    if len(head) == 4 and all(32 <= byte < 127 for byte in head):
        return head.decode("ascii")
    return head.hex()


def _kind(data: bytes) -> str:
    if data[:4] == LUA_MAGIC:
        return "lua"
    if data[:4] == ZIP_MAGIC:
        return "zip"
    if data[:4] == DDS_MAGIC:
        return "dds"
    if len(data) >= 4 and struct.unpack_from("<I", data, 0)[0] in FONT_MAGICS:
        try:
            parse_font(data)
        except VlrError:
            return "other"
        return "font"
    return "other"


def _read(blockset: BlockSet, row: Entry | None) -> bytes | None:
    if row is None or not row.stored_size:
        return None
    raw = blockset.read(blockset.payload_base + row.offset, row.stored_size)
    if raw is None:
        return None
    return xor_bytes(raw, row.key, 0)


def _unique_zip_entries(data: bytes) -> dict[str, ZipEntry] | None:
    entries: dict[str, ZipEntry] = {}
    try:
        for entry in parse_zip_local(data):
            if entry.is_dir:
                continue
            if entry.name in entries:
                return None
            entries[entry.name] = entry
    except (VlrError, zipfile.BadZipFile):
        return None
    return entries


def merge_zip(old: bytes, xbox: bytes, new: bytes) -> tuple[bytes, dict] | None:
    """以 Xbox ZIP 为底，替换汉化包真正改动过的图片条目。

    汉化包的新 ZIP 与 Xbox 的差异不全是补丁改动（还有平台/构建差异）；直接整包
    替换会覆盖 Xbox 专用图片。这里按条目比较旧包与新包，只替换确实变化的条目。
    """
    old_entries = _unique_zip_entries(old)
    xbox_entries = _unique_zip_entries(xbox)
    new_entries = _unique_zip_entries(new)
    if old_entries is None or xbox_entries is None or new_entries is None:
        return None
    new_only = set(new_entries) - set(old_entries) - set(xbox_entries)
    if new_only:
        # 补丁新增的条目没有旧内容可判断，保守跳过。
        return None
    chosen: list[ZipEntry] = []
    replaced = kept = added = 0
    try:
        for name in sorted(set(xbox_entries) | set(new_entries)):
            if name in xbox_entries:
                if (
                    name in old_entries
                    and name in new_entries
                    and old_entries[name].plain() != new_entries[name].plain()
                ):
                    chosen.append(new_entries[name])
                    replaced += 1
                else:
                    chosen.append(xbox_entries[name])
                    kept += 1
            else:
                chosen.append(new_entries[name])
                added += 1
        rebuilt = rebuild_zip(chosen)
    except (VlrError, zipfile.BadZipFile, OSError):
        return None
    return rebuilt, {"replaced": replaced, "kept": kept, "added": added}


def plan_vlr(
    xbox: Archive,
    new: BlockSet,
    old: BlockSet,
    allow_lua_drift: Iterable[int] = LUA_ALLOW_DRIFT_DEFAULT,
    collect: bool = False,
    max_resource: int = DEFAULT_MAX_RESOURCE,
) -> tuple[dict, dict[int, bytes] | None]:
    """生成 VLR 资源移植计划；``collect`` 为真时同时返回待写资源。"""
    allow = set(allow_lua_drift)
    old_rows = dict(old.rows())
    by_key: dict[int, list[Entry]] = defaultdict(list)
    for entry in xbox.entries:
        by_key[entry.key].append(entry)

    decisions: list[VlrDecision] = []
    resources: dict[int, bytes] = {}
    stats: Counter[str] = Counter()
    kinds: Counter[str] = Counter()
    signatures: Counter[str] = Counter()

    for ordinal, row in new.rows():
        if not row.stored_size:
            stats["empty"] += 1
            continue
        if row.stored_size > max_resource:
            stats["too-large"] += 1
            continue
        new_data = _read(new, row)
        if new_data is None:
            stats["incomplete"] += 1
            continue
        targets = by_key.get(row.key, [])
        if not targets:
            stats["skip-no-target"] += 1
            continue
        if len(targets) > 1:
            stats["skip-ambiguous"] += 1
            continue
        target = targets[0]
        xbox_data = xbox.read_entry(target)
        if xbox_data == new_data:
            stats["unchanged"] += 1
            continue

        old_data = _read(old, old_rows.get(ordinal))
        if old_data is None:
            stats["incomplete-old"] += 1
            continue
        if old_data == new_data:
            # 汉化包没有改动这条资源，差异来自平台/构建；保留 Xbox 版本。
            stats["skip-platform-diff"] += 1
            continue

        kind = _kind(new_data)
        kinds[kind] += 1
        reason = ""
        rebuilt: bytes | None = None
        safe = False
        if kind == "lua":
            try:
                safe = lua_rest(old_data) == lua_rest(xbox_data)
            except VlrError:
                safe = False
            if not safe and ordinal in allow:
                safe = True
                reason = "源码路径/调试信息外仍有差异，已按显式白名单移植"
            elif not safe:
                reason = "Lua 可执行内容与 Xbox 不一致，未自动移植"
            else:
                reason = "可执行内容一致（忽略源码路径/调试信息）"
        elif kind == "font":
            safe, reason = font_gate(old_data, xbox_data, new_data)
            if safe and "类型" in reason:
                stats["font-type-change"] += 1
        elif kind == "zip":
            merged = merge_zip(old_data, xbox_data, new_data)
            if merged is None:
                reason = "ZIP 条目清单与 Xbox 不一致"
            else:
                rebuilt, zip_stats = merged
                safe = True
                reason = (
                    "ZIP 合并：替换 {replaced}，保留 {kept}，新增 {added}"
                ).format(**zip_stats)
                stats["zip-replaced"] += zip_stats["replaced"]
                stats["zip-kept"] += zip_stats["kept"]
        elif kind == "dds":
            safe = old_data == xbox_data
            if not safe:
                reason = "DDS 与 Xbox 不一致"
            else:
                reason = "DDS 与 Xbox 一致"
        else:
            safe = old_data == xbox_data
            if not safe:
                reason = "资源与 Xbox 不一致"
            else:
                reason = "资源与 Xbox 一致"

        if not safe:
            stats["skip-uncertain"] += 1
            decisions.append(
                VlrDecision(
                    ordinal=ordinal,
                    key=row.key,
                    steam_id=row.entry_id,
                    xbox_id=target.entry_id,
                    kind=kind,
                    action="skip-uncertain",
                    reason=reason,
                    old_size=len(old_data or b""),
                    new_size=len(new_data),
                    xbox_size=target.stored_size,
                    sha256=hashlib.sha256(new_data).hexdigest(),
                )
            )
            continue

        payload = rebuilt if kind == "zip" and rebuilt is not None else new_data
        action = "in_place" if len(payload) == target.stored_size else "append"
        stats["changed"] += 1
        stats[action] += 1
        signatures[_signature(new_data)] += 1
        decisions.append(
            VlrDecision(
                ordinal=ordinal,
                key=row.key,
                steam_id=row.entry_id,
                xbox_id=target.entry_id,
                kind=kind,
                action=action,
                reason="源码路径归一化" if kind == "lua" else "容器兼容",
                old_size=len(old_data),
                new_size=len(payload),
                xbox_size=target.stored_size,
                sha256=hashlib.sha256(payload).hexdigest(),
                rebuilt=rebuilt,
            )
        )
        if collect:
            resources[target.entry_id] = payload

    plan = {
        "schema": SCHEMA,
        "profile": "vlr",
        "xbox": {
            "bytes": xbox.size,
            "sha256": sha256_file(xbox.path),
            "entries": xbox.count,
            "index_start": xbox.index_start,
            "payload_base": xbox.payload_base,
        },
        "patch": {
            "index_start": new.index_start,
            "payload_base": new.payload_base,
            "entries": new.count,
        },
        "stats": dict(stats),
        "kinds": dict(kinds),
        "signatures": dict(signatures),
        "allow_lua_drift": sorted(allow),
        "entries": [decision.as_dict() for decision in decisions],
    }
    return plan, (resources if collect else None)


def build_vlr(
    xbox_path: Path,
    new_dir: Path,
    old_dir: Path,
    dest: Path,
    plan_path: Path | None = None,
    allow_lua_drift: Iterable[int] = LUA_ALLOW_DRIFT_DEFAULT,
    full_verify: bool = True,
) -> dict:
    """生成中文副本并重读校验；不修改游戏目录。"""
    xbox = Archive(xbox_path)
    new = BlockSet(new_dir)
    old = BlockSet(old_dir)
    plan, resources = plan_vlr(xbox, new, old, allow_lua_drift=allow_lua_drift, collect=True)
    assert resources is not None
    if not resources:
        raise VlrError("计划中没有可写入的资源")
    result = xbox.rewrite(dest, resources)
    verification = xbox.verify_rewrite(dest, resources, full=full_verify)
    report = {
        "output": str(dest),
        "plan": plan,
        "write": result,
        "verify": verification,
    }
    if plan_path is not None:
        Path(plan_path).parent.mkdir(parents=True, exist_ok=True)
        Path(plan_path).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------


def text_coverage(new: BlockSet, ordinals: Iterable[int] | None = None) -> dict:
    """统计 p_n 中 Lua 文本与字体 cmap 的覆盖情况。

    ``ordinals`` 给定时只统计这些条目（用于只覆盖实际移植的脚本，避免把未改动
    的日文脚本算进缺字）。
    """
    wanted = set(ordinals) if ordinals is not None else None
    chars: set[str] = set()
    lua_count = 0
    string_count = 0
    for ordinal, row in new.rows():
        if wanted is not None and ordinal not in wanted:
            continue
        if not row.stored_size:
            continue
        data = _read(new, row)
        if data is None or data[:4] != LUA_MAGIC:
            continue
        lua_count += 1
        try:
            strings = lua_strings(data)
        except VlrError:
            continue
        for raw in strings:
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            string_count += 1
            for char in text:
                if char != "\x00" and ord(char) >= 0x100:
                    chars.add(char)
    cjk = {char for char in chars if 0x2E80 <= ord(char) <= 0x9FFF}
    fonts: list[bytes] = []
    font_count = 0
    for ordinal, row in new.rows():
        if not row.stored_size:
            continue
        data = _read(new, row)
        if data is None or _kind(data) != "font":
            continue
        font_count += 1
        fonts.append(data)
    covered = font_coverage(fonts)
    missing = sorted(char for char in cjk if ord(char) not in covered)
    return {
        "lua_resources": lua_count,
        "lua_strings": string_count,
        "non_ascii_chars": len(chars),
        "cjk_chars": len(cjk),
        "font_resources": font_count,
        "font_cjk_coverage": len(cjk) - len(missing),
        "missing_cjk": len(missing),
        "missing_sample": "".join(missing[:80]),
    }
