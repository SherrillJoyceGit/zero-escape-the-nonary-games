# 999 Xbox 归档研究脚本

这些脚本用于复核 999 Xbox 版 `ze1_data.bin` 的容器结构、文本记录与 Steam 汉化补丁对齐结果。
输入输出都包含游戏内容或第三方译文，**只能放在本地 `local-data/`，不要提交到 Git**。

## 环境

把研究目录设为环境变量（PowerShell）：

```powershell
$env:ZE_RESEARCH_DIR = "D:\AiWorks\projects\zero-escape-the-nonary-games\local-data\research-999-xbox-1.1.0.0"
```

该目录需要包含：

- `steam-files/p_o`、`steam-files/p_n`：汉化包块补丁（本地解包）
- `archive.tsv`、`dialogue.tsv`、`summary.json`：由 `archive_audit.py` 生成

## 脚本

```powershell
# 1) 解析归档，生成索引、对白与摘要
python tools/research/archive_audit.py `
  "<游戏目录>\ze1_data.bin" `
  "$env:ZE_RESEARCH_DIR"

# 2) 无修改重封，验证与原件逐字节一致
python tools/research/roundtrip_audit.py

# 3) 对比 Steam 补丁新旧块，生成中文对白与改动资源清单
python tools/research/steam_compare.py
```

## 说明

- `archive_audit.py` 是唯一参数化的入口，可对任意同格式归档运行。
- `roundtrip_audit.py` / `steam_compare.py` 读取 `ZE_RESEARCH_DIR`，默认使用脚本所在目录。
- 这些脚本在本项目的 999 调研中实际使用过；结论与指纹见
  [兼容性与材料记录](../../docs/compatibility.md) 与 [脱敏证据](../../docs/evidence/999-xbox-1.1.0.0.json)。
