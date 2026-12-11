"""把 Steam 汉化包改动过的资源映射到 Xbox 归档。

映射依据是资源 key（Steam 与 Xbox 的条目 id 不同，key 相同）。只把“解码后内容
确实不同”的资源算作改动；资源更大时需要追加到文件末尾并更新索引。
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .archive import Archive, ArchiveError, Entry, sha256_file, xor_bytes
from .steam_patch import BlockSet

DEFAULT_MAX_RESOURCE = 32 * 1024 * 1024
SCHEMA = 1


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
        }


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
) -> tuple[dict, dict[int, bytes] | None]:
    """生成移植计划；``collect`` 为真时同时返回待写资源（条目 id → 明文）。"""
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
        if old_data is not None and old_data != xbox_data:
            # 汉化包改动了它，但 Xbox 旧内容与 Steam 旧内容不同，无法可靠对齐；
            # 按项目规则保留原文并登记，不盲目覆盖。
            stats["skip-uncertain"] += 1
            continue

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
) -> dict:
    """生成移植后的归档副本，并重读校验。不修改游戏目录。"""
    xbox = Archive(xbox_path)
    new = BlockSet(new_dir)
    old = BlockSet(old_dir)
    plan, resources = plan_and_collect(xbox, new, old, collect=True)
    assert resources is not None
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
