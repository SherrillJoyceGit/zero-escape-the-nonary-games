"""VLR 汉化包与 Xbox 日语归档的只读比较。

用法（PowerShell）::

    python tools/research/vlr_compare.py `
      --archive "E:\\XboxGames\\Zero Escape- The Nonary Games\\Content\\ze2_data_jp.bin" `
      --patch-dir local-data/research-vlr-xbox-1.1.0.0/steam-files/p_n `
      --old-dir  local-data/research-vlr-xbox-1.1.0.0/steam-files/p_o `
      --output-dir local-data/research-vlr-xbox-1.1.0.0

输出包含游戏文本，只能放在本地 ``local-data/``，不要提交到 Git。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.ze.archive import Archive, xor_bytes
from tools.ze.steam_patch import BlockSet
from tools.ze.vlr import lua_strings, plan_vlr, text_coverage


def main() -> int:
    parser = argparse.ArgumentParser(description="VLR 汉化包与 Xbox 日语归档只读比较")
    parser.add_argument("--archive", required=True, help="ze2_data_jp.bin")
    parser.add_argument("--patch-dir", required=True, help="p_n 目录")
    parser.add_argument("--old-dir", required=True, help="p_o 目录")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--allow-lua-drift", type=int, nargs="*", default=[])
    args = parser.parse_args()

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    entity = Archive(Path(args.archive))
    new = BlockSet(Path(args.patch_dir))
    old = BlockSet(Path(args.old_dir))
    plan, _ = plan_vlr(entity, new, old, allow_lua_drift=args.allow_lua_drift)
    (output / "vlr-plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    rows = ["ordinal\tkind\taction\treason\tkey\tnew_size\txbox_size\tsha256"]
    for entry in plan["entries"]:
        rows.append(
            "\t".join(
                [
                    str(entry["ordinal"]),
                    entry["kind"],
                    entry["action"],
                    entry["reason"],
                    entry["key"],
                    str(entry["new_size"]),
                    str(entry["xbox_size"]),
                    entry["sha256"],
                ]
            )
        )
    (output / "steam-changed-resources.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    changed_lua = [
        entry["ordinal"]
        for entry in plan["entries"]
        if entry["kind"] == "lua" and entry["action"] != "skip-uncertain"
    ]
    coverage = text_coverage(new, changed_lua)
    (output / "vlr-font-coverage.json").write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    text_rows = ["ordinal\ttext"]
    for ordinal, row in new.rows():
        if ordinal not in set(changed_lua) or not row.stored_size:
            continue
        raw = new.read(new.payload_base + row.offset, row.stored_size)
        if raw is None:
            continue
        data = xor_bytes(raw, row.key, 0)
        try:
            strings = lua_strings(data)
        except ValueError:
            continue
        for value in strings:
            try:
                text = value.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if text.strip("\x00"):
                text_rows.append(f"{ordinal}\t{text}")
    (output / "vlr-text.tsv").write_text("\n".join(text_rows) + "\n", encoding="utf-8")

    summary = {
        "archive": str(args.archive),
        "stats": plan["stats"],
        "kinds": plan["kinds"],
        "coverage": coverage,
        "skipped": [
            entry for entry in plan["entries"] if entry["action"] == "skip-uncertain"
        ],
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
