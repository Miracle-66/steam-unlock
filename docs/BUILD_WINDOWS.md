# Windows 构建与复现

## 正式版：需要自备 payload

1. 完整解压，进入 `steam-unlock/`，保留子目录。
2. 安装 Windows CPython 3.12 x64，勾选 Add Python to PATH。构建接受 Python 3.10–3.14，推荐 3.12。首次安装构建依赖需要网络。
3. 在项目根目录放入你的真实 `payload/`，确认五个文件均非空：

```text
payload/
  OpenSteamTool.dll
  dwmapi.dll
  xinput1_4.dll
  steam.cfg
  steam_client_win64_2026_05.manifest
```

4. 双击 `build.bat`，仅在看到“完成：dist\SteamUnlock.exe”后运行新产物。运行 Windows 桌面窗口需要 Edge WebView2 Runtime。

最后一个文件是 Valve 客户端包的文本清单，含 `version`、`file` 和 `sha2`，不是 Depot 清单或 JSON。设置里的回退动作只接受固定目标版本 2026 年 5 月 22 日（版本号 `1779486452`）。不要用占位 payload 构建正式版。

### 正式入口和构建过程

`agent.py` 默认服务 `webui/workbench.html`；兼容入口 `/legacy` 服务 `webui/index.html`。`SteamUnlock.spec` 同时收集两个入口所需的运行资源、正式后端、图标和 `payload.zip`。未嵌入 `_check/`、体验壳或演示适配器。正式构建无需先安装 Node；仓库里的 `workbench.html` 是运行资源，不是 EXE 构建目录。

`build.bat` 调用 `scripts/check_build.py` 检查资源，创建 `.venv-build` 并安装 `requirements-build.txt` 指定的依赖。`scripts/build_release.py` 生成 `payload.zip`，再执行 PyInstaller。失败时不要误用旧 `dist/`。

### 源码启动与测试

```powershell
python scripts/check_build.py --source-only
python _check/test_review.py
python _check/test_packages.py
python _check/test_sources.py
python _check/api_smoke.py
pwsh -File _check/browser-workbench.ps1
```

最后一条需要 Node 和 Edge，用本地 HTTP 夹具。源码运行可用 `python agent.py`；安装 `pywebview` 后可用原生窗口。测试不会验证真实 Steam 的注入、回退或游戏下载。

### 真实环境验收

先备份，用可还原的测试安装进行操作。确认路径、内核和 Hub Key，然后验证搜索、确认入库、Lua 保存、设置里的回退与冻结，以及失败时的日志。客户端回退和内核操作前必须完全退出 Steam。净化、真实 DLC/工坊管理及其他待接入项见 [待办](../待办.md)。当前未用真实 payload 构建并验收正式 EXE。

## 离线体验壳：不需要 payload

需要 Windows x64、PowerShell、Node（仅用于生成页面）、`.NET Framework` C# 编译器和 WebView2 SDK。脚本默认查找 `%USERPROFILE%\.nuget\packages\microsoft.web.webview2\1.0.2903.40`，也可用 `-SdkPath` 指定解包目录。

```powershell
pwsh -File preview-shell/build.ps1
```

脚本从仓库内的前端源码生成离线网页，再编译 `dist-preview\SteamUnlock-OfflinePreview.exe` 与配套 SDK DLL。运行只需要 WebView2 Runtime 和 .NET Framework 4.6.2 或更高版本；把 EXE 和配套 DLL 放在一起。它不运行 Python 服务，不读取或修改真实 Steam。`-PreviewPath` 可改为使用已生成的统一离线预览 HTML。

体验壳已在 150% 系统缩放下验证无独立标题栏、启动边界、最大化/还原。启动按鼠标所在屏幕的可用工作区定位；拖动应用工具栏空白处移动窗口。相关修正当前只适用于体验壳，不代表正式窗口已完成同样的迁移。

## 重建前端与重新打源码包

```powershell
node scripts/build-workbench.cjs
node scripts/package-source.cjs
```

第一条重建 `webui/workbench.html`。也可以传入两个路径分别输出正式网页和离线网页，例如 `node scripts/build-workbench.cjs build/check/workbench.html build/check/desktop-unified.html`。旧版离线预览另用 `node scripts/build-preview.cjs` 生成。

源码 ZIP 不用 Git，不带 EXE、SDK DLL、payload 或构建目录。ZIP 外的 `.sha256` 校验压缩包，包内 `SOURCE_FILES.sha256` 校验文件。
