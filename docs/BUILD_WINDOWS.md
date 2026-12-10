# Windows 编译与复现

## 最短步骤

1. 完整解压源码包，进入 steam-unlock 目录，保留 webui、extension、scripts 等子目录。
2. 安装 Windows CPython 3.12 x64，勾选 Add Python to PATH。构建支持 Python 3.10–3.14；推荐 3.12。准备网络以安装构建依赖。
3. 将你原来的 payload 放入项目根目录，确认下面五个文件都存在且非空。
4. 双击 build.bat；看到「完成：dist\SteamUnlock.exe」才算此次构建成功。
5. 将 dist\SteamUnlock.exe 放在可写目录后运行，按 UAC 提示启动；Windows 需要可用的 Edge WebView2 Runtime。

```text
steam-unlock/
  agent.py
  SteamUnlock.spec
  build.bat
  requirements-build.txt
  scripts/
  webui/
  extension/icons/icon.ico
  payload/
    OpenSteamTool.dll
    dwmapi.dll
    xinput1_4.dll
    steam.cfg
    steam_client_win64_2026_05.manifest
```

最后一个 manifest 是 Steam 客户端包的 Valve 文本描述，含 version、file、sha2 等字段。它不是 Depot 二进制 manifest，也不是 JSON；构建会使用 steam_client.py 的解析器检查。

## 为什么编译后就是本次修改

agent.py 加载 webui/index.html，HTML 引用 app.css、icons.js、app.js、workspace.js。SteamUnlock.spec 明确把这五个资源与 payload.zip、图标打入成品；library_packages.py 与 community_sources.py 是真实导入/候选来源实现，参与 PyInstaller 模块收集。

preview.html 不在交付包内；preview.js、preview-packages.js 仅保留用于开发回归，正式 HTML 不加载它们，Spec 也不收集它们。编译不需要生成体验网页。

界面结构、主题、动效和工具功能来自本次源码；库里的游戏、封面、安装状态来自你的真实环境，因此和此前示例数据会有差别。

## 构建行为

build.bat 支持 python 或 py -3，先检查资源，再创建 .venv-build；固定 pywebview 6.2.1、PyInstaller 6.17.0。scripts/build_release.py 重新生成 payload.zip，执行 PyInstaller --noconfirm --clean SteamUnlock.spec。

这些是顶层依赖版本固定，不是跨 Python/系统的逐字节可复现构建。若旧虚拟环境异常，可只删除项目内的 .venv-build 后重跑。升级依赖前同时修改 requirements-build.txt 并重新验证。

## 源码运行与验证

在项目目录的 PowerShell 中：

```powershell
python scripts/check_build.py --source-only
python _check/test_review.py
python _check/test_packages.py
python _check/test_sources.py
python _check/api_smoke.py
```

源码模式运行正式窗口：

```powershell
python -m venv .venv-build
.\.venv-build\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv-build\Scripts\python.exe agent.py
```

无需 Node 编译前端。Node 22 + Edge 仅用于可选界面回归：node scripts/build-preview.cjs、node _check/preview_smoke.cjs。它们生成的演示数据不参与成品。

## 回家验收

- 首页没有 Hero 海报，游戏库能切换卡片/列表、查看详情；浅/深主题、减少动效正常。
- 「工具 → 配置包」能预检你的 Lua/ZIP；先看目标 App ID 和差异，再确认替换；成功后可撤销。
- 点击「查询候选」能看到三个内置来源与各自结果；仅清单候选要求现有 Lua。
- 运行记录集中在工具页，可筛选和导出。
- 内核与客户端按钮在 payload 正确后显示实际资源状态。

安装内核或客户端覆盖前需完全退出 Steam。配置导入后按界面提示重启 Steam，再确认实际效果。

## 本轮验证边界

源码和真实接口已检查，payload 未提供，Windows Runner 没有 Python。本轮没有 EXE 构建/原生窗口验证记录。构建前置检查可以发现文件、解析和依赖问题，无法证明第三方 DLL 兼容性、社区配置完整性或真实游戏可运行。

下载包外的 .sha256 校验压缩包；包内 SOURCE_FILES.sha256 校验源码。不要使用失败构建留下的旧 dist 文件作为此次成果。
