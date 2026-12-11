# 999 中文移植补丁包（使用说明）

本包把 Steam 版《999 汉化补丁 v1.0.1 静态版》里已有的中文文本与界面图片移植到 Xbox PC 版。
**只做资源搬运，不重新翻译。** 仅限个人本地使用，请勿再分发游戏内容或第三方译文。

## 适用条件

- Xbox App 版《Zero Escape: The Nonary Games》，版本 **1.1.0.0**
- 原版 `ze1_data.bin`，SHA-256：`950329f53ef43801b1aad22863ae409ddbeacd1663da45994beb8b06fd63784e`
- Windows 10/11，游戏完全退出

## 安装

1. 解压本文件夹到任意位置。
2. 打开 PowerShell，执行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\apply.ps1
   ```

   脚本会自动找到已安装的游戏数据，核对版本指纹，备份原文件到
   `ze1_data.bin.original.bak`，再应用补丁并校验结果。

3. 用下面的脚本启动（会临时把“区域格式”切到日语，退出后自动还原）：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\launch-jp.ps1
   ```

   也可以自行把 Windows 的“区域格式”设为日语后正常启动游戏。

## 还原

```powershell
powershell -ExecutionPolicy Bypass -File .\apply.ps1 -Restore
```

## 已知问题

- 存读档界面等少量 UI 仍是日文，不影响游玩。
- 游戏语言由当前用户的“区域格式”决定；`launch-jp.ps1` 只在游戏运行期间切换。
- 未验证：存档读写、选项分支、长时间稳定性。
- 游戏更新导致 `ze1_data.bin` 指纹变化时，安装脚本会拒绝应用，不覆盖未知版本。
