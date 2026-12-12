"""把 Steam 汉化包改动过的资源映射到 Xbox 归档。

映射依据是资源 key（Steam 与 Xbox 的条目 id 不同，key 相同）。只把“解码后内容
确实不同”的资源算作改动；资源更大时需要追加到文件末尾并更新索引。
"""

from __future__ import annotations

import hashlib
import struct
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .archive import Archive, ArchiveError, Entry, sha256_file, xor_bytes
from .names import replace_names
from .steam_patch import BlockSet
from .text_table import replace_strings

DEFAULT_MAX_RESOURCE = 32 * 1024 * 1024
SCHEMA = 1
# 第一章物品名表（A01–A42 的全局表），用于名称等长替换。
ITEM_TABLE_KEY = 0x77D593A0


@dataclass(frozen=True)
class PlanItem:
    key: int
    steam_id: int
    xbox_id: int
    signature: str
    steam_size: int
    xbox_size: int
    action: str
    sha256: str
    steam_changed: bool = True
    platform_diff: bool = False

    def as_dict(self) -> dict:
        return {
            "key": f"{self.key:08x}",
            "steam_id": self.steam_id,
            "xbox_id": self.xbox_id,
            "signature": self.signature,
            "steam_size": self.steam_size,
            "xbox_size": self.xbox_size,
            "action": self.action,
            "sha256": self.sha256,
            "steam_changed": self.steam_changed,
            "platform_diff": self.platform_diff,
        }


def _validate_forced_resource(key: int, data: bytes) -> None:
    """强制包含平台差异资源前，确认它是可整体替换的 SIR1 表。"""
    if len(data) < 16 or data[:4] != b"SIR1":
        raise ArchiveError(f"强制包含的资源 {key:08x} 不是 SIR1")
    size1, _zero, size2 = struct.unpack_from("<III", data, 4)
    if not 0 < size1 <= size2 <= len(data):
        raise ArchiveError(f"强制包含的资源 {key:08x} 头部尺寸不合法：{size1}/{size2}/{len(data)}")


def _signature(data: bytes) -> str:
    head = data[:4]
    if len(head) == 4 and all(32 <= byte < 127 for byte in head):
        return head.decode("ascii")
    return head.hex()


def plan_and_collect(
    xbox: Archive,
    new: BlockSet,
    old: BlockSet,
    max_resource: int = DEFAULT_MAX_RESOURCE,
    collect: bool = False,
    force_keys: Iterable[int] | None = None,
    include_uncertain: bool = False,
) -> tuple[dict, dict[int, bytes] | None]:
    """生成移植计划；``collect`` 为真时同时返回待写资源（条目 id → 明文）。"""
    forced = set(force_keys or ())
    old_rows = dict(old.rows())
    by_key: dict[int, list[Entry]] = defaultdict(list)
    for entry in xbox.entries:
        by_key[entry.key].append(entry)

    items: list[PlanItem] = []
    resources: dict[int, bytes] = {}
    stats: Counter[str] = Counter()
    signatures: Counter[str] = Counter()

    for ordinal, row in new.rows():
        if not row.stored_size:
            stats["empty"] += 1
            continue
        if row.stored_size > max_resource:
            stats["too-large"] += 1
            continue
        raw = new.read(new.payload_base + row.offset, row.stored_size)
        if raw is None:
            stats["incomplete"] += 1
            continue
        data = xor_bytes(raw, row.key, 0)
        targets = by_key.get(row.key, [])
        if not targets:
            stats["skip-no-target"] += 1
            continue
        if len(targets) > 1:
            stats["skip-ambiguous"] += 1
            continue
        target = targets[0]

        xbox_data = xbox.read_entry(target)
        if xbox_data == data:
            stats["unchanged"] += 1
            continue

        previous = old_rows.get(ordinal)
        old_data: bytes | None = None
        if previous is not None and previous.stored_size:
            old_raw = old.read(old.payload_base + previous.offset, previous.stored_size)
            if old_raw is not None:
                old_data = xor_bytes(old_raw, previous.key, 0)
        if old_data is not None and old_data == data:
            # 汉化包没有改动这条资源，差异来自平台；不覆盖 Xbox 的版本。
            stats["skip-platform-diff"] += 1
            continue
        platform_diff = old_data is not None and old_data != xbox_data
        if platform_diff:
            if not (include_uncertain or row.key in forced):
                # 汉化包改动了它，但 Xbox 旧内容与 Steam 旧内容不同，无法可靠对齐；
                # 按项目规则保留原文并登记，不盲目覆盖。
                stats["skip-uncertain"] += 1
                continue
            _validate_forced_resource(row.key, data)
            stats["forced-platform-diff"] += 1

        action = "in_place" if len(data) == target.stored_size else "append"
        signature = _signature(data)
        signatures[signature] += 1
        items.append(
            PlanItem(
                key=row.key,
                steam_id=row.entry_id,
                xbox_id=target.entry_id,
                signature=signature,
                steam_size=len(data),
                xbox_size=target.stored_size,
                action=action,
                sha256=hashlib.sha256(data).hexdigest(),
                steam_changed=old_data != data if old_data is not None else True,
                platform_diff=platform_diff,
            )
        )
        if collect:
            resources[target.entry_id] = data

    stats["changed"] = len(items)
    stats["in_place"] = sum(1 for item in items if item.action == "in_place")
    stats["append"] = sum(1 for item in items if item.action == "append")
    plan = {
        "schema": SCHEMA,
        "xbox": {
            "bytes": xbox.size,
            "sha256": sha256_file(xbox.path),
            "entries": xbox.count,
        },
        "patch": {
            "index_start": new.index_start,
            "payload_base": new.payload_base,
            "entries": new.count,
        },
        "stats": dict(stats),
        "signatures": dict(signatures),
        "entries": [item.as_dict() for item in items],
    }
    return plan, (resources if collect else None)


def build(
    xbox_path: Path,
    new_dir: Path,
    old_dir: Path,
    dest: Path,
    plan_path: Path | None = None,
    full_verify: bool = True,
    force_keys: Iterable[int] | None = None,
    include_uncertain: bool = False,
    name_map: dict[str, str] | None = None,
    text_map: dict[int, dict[str, str]] | None = None,
) -> dict:
    """生成移植后的归档副本，并重读校验。不修改游戏目录。"""
    xbox = Archive(xbox_path)
    new = BlockSet(new_dir)
    old = BlockSet(old_dir)
    plan, resources = plan_and_collect(
        xbox,
        new,
        old,
        collect=True,
        force_keys=force_keys,
        include_uncertain=include_uncertain,
    )
    assert resources is not None
    if text_map:
        for entry_id, mapping in text_map.items():
            target_entry = xbox.entry(entry_id)
            data = resources.get(entry_id)
            if data is None:
                data = xbox.read_entry(target_entry)
            updated = replace_strings(data, mapping)
            resources[entry_id] = updated
            plan_entry = next((item for item in plan["entries"] if item["xbox_id"] == entry_id), None)
            action = "in_place" if len(updated) == target_entry.stored_size else "append"
            if plan_entry is None:
                plan["entries"].append(
                    {
                        "key": f"{target_entry.key:08x}",
                        "steam_id": None,
                        "xbox_id": entry_id,
                        "signature": updated[:4].decode("ascii", "replace"),
                        "steam_size": len(updated),
                        "xbox_size": target_entry.stored_size,
                        "action": action,
                        "sha256": hashlib.sha256(updated).hexdigest(),
                        "steam_changed": True,
                        "platform_diff": False,
                    }
                )
                plan["stats"]["changed"] = plan["stats"].get("changed", 0) + 1
                plan["stats"][action] = plan["stats"].get(action, 0) + 1
            else:
                plan_entry["sha256"] = hashlib.sha256(updated).hexdigest()
                plan_entry["steam_size"] = len(updated)
    if name_map:
        target = next((entry for entry in xbox.entries if entry.key == ITEM_TABLE_KEY), None)
        if target is None:
            raise ArchiveError(f"找不到物品名表 key {ITEM_TABLE_KEY:08x}")
        original = resources.get(target.entry_id)
        if original is None:
            raise ArchiveError("物品名表不在本次写入资源中")
        updated = replace_names(original, name_map)
        resources[target.entry_id] = updated
        for entry in plan["entries"]:
            if entry["xbox_id"] == target.entry_id:
                entry["sha256"] = hashlib.sha256(updated).hexdigest()
                entry["steam_size"] = len(updated)
                break
    if not resources:
        raise ArchiveError("计划中没有可写入的资源")
    result = xbox.rewrite(dest, resources)
    verification = xbox.verify_rewrite(dest, resources, full=full_verify)
    report = {
        "output": str(dest),
        "plan": plan,
        "write": result,
        "verify": verification,
    }
    if plan_path is not None:
        import json

        Path(plan_path).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
