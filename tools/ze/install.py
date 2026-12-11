"""带指纹校验、备份、失败回滚的本地安装与恢复。

设计约束（来自项目规则）：写入正式游戏目录前必须核对目标指纹、保留备份；
写入失败要回滚；恢复前核对当前文件，避免覆盖更新后的未知文件。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .archive import BLOCK, sha256_file

SCHEMA = 1
DEFAULT_PROCESS_NAMES = ("skp1gp.exe", "Launcher.exe", "skp2gp_dll.dll")


class InstallError(RuntimeError):
    """安装或恢复条件不满足。"""


def _atomic_write_json(path: Path, payload: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _copy_into(source: Path, target: Path, expected_sha256: str, chunk: int = BLOCK) -> None:
    source = Path(source)
    target = Path(target)
    if not target.exists():
        raise InstallError(f"目标不存在：{target}")
    with source.open("rb") as src, target.open("r+b") as dst:
        while True:
            data = src.read(chunk)
            if not data:
                break
            dst.write(data)
        dst.truncate()
        dst.flush()
        os.fsync(dst.fileno())
    actual = sha256_file(target)
    if actual != expected_sha256:
        raise InstallError(f"写入后指纹不一致：{actual} != {expected_sha256}")


def running_processes(names: tuple[str, ...] = DEFAULT_PROCESS_NAMES) -> list[str]:
    """尽力列出正在运行的游戏进程；无法查询时返回空列表。"""
    wanted = {name.lower() for name in names}
    try:
        completed = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    found: list[str] = []
    for line in completed.stdout.splitlines():
        first = line.split('","')[0].strip('"').strip().lower()
        if first in wanted:
            found.append(first)
    return found


def install(
    source: Path,
    target: Path,
    backup_dir: Path,
    state_path: Path,
    process_check: bool = True,
) -> dict:
    source = Path(source)
    target = Path(target)
    backup_dir = Path(backup_dir)
    state_path = Path(state_path)
    if not source.is_file():
        raise InstallError(f"补丁文件不存在：{source}")
    if not target.is_file():
        raise InstallError(f"目标文件不存在：{target}")
    source_hash = sha256_file(source)
    target_hash = sha256_file(target)

    state: dict | None = None
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("status") == "installing":
            raise InstallError("发现未完成的安装记录；请先执行恢复")
        if (
            state.get("status") == "installed"
            and state.get("installed_sha256") == target_hash == source_hash
        ):
            return {"status": "already-installed", "target": str(target), "sha256": target_hash}

    if process_check:
        running = running_processes()
        if running:
            raise InstallError("游戏仍在运行：" + ", ".join(running))

    backup_dir.mkdir(parents=True, exist_ok=True)
    backup: Path
    original_hash: str
    if state is not None and state.get("backup") and Path(state["backup"]).is_file():
        # 同一目标反复安装实验补丁时，始终保留最初的原始备份。
        backup = Path(state["backup"])
        original_hash = state.get("backup_sha256", "")
        if sha256_file(backup) != original_hash:
            raise InstallError(f"已有原始备份指纹不符：{backup}")
    else:
        original_hash = target_hash
        backup = backup_dir / f"{target.name}.{target_hash[:12]}.bak"
        if backup.exists():
            if sha256_file(backup) != target_hash:
                raise InstallError(f"已有备份指纹不符：{backup}")
        else:
            shutil.copy2(target, backup)
            if sha256_file(backup) != target_hash:
                backup.unlink(missing_ok=True)
                raise InstallError("备份校验失败")

    state = {
        "schema": SCHEMA,
        "target": str(target),
        "backup": str(backup),
        "backup_sha256": original_hash,
        "original_sha256": original_hash,
        "installed_sha256": source_hash,
        "source": str(source),
        "status": "installing",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "process": "tools/ze/install.py",
    }
    _atomic_write_json(state_path, state)
    try:
        _copy_into(source, target, source_hash)
    except BaseException as exc:
        try:
            _copy_into(backup, target, original_hash)
            state["status"] = "rolled-back"
        except BaseException:
            state["status"] = "rollback-failed"
        state["error"] = str(exc)
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        _atomic_write_json(state_path, state)
        raise
    state["status"] = "installed"
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_write_json(state_path, state)
    return {
        "status": "installed",
        "target": str(target),
        "backup": str(backup),
        "original_sha256": original_hash,
        "installed_sha256": source_hash,
    }


def restore(state_path: Path, target: Path | None = None, force: bool = False) -> dict:
    state_path = Path(state_path)
    if not state_path.exists():
        raise InstallError(f"状态文件不存在：{state_path}")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    target = Path(target) if target else Path(state["target"])
    backup = Path(state["backup"])
    if not target.is_file():
        raise InstallError(f"目标文件不存在：{target}")
    if not backup.is_file():
        raise InstallError(f"备份不存在：{backup}")
    current = sha256_file(target)
    installed = state.get("installed_sha256")
    if current != installed and not force:
        raise InstallError(
            "目标指纹与安装记录不一致；可能被更新或改动，拒绝恢复（可用 force 跳过）"
        )
    expected = state.get("backup_sha256")
    if sha256_file(backup) != expected:
        raise InstallError("备份指纹不符，拒绝恢复")
    _copy_into(backup, target, expected)
    state["status"] = "restored"
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_write_json(state_path, state)
    return {
        "status": "restored",
        "target": str(target),
        "sha256": expected,
    }
