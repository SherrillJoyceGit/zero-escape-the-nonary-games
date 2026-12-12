"""VLR 日语归档无修改往返验证。

用法（PowerShell）::

    python tools/research/vlr_roundtrip.py `
      --archive "E:\\XboxGames\\Zero Escape- The Nonary Games\\Content\\ze2_data_jp.bin" `
      --output-dir local-data/research-vlr-xbox-1.1.0.0/roundtrip

输出约 2.3 GB，只能放在本地 ``local-data/``，不要提交到 Git。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.ze.archive import Archive


def main() -> int:
    parser = argparse.ArgumentParser(description="VLR 日语归档无修改往返验证")
    parser.add_argument("--archive", required=True, help="ze2_data_jp.bin")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / Path(args.archive).name
    if dest.exists():
        raise SystemExit(f"输出已存在：{dest}")
    report = Archive(Path(args.archive)).roundtrip(dest)
    (output / "roundtrip.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
