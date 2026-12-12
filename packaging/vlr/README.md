# VLR 中文移植补丁包（使用说明）

本包把 Steam 版《VLR 汉化补丁 v1.0.0》的中文文本、字体与界面图片移植到 Xbox PC 版
《Zero Escape: The Nonary Games》的日语数据 **`ze2_data_jp.bin`**。
**只做资源搬运，不重新翻译。** 仅限个人本地使用，请勿再分发游戏内容或第三方译文。

## 适用条件

- Xbox App 版《Zero Escape: The Nonary Games》，版本 **1.1.0.0**
- 原版 `ze2_data_jp.bin`，SHA-256 见 `manifest.json`
- Windows 10/11，游戏完全退出
- 建议可用磁盘空间 ≥ 5 GB（安装时会保留原文件备份）

## 安装

1. 解压本文件夹到任意位置。
2. 打开 PowerShell，执行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\apply.ps1
   ```

   脚本会自动找到已安装的游戏数据，核对版本指纹，备份原文件到
   `ze2_data_jp.bin.original.bak`，再应用补丁并校验结果。

3. 用下面的脚本启动（会临时把“区域格式”切到日语，退出后自动还原）：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\launch-ja.ps1
   ```

   该脚本把当前用户的**区域格式**临时切到日语，然后打开启动器；请在启动器中点击“起動”。脚本会等到 VLR 退出后恢复区域格式。也可以在启动器中选择日语，或自行把 Windows 的“区域格式”设为日语后正常启动。

## 还原

```powershell
powershell -ExecutionPolicy Bypass -File .\apply.ps1 -Restore
```

## 已知问题

- 档案/额外内容菜单脚本 `archive_ja_steam.lua` 因 Steam 与 Xbox 构建差异保留原文。
- 补丁未翻译的部分日文行含 102 个日文专用汉字，新字体 cmap 不含这些字形，可能显示为缺字。
- 其余少量 UI 可能仍为日文。
- 游戏语言由当前用户的“区域格式”决定；`launch-ja.ps1` 只在游戏运行期间切换。
- 未验证：存档读写、选项分支、长时间稳定性。
- 游戏更新导致 `ze2_data_jp.bin` 指纹变化时，安装脚本会拒绝应用，不覆盖未知版本。
