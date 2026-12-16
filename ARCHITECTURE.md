# Steam Unlock — 结构 / 契约 / 验证说明

> **当前入口（2026-12-11）**：`agent.py` 默认服务 `webui/workbench.html`；本篇关于 `webui/legacy/index.html` 的页面、旧入口及验收记录是兼容旧版的历史说明。新工作台的源码位置、离线体验壳与接口以 [开发交接](docs/DEVELOPMENT_HANDOFF.md) 为准，未完成项见 [待办](待办.md)。

> 2026-12-10 交付补充：最新功能与接口以 UPDATES.md 和 docs/DEVELOPMENT_HANDOFF.md 为准；Windows 构建以 docs/BUILD_WINDOWS.md 为准。旧章节中的单一社区入口、仓库覆盖判断与打包命令属于历史记录。本次候选查询使用 community_sources.py，Spec 明确收集正式 webui，build.bat 使用独立环境与固定构建依赖。本轮未构建 Windows EXE。

> **2026-12-11 补充**：净化与归属记录在 `agent.py`——`backup/unlock-ownership.json`、`GET /api/cleanup-plan`、`POST /api/client-cleanup`；只读比对 `GET /api/snapshot-check`；真实数据 `GET /api/dlc`、`GET /api/workshop`、`GET /api/workshop-cover/<id>.jpg`、`POST /api/workshop-open`。正式 EXE 已构建，实机验证范围见 [更新记录](UPDATES.md)。

> **2026-12-11 补充（工作台）**：配色与主题在 `webui/workbench-src/` 的 `shelf.tokens.css`（紫色主色）、`desktop.model.js`（默认 `system`）、`unified.src.html`（首屏取系统主题）；窗口底色由 `app_web.py` 按系统主题取。修改器界面在 `webui/workbench.live.js`，接口是 `GET /api/trainer-search`、`GET /api/trainer-detail`、`GET /api/trainer-list`、`POST /api/trainer-get`、`POST /api/trainer-remove`、`POST /api/trainer-open`，抓取实现为 `trainer_manager.py`（只放行 flingtrainer.com 的 https 地址）；搜索只查本地索引（`post-sitemap.xml` 落盘到状态目录的 `trainer-index.json`，路径由 `agent.py` 调 `trainer_manager.configure()` 指定），索引不可用才退回站内搜索页。创意工坊修补入口读 `GET /api/workshop-watch`，开关用 `POST /api/workshop-watch`。正式页面由 `node scripts/build-workbench.cjs` 生成，不要手改 `webui/workbench.html`。

> **2026-12-12 补充（DLC 只需授权）**：实测 appid 1468810（鬼谷八荒，本体已购买）——只写 `addappid(<dlc>)` 就能让游戏认 DLC，**不需要枚举 depot、不需要清单、不联网**。反证：注释掉这几行并重启 Steam，DLC 立即失效；恢复后重新生效。因此 `POST /api/dlc-apply` 刻意绕开 `fetch_depots`。原因：DLC 内容本来就在已拥有的本体 depot 里，缺的只是授权标记；而 `api.steamcmd.net` 对 1468810 返回 `_missing_token`，走完整入库会在第一步就失败（`community_sources.py` 的 CaiGames 源转发同一份数据，同样失败）。前提是**本体已经拥有**；纯未拥有游戏的 DLC 仍需 depot + 清单，不要误用这条路径。

写给后续接手的人或 AI：改之前先读这里，改完按 §9 自检。
所有路径都相对当前仓库根目录。

> **2026-12-15 审查与入口**：正式入口 `webui/workbench.html`（工作台），兼容入口 `/legacy` 服务 `webui/legacy/index.html`（旧版）。**§4 至 §9 中关于 `webui/index.html`、`app.js`、`workspace.js` 的路由、元素 id 与验收记录属于 `/legacy` 旧版契约**；正式版接口（含 `installed`、`dlc`、`dlc-apply`、`workshop`、`workshop-open` 与客户端回退）以 [开发交接](docs/DEVELOPMENT_HANDOFF.md) 为准。并发规则：所有会改写 Steam 目录的操作共用 `CONFIG_LOCK`（`library_packages.LOCK`，可重入）；`configuration_busy()` 是外部（含测试）表达「忙」的唯一判定入口。来源校验：`_origin_ok()` 只放行回环同源、`https://store.steampowered.com` 与本仓库扩展的固定 ID（`EXTENSION_IDS`，由 `extension/manifest.json` 的 `key` 派生，其它扩展一律 403）。2026-12-15 审查修复与目录精简计划见 [审查修复计划](docs/PLAN-2026-12-15-review-fixes.md)。

## 当前交互与离线预览

导航为添加游戏 / 游戏库 / 工具 / 设置；按用户要求删除书签 `bm` 和 Hero，日志原有 id 保留但移至工具页。
桌面使用侧栏，窄窗口使用横向导航。首页提供搜索、三步引导、任务结果和最近操作；游戏库有卡片 / 列表视图和详情抽屉。
侧边栏可收起：底部 `btnNavToggle` 在 212px 与 64px 图标栏之间切换，收起后只留图标，悬停或聚焦用 `data-tip` 提示，当前页仍高亮。窗口小于 900px 自动收起（用户手动选过就按手动结果），小于 761px 导航变横向，不存在收起状态。状态存 `steam-unlock.preferences.v1` 的 `nav`（`true` / `false` / 缺省＝跟随宽度）。
质感只靠 CSS：背景两处柔和渐变、侧栏纵向渐变、卡片顶部内高光（`--wash-1` / `--wash-2` / `--shadow-card`）。不做亚克力：不调 DWM `SetWindowCompositionAttribute`、窗口不透明、没有开关，`app_web.py` 不动。

`webui/legacy/workspace.js` 负责工具页分类、导入与修复、游戏库选择 / 导出、串行准备队列、环境诊断、日志筛选和物理交互。它由 `app.js` 的 `initWorkspace()` 初始化；业务文件操作都在 `library_packages.py`。固定版本没有新增界面。

配置包接口：`POST /api/package/preview {data(base64), filename, appid?}` → 15 分钟有效 token、每个游戏的替换 / 新增 / 清单差异与缺失情况；`POST /api/package/community {appid}` 从固定的 GitHub codeload 分支下载并返回同样的预检结果；`POST /api/package/apply {token, replace}` 写入前核对快照、备份、原子替换并返回 `undo` 标识；`POST /api/package/undo {undo}` 保护后续文件修改并还原；`POST /api/package/export {appids}` 返回 ZIP 文件名和 base64。`GET /api/diagnose` 返回检测与处理建议。单文件最大 8 MB、展开最大 16 MB、1000 条目；ZIP 路径检查、重复冲突检查，Lua 仅接受声明式配置语句，不在服务中执行。

备份放在 `BASE_DIR/backup/game-config/<时间戳-随机标识>/`，索引同时记录旧文件和新建文件及导入后哈希，服务重启后仍可按标识撤销。前端按钮保留最近一次导入标识，刷新页面后按钮重置，磁盘备份仍保留。导入与引擎准备共享 RLock；正在准备时导入 / 撤销返回 409。单独 Lua 导入保留原有清单缓存，缺失会提示；导入不会保证游戏已经修复。
`steam-unlock.preferences.v1` 仅存储主题、视图、减少动效和侧边栏收起状态。正式界面的 `steam-unlock.recent.v1` 保存最近 6 次处理的名称、App ID、时间、结果和提示，不保存 Key；预览不持久化操作记录。
确认窗口和详情抽屉对背景使用 `inert`，限制焦点并在关闭后恢复。支持 Ctrl + K 搜索、Alt + 1–4 切页、方向键选择导航、Esc 关闭弹层。
游戏卡任意位置可右键：查看详情 / 获取清单 / 打开所在文件夹 / 编辑 Lua / 移除，Esc 关闭。Lua 编辑器带行号、切换版本模式（注释或还原全部 `setManifestid`）和括号配平校验；保存前给每个副本写 `.bak-<时间戳>`，保存后提示「重启 Steam 后生效」，可立即重启或稍后。
`GET /api/search?q=` 返回 `{results: [{appid, name, cover}]}`，支持名称、链接、App ID。
任务终态为 `done` / `partial` / `error`：无清单或无配置为失败，部分下载或缺少密钥为部分成功。
`inspect` 新增 `attention` / `status_note`，界面不再用清单缓存数量判断待补全，缓存仅统计 lua 中对应的 gid。
“需要关注”依据本次进程中的最近任务结果及配置读取异常；历史任务尚未持久化。

`node scripts/build-preview.cjs` 生成可直接双击的 `preview.html`。它内嵌正式 HTML/CSS/JS，额外加载 `preview.js` / `preview-packages.js` 模拟接口；CSP 禁止联网，不读写 Steam 或 Key。
预览文件是生成产物，不直接编辑。

本轮检查：`python _check/test_review.py`、`python _check/test_packages.py`、`python _check/api_smoke.py`、`node _check/preview_smoke.cjs`。
后者在独立无头 Edge 中验证搜索、结果反馈、重试、筛选、设置和小窗口，并保存 `_check/review-*.png`。
当前浏览器检查还覆盖深浅主题、视图持久化、详情、键盘焦点、重复提交、任务期间切换搜索、服务错误、修改器下载、侧边栏收起与多尺寸布局。测试只使用离线内存接口，不访问真实 Steam。
`SM_STATE_DIR` 可指定独立状态目录，测试使用临时目录，避免影响真实用户状态。

---

> **2026-12-17 内核对齐 1.5.8 / 无 Key 路径的改动与审核手册：见 `docs/ARCH-REVIEW-2026-12-17.md`（依赖矩阵、五条业务流、不变量、审核清单、已知风险都在那）。**

## 0. 一句话架构

本地 HTTP 服务（`agent.py`，只监听 `127.0.0.1`）+ 原生窗口外壳（`app_web.py`，pywebview/WebView2）+ 纯静态前端（`webui/`）。
**业务全在后端**，前端只取数、渲染、交互；前端不含任何 Steam 逻辑。

## 1. 给 AI 的操作守则

1. 改后端能力：`agent.py` 加函数 → `Handler.do_GET/do_POST` 加路由 → `_check/api_smoke.py` 加检查 → `webui/legacy/app.js` 用 `api()` 调。
2. 改界面：只动 `webui/legacy/index.html` + `webui/legacy/app.css`（必要时 `webui/legacy/app.js`）。**不要改 §5 里列的元素 id**，测试脚本和逻辑都靠它们。
3. 改窗口行为（尺寸 / DPI / 图标 / 回退链）：`app_web.py`。
4. 改客户端目标版本：换 `payload/steam_client_win64_2026_11.manifest`（`version` + 包列表）后重跑 `build.bat`。
5. 改内核文件：`payload/*.dll`（`build.bat` 会重新生成 `payload.zip`）。
6. 任何 `.bat` 必须 **CRLF** 换行（见 §8 坑 #1）。
7. 绝不要 `taskkill` 用户正在运行的 Steam；也不要让测试指向真实 Steam 目录（用 §9 的沙箱环境变量）。

## 2. 目录地图

| 路径 | 职责 | 状态 |
|---|---|---|
| `agent.py` | 入口 + HTTP 服务 + 全部业务胶水：探测 Steam 目录、装内核、job 队列、已入库列表、封面/名称缓存、客户端版本回退、修改器 job / 已下载列表 / 打开 / 删除、静态文件服务、来源校验 | 在用 |
| `app_web.py` | 窗口外壳：DPI 感知、按工作区裁剪并居中、设图标；pywebview → Edge `--app` → 默认浏览器 三级回退 | 在用 |
| `webui/workbench.html` | 正式工作台（自包含，`node scripts/build-workbench.cjs` 生成，不要手改） | 在用 |
| `webui/workbench-src/` `webui/workbench.live.js` | 工作台源码与正式接口适配器 | 在用 |
| `webui/legacy/index.html` | 旧版页面骨架（`/legacy` 入口；主页 / 已入库 / 工具含日志 / 设置 / 弹层 / toast） | 兼容 |
| `webui/legacy/app.css` | 旧版深浅主题、布局、卡片、表格行、工具面板、轻微物理交互 | 兼容 |
| `webui/legacy/app.js` | 旧版前端逻辑：取数、渲染、轮询、日志、弹层、深链 | 兼容 |
| `webui/legacy/icons.js` `webui/legacy/workspace.js` `webui/legacy/preview*.js` | 旧版图标表 / 工具页逻辑 / 离线预览适配器 | 兼容 |
| `steam_manifest_cli.py` | 引擎（`agent.py` 里 `import ... as engine`）：lua 生成、清单下载（`dl_one`：有 Key 走 ManifestHub，无 Key/失败回退 `provider_code` 取码 + Steam CDN，见 `keyless_manifest`）、公开密钥库、`state.json`、CLI（`--update-all` / `--lock` / `--unlock`） | 在用 |
| `steam_client.py` | Steam 客户端整包拉取 / 校验 / 覆盖 / 备份 / 回滚（官方 CDN） | 在用 |
| `workshop_watch.py` | 工坊 / 更新清单自动修补线程：扫 `content_log` 的 `Failed to get manifest request code`，把 depot+gid 补进 depotcache（`agent.main()` 启动时自动开）；**无 Key 也可工作**（`dl_one` 回退 provider+CDN） | 在用 |
| `trainer_manager.py` | 修改器检索/下载：抓 FLiNG 官网公开页（搜索 → 详情 → 直链 → 落盘）。`fetch(url, outdir, pick=0, progress=None)` 流式下载（256 KB 一块），`progress(done, total)` 用于前端进度条；zip 自动解压。**自建实现，不含 GPL 代码** | 在用 |
| `payload/` | 内核 **OpenSteamTool 1.5.8**（`OpenSteamTool.dll` `dwmapi.dll` `xinput1_4.dll`）+ `steam.cfg` + 目标客户端 manifest（`steam_client_win64_2026_11.manifest`，version 1794536281） | 在用 |
| `extension/` | 浏览器扩展；`extension/icons/icon.ico` 同时是窗口图标来源 | 在用 |
| `build.bat` `SteamUnlock.spec` `SteamUnlock.manifest` | 打包（PyInstaller onefile、UAC admin、DPI manifest） | 在用 |
| `start.bat` `update_all.bat` `download_manifest.bat` | 启动 / 一键更新 / 清单下载脚本 | 在用 |
| `tools/` | 命令行辅助：`archive_game.py`（留存 lua+清单）、`fill_dlc.py`（补全 DLC）、`watch_manifest.py`（旧清单监听） | 在用 |
| `_check/` | 验证脚本与夹具（见 §9） | 在用 |
| `_check/archive/` | Qt 时代历史脚本（`ui_*.py` `diag_*.py` `bench*.py` 等），仅供看历史做法 | 归档 |
| `dist/` `build/` | 打包产物与中间文件 | 产物 |
| `backup/` | 客户端回退时生成的备份（`BASE_DIR/backup/<时间戳>/`） | 产物 |

## 3. 启动与数据流

```
agent.main()
  ├─ apply_saved_steam_dir()        # SM_STEAM_DIR → config.json → state.json → 自动探测
  ├─ engine.configure_paths(...)     # 重算 depotcache / lua / stplug-in 路径
  ├─ workshop_watch.start()          # 工坊/更新清单自动修补线程（失败不影响启动）
  ├─ ThreadingHTTPServer(127.0.0.1:PORT)
  └─ app_web.run(srv)               # SU_NO_GUI=1 时跳过，只跑服务
```

- 前端所有请求都是**同源** `http://127.0.0.1:<PORT>/...`。
- 耗时操作走 job 队列：`POST` 立刻返回 `{"job": "<id>"}`，前端轮询 `GET /api/job?id=<id>` 直到 `state` 变成 `done` / `error`。
- 前端 JS 异常通过 `POST /api/client-log` 回传，写进 `BASE_DIR/webui.log`（打包后没有控制台，只能靠它）。

## 4. HTTP 接口契约

> 以下为 `/legacy` 旧版契约（`webui/legacy/index.html` + `app.js` + `workspace.js`）。正式工作台的完整接口以 [开发交接](docs/DEVELOPMENT_HANDOFF.md) 为准；两者共用 `agent.py` 的同一套路由。

### GET

| 路由 | 返回 |
|---|---|
| `/` `/index.html` `/go` `/workbench` | `webui/workbench.html` |
| `/legacy` | `webui/legacy/index.html` |
| `/webui/<rel>` | 静态文件；后缀白名单 `.html .css .js .svg .png .jpg .ico`；含 `..` 一律 404；子目录（如 `legacy/`）可用 |
| `/api/cover/<appid>.jpg` | `STATE_DIR/covers/<appid>.jpg`；appid 必须纯数字，否则 404 |
| `/api/health` | 见下方 health 结构 |
| `/api/inspect?appid=` | 单个 appid 的本地状态（`inspect()`） |
| `/api/list` | 已入库数组（`list_rows()`，按 lua mtime 倒序） |
| `/api/meta?appids=a,b,c` | `{appid: {name, cover}}`，单次最多 12 个，缺名称/封面时才联网 |
| `/api/job?id=` | `{id, appid, kind, state, log[], summary, error, progress, total}`；不存在 404。`kind` = `unlock` \| `client` \| `trainer`；`trainer` 任务里 `progress.done` / `total` 是字节数，`summary` 是 `trainer_manager.fetch()` 的返回值 |
| `/api/workshop-watch` | 清单修补线程状态：`{enabled, running, fixed, failed, scans, since_h, events[]}`；`events` 每项 `{t, kind: fixed\|failed\|error, msg, app?, depot?, gid?, kb?, attempt?, why?}` |
| `/api/trainer-search?q=&appid=` | 搜修改器：`{query, appid, tried[], results: [{title, url}]}`。缺 `q` 与 `appid` 返回 400，抓取失败 502。**站点只有英文标题**：`q` 为中文且给 `appid` 时，自动用商店 `l=english` 的英文名再搜一次（`tried` 会列出实际用过的关键词，英文名缓存在 `state.names_en`） |
| `/api/trainer-detail?url=` | 解析详情页：`{title, version, downloads: [{name, url, kind}]}`，`kind` = `exe\|zip\|archive`。**只接受 `https://flingtrainer.com/...`**，其它 400。冷启动约 5–8 秒（并发解析 10 条下载链），同页 10 分钟内命中内存缓存（<100 ms） |
| `/api/trainer-list` | 已下载修改器数组（`trainer_rows()`，按目录 mtime 倒序），每行 `{name, path, size, files, mtime}`；`name` 是 `BASE_DIR/trainers/` 下的一级目录名，`files` 是目录内文件数 |
| `/api/lua-read?appid=` | Lua 编辑器读取：`{appid, path, text, mode, files: [{path, mtime}]}`（`config/lua` 的副本排在前）。appid 不是 `\d{1,12}`、没有 lua、超过 1 MB 或不是 UTF-8 → 400 |

`/api/health`：

```jsonc
{
  "ok": true, "port": 8737,
  "steam_dir": "...", "steam_ok": true,
  "lua_dir": "...", "cache_dir": "...",
  "admin": false, "steam_running": false,
  "kernel": { "steam_dir": "...", "steam_ok": true, "cfg": true, "ready": true,
              "files": [{ "name": "OpenSteamTool.dll", "present": true,
                          "same": true, "size": 123, "payload_missing": false }] },
  "key":    { "has_key": true, "masked": "abcdef0123…9f0a", "age_h": 3.2,
              "valid": true, "msg": "有效" },
  "client": { "target": { "version": "1779486452", "built": "2026-05-22",
                          "packages": [...], "total_bytes": 354245203 },
              "current": "17xxxxxxxxx", "current_built": "2026-xx-xx",
              "backup": "<最近一次备份目录或空>" }
}
```

`/api/list` 每行（`inspect()` + `cover`）：

```jsonc
{ "appid": "1942280", "lua": true, "lua_path": "...",
  "depots": 4, "manifests": 3,
  "acf": { "stateflags": 4, "size": 123456 } | null,
  "installed": true, "name": "...", "buildid": "...", "mtime": 1730000000.0,
  "cover": "/api/cover/1942280.jpg" }   // 没缓存封面时为 ""
```

### POST

所有 POST 先过 `Handler._origin_ok()`，不通过返回 `403 {"error": "来源不被允许"}`。

| 路由 | 请求体 | 返回 |
|---|---|---|
| `/api/install-kernel` | `{write_cfg: bool, close_steam: bool}` | `{ok, steps[], kernel}`。写 `steam.cfg` 前先查 `kernel_support()`：当前客户端不在内核支持表里就不冻结，并在 `steps` 里给出最新受支持稳定版 |
| `/api/steam-dir` | `{steam_dir}` | `{ok, msg, steam_dir}` |
| `/api/key` | `{apikey}`（76 位 hex，会联网校验） | `{ok, msg}` |
| `/api/unlock` | `{target \| appid, apikey?}` | `{job, appid}`；参数错 400。**没 Key 也放行**：`run_job` 检测到无可用 Key 时走 `lua_only`，只写 lua（depot+gid+密钥），不下载清单，由内核 OpenSteamTool 1.5.x 在 Steam 安装时向 20770407 取 manifest code |
| `/api/remove` | `{appid}` | `{ok, steps[]}`（只删 lua，清单保留） |
| `/api/client-restore` | `{}` | `{job}`（`kind: "client"`，`progress.done` / `total`） |
| `/api/client-rollback` | `{}` | `{ok, steps[]}` |
| `/api/client-log` | `{level, message}` | `{ok: true}` |
| `/api/workshop-watch` | `{enabled: bool}` | 同 GET 的状态结构（用于开关监听，不重启线程） |
| `/api/trainer-get` | `{url, pick?: 0}` | `{job}`（`kind: "trainer"`，`progress.done` / `total` 为字节数，`log[]` 含大小与落盘位置，`summary` = `fetch()` 返回值）；`url` 同样只接受 flingtrainer.com，其它 400。落盘目录固定 `BASE_DIR/trainers/<文件名去后缀>/`，zip 自动解压。**不要同步等待**，前端按 job 轮询 |
| `/api/trainer-remove` | `{name}` | `{ok, steps[]}`；`name` 必须是 `BASE_DIR/trainers/` 下的一级目录名（含 `..`、分隔符或不存在 → `ok: false`） |
| `/api/trainer-open` | `{name}` | `{ok, msg}`；同上路径限制，用 `os.startfile` 打开目录 |
| `/api/lua-write` | `{appid, text}` | `{ok, changed, files: [{path, backup}], message}`。内容为空、括号/字符串/多行注释没闭合、缺主 `addappid(<appid>)`、超过 1 MB → 400；准备任务在跑 → 409。每个副本先写 `<path>.bak-%Y%m%d-%H%M%S` 再原子覆盖，保留原换行与 BOM；内容没变不写盘（`changed: false`） |
| `/api/dlc-apply` | `{appid, dlc: [id], mode?: "add"\|"remove"}` | `{ok, changed, appid, mode, added[], removed[], files[], message}`；lua 不存在时按需创建。只增删 `addappid(<dlc>)` 行，**不查 depot、不下载清单、不联网**；`remove` 是把行注释掉而不是删除。非法 appid、空列表、超 200 个 → 400；准备任务在跑 → 409 |
| `/api/kernel-support` | 无（`?force=1` 跳过 6 小时缓存） | `{current: {version, client, ui}, supported, matched, count, latest_stable, latest, checked}`。读 `huanyuejue/steam-monitor` 的 README 表格（gh-proxy 优先，再 GitHub raw），按当前 `steamclient64.dll` 的 sha256 匹配 |
| `/api/installed` | 无 | Steam **已安装**的游戏：`{steam_dir, items: [{appid, name, size, updated, has_lua, installed}], total, message}`。读 `steamapps/appmanifest_*.acf`，**与「已入库」（只看 lua）完全独立**；`steamapps` 读不到 → 502。用于「已购买但没入库」的游戏补 DLC 授权 |
| `POST /api/import` | 原始字节（`?name=` 带文件名） | 外部包导入：`{ok, source: "zip"\|"lua", lua: [{appid, path, backup, changed}], manifests: [{name, path, backup, changed, size}], skipped[], message}`。按内容识别，不看扩展名：zip 里取 `<appid>.lua` 与 `<depot>_<gid>.manifest`（带目录前缀也只取文件名），单个 `.lua` 直接写。lua 必须含 `addappid(<同名 appid>)` 且括号闭合，否则列入 `skipped`；超 64 MB→413，认不出→400，准备任务在跑→409。旧文件先备份 `.bak-<时间戳>`，并记进归属表 |
| `/api/lua-open` | `{appid}` | `{ok, msg}`；`os.startfile` 打开 lua 所在目录，没有 lua → `ok: false`。准备任务在跑 → 409 |
| `/api/steam-restart` | `{}` | `{ok, steps[]}`；结束 Steam 再启动 `steam.exe`。不受 `configuration_busy()` 限制 |

`_origin_ok()` 规则（**改这里要格外小心，见 §8 坑 #2**）：
无 `Origin` → 放行；`chrome-extension://` / `moz-extension://` / `https://store.steampowered.com` → 放行；
其余必须 `Host` 是回环（`127.0.0.1` / `localhost` / `[::1]`）**且** `Origin` 与 `http(s)://<Host>` 完全一致。

## 5. 前端契约

`webui/legacy/app.js` 用 `const $ = id => document.getElementById(id)` 取元素，以下 id 不要随意改名：

- 顶栏：`logo` `nav`（`[data-page="home"|"lib"|"dl"|"settings"]`，按钮带 `data-tip` 与 `aria-label`，文字包在 `.nav-text` 里）`btnNavToggle` `svcDot` `svcText` `btnRefresh` `btnQuickSearch` `btnHelp` `btnTheme`
- 添加游戏：`appInput` `btnGo` `bJob` `addProgress` `result` `resultIco` `resultText`
- 内核：`cardKernel` `bKernel` `vDir` `dirRow` `dirInput` `btnDir` `dAdmin` `bAdmin` `dSteam` `bSteam` `fileList` `btnKernel` `btnKernelText` `tgCfg` `tgKill`
- API Key：`cardKey` `bKey` `vKey` `vKeyTime` `keyInput` `btnKey` `keyLink`；书签 `bm` 按用户要求删除。
- 客户端：`cardClient` `vClient` `btnClient` `btnClientText` `btnRollback` `clientProgress`
- 已入库：`page-lib` `libSummary` `btnReload` `btnReadFile` `segFilter`（`data-filter`: all/installed/missing/todo，数量写在按钮文字里）`searchInput` `segSort`（`data-sort`: recent/name/size）`libList` `libEmpty` `libEmptyText`；统计卡 `stAll` / `stInstalled` / `stTodo` 已删除。
- 配置包入口（工具页）：`packageFile` `btnChoosePackage` `packageStatus` `packagePreview` `packageTarget` `packageReplace` `packageReplaceRow` `btnApplyPackage` `btnUndoPackage` `btnCommunityPackage` `btnDemoPackage` `btnClearTarget`；原来的 `packageDrop` 拖拽卡已删除，`btnReadFile`（游戏库页）与 `btnChoosePackage`（工具页）都只是 `packageFile.click()`。把 Lua / ZIP 直接拖到 `#libList` 的某张卡片上会高亮 `.row.is-drop` 并以 `row.dataset.appid` 作为目标进入配置包预检。
- 下载：`page-dl` `cardTrainer` `bTrainer` `trInput` `btnTrSearch` `trProgress` `trResults` `trFiles` `trEmpty` `trEmptyText` `cardTrDone` `trDoneSum` `trDone` `trDoneEmpty` `cardWatch` `bWatch` `tgWatch` `wFixed` `wFailed` `wScans` `wEvents`
- 日志：`logdock` `logCount` `btnAuto` `btnCopy` `btnClear` `btnExpand` `logScroll`
- 弹层 / 提示：`modal` `modalIco` `modalTitle` `modalText` `modalInfo` `modalCancel` `modalOk` `toasts`
- 右键菜单 / Lua 编辑器（都在 `#app` 之外）：`ctxMenu`（按钮带 `data-ctx="detail|update|open|lua|remove"`）`luaEditor` `luaTitle` `luaPath` `btnCloseLua` `btnLuaMode` `luaModeHint` `luaGutter` `luaText` `luaHint` `btnLuaCancel` `btnLuaSave`

其它约定：

- 游戏卡右键菜单：`#libList` 上的 `contextmenu` 在卡片任意位置弹出 `#ctxMenu`（查看详情 / 获取清单 / 打开所在文件夹 / 编辑 Lua / 移除），打开时焦点落在第一项；Esc、点击别处、窗口失焦、`#main` 滚动都会关闭。
- Lua 编辑器：打开时 `#app` 置 `inert`，`luaGutter` 的行号跟随 `luaText` 同步；`btnLuaMode` 注释/还原全部 `setManifestid` 行并在 `luaModeHint` 说明当前模式；保存成功先关编辑器再弹「已保存，重启 Steam 后生效」（`立即重启 Steam` / `稍后`，`modalInfo` 列出 `.bak` 路径），点「稍后」不会碰 Steam。
- 侧边栏收起：`applyNav()` 按 `state.navManual`（`null`＝跟随宽度）给 `#app` 加 / 去 `is-nav-collapsed`，同时改 `btnNavToggle` 的 `aria-expanded`、`aria-label` 和箭头图标；点击切换手动状态并 `savePrefs()`，窗口 `resize` 重新计算。样式只在 `@media (min-width: 761px)` 内生效，所以横向导航不受影响。
- 图标：`<span data-ico="name" data-size="15"></span>`，由 `hydrateIcons()` 填充。可用名（`icons.js`）：
  `arrowRight sun moon settings plus cpu key download refresh undo trash copy chevronDown chevronUp chevronLeft chevronRight list grid check checkCircle alert xCircle info search sort image folder external play x shield package bookmark clock terminal gamepad lock user`
- 任何插进 `innerHTML` 的文本必须过 `esc()`。
- 开关状态读 `aria-checked`（`tgCfg` / `tgKill` / `tgWatch`），安装内核时作为 `write_cfg` / `close_steam` 提交；`tgWatch` 提交给 `/api/workshop-watch`。
- 已入库行有 `data-act="trainer"` 按钮，点击后 `openTrainerFor()` 跳到下载页并把游戏名预填进 `trInput`。
- `switchPage()` 负责切换 `page-home` / `page-lib` / `page-dl` / `page-settings` 的 `hidden` 与 `nav` 的 `.is-active`（**别在别处只改 `hidden`**，否则导航高亮会不同步）；进入 `dl` 时自动 `loadTrainers()` + `refreshWorkshop()`。
- 页面由 `.main` 滚动；日志在工具页的普通卡片中，`setDock(true)` 导航到运行记录，错误日志不自动切页。
- 深链：`/go?appid=<id>` 预填并自动入库；`/?page=lib` 直接打开已入库页；`/?page=dl` 打开下载页，`/?page=dl&q=<关键词>` 打开并自动搜索。

## 6. 环境变量与路径

| 变量 | 作用 |
|---|---|
| `SU_PORT` | 服务端口，默认 `8737` |
| `SU_NO_GUI=1` | 只起服务，不开窗口（`api_smoke.py` / `web_shot.py` 用） |
| `SU_NO_WINDOW=1` | 不开 pywebview，用默认浏览器打开页面 |
| `SM_STEAM_DIR` | 覆盖 Steam 目录（测试指向 `_check/fakesteam`） |
| `SM_DEPOTCACHE_DIR` `SM_LUA_DIR` `SM_STPLUGIN_DIR` | 覆盖引擎的三个派生目录 |
| `USERPROFILE` | 决定 `engine.STATE_DIR`（`~/.workbuddy/steam-manifest-cli`）。**测试必须改**，否则会污染真实 state 与封面缓存 |

> `agent.py` 文件头 docstring 里写的 `SU_NO_BROWSER` 已失效，实际开关是 `SU_NO_GUI` / `SU_NO_WINDOW`。

源码 vs 冻结（`agent.py` 顶部）：

- `BUNDLE_DIR = sys._MEIPASS or HERE` —— 只读资源：`webui/`、`payload.zip`、`extension/icons/icon.ico`
- `BASE_DIR = exe 所在目录 or HERE` —— 可写：`config.json`、`webui.log`、`crash.log`、`backup/`
- `PAYLOAD`：源码模式是 `./payload`；冻结模式把 `payload.zip` 解到 `BUNDLE_DIR/_payload`
  （不能把散装 `dwmapi.dll` / `xinput1_4.dll` 直接交给 PyInstaller，同名系统 DLL 会被提到包根遮蔽真实系统 DLL）

## 7. 落盘文件

| 文件 | 内容 |
|---|---|
| `BASE_DIR/config.json` | `{steam_dir}` |
| `STATE_DIR/state.json` | `{apikey, key_saved_at, names: {appid: name}, steam_dir}` |
| `STATE_DIR/covers/<appid>.jpg` | 封面本地缓存（Steam 商店 `header_image`） |
| `STATE_DIR/client_pkgs/` | 客户端包下载缓存 |
| `BASE_DIR/backup/<时间戳>/` | 客户端覆盖前的备份（供「回滚上次」） |
| `BASE_DIR/trainers/<名>/` | 下载的修改器（`/api/trainer-get` 落盘），单 exe 或解压后的 zip；也是 `/api/trainer-list` / `/api/trainer-open` / `/api/trainer-remove` 的操作对象（只认一级目录） |
| `<Steam>/config/{lua,stplug-in}/<appid>.lua.bak-<%Y%m%d-%H%M%S>` | Lua 编辑器保存前的备份（`/api/lua-write` 每个副本各写一份，保存提示里会回显路径） |
| `BASE_DIR/webui.log` | 前端 JS 报错回传 |
| `BASE_DIR/crash.log` | 窗口启动失败时的 traceback |

## 8. 打包

`build.bat`（**必须 CRLF**）：

1. 没有 PyInstaller 就 `pip install --upgrade pyinstaller`
2. 重新生成 `payload.zip`（只含 `OpenSteamTool.dll` `dwmapi.dll` `xinput1_4.dll` `steam.cfg` `steam_client_win64_2026_11.manifest`）
3. `python -m PyInstaller --noconfirm --clean --onefile --windowed --name SteamUnlock --uac-admin --manifest SteamUnlock.manifest --icon extension\icons\icon.ico --add-data "payload.zip;." --add-data "extension\icons\icon.ico;extension\icons" --add-data "webui;webui" --hidden-import webview agent.py`

pywebview / pythonnet 自带 PyInstaller hook（`webview.__pyinstaller`、`pythonnet._pyinstaller`），`webview/lib`、`webview/js`、`Python.Runtime.dll` 会自动收集，不用手写 `datas`。
产物：`dist\SteamUnlock.exe`（约 51 MB，单文件，可直接分发）。

### 已知坑

1. **`.bat` 必须是 CRLF。** LF-only 时 cmd.exe 解析不了 `^` 续行和多行 `if (...)`，会报 `'ile' is not recognized` / `'n' is not recognized` / `'import' is not recognized` 之类的怪错，看起来像打包脚本坏了。改完 `.bat` 记得转 CRLF。
2. **WebView2 的同源 POST 会带 `Origin` 头。** 只放行扩展和商店域会让界面里**所有按钮**返回 403「来源不被允许」。必须允许「回环 Host + 同源」，同时把 Host 限死在回环以防 DNS 重绑定。
3. **pywebview 的 `width/height` 是逻辑像素，且不会自己避开任务栏。** 实际尺寸由 `app_web._decorate()` 用 `SetWindowPos` 按物理像素设置：`min(PREF*dpr, 工作区-MARGIN)`，下限 `MIN*dpr`，并居中。`min_size` 用 `_logical_min()`。
4. **pywebview 6.x 的 `create_window` 没有 `icon` 参数。** 图标靠 `LoadImageW` + `WM_SETICON`（`_set_icon`）。
5. **无头 Edge 截图里 CSS transition 不会走完**（`--virtual-time-budget`），颜色/状态圆点可能显示成灰色。这是截图假象，用 `--dump-dom` 核对 class 即可。
6. **WebView2 用 DirectComposition 绘制，`PrintWindow` 常返回全黑。** 要截真实窗口请用桌面 `BitBlt`（`frozen_window.screen_capture()`），必要时临时 `HWND_TOPMOST`，截完恢复 `HWND_NOTOPMOST`。
7. **输出被管道缓冲会看起来"卡住"。** 跑测试时重定向到文件或加 `-u`；`web_func.py` 因此把进度写进 `_check/_webfunc.log`。
8. **`--dump-dom` 输出是 UTF-8**，按字节读再 decode，别用默认 gbk。
9. **装内核 / 客户端回退要求 Steam 完全退出。** Steam 在跑时 `install_kernel` 会拒绝并返回步骤日志，这是正确行为，测试要接受这个结果而不是去杀进程。
10. **封面与名称缓存写在 `STATE_DIR`**（受 `USERPROFILE` 影响），测试不改 `USERPROFILE` 就会污染真实缓存。

## 9. 验证

沙箱环境（所有脚本都已内置，**不要**指向真实 Steam）：

```
SM_STEAM_DIR = _check/fakesteam
USERPROFILE  = _check/home
```

| 命令 | 覆盖 | 当前基线 |
|---|---|---|
| `python _check/api_smoke.py` | 进程内起服务（端口 8807）：静态资源、目录穿越、health/list/meta/inspect/job、来源矩阵、写操作拒绝、修改器搜索/详情/下载域名校验、已下载列表、打开/删除越界、工坊状态、下载任务走 job 队列（用假 `fetch` 验证 `progress`）、Lua 编辑（读取、括号/字符串/主 addappid/空内容拦截、准备期间 409、写入并生成 `.bak`、内容没变不写盘、打开不存在的文件夹；**不测** `/api/steam-restart` 和成功的 `/api/lua-open`，避免动用户的 Steam 和弹资源管理器） | `PASS 63~64 / FAIL 0`（「封面可取」只在列表首行已有封面缓存时才跑，所以总数会差 1） |
| `python _check/web_shot.py [tag]` | 无头 Edge 按 7 档尺寸/DPR + `?page=lib`（常规与 1920 宽各一张）+ `?page=dl`（常规与最小宽度各一张）截图，输出 `_check/w_<tag>_{default,min,narrow,auto,wide,dpr175,dpr200,lib,libwide,dl,dlmin}.png`，末尾 `ALL_OK`；单张超时 90s，最多重试一次 | 全部 OK，无横向滚动 |
| `python _check/web_func.py` | 真开 pywebview 窗口（端口 8805），`evaluate_js` 点遍主要动作；进度写 `_check/_webfunc.log`，240s 看门狗；跑完把夹具 lua 写回并删掉测试产生的 `.lua.bak-*` | `PASS 46 / FAIL 0` |
| `node scripts/build-preview.cjs && node _check/preview_smoke.cjs` | 离线预览（`preview.html`，CDP 驱动无头 Edge）：四个页面、搜索/入库/重试、配置包导入撤销、诊断、日志筛选、六档尺寸布局，以及右键菜单、Lua 编辑器和侧边栏收起 | `PASS 94 / FAIL 0` |
| `python _check/frozen_window.py [tag]` | 启动 `dist\SteamUnlock.exe`（端口 8810），核对窗口矩形在工作区内、图标已设、WebView2 进程在跑，BitBlt 截屏 | 窗口在工作区内、图标正常 |
| `python _check/test_client.py` | 客户端清单解析 / 真实 CDN 下载 / 覆盖 / 回滚（只写临时目录） | 全 PASS |

`web_shot.py` 的 7 档：default 1147×803 dpr1、min 520×460、narrow 700×560、auto 880×700（侧栏自动收起）、wide 1920×1032、dpr175、dpr200；另有 `lib` / `libwide`（1920 宽的库页面）/ `dl` / `dlmin` 四张页面截图。
`web_func.py` 覆盖：窗口位置/尺寸/图标/DPR、图标已注入、无横向滚动、降级按钮无需滚动可见、客户端确认弹层与取消、开关、内核安装（接受「Steam 正在运行」拒绝）、日志展开收起、无 Key 时「搜索 → 确认」入库给出提示、列表/封面/占位、统计卡与装饰卡已移除、封面收一档（≥3 列且 ≥160px）、筛选、按 App ID 搜索、右键菜单（标题与封面都能弹、Esc 关闭、查看详情开抽屉）、Lua 编辑器（行号、切换版本模式、Esc 关闭、保存生成 `.bak` 并提示重启、点「稍后」不重启 Steam）、移除、下载页可打开、已下载列表与后端一致、下载页无横向滚动、列表「修改器」入口跳到下载页并预填、侧边栏默认展开 / 收起成图标栏 / 刷新后仍在（跑完把 `nav` 偏好清回自动）、`/go?appid=` 深链、`webui.log` 无 JS 报错。

注意：

- 无头 Edge 的截图在这台机器上会偶发卡死（`web_shot.py` 单张超时后重试一次，`preview_smoke.cjs` 的 `shot()` 超时后跳过并打印 `SKIP screenshot …`）。截图只是留档，断言不依赖它；不要把超时当成界面回归。
- `Emulation.setDeviceMetricsOverride` 改宽度后**不保证给页面派发 `resize`**（布局和 `innerWidth` 会变，事件可能不来）。`preview_smoke.cjs` 里验证侧栏随宽度变化时，改完宽度会显式 `window.dispatchEvent(new Event('resize'))`；真实窗口不受影响。
- `web_func.py` 直接起服务、不走 `agent.main()`，所以**不会调用 `workshop_watch.start()`**，下载页的工坊徽标显示「未启动」是预期结果，不是 bug。
- 测试**不真实下载**第三方修改器（`api_smoke` 把 `trainer_manager.fetch` 换成假实现）；真实下载只在用户在界面上点「下载」时发生。

历史脚本（Qt 时代，仅供参考）：`ui_check.py` `ui_test.py` `ui_manage.py` `diag_*.py` `bench_*.py` `smoke_webview.py` `shot_client.py` `probe_size.py` `font_test.py`。
其中 `import app_gui` / `su_ui.*` 的那几个**已无法运行**（旧 Qt 界面 `su_ui/` 与 `app_gui.py` 已删除），保留只为看历史做法，不要当成验证手段。

### 改动后自检清单

1. `.bat` 是 CRLF；`build.bat` 能跑通（`dist\SteamUnlock.exe` 重新生成）。
2. `python _check/api_smoke.py` → `FAIL 0`。
3. `python _check/web_shot.py <tag>` → `ALL_OK`，7 档截图里没有横向滚动、没有内容被裁掉。
4. 动了交互就跑 `python _check/web_func.py` → `FAIL 0`。
5. 动了 `webui/` 或 `preview.js` 就重跑 `node scripts/build-preview.cjs && node _check/preview_smoke.cjs` → `FAIL 0`。
6. 动了打包或窗口外壳就重跑 `build.bat` + `python _check/frozen_window.py`。
7. 清掉测试产物：`dist/webui.log`、`_check/_edgeprof_*`、`_check/_webfunc.*`。
8. 没有动到真实 Steam 目录，也没有杀用户的 Steam。

## 10. 常见改动落点速查

| 想做的事 | 改哪 |
|---|---|
| 新增一个后端能力 | `agent.py`（函数 + 路由）→ `api_smoke.py` → `app.js`（`api()` 调用 + 渲染） |
| 调布局 / 主题 / 间距 | `webui/legacy/app.css`（`.grid2` ≥900px 两列；`.card-body` gap 14；`.col` 右列容器） |
| 加/改页面元素 | `webui/legacy/index.html`（保持 §5 的 id 契约）+ `webui/legacy/app.js` |
| 加图标 | `webui/legacy/icons.js` 里加一个 SVG 项，再用 `data-ico` 引用 |
| 改窗口尺寸 / 最小尺寸 / 边距 | `app_web.py` 的 `PREF_W/PREF_H`、`MIN_W/MIN_H`、`MARGIN` |
| 换客户端目标版本 | `payload/steam_client_win64_2026_11.manifest` → 重跑 `build.bat` |
| 换内核 DLL | `payload/*.dll` → 重跑 `build.bat` |
| 改 lua / 清单 / 密钥库逻辑 | `steam_manifest_cli.py`（注意 `agent.py` 通过 `engine.*` 调用） |
| 改内核取码上游 / 无 Key 清单下载 | `steam_manifest_cli.py` 的 `MANIFEST_CODE_PROVIDERS` `MANIFEST_CDN_HOSTS` `provider_code()` `keyless_manifest()`（内核 1.5.8 的取码在 DLL 内，`opensteamtool.toml` 的 `[manifest] url` 可改） |
| 改「冻结/支持检测」 | `agent.py` 的 `kernel_support()` `_install_kernel()`（写 `steam.cfg` 前判定） + `GET /api/kernel-support`；monitor 表在 `huanyuejue/steam-monitor` README |
| 改客户端下载 / 覆盖 / 回滚 | `steam_client.py` |
| 改修改器抓取 / 下载 / 落盘 | `trainer_manager.py`（`agent.py` 通过 `trainer_manager.*` 调用，job 逻辑在 `agent.py` 的 `start_trainer_get` / `_run_trainer`） |
| 改下载页（修改器卡片 / 已下载列表 / 工坊面板） | `webui/legacy/index.html` + `webui/legacy/app.css`（`.tlist` `.trow` `.tfiles` `.evt`）+ `webui/legacy/app.js`（`/* 修改器 / 下载 */` 与 `/* 工坊自动修补 */` 两段） |
| 改右键菜单 / Lua 编辑器 | `webui/legacy/index.html`（`#ctxMenu` `#luaEditor`）+ `webui/legacy/app.css`（`.ctx-menu` `.lua-*`）+ `webui/legacy/app.js`（`/* 游戏卡右键菜单 */` 与 `/* Lua 编辑器 */` 两段）+ `agent.py`（`lua_read` / `lua_write` / `open_lua_dir` / `restart_steam`）+ `webui/legacy/preview.js` |
| 改侧边栏收起 / 表面质感 | `webui/legacy/index.html`（`#btnNavToggle`、`.nav-text`、`data-tip`）+ `webui/legacy/app.css`（`@media (min-width: 761px)` 里的 `.is-nav-collapsed`、`.nav-toggle`、`--wash-1` / `--wash-2` / `--shadow-card`）+ `webui/legacy/app.js`（`applyNav()` / `state.navManual` / `savePrefs()`）；不要为此动 `app_web.py` |
