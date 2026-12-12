# Zero Escape: The Nonary Games Xbox PC 汉化项目

本项目研究并实现《Zero Escape: The Nonary Games》Xbox PC 版汉化，覆盖 **999** 与 **Virtue’s Last Reward（VLR）**。两部作品分别调研、验证和记录兼容性，实施顺序在调研后确定。

**999 已完成归档调研、整包中文移植与游戏内验证：日文模式下对白、旁白、主菜单、帮助/教程、浸水提示、拾取提示与物品名显示中文；v0.2.1 起提供可复现的增量补丁包与临时区域格式启动脚本。** VLR 已完成汉化包解包、格式调研、资源对齐、中文副本、增量补丁与安装/还原脚本；用户实测 VLR 游戏内中文正常显示，存读档、选项与稳定性待验证；两部作品分别记录、不相互推定。

当前版本为 `0.2.1`，唯一来源为根目录 [VERSION](VERSION)；发布说明见 [v0.2.1 发布说明](docs/releases/v0.2.1.md)。版本号用于项目自身管理，不代表游戏构建号或汉化兼容性；流程见 [版本与分支管理](docs/versioning.md)。

## 工作顺序

材料与格式调研 → 按结论开发必要工具 → 无修改回封验证 → 中文小样 → 逐步扩展。

两部作品的引擎与资源格式已分别登记：999 为 `bin.` 归档 + SIR1 文本，VLR 为 `bin.` 归档 + UTF-8 Lua 与 FOT 字体。VLR 中文显示已通过用户实测，字体缺字、`archive_ja_steam.lua` 版本差异及两部作品的存读档/稳定性仍未确认。一部作品的调研结论不能直接用作另一部作品的兼容性证明；资源可解析也不代表能够回封或在游戏中正常使用。

## 文档导航

- [协作规则](AGENTS.md)：后续代理和贡献者的工作约束。
- [版本与分支管理](docs/versioning.md)：版本号、开发分支、提交、标签及热修复流程。
- [项目计划](PROJECT_PLAN.md)：阶段顺序、交付物和验收要求。
- [v0.2.1 发布说明](docs/releases/v0.2.1.md)：999 提示/帮助/物品名修复、校验和、安装/还原与已知问题。
- [v0.2.1 Release](https://github.com/SherrillJoyceGit/zero-escape-the-nonary-games/releases/tag/v0.2.1)：GitHub 发布页与制品包。
- [v0.2.0 发布说明](docs/releases/v0.2.0.md)：版本内容、校验和、安装/还原与已知问题。
- [v0.2.0 Release](https://github.com/SherrillJoyceGit/zero-escape-the-nonary-games/releases/tag/v0.2.0)：GitHub 发布页与制品包。
- [兼容性与材料记录](docs/compatibility.md)：两部作品的材料登记、研究证据及验证结果。
- [补丁包生成与使用](docs/patch-package.md)：999 增量补丁、安装/还原脚本与区域格式启动方式。
- [VLR 补丁包生成与使用](docs/patch-package-vlr.md)：VLR 增量补丁、安装/还原与日语区域格式启动方式。
- [999 脱敏证据](docs/evidence/999-xbox-1.1.0.0.json)：归档指纹、资源统计与移植结果。
- [VLR 脱敏证据](docs/evidence/vlr-xbox-1.1.0.0.json)：归档指纹、资源对齐、字体覆盖与移植结果。
- [第三方来源与资源条件](THIRD_PARTY_NOTICES.md)：游戏、译文、字体及后续依赖的来源和许可记录要求。

## 本地资源与许可

游戏原件、提取文本、第三方汉化资源、备份和生成补丁统一保存在本地 `local-data/`，该目录已被 Git 忽略。公开提交前检查文档及报告，移除剧情全文和私人路径；不要强制提交被忽略的资源。

本项目自有代码和文档采用 [MIT 许可](LICENSE)。该许可不覆盖游戏、第三方译文或字体，相关使用条件须分别核对。

参考项目《Raging Loop》仅用于借鉴工程组织方式，其技术选型、资源来源与平台兼容结论不适用于本项目。
