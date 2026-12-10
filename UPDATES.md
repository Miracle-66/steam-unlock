# Steam Unlock 更新记录 · 2026-12-10

本次交付是修改后的完整源码快照，不是体验网页。补上自备 payload 后，在 Windows 运行 build.bat，成品加载 webui/index.html、app.css、icons.js、app.js、workspace.js，使用 agent.py 的真实接口。

## 界面

- 游戏库改为卡片，支持切换列表、详情抽屉、筛选、排序与多选。
- 首页移除大幅 Hero 海报；移除书签小工具。
- 按钮下压、卡片轻微倾斜，支持减少动效与系统偏好。
- 运行记录集中在「工具 → 运行记录」，支持级别筛选、搜索、TXT 导出。
- 浅色、深色、跟随系统主题；Ctrl+K 搜索、Alt+1–4 切页、Esc 关闭弹窗。

## 配置导入与修复

- 「工具 → 配置包」接受独立 Lua 或 ZIP，扫描子目录，从内容识别主 App ID，跳过说明文件。
- 游戏库「修复」或拖入卡片会指定目标游戏，其他 App ID 的文件不能替换它。
- 先展示新增/替换、清单引用变化、包内清单、本地缓存与缺失项，确认后才写入。
- 自动备份、逐文件原子写入、写入失败回滚；支持撤销，并阻止覆盖导入后的其他修改。
- Lua 同步到配置目录，清单写入 depotcache；只处理配置数据，不执行 Lua。
- 支持选中游戏导出 ZIP，以及串行准备队列、暂停后续任务、重试未完成项、环境诊断。

## 社区候选来源

独立实现 Fluent 所使用的候选查询方式，没有复制其后端实现。内置：

1. Auiowu/ManifestAutoUpdate
2. Satisl/MAU
3. SteamAutoCracks/ManifestHub

可添加最多 5 个 GitHub owner/repo。先查询 App ID 分支与提交文件树，展示 Lua/清单数量、提交时间、内容类型，并区分没有分支和网络/限流错误。选中后下载对应提交的 ZIP，再进入统一预检与确认流程。仅清单来源需要现有 Lua；两个目录的 Lua 不一致时要求先统一。

这条候选路径不使用 ManifestHub API Key，但取决于社区是否提供完整文件。原有 Hub 清单下载/生成流程仍需要相应服务凭证。候选类型、更新时间和预检通过，都不能保证在 Steam 中可用。

## 构建和交付

- build.bat 检测 Windows x64 Python 和五个 payload 文件，使用独立 .venv-build 安装固定版本 pywebview / PyInstaller。
- scripts/build_release.py 原子生成 payload.zip，再按 SteamUnlock.spec 打包；失败立即停止。
- Spec 明确收集正式界面与新增后端模块；演示适配器不进入 EXE。
- 源码包带 SOURCE_FILES.sha256 与 SOURCE_PACKAGE.json，排除 payload、密钥、运行状态、备份和构建产物。

已验证：源码检查、19 项配置包测试、15 项候选来源测试、11 项任务/搜索测试、53 项真实本地 HTTP 接口检查。上述测试使用临时目录与网络夹具。交付环境缺 payload，Windows Runner 也没有 Python，因此本轮没有构建或运行 Windows EXE，也没有验证真实游戏下载/启动。

回家先读 [Windows 编译](docs/BUILD_WINDOWS.md)，术语和来源关系见 [术语说明](docs/STEAM_TERMS.md)，继续开发见 [开发交接](docs/DEVELOPMENT_HANDOFF.md)。
