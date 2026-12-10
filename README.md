# Steam Unlock

这是修改后的真实源码交付包。Windows 编译后使用正式 webui 与 Python 后端；包含游戏库卡片/详情、主题与轻动效、Lua/ZIP 配置修复导入、社区候选来源、备份撤销、导出、队列与集中运行记录。

## 回家上手

1. 完整解压，安装 Windows Python 3.12 x64。
2. 把自备 payload 放入项目根目录。
3. 双击 build.bat，成功后运行 dist\SteamUnlock.exe。

详细资源列表、依赖和验收步骤见 [Windows 编译](docs/BUILD_WINDOWS.md)。本轮缺少 payload 和 Windows Python，未构建 EXE；已验证源码和本地接口。

## 文档

- [更新记录](UPDATES.md)：本次界面与功能改动。
- [术语说明](docs/STEAM_TERMS.md)：App ID / Depot / Manifest / Lua / Key 的关系及 Fluent 来源方式。
- [开发交接](docs/DEVELOPMENT_HANDOFF.md)：模块、接口、边界与后续方向。
- [架构](ARCHITECTURE.md)：原有项目约定，最新变化优先看更新记录和交接文档。

## 自检

```text
python scripts/check_build.py --source-only
python _check/test_review.py
python _check/test_packages.py
python _check/test_sources.py
python _check/api_smoke.py
```

SOURCE_FILES.sha256 是包内文件校验表，SOURCE_PACKAGE.json 记录快照信息。源码包不含 payload、个人密钥、运行状态、备份、成品 EXE 或生成的体验网页。前端无需 Node 构建；保留的预览源码仅供开发回归，不进入 EXE。
