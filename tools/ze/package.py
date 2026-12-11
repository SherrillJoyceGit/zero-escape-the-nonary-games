"""把增量补丁、安装脚本与说明组装成可拷贝的补丁包（zip）。

补丁本身包含第三方译文与游戏改动数据，只应生成到本地 ``local-data/``，
不提交到 Git；仓库只保存生成脚本与说明。
"""

from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path

from .delta import read_header, sha256_file

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGING_DIR = REPO_ROOT / "packaging"
GAME_VERSION = "1.1.0.0"
PACKAGE_NAME = "Zero Escape: The Nonary Games (Xbox PC) 999 中文移植"


class PackageError(ValueError):
    """补丁包组装请求不合法。"""


def _copy_entries(zip_file: zipfile.ZipFile, base: Path) -> None:
    for path in sorted(base.iterdir()):
        if path.is_file():
            zip_file.write(path, arcname=path.name)


def build_package(
    patch: Path,
    output: Path,
    plan: Path | None = None,
    game_version: str = GAME_VERSION,
) -> dict:
    patch = Path(patch)
    output = Path(output)
    if not patch.is_file():
        raise PackageError(f"补丁不存在：{patch}")
    if not (PACKAGING_DIR / "apply.ps1").is_file():
        raise PackageError("packaging/ 缺少 apply.ps1")

    header = read_header(patch)
    resources = None
    if plan is not None:
        plan_data = json.loads(Path(plan).read_text(encoding="utf-8"))
        stats = plan_data.get("stats", {})
        signatures = plan_data.get("signatures", {})
        resources = {
            "total": stats.get("changed"),
            "in_place": stats.get("in_place"),
            "append": stats.get("append"),
            "skip_uncertain": stats.get("skip-uncertain"),
            "skip_platform_diff": stats.get("skip-platform-diff"),
            "skip_no_target": stats.get("skip-no-target"),
            "sir1": signatures.get("SIR1"),
            "png": signatures.get("89504e47"),
            "dds": signatures.get("DDS "),
            "sir0": signatures.get("SIR0"),
        }

    manifest = {
        "name": PACKAGE_NAME,
        "game_version": game_version,
        "translation_source": "999 汉化补丁 v1.0.1 静态版（Steam，用户持有）",
        "source": {
            "file": "ze1_data.bin",
            "sha256": header["source_sha256"],
        },
        "target": {
            "sha256": header["target_sha256"],
            "bytes": header["target_size"],
        },
        "patch": {
            "file": "patch.bin",
            "sha256": sha256_file(patch),
            "bytes": patch.stat().st_size,
            "chunks": header["chunks"],
        },
        "resources": resources,
        "requirements": [
            f"Xbox 版 {game_version} 原版 ze1_data.bin",
            "游戏需在日语模式下运行；可用 launch-jp.ps1 临时切换区域格式",
        ],
        "known_issues": [
            "存读档界面等少量 UI 仍为日文",
            "存档读写、选项分支、长时间稳定性未验证",
        ],
        "license": "仅限个人本地使用；不包含或再分发游戏与第三方译文",
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise PackageError(f"输出已存在：{output}")
    with tempfile.TemporaryDirectory() as temp:
        manifest_path = Path(temp) / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            _copy_entries(zip_file, PACKAGING_DIR)
            zip_file.write(patch, arcname="patch.bin")
            zip_file.write(manifest_path, arcname="manifest.json")
    return {
        "output": str(output),
        "bytes": output.stat().st_size,
        "sha256": sha256_file(output),
        "manifest": manifest,
    }
