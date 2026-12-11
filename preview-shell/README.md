# Steam Unlock · 离线体验版（Windows x64）

双击 `SteamUnlock-OfflinePreview.exe`。如果从 ZIP 获取，先完整解压；EXE 旁边的三个 WebView2 DLL 必须留在同一目录。系统需要 Microsoft Edge WebView2 Runtime 和 .NET Framework 4.6.2 或更高版本（运行时无需 .NET 8、Python 或 Node）。

本版内置 240 条演示条目。搜索 `105600` 可体验确认入库，「传送门 2」可体验创意工坊列表，「空洞骑士」可体验 DLC 和 Lua。首次配置、Key 验证、客户端回退与净化全部是模拟；不需要真实 Key、Steam、payload 或后端，不会读写真实 Steam。此壳不打开外部来源。主题保存在独立 WebView2 用户数据目录，示例状态重开后重置。

## 窗口行为

- 使用 Per-Monitor V2 高 DPI，WebView2 保持 100% 页面缩放，跟随屏幕 DPI。
- 没有独立的白色系统标题栏。拖动应用工具栏空白处移动，双击可最大化或还原，窗口按钮在工具栏右侧。普通窗口可以拖边缘调整大小。
- 启动按鼠标所在屏幕的可用工作区居中；最大化也为任务栏留出空间。

## 从源码构建

在项目根目录运行 `pwsh -File preview-shell/build.ps1`。需要 Node 生成离线 HTML，以及本地 WebView2 SDK 编译。默认使用 `webui/workbench-src/`，不需要相邻工程。用 `-PreviewPath` 指定现成的统一离线 HTML 时可跳过 Node；用 `-SdkPath` 指定 SDK 目录。产物放在 `dist-preview/`。不改变正式程序的入口或 payload 打包方式。
