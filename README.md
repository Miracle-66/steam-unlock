# Steam Unlock

这个源码包包含正式工作台、Python 后端、兼容用的旧界面和独立离线体验壳源码。解压后的 `steam-unlock/` 就是项目根目录，不需要 Git。

## 两种运行方式

| 目的 | 入口 | 说明 |
| --- | --- | --- |
| 使用正式版 | 补齐自备 `payload/` 后运行 `build.bat`，再运行 `dist\SteamUnlock.exe` | 默认打开统一工作台，连接本地 Python 服务与真实 Steam。旧界面仍可从 `/legacy` 打开。 |
| 只体验交互 | `pwsh -File preview-shell/build.ps1`，再运行 `dist-preview\SteamUnlock-OfflinePreview.exe` | 只用内置示例；不启动后端，不需要 payload，不操作 Steam。原生窗口支持高 DPI，窗口按钮并入应用工具栏。 |

详细依赖、启动方式和验收边界见 [Windows 编译](docs/BUILD_WINDOWS.md)。当前未完成事项以 [待办](待办.md) 为准。

## 前端与源码打包

- `webui/workbench.html` 是正式运行所需的自包含页面，随源码保留，正常启动和正式 EXE 构建都不用先运行 Node。
- 要修改并重建正式工作台：编辑 `webui/workbench-src/` 和 `webui/workbench.live.js`，然后运行 `node scripts/build-workbench.cjs`。
- `node scripts/package-source.cjs` 打包当前目录中的源码；可指定输出 ZIP 路径。无需 Git、Python 或 payload。
- ZIP 内有 `SOURCE_PACKAGE.json` 和 `SOURCE_FILES.sha256`。源码包不含 EXE、SDK DLL、`dist/`、`dist-preview/`、`build/`、payload、真实密钥、游戏备份和本机运行数据。内置 `_check/fakesteam/` 仅为虚构测试夹具。

## 自检

```powershell
python scripts/check_build.py --source-only
python _check/test_review.py
python _check/test_packages.py
python _check/test_sources.py
python _check/api_smoke.py
pwsh -File _check/browser-workbench.ps1
```

浏览器回归需要 Node 和 Edge，用本地 HTTP 夹具；不会连接或修改真实 Steam。

## 文档

- [更新记录](UPDATES.md)：正式工作台、离线窗口与验收记录。
- [开发交接](docs/DEVELOPMENT_HANDOFF.md)：入口、模块和接口边界。
- [术语说明](docs/STEAM_TERMS.md)：App ID、Depot、Manifest、Lua 和 Key。
- [架构](ARCHITECTURE.md)：兼容旧版与历史实现；当前入口以开发交接为准。
