"""命令行入口：``python -m tools.ze.cli <command> ...``。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import archive as archive_mod
from . import codepage_patch as codepage_mod
from . import delta as delta_mod
from . import install as install_mod
from . import names as names_mod
from . import package as package_mod
from . import locale_patch as locale_mod
from . import port as port_mod
from . import sir as sir_mod
from . import text_table as text_table_mod
from . import vlr as vlr_mod
from .steam_patch import BlockSet


def _print(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_inspect(args: argparse.Namespace) -> int:
    entity = archive_mod.Archive(Path(args.archive))
    _print(entity.summary())
    return 0


def cmd_roundtrip(args: argparse.Namespace) -> int:
    _print(archive_mod.roundtrip(Path(args.source), Path(args.output)))
    return 0


def _parse_keys(values: list[str]) -> set[int]:
    try:
        return {int(value, 16) for value in values}
    except ValueError as exc:
        raise SystemExit(f"无效的 --include-key：{exc}") from exc


def cmd_plan(args: argparse.Namespace) -> int:
    entity = archive_mod.Archive(Path(args.archive))
    new = BlockSet(Path(args.patch_dir))
    old = BlockSet(Path(args.old_dir))
    plan, _ = port_mod.plan_and_collect(
        entity,
        new,
        old,
        force_keys=_parse_keys(args.include_key),
        include_uncertain=args.include_uncertain,
    )
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    _print({"plan": str(args.output), "stats": plan["stats"], "signatures": plan["signatures"]})
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    name_map = names_mod.load_mapping(Path(args.name_map)) if args.name_map else None
    text_map = text_table_mod.load_text_map(Path(args.text_map)) if args.text_map else None
    report = port_mod.build(
        Path(args.archive),
        Path(args.patch_dir),
        Path(args.old_dir),
        Path(args.output),
        plan_path=Path(args.plan) if args.plan else None,
        full_verify=not args.fast_verify,
        force_keys=_parse_keys(args.include_key),
        include_uncertain=args.include_uncertain,
        name_map=name_map,
        text_map=text_map,
    )
    _print(
        {
            "output": report["output"],
            "write": report["write"],
            "verify": report["verify"],
            "plan_stats": report["plan"]["stats"],
        }
    )
    return 0


def cmd_vlr_plan(args: argparse.Namespace) -> int:
    entity = archive_mod.Archive(Path(args.archive))
    new = BlockSet(Path(args.patch_dir))
    old = BlockSet(Path(args.old_dir))
    plan, _ = vlr_mod.plan_vlr(entity, new, old, allow_lua_drift=args.allow_lua_drift or ())
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    _print({"plan": str(args.output), "stats": plan["stats"], "kinds": plan["kinds"]})
    return 0


def cmd_vlr_build(args: argparse.Namespace) -> int:
    report = vlr_mod.build_vlr(
        Path(args.archive),
        Path(args.patch_dir),
        Path(args.old_dir),
        Path(args.output),
        plan_path=Path(args.plan) if args.plan else None,
        allow_lua_drift=args.allow_lua_drift or (),
        full_verify=not args.fast_verify,
    )
    _print(
        {
            "output": report["output"],
            "write": report["write"],
            "verify": report["verify"],
            "plan_stats": report["plan"]["stats"],
        }
    )
    return 0


def cmd_vlr_report(args: argparse.Namespace) -> int:
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    changed_lua = [
        entry["ordinal"]
        for entry in plan["entries"]
        if entry["kind"] == "lua" and entry["action"] != "skip-uncertain"
    ]
    coverage = vlr_mod.text_coverage(BlockSet(Path(args.patch_dir)), changed_lua)
    report = {
        "plan": str(args.plan),
        "stats": plan["stats"],
        "kinds": plan["kinds"],
        "coverage": coverage,
        "skipped": [
            entry for entry in plan["entries"] if entry["action"] == "skip-uncertain"
        ],
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    _print({"report": str(args.output), "coverage": coverage})
    return 0


def cmd_patch_text(args: argparse.Namespace) -> int:
    entity = archive_mod.Archive(Path(args.archive))
    if args.edits:
        payload = json.loads(Path(args.edits).read_text(encoding="utf-8"))
        entry_id = int(payload["entry"])
        edits = payload["edits"]
    else:
        if not (args.entry and args.message and args.text):
            raise SystemExit("单条模式需要 --entry、--message 与 --text")
        entry_id = args.entry
        edits = [
            {
                "message": args.message,
                "text": args.text,
                "encoding": args.encoding,
                "pad_hex": args.pad_hex,
            }
        ]
    data = entity.resource(entry_id)
    applied = []
    for edit in edits:
        message = edit["message"]
        kind = edit.get("kind", "talk")
        encoding = edit.get("encoding", "cp932")
        try:
            encoded = edit["text"].encode(encoding)
        except UnicodeEncodeError as exc:
            raise SystemExit(f"文本无法用 {encoding} 编码：{exc}")
        old = sir_mod.find_text(data, kind, message)
        if len(encoded) > len(old):
            raise SystemExit(f"{message} 新文本 {len(encoded)} 字节，超过原文本 {len(old)} 字节")
        pad_hex = edit.get("pad_hex")
        pad = bytes.fromhex(pad_hex) if pad_hex else b"\x20"
        if not pad:
            raise SystemExit("填充字节不能为空")
        while len(encoded) < len(old):
            encoded += pad
        encoded = encoded[: len(old)]
        data = sir_mod.replace_text(data, kind, message, encoded)
        applied.append(
            {
                "kind": kind,
                "message": message,
                "encoding": encoding,
                "old_text_hex": old.hex(),
                "new_text_hex": encoded.hex(),
                "old_len": len(old),
                "new_len": len(encoded),
            }
        )
    result = entity.rewrite(Path(args.output), {entry_id: data})
    verification = entity.verify_rewrite(Path(args.output), {entry_id: data}, full=False)
    _print(
        {
            "output": args.output,
            "entry": entry_id,
            "edits": applied,
            "write": result,
            "verify": verification,
        }
    )
    return 0


def cmd_locale_patch(args: argparse.Namespace) -> int:
    _print(locale_mod.patch_file(Path(args.source), Path(args.output), args.offset))
    return 0


def cmd_codepage_patch(args: argparse.Namespace) -> int:
    _print(
        codepage_mod.patch_file(
            Path(args.source),
            Path(args.output),
            args.before.encode("ascii"),
            args.after.encode("ascii"),
        )
    )
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    _print(delta_mod.make_patch(Path(args.source), Path(args.target), Path(args.output), args.block))
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    _print(delta_mod.apply_patch(Path(args.source), Path(args.patch), Path(args.output) if args.output else None))
    return 0


def cmd_package(args: argparse.Namespace) -> int:
    _print(
        package_mod.build_package(
            Path(args.patch),
            Path(args.output),
            Path(args.plan) if args.plan else None,
            args.game_version,
            profile=args.profile,
        )
    )
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    _print(
        install_mod.install(
            Path(args.source),
            Path(args.target),
            Path(args.backup_dir),
            Path(args.state),
            process_check=not args.no_process_check,
        )
    )
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    _print(
        install_mod.restore(
            Path(args.state),
            Path(args.target) if args.target else None,
            force=args.force,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ze", description="999 Xbox 档案与补丁工具")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="输出归档摘要")
    inspect.add_argument("archive")
    inspect.set_defaults(func=cmd_inspect)

    roundtrip = sub.add_parser("roundtrip", help="解码后重新编码，验证字节一致")
    roundtrip.add_argument("source")
    roundtrip.add_argument("output")
    roundtrip.set_defaults(func=cmd_roundtrip)

    plan = sub.add_parser("plan", help="生成 Steam 资源到 Xbox 的移植计划")
    plan.add_argument("--archive", required=True)
    plan.add_argument("--patch-dir", required=True, help="汉化包新资源块目录，如 p_n")
    plan.add_argument("--old-dir", required=True, help="汉化包旧资源块目录，如 p_o")
    plan.add_argument("--include-key", action="append", default=[], help="强制包含的资源 key（十六进制，可重复）")
    plan.add_argument("--include-uncertain", action="store_true", help="包含全部平台差异资源")
    plan.add_argument("--output", required=True)
    plan.set_defaults(func=cmd_plan)

    build = sub.add_parser("build", help="生成移植后的归档副本并校验")
    build.add_argument("--archive", required=True)
    build.add_argument("--patch-dir", required=True)
    build.add_argument("--old-dir", required=True)
    build.add_argument("--include-key", action="append", default=[], help="强制包含的资源 key（十六进制，可重复）")
    build.add_argument("--include-uncertain", action="store_true", help="包含全部平台差异资源")
    build.add_argument("--name-map", default=None, help="物品名等长替换映射 JSON")
    build.add_argument("--text-map", default=None, help="按条目 id 的等长文本替换映射 JSON")
    build.add_argument("--output", required=True)
    build.add_argument("--plan", default=None)
    build.add_argument("--fast-verify", action="store_true", help="只校验更新资源，不逐条比对未更新资源")
    build.set_defaults(func=cmd_build)

    vlr_plan = sub.add_parser("vlr-plan", help="生成 VLR 汉化包到 Xbox 日语归档的移植计划")
    vlr_plan.add_argument("--archive", required=True)
    vlr_plan.add_argument("--patch-dir", required=True, help="汉化包新资源块目录，如 p_n")
    vlr_plan.add_argument("--old-dir", required=True, help="汉化包旧资源块目录，如 p_o")
    vlr_plan.add_argument("--output", required=True)
    vlr_plan.add_argument("--allow-lua-drift", type=int, nargs="*", default=[], help="显式允许移植的 Lua 序号")
    vlr_plan.set_defaults(func=cmd_vlr_plan)

    vlr_build = sub.add_parser("vlr-build", help="生成 VLR 中文归档副本并校验")
    vlr_build.add_argument("--archive", required=True)
    vlr_build.add_argument("--patch-dir", required=True)
    vlr_build.add_argument("--old-dir", required=True)
    vlr_build.add_argument("--output", required=True)
    vlr_build.add_argument("--plan", default=None)
    vlr_build.add_argument("--allow-lua-drift", type=int, nargs="*", default=[])
    vlr_build.add_argument("--fast-verify", action="store_true", help="只校验更新资源，不逐条比对未更新资源")
    vlr_build.set_defaults(func=cmd_vlr_build)

    vlr_report = sub.add_parser("vlr-report", help="输出 VLR 计划摘要与字体/文本覆盖")
    vlr_report.add_argument("--plan", required=True)
    vlr_report.add_argument("--patch-dir", required=True)
    vlr_report.add_argument("--output", required=True)
    vlr_report.set_defaults(func=cmd_vlr_report)

    patch_text = sub.add_parser("patch-text", help="等长替换 SIR1 Talk 文本")
    patch_text.add_argument("--archive", required=True)
    patch_text.add_argument("--entry", type=int, default=None)
    patch_text.add_argument("--message", default=None)
    patch_text.add_argument("--text", default=None)
    patch_text.add_argument("--encoding", default="cp932")
    patch_text.add_argument("--pad-hex", default=None, help="不足原长度时的填充字节，默认 20")
    patch_text.add_argument("--edits", default=None, help="批量编辑 JSON 文件")
    patch_text.add_argument("--output", required=True)
    patch_text.set_defaults(func=cmd_patch_text)

    locale = sub.add_parser("locale-patch", help="把 DLL 中的 ja-JP 改为 zh-CN")
    locale.add_argument("--source", required=True)
    locale.add_argument("--output", required=True)
    locale.add_argument("--offset", type=int, default=None)
    locale.set_defaults(func=cmd_locale_patch)

    codepage = sub.add_parser("codepage-patch", help="替换 DLL 中的文本编码名")
    codepage.add_argument("--source", required=True)
    codepage.add_argument("--output", required=True)
    codepage.add_argument("--before", default="Japanese_Japan.932")
    codepage.add_argument("--after", default="Chinese_China.936")
    codepage.set_defaults(func=cmd_codepage_patch)

    install = sub.add_parser("install", help="备份后安装文件并记录状态")
    install.add_argument("--source", required=True)
    install.add_argument("--target", required=True)
    install.add_argument("--backup-dir", required=True)
    install.add_argument("--state", required=True)
    install.add_argument("--no-process-check", action="store_true")
    install.set_defaults(func=cmd_install)

    restore = sub.add_parser("restore", help="按状态文件恢复备份")
    restore.add_argument("--state", required=True)
    restore.add_argument("--target", default=None)
    restore.add_argument("--force", action="store_true")
    restore.set_defaults(func=cmd_restore)

    pack = sub.add_parser("pack", help="生成源文件到目标文件的增量补丁")
    pack.add_argument("--source", required=True)
    pack.add_argument("--target", required=True)
    pack.add_argument("--output", required=True)
    pack.add_argument("--block", type=int, default=65536)
    pack.set_defaults(func=cmd_pack)

    apply_cmd = sub.add_parser("apply", help="应用增量补丁")
    apply_cmd.add_argument("--source", required=True)
    apply_cmd.add_argument("--patch", required=True)
    apply_cmd.add_argument("--output", default=None)
    apply_cmd.set_defaults(func=cmd_apply)

    package_cmd = sub.add_parser("package", help="组装可拷贝的补丁包 zip")
    package_cmd.add_argument("--patch", required=True)
    package_cmd.add_argument("--output", required=True)
    package_cmd.add_argument("--plan", default=None)
    package_cmd.add_argument("--game-version", default="1.1.0.0")
    package_cmd.add_argument("--profile", choices=["999", "vlr"], default="999")
    package_cmd.set_defaults(func=cmd_package)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
