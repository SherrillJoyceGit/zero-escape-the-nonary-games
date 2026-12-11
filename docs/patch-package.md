# 999 中文补丁包：生成与使用

本页说明如何从本地材料**复现**补丁包，以及补丁在目标机器上的使用与还原方式。
补丁文件本身包含第三方译文与游戏改动数据，**不提交到 Git**，只保存在本地
`local-data/`；仓库保存生成脚本、安装脚本和说明。

## 前置材料（均只放本地）

- 原版 `ze1_data.bin`（Xbox 版 1.1.0.0，SHA-256 `950329f5…63784e`）
- 由 Steam 汉化补丁 v1.0.1 静态版移植得到的副本（SHA-256 `868095fc…473dd9`）
- `local-data/build/steam-plan.json`（移植计划，含资源 key、大小与哈希）

## 生成补丁与补丁包

```powershell
# 1) 原版 -> 移植副本 的增量补丁
python -m tools.ze.cli pack `
  --source local-data/backups/ze1_data.bin.950329f53ef4.bak `
  --target local-data/build/ze1_data.steam-port.bin `
  --output local-data/package/patch.bin

# 2) 组装 zip（脚本、说明、manifest 与 patch.bin）
python -m tools.ze.cli package `
  --patch local-data/package/patch.bin `
  --plan local-data/build/steam-plan.json `
  --output local-data/package/ZeNonary999-CN.zip
```

补丁格式见 `tools/ze/delta.py`，安装脚本见 `packaging/apply.ps1`，
临时区域格式启动脚本见 `packaging/launch-jp.ps1`。

## 目标机器上的使用

1. 解压 zip，完全退出游戏。
2. 运行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\apply.ps1
   ```

   脚本通过 `Get-AppxPackage` 定位游戏，核对原版指纹，备份为
   `ze1_data.bin.original.bak`，应用补丁并校验目标指纹；失败自动回滚。

3. 启动：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\launch-jp.ps1
   ```

   该脚本把当前用户的**区域格式**临时切到 `ja-JP`（不改显示语言、不需管理员），
   游戏退出后恢复；因此美区、港区等任意区域都能进入日文模式，从而加载中文移植资源。

4. 还原：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\apply.ps1 -Restore
   ```

## 已知问题与边界

- 存读档界面等少量 UI 仍为日文（不在 Steam 补丁改动范围内）。
- 存档读写、选项分支、长时间稳定性未验证。
- 游戏更新导致原版指纹变化时，安装脚本拒绝执行，不覆盖未知版本。
- 补丁包含第三方译文，仅限个人本地使用；不要再分发或公开上传。
- 语言模式由用户区域格式决定，必须通过 `launch-jp.ps1` 或手动切换区域格式启动。

## 验收记录

- 增量补丁：24,572,116 字节、255 块、SHA-256 `695ea0fc…42c199`。
- 原版副本应用后指纹等于移植副本 `868095fc…473dd9`（Python 与 PowerShell 安装脚本均验证）。
- 游戏实测：日文模式下开场对白/旁白与主菜单显示中文，未见崩溃。
