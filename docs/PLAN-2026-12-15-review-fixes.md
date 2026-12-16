# 2026-12-15 审查结论、修复计划与交接（已完成）

> 2026-12-15 晚已按本计划完成 §3.1–§3.4 与 §4 的目录精简第一轮（未提交）。
> 本文件保留为审查结论与记录的索引；当前仓库状态以下列为准。

## 0. 一句话状态

- 审查结论（§1）全部修复：并发互斥、`_origin_ok`、`search_games` 误判、文档矛盾。
- 并发修复收尾：`api_smoke.py` 的 `TimeoutError` 已查明并修掉——`_lock_held()` 原先调用
  `acquire()` 时没有 `blocking=False`，`start_client_restore` 自持 `CLIENT_OPERATION_LOCK`
  时会阻塞两次；现在先试 `acquire(blocking=False)`，Mock 场景读取 `locked()`，都不行时保守
  判为被占用。
- 目录精简第一轮已做（§4）：旧版前端 → `webui/legacy/`、辅助脚本 → `tools/`、
  Qt 历史脚本 → `_check/archive/`、删除根目录生成物、`SOURCE_*` 不再入库。
  **未做的**：Python 业务模块未移动（`app/` 方案评分收益低、牵动 Spec/测试/打包，暂缓）。
- 未做：浏览器回归（`browser-workbench.ps1`）、EXE 重建（`build.bat`）、`webui/workbench.html`
  无需重建（本轮未改工作台前端源码）。
- 验证：`_check/api_smoke.py` **82 项 / 0 FAIL**；`test_review` 11、`test_packages` 20、
  `test_sources` 15 全过；`check_build.py --source-only` PASS；`build-preview.cjs` 与
  `package-source.cjs` 可跑通。

剩余可选后续（未列入本轮）：
1. 浏览器回归 `pwsh -File _check/browser-workbench.ps1`；
2. `node scripts/build-workbench.cjs`（改了 `webui/workbench-src/` 才需要；本轮没改）；
3. 视需要再评估是否把 Python 业务模块移入 `app/`（会牵动 `SteamUnlock.spec` 的入口、
   `trainer_manager.py` 的 `__main__` 说明、`scripts/package-source.cjs` 清单与 `_check/*`
   的 `sys.path`，单独一轮做）。

## 0.1 原始计划（保留）

## 1. 审查结论（2026-12-15）

| # | 问题 | 位置 | 严重度 | 结论 |
|---|---|---|---|---|
| 1 | `dlc_apply` 锁外读-合并、锁内写；`import_package` 整段锁外；`remove_game` 直接删 lua；客户端/内核操作未纳入互斥 | `agent.py` | 高：可能静默覆盖 `process_appid` 刚写的 lua 行 | 修复中（§3.1） |
| 2 | `_origin_ok()` 放行任意 `chrome-extension://` / `moz-extension://` | `agent.py` 约 2113 行 | 中：本机任意扩展可调写接口 | 未开始（§3.2） |
| 3 | `search_games` 先用 `extract_appid` 兜底正则 `(\d{2,9})` 截数字，标题含数字的游戏被当成 appid | `agent.py` `search_games`、`steam_manifest_cli.py` `extract_appid` | 中：搜索结果错误 | 未开始（§3.3） |
| 4 | 文档矛盾：`ARCHITECTURE.md` 的 §4/§5 是 `/legacy` 旧版契约，与顶部“正式入口 workbench”和 `DEVELOPMENT_HANDOFF.md` 冲突；`agent.py` 头 docstring 写已失效的 `SU_NO_BROWSER` | `ARCHITECTURE.md`、`agent.py:1-22` | 维护风险 | 未开始（§3.4） |
| 5 | 目录散乱：根目录残留脚本/产物/历史文件，`webui/` 混放正式与旧版与预览，`_check/` 混放现行测试与 Qt 时代历史脚本 | 根目录、`webui/`、`_check/` | 维护风险 | 未开始（§4 方案） |
| 6 | 小问题：`merge_dlc_text` 已存在 DLC 再报 `added` 语义模糊；`workshop_watch._done/_tries/_next_at` 无界增长；`restart_steam` 与入库并行可能杀到刚启动的 Steam（文档已说明不受锁限制） | `agent.py`、`workshop_watch.py` | 低 | 暂不处理，记为已知边界 |

已核对的“不是 bug”：`/api/dlc-apply` 注释行不算已授权；`lua_write(expected)` 一致性校验；
配置包预览/应用/撤销的快照校验；`run_job` 的 `else`/`finally` 结构本身正确。`run_job` 现已把
“开始处理 appid”放进 `redirect_stdout` 内捕获（原来只靠 `job["log"]` 记录，异常时会丢）。

## 2. 已完成的改动（已落盘、未提交）

全部在 `agent.py`：

- 新增 `CONFIG_LOCK = library_packages.LOCK`（可重入），所有改写 Steam 目录的操作共用它。
- 新增 `_busy_reason()`：在 `JOBS_LOCK` 内判“准备”任务，非阻塞探测 `CLIENT_OPERATION_LOCK`
  （“客户端”）与 `INSTALL_LOCK`（“内核”）。`_lock_held()` 用 `acquire(blocking=False)`+`release()`，
  不用 `.locked()`，因为测试把锁替换成了 Mock。`configuration_busy()` 保留为**唯一对外判定入口**
  （`api_smoke.py` 用 `patch.object(agent, "configuration_busy", return_value=True)` 表达“忙”）。
- `lua_write`：整个读-校验-写放进 `CONFIG_LOCK`；`expected` 校验改用锁内已读 `old` 解码，不再二次读盘。
- `dlc_apply`：读-合并-写在 `CONFIG_LOCK` 内，调用 `lua_write(appid, new_text, expected=旧文本)`；
  新建 lua 的落盘与 `record_ownership` 也在锁内。
- `import_package`：解析在锁外，落盘阶段在 `CONFIG_LOCK` 内；`record_ownership` 在锁外。
- `remove_game`：在 `CONFIG_LOCK` 内、先 `configuration_busy()` 再删。
- `install_kernel`：外层 `CONFIG_LOCK` + `configuration_busy()`，原函数体改名 `_install_kernel`。
- `start_client_restore`：`JOBS` 登记前用 `_busy_reason() in ("准备","内核")` 拒绝；
  `rollback_client`、`apply_cleanup`（预检+写入在锁内）、`cleanup_plan`（用 `_busy_reason()`）一并纳入。
- 路由：`/api/dlc-apply`、`/api/lua-write`、`/api/lua-open` 在 `CONFIG_LOCK` 内检查+执行；
  `/api/import` 先读完 body，再在锁内检查+执行；`/api/package/apply|undo` 同；新增模块级
  `_package_route(p, b)` 收拢包路由实现，Handler 与测试共用。
- `new_job`：排队时在 `JOBS_LOCK` 内记一条“已排队等待”日志。

### 卡点：`api_smoke.py` 超时

改动顺序：上述改动后 `api_smoke.py` 一度 `PASS 78 / FAIL 0`。之后又做了
`_package_route` 抽取（把包路由 try/except 拆成两个分支）和 `_lock_held` 去掉 `TypeError` 分支，
再跑就 `TimeoutError: timed out`（脚本里 `urlopen(..., timeout=30)`），未打印失败项。
嫌疑：① 两个 `with CONFIG_LOCK:` 分支中某条路径在锁内调用 `configuration_busy()`
（正常不递归，但 `patch` 的 Mock 在锁内调 `configuration_busy` 无影响）；
② `_package_route` 里的 `/api/package/undo` / `apply` 嵌套了 `library_packages` 自己的 `LOCK`
（`with LOCK:`，与 `CONFIG_LOCK` 同一把可重入锁，应无死锁）；③ 更可能是测试服务线程卡在
某次 `library_packages.LOCK` 上：`/api/package/apply` 在 Handler 里拿 `CONFIG_LOCK`，
而 `library_packages.apply_package` 内又 `with LOCK:` —— 同线程可重入，不应卡。
先复跑并在失败时打印具体是哪一行请求超时（建议临时在 `call()` 里打印 method+path）。
**不要用删掉锁的方式绕过**；如果确认是测试脚本的时序问题，再改测试。

## 3. 明天按顺序做

### 3.1 收尾并发修复

- 复查 `git diff agent.py`，确认语义：判定与写入在同一 `CONFIG_LOCK` 内；`configuration_busy` 仍是
  唯一判定入口；没有在锁内做网络请求或长时间等待（`probe_key`/`process_appid` 在 `run_job` 内
  已有 `with CONFIG_LOCK:` 包住，网络下载在锁里是原有设计，若担心卡住其它写操作可把锁缩小到
  `sync_lua` 调用处，但需另评估）。
- 解决 `api_smoke.py` 超时，目标 `PASS 78 / FAIL 0`。
- 加两条并发回归测试（新写或临时脚本）：两个线程同时 `dlc_apply` 与模拟 `process_appid` 写同一
  lua，断言没有丢行；`remove_game` 在 `configuration_busy=True` 时拒绝。

### 3.2 收紧 `_origin_ok()`（安全）

- 目标：只放行自带扩展的 ID。扩展 `extension/manifest.json` 目前没有 `"key"` 字段，无法得到稳定
  ID；两步走：
  1. `extension/manifest.json` 加 `key`（Chrome 扩展非商店包用 `key` 固定 ID；需要生成 RSA key
     base64），得到固定 ID；
  2. `agent.py` 增加 `EXTENSION_IDS = ("<固定ID>",)`，`_origin_ok()` 对扩展只放行
     `chrome-extension://<id>`；同时可保留一个宽松开关（环境变量 `SU_ALLOW_ANY_EXTENSION=1`）供
     本地调试，但默认关闭。
- 兜底方案（若不想动扩展）：对写接口（POST）要求页面注入的 per-session token（启动时随机生成，
  由 `workbench.html` 的 boot 注入），扩展走 `X-SU-Token`；GET 保持现规则。这与现有测试兼容
  （测试无 Origin，直接放行）。
- 更新 `api_smoke.py`：把「扩展放行」改为断言未登记扩展 ID 被 403、登记 ID 放行、无 Origin 仍放行。
- 同步 `ARCHITECTURE.md` §4 `_origin_ok` 规则段。

### 3.3 修 `extract_appid` 搜索误伤

- 在 `agent.py` 的 `search_games()`：先判 `query.isdigit() and 1 <= len(query) <= 12` 才按纯
  appid 走；URL 形态只认含 `steampowered.com` / `steamcommunity.com` 的链接；否则一律走
  `storesearch` 名称搜索。`extract_appid()` 保留给 `submit_unlock` 用户显式输入（那里输入本就是
  链接或 ID）。
- 在 `steam_manifest_cli.py` 把兜底正则 `(\d{2,9})` 收紧为仅对 URL 生效，或在 `search_games`
  完全绕开它（推荐后者，改动最小）。
- 回归：`GET /api/search?q=Left 4 Dead 2` 应返回名称搜索结果而不是 appid 查询（用 mock 的
  `storesearch`）。`test_review.py` 的 `test_link_search_uses_resolved_id` 已覆盖链接路径。

### 3.4 更新文档，解决 §4/§5 矛盾

- `ARCHITECTURE.md`：
  - 顶部保留“当前入口 workbench”的说明；把 §4、§5、§6、§9 中**属于 `/legacy` 旧版**的内容块
    整体标注为「旧版 `/legacy` 契约（仅对 `webui/index.html` + `app.js` 生效）」；正式版接口以
    `docs/DEVELOPMENT_HANDOFF.md` 为准，并在 §4 开头加一句指路。
  - 在 §4 增加正式版本次变更的接口：`GET/POST /api/installed`、`/api/dlc`、`/api/dlc-apply`、
    `GET /api/workshop`、`POST /api/workshop-open`、`/api/dlc-apply` 的并发/404/409 语义。
  - 更新 §9 验证表基线（`api_smoke` 78 项等）与已过时的 `web_func.py` 说明。
- `agent.py` 顶部 docstring：`SU_NO_BROWSER` → `SU_NO_GUI` / `SU_NO_WINDOW`。
- `docs/DEVELOPMENT_HANDOFF.md`：在“当前接口”补并发规则（`CONFIG_LOCK` /
  `configuration_busy`）与 `_origin_ok` 规则。
- `README.md`：改动见 §5（已先写目录结构草图，待目录落实后同步）。
- `UPDATES.md`：修复全部完成后追加 2026-12-15 条目。
- `待办.md`：把本文件 §3/§4 作为当前待办引用或复制条目。

## 4. 目录精简方案（评审后实施；尽量少破坏打包/引用）

现状（根目录）：散落 `agent.py` `app_web.py` `archive_game.py` `fill_dlc.py` `watch_manifest.py`
`community_sources.py` `library_packages.py` `steam_client.py` `steam_manifest_cli.py`
`trainer_manager.py` `workshop_watch.py`；产物/生成物 `preview.html`（约 200 KB，已 gitignore）、
`payload.zip`、`steam-unlock-source-20261210.zip`、`SOURCE_FILES.sha256`、
`SOURCE_PACKAGE.json`、`_manifest_watch.json`（运行数据）；文档 `ARCHITECTURE.md`、
`UPDATES.md`、`待办.md`、`README.md`；脚本 `start.bat` `download_manifest.bat`
`update_all.bat` `build.bat` + `SteamUnlock.spec/.manifest/requirements-build.txt`。

方案（保持入口不变，避免同时改 PyInstaller/Spec/测试）：
- `app/`：`agent.py` `app_web.py` 与业务模块（`steam_manifest_cli.py` `steam_client.py`
  `library_packages.py` `community_sources.py` `trainer_manager.py` `workshop_watch.py`）
  一起移动；根目录保留 `agent.py` 薄入口或经 `build.bat` 改 spec 入口。**注意** `scripts/
  check_build.py`、`scripts/package-source.cjs`、`SteamUnlock.spec`、`_check/*` 大量按
  根目录 hardcode，需同步改。
- `tools/`：`archive_game.py` `fill_dlc.py` `watch_manifest.py`（命令行辅助，不参与 EXE）。
- `webui/legacy/`：`index.html` `app.css` `app.js` `workspace.js` `icons.js` `preview*.js`；
  正式 `workbench.*` 与 `workbench-src/` 留在 `webui/`。路由 `/legacy` 与 `webui_file`
  白名单、`check_build.py`、`SteamUnlock.spec` 的 `RUNTIME_WEBUI` 同步改。
- 根目录产物：`steam-unlock-source-20261210.zip`、`preview.html` 移 `releases/` / `dist/`
  或删除（均已被 gitignore / 生成物）；`SOURCE_*.json/sha256` 由 `package-source.cjs` 生成，
  不进仓库（或移 `releases/`）；`_manifest_watch.json` 删除或移 `backup/`。
- `_check/`：保留现行 `api_smoke.py` `test_review.py` `test_packages.py`
  `test_sources.py` `preview_smoke.cjs` `browser-workbench.ps1` `workbench_fixture.cjs`
  `web_shot.py` `web_func.py` `frozen_window.py` `test_client.py`；Qt 时代 `ui_*.py`
  `diag_*.py` `bench*.py` `smoke_webview.py` `shot_client.py` `probe_size.py` `font_test.py`
  移 `_check/archive/`。`preview_smoke.cjs` 若仍引用旧路径需同步。
- 先做低风险的：删除/移动生成物和归档脚本 → 再动 `webui`/模块目录（改动大，单独一轮并跑全测）。
- **每步都要跑**：`python scripts/check_build.py --source-only`、`python _check/api_smoke.py`、
  `test_review/test_packages/test_sources`、`node scripts/build-workbench.cjs`（若有前端改动）。
  注意 `package-source.cjs` 和 `check_build.py` 是路径白名单/必需清单，改目录必须同步两者。

## 5. 验证基线（审查当天）

- `_check/api_smoke.py`：改动前 `PASS 78 / FAIL 0`；当前（并发改动后）超时，待修。
- `_check/test_review.py` 11 项、`test_packages.py` 20 项、`test_sources.py` 15 项：改动前全过。
- 浏览器：`node scripts/build-workbench.cjs` 后 `pwsh -File _check/browser-workbench.ps1`
  （需要 Edge + Node，本轮未跑）。
- 环境：运行 Python 为 `C:\Users\Administrator\scoop\apps\python\current`，`pwsh` 下需
  `$env:PYTHONIOENCODING='utf-8'`。

## 6. 已知边界（照实说）

- 未在真实 Steam 上验证：`/api/dlc-apply` 后重启生效、内核安装、客户端回退。
- 锁细化后 `run_job` 的 `process_appid` 仍在 `CONFIG_LOCK` 内做下载（原有行为）；若发现长时间
  占用导致其它写操作 409 频繁，再评估缩小锁范围。
- `restart_steam()` 刻意不受 `configuration_busy` 限制（文档约定）；与入库并行时可能中断刚启动
  的 Steam，暂保持现状并在文档标注。
