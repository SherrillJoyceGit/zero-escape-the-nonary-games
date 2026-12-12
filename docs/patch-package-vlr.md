# VLR 中文补丁包：生成与使用

本页说明如何从本地材料**复现** VLR 补丁包，以及补丁在目标机器上的使用与还原方式。
补丁文件本身包含第三方译文与游戏改动数据，**不提交到 Git**，只保存在本地
`local-data/`；仓库保存生成脚本、安装脚本和说明。

## 前置材料（均只放本地）

- 原版 `ze2_data_jp.bin`（Xbox 版 1.1.0.0，2,299,046,928 字节，SHA-256 `0919dfc0…9711ac`）
- 由 Steam 汉化包 v1.0.0 移植得到的副本 `local-data/build/ze2_data_jp.zh.bin`
  （2,311,665,650 字节，SHA-256 `d75e8ad4…0b50c46`）
- `local-data/build/vlr-plan.json`（移植计划，含资源 key、类型、大小与哈希）
- `local-data/research-vlr-xbox-1.1.0.0/steam-files/p_o`、`p_n`（汉化包块补丁）

## 生成补丁与补丁包

```powershell
# 1) 原版 -> 中文副本 的增量补丁
python -m tools.ze.cli pack `
  --source "E:\XboxGames\Zero Escape- The Nonary Games\Content\ze2_data_jp.bin" `
  --target local-data/build/ze2_data_jp.zh.bin `
  --output local-data/package/patch-vlr.bin

# 2) 组装 zip（脚本、说明、manifest 与 patch.bin）
python -m tools.ze.cli package `
  --patch local-data/package/patch-vlr.bin `
  --plan local-data/build/vlr-plan.json `
  --profile vlr `
  --output local-data/package/ZeNonaryVLR-CN.zip
```

补丁格式见 `tools/ze/delta.py`，VLR 安装脚本见 `packaging/vlr/apply.ps1`，
临时区域格式启动脚本见 `packaging/vlr/launch-ja.ps1`。

## 目标机器上的使用

1. 解压 zip，完全退出游戏。
2. 运行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\apply.ps1
   ```

   脚本通过 `Get-AppxPackage` 定位游戏，核对原版指纹，备份为
   `ze2_data_jp.bin.original.bak`，应用补丁并校验目标指纹；失败自动回滚。

3. 启动：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\launch-ja.ps1
   ```

   该脚本把当前用户的**区域格式**临时切到 `ja-JP`（不改显示语言、不需管理员），
   VLR 退出后恢复；因此任意区域都能进入日语模式并加载中文移植资源。

4. 还原：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\apply.ps1 -Restore
   ```

## 已知问题与边界

- 档案/额外内容菜单脚本 `archive_ja_steam.lua` 因 Steam 与 Xbox 构建差异保留原文。
- 未翻译日文行中的 102 个日文专用汉字不在新字体 cmap 内，可能显示为缺字。
- 其余少量 UI 仍为日文。
- 存档读写、选项分支、长时间稳定性未验证。
- 游戏更新导致原版指纹变化时，安装脚本拒绝执行，不覆盖未知版本。
- 补丁包含第三方译文，仅限个人本地使用；不要再分发或公开上传。
- 语言模式由用户区域格式决定，必须通过 `launch-ja.ps1` 或手动切换区域格式启动。

## 验收记录

- 中文副本：182 个资源（12 原位、170 追加，追加 12,617,442 字节）；全量重读 182 个更新资源一致、2,252 个未更新条目逐字节不变。
- 增量补丁：17,338,278 字节、73 块、SHA-256 `18bc16f8…d4c7f404`。
- 补丁包：14,619,657 字节、SHA-256 `953889ea…3a4d46a5`。
- 安装/还原：在原版全量副本上，`apply.ps1` 应用后指纹等于目标 `d75e8ad4…0b50c46`，`apply.ps1 -Restore` 后指纹等于原版 `0919dfc0…9711ac`。
- 正式游戏目录：安装/还原指纹同样通过；启动器在 ja-JP 下正常打开；测试后已还原正式数据。游戏内中文对白/UI、存读档与选项分支待验证。
