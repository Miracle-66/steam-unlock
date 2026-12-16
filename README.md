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

## 目录结构

```text
agent.py                     本地 HTTP 服务与全部业务胶水（入口）
app_web.py                   原生窗口外壳（pywebview → Edge --app → 浏览器）
steam_manifest_cli.py        引擎：lua 生成 / 清单下载 / 密钥库
steam_client.py              Steam 客户端整包回退与回滚
library_packages.py          配置包预检 / 应用 / 撤销 / 导出
community_sources.py         GitHub 社区候选来源
trainer_manager.py           修改器检索 / 下载（flingtrainer）
workshop_watch.py            工坊 / 更新清单自动修补线程
tools/                       命令行辅助：archive_game.py fill_dlc.py watch_manifest.py
webui/workbench.html         正式工作台（自包含，由 scripts/build-workbench.cjs 生成）
webui/workbench-src/         工作台前端源码
webui/workbench.live.js      工作台正式接口适配器
webui/legacy/                兼容旧界面（/legacy；index.html app.css app.js workspace.js icons.js preview*.js）
preview-shell/               独立离线体验壳（WinForms/WebView2）
preview.html                 旧版离线预览（生成物，已 gitignore，不入库）
payload/                     内核 DLL 与客户端清单（自备，不入库）
scripts/                     构建 / 打包 / 检查脚本
docs/                        开发交接、构建、术语、审查与计划
_check/                      自检脚本与夹具（fakesteam 等）
_check/archive/              Qt 时代历史脚本（仅供参考）
```

> 说明：目录精简第一轮已完成（旧版前端进 `webui/legacy/`、辅助脚本进 `tools/`、历史脚本进
> `_check/archive/`、根目录生成物已清掉、`SOURCE_*` 不再入库）；详情见
> [审查修复计划](docs/PLAN-2026-12-15-review-fixes.md)。
>
> `README.md`、`待办.md`、`UPDATES.md`、`ARCHITECTURE.md` 等说明文件仍放在仓库根目录；
> 若再移到 `docs/`，需同步 `scripts/package-source.cjs` 的清单。

## 文档

- [更新记录](UPDATES.md)：正式工作台、离线窗口与验收记录。
- [开发交接](docs/DEVELOPMENT_HANDOFF.md)：入口、模块和接口边界（**正式版接口以此为准**）。
- [术语说明](docs/STEAM_TERMS.md)：App ID、Depot、Manifest、Lua 和 Key。
- [架构](ARCHITECTURE.md)：兼容旧版与历史实现；§4 起为 `/legacy` 旧版契约。
- [审查修复计划](docs/PLAN-2026-12-15-review-fixes.md)：2026-12-15 审查结论与待办。
