# 999 / VLR Xbox 档案与补丁工具

Python 3.10，仅标准库。所有命令默认只读；写操作需要显式给出输出路径。

## 999 命令

```text
python -m tools.ze.cli inspect <archive>
python -m tools.ze.cli roundtrip <source> <output>
python -m tools.ze.cli plan --archive <ze1_data.bin> --patch-dir <p_n> --old-dir <p_o> --output <plan.json>
python -m tools.ze.cli build --archive <ze1_data.bin> --patch-dir <p_n> --old-dir <p_o> --output <out.bin> [--plan <plan.json>]
python -m tools.ze.cli patch-text --archive <src.bin> --entry 4541 --message Abad_010_020_03_00 --text "我来看看" --encoding cp932 --pad-hex 8140 --output <out.bin>
python -m tools.ze.cli locale-patch --source <skp2gp_dll.dll> --output <patched.dll>
python -m tools.ze.cli install --source <patched> --target <game file> --backup-dir <local-data/backups> --state <state.json>
python -m tools.ze.cli restore --state <state.json>
```

## VLR 命令

```text
python -m tools.ze.cli vlr-plan --archive <ze2_data_jp.bin> --patch-dir <p_n> --old-dir <p_o> --output <plan.json> [--allow-lua-drift 965]
python -m tools.ze.cli vlr-build --archive <ze2_data_jp.bin> --patch-dir <p_n> --old-dir <p_o> --output <out.bin> [--plan <plan.json>] [--allow-lua-drift 965]
python -m tools.ze.cli vlr-report --plan <plan.json> --patch-dir <p_n> --output <report.json>
python -m tools.ze.cli package --patch <patch.bin> --plan <plan.json> --profile vlr --output <ZeNonaryVLR-CN.zip>
```

VLR 的 `vlr-plan` 会对 Lua 去掉源码路径与调试信息后比较、对 FOT/SKP2 字体做构建标识归一化、对 ZIP 按 Xbox 条目合并、对 DDS 逐字节比较；`archive_ja_steam.lua` 默认保留原文，确需移植时用 `--allow-lua-drift 965`。

## 约定

- 游戏原件与构建产物只放 `local-data/`，不提交。
- `install` 在写入前校验目标指纹、要求游戏未运行、复制备份；写入失败自动回滚。
- `restore` 要求当前文件与安装记录一致；不一致时拒绝，除非显式 `--force`。
- 测试使用合成档案：`python -m unittest discover -s tests -v`。
