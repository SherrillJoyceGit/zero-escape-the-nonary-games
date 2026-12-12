"""列出或解包 VLR 汉化安装器（Enigma Virtual Box）的载荷。

用法（PowerShell）::

    python tools/research/vlr_patch_audit.py `
      --exe local-data/third-party/steam-patches/VLR汉化补丁_v1.0.0.exe `
      --evb-tool-dir local-data/research-999-xbox-1.1.0.0/evb-tool `
      --out-dir local-data/research-vlr-xbox-1.1.0.0 `
      --extract

输出包含第三方资源，只能放在本地 ``local-data/``，不要提交到 Git。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="列出/解包 VLR 汉化安装器载荷")
    parser.add_argument("--exe", required=True)
    parser.add_argument("--evb-tool-dir", required=True, help="包含 evbunpack 的目录")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--extract", action="store_true", help="解包；默认只列出目录")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "steam-files"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(args.evb_tool_dir).resolve()) + os.pathsep + env.get("PYTHONPATH", "")
    command = [sys.executable, "-m", "evbunpack"]
    if args.extract:
        command += ["--ignore-pe"]
        log_name = "evb-extract.log"
    else:
        command += ["-l", "--ignore-pe"]
        log_name = "evb-list.log"
    command += [str(Path(args.exe).resolve()), str(target.resolve())]
    completed = subprocess.run(
        command,
        cwd=str(Path(args.evb_tool_dir).resolve()),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log = (completed.stdout or "") + (completed.stderr or "")
    (out_dir / log_name).write_text(log, encoding="utf-8")
    print(log[-4000:])
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
