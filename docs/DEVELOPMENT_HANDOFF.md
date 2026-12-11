# 开发交接

## 入口与边界

| 入口或文件 | 作用 |
| --- | --- |
| `/` → `webui/workbench.html` | 正式统一工作台，调用同源本地 HTTP 接口。运行时不加载示例游戏。 |
| `/legacy` → `webui/index.html` | 旧版兼容界面；保留配置包、候选来源、备份/撤销、导出、队列和原工具入口。 |
| `webui/workbench-src/`、`webui/workbench.live.js` | 工作台共享前端源码和正式接口适配器。修改后运行 `node scripts/build-workbench.cjs`，不直接手改生成页。 |
| `agent.py`、`steam_client.py`、`steam_manifest_cli.py` | 本地 HTTP 接口、客户端和清单任务。 |
| `library_packages.py`、`community_sources.py` | Lua/ZIP 预检、应用、备份、撤销、导出，以及社区候选。 |
| `app_web.py`、`SteamUnlock.spec` | 正式 WebView2 窗口与 PyInstaller 打包。 |
| `preview-shell/` | 独立离线 WinForms/WebView2 壳。高 DPI、无白色标题栏、工作区定位由此实现，不共用正式窗口。 |
| `scripts/package-source.cjs` | 直接读取源码文件打包，不依赖 Git。 |

离线模式只改变示例状态。不要用示例 DLC / 创意工坊封面、订阅时间或文件夹冒充正式数据；未完成的工作见 [待办](../待办.md)。

## 当前接口

- 库和搜索：`GET /api/list`、`GET /api/search?q=…`。确认入库或更新后提交 `POST /api/unlock`，通过 `GET /api/job?id=…` 查询状态。新版尚未接入独立只读版本比对与社区回退。
- 环境：`GET /api/health`、`POST /api/steam-dir`、`POST /api/key`、`POST /api/install-kernel`。`GET /api/diagnose` 供旧版检查。
- Lua：`GET /api/lua-read?appid=…`、`POST /api/lua-write`。新版提交 `expected` 原文本以防覆盖已变化的 Lua；保存前备份。模式切换只修改现有 `setManifestid` 的启用状态。
- 客户端：`POST /api/client-downgrade` 启动固定版本回退任务并在成功覆盖后禁止自动更新；冻结失败可报告部分成功。不能用该接口代替净化。旧版另有 `/api/client-restore` 和 `/api/client-rollback`。
- 社区：`GET /api/community/sources`、`POST /api/community/search` 返回候选令牌；`POST /api/package/community` 接受 `{candidate}`，按服务器记下的提交下载后预检。旧的 `{appid}` 不再适用。
- 配置包：`POST /api/package/preview` 接受 `{data, filename, appid?}`（`data` 为 Base64）；`POST /api/package/apply` 接受 `{token, replace}`。撤销和导出分别走 `/api/package/undo`、`/api/package/export`。候选和预检令牌在内存中，15 分钟有效。备份在 `backup/game-config/`，撤销会校验后续变更。
- 工坊自动修补：`GET/POST /api/workshop-watch` 属于现有后端；旧界面保留相应入口。它与列出工坊订阅的管理器不是一个功能。

Lua / ZIP 预检只接受配置声明，不执行脚本；限制为 8 MB 压缩包、16 MB 展开、1000 项、单 Lua 1 MB。包内清单和命中候选都不能保证游戏可用。真实 Steam 读写仅在正式流程中发生。

## 回归与交付

使用 [Windows 编译](BUILD_WINDOWS.md) 中的源码测试。正式工作台静态资源、HTTP 契约、浏览器接口夹具和离线预览壳是不同验收层级。新增正式资源时检查 `SteamUnlock.spec` 和 `scripts/check_build.py`，新增需要分发的源码时检查 `scripts/package-source.cjs`。源码包含校验清单，不含运行数据或产物。
