# Steam Unlock 更新记录

## 2026-12-15 · 审查修复与目录精简

- **并发互斥补齐**。`lua_write`、`dlc_apply`、`import_package` 落盘阶段、`remove_game`、`install_kernel`、`start_client_restore` 检查、`rollback_client`、`apply_cleanup` 全部共用 `CONFIG_LOCK`（`library_packages.LOCK`，可重入），读-校验-写在锁内完成；`configuration_busy()` 仍是唯一对外「忙」判定入口（内部 `_busy_reason()` 区分准备 / 客户端 / 内核）。修掉上一轮 `api_smoke.py` 的 `TimeoutError`：`_lock_held()` 原先把 `acquire()` 当无参调用，自持锁时会阻塞。
- **收紧来源校验**。`_origin_ok()` 只放行回环同源、`store.steampowered.com` 与本仓库扩展的固定 ID；`extension/manifest.json` 增加 `key`（派生 ID `xntjcsuufvykyqoh`），其它扩展一律 403（原来任意扩展都放行）。
- **修搜索误判**。`search_games()` 只在纯数字 App ID 或明确 Steam 链接上跳过名称搜索；标题含数字的游戏（如 `Left 4 Dead 2`）改走商店搜索，不再被 `extract_appid` 的兜底正则当成 appid。
- **目录精简**：旧版前端移入 `webui/legacy/`（`/legacy` 指向 `webui/legacy/index.html`，`api_smoke.py` 与 `build-preview.cjs` 同步）；命令行辅助脚本移入 `tools/`；`_check/` 的 Qt 时代历史脚本移入 `_check/archive/`；删除根目录生成物 `preview.html`、`steam-unlock-source-20261210.zip`、`_manifest_watch.json`；`SOURCE_PACKAGE.json` / `SOURCE_FILES.sha256` 不再入库（由 `scripts/package-source.cjs` 生成）。`SteamUnlock.spec`、`scripts/check_build.py`、`scripts/package-source.cjs` 的路径清单同步。
- 文档：`ARCHITECTURE.md` 标明 §4 起为 `/legacy` 旧版契约并补充并发/来源规则；`agent.py` 顶部 docstring 修正环境变量说明；`docs/DEVELOPMENT_HANDOFF.md` 增加「并发与来源规则」。

验证：`_check/api_smoke.py` 82 项（0 FAIL，新增并发写不丢行、忙时拒绝移除/DLC 写入、本扩展放行、陌生扩展 403），`test_review` 11 项、`test_packages` 20 项、`test_sources` 15 项全过，`check_build.py --source-only` PASS，`build-preview.cjs` 与 `package-source.cjs` 可跑通。浏览器回归（`browser-workbench.ps1`）与 EXE 重建本轮未跑。

## 2026-12-12 · 已安装游戏 · 管理 DLC 与 `configured` 修正

- **工具页新增「已安装游戏 · 管理 DLC」**。列表读 `GET /api/installed`（来自 `steamapps/appmanifest_*.acf`），包含从没入库过的游戏；点整行打开 DLC 面板，勾选或取消立即提交 `POST /api/dlc-apply`，成功后重拉 `GET /api/dlc`，不只改本地状态。这条路径只把 `addappid` 写进 `Steam/config/lua/<appid>.lua`，不调 `/api/unlock`、不枚举 depot、不下载任何内容；`list_added()` 未改动，「已入库」仍然只看 lua，两边数据互不影响。
- **修正 `/api/dlc` 的 `configured`**。原来对整段文本做正则，被注释掉的 `--addappid(...)` 也算已授权，取消勾选后复选框会跳回勾选、「已授权 x / y」不准。现在改用和写入同一套逐行匹配（`_find_appid_line`），注释行不再算已授权。
- **报错与边界**：`409` 提示「入库任务正在运行，完成后再改」；`502` 且错误含 `steamapps` 提示「读不到 Steam 目录」并给设置入口；`400` 及其它错误显示后端原文；`changed:false` 提示「未变化」而不是报错；提交中只禁用该行。面板底部「重启 Steam」会结束并重新启动 Steam 进程，界面上已写明。
- 已按正式源码重新打包 `dist\SteamUnlock.exe`。

验证范围：单元测试 35 项、HTTP 契约冒烟 75 项（0 FAIL）、构建前置检查；`configured` 往返 6 项（勾选为真、取消为假、取消写成注释而不是删除、重新勾选为真、主游戏行保留）；前端在无头 Edge + 本地夹具上实跑 38 项（列表与 `/api/installed` 一致、点行开面板、勾选后重拉、行级禁用、错误文案表、无 `/api/unlock`、已入库列表不变、无 JS 异常）；正式 EXE 以服务模式确认页面与 `/api/installed` 已是新版。未在真实 Steam 上验证「重启后 DLC 实际生效」，1468810 的验收只在夹具 App ID 上跑过。

## 2026-12-11 · 修改器本地索引、侧栏只在悬停时展开、获取 Key 链接

- **修改器搜索改为查本地索引，不再逐次联网**。首次搜索抓一次 flingtrainer.com 的 `post-sitemap.xml`（772 个修改器页），落盘到状态目录的 `trainer-index.json`；之后查询只读本地文件，命中即返回。索引超过 24 小时重建，没命中且索引超过 6 小时会重建一次再找；连索引都拿不到时才退回站内搜索页。匹配按词做子串比对，并支持缩写（`gta` → Grand Theft Auto）。这就是参考项目搜索稳定的原因：它查的也是本地数据库。
- **侧栏去掉「关于」和「固定」**。侧栏默认折叠，只有鼠标移入才展开，移开即收起；键盘聚焦不再让侧栏保持展开，正文也不会因展开而位移。
- **验证 Hub Key 的输入框旁恢复获取链接**。「没有 Key？到 ManifestHub 免费获取」是指向 `https://manifesthub2.filegear-sg.me/` 的超链接，在新窗口打开。
- 已按正式源码重新打包 `dist\SteamUnlock.exe`。

验证范围：单元测试 35 项、HTTP 契约冒烟 70 项、构建前置检查；无头浏览器实跑侧栏（无「关于」「固定」、默认 43px、悬停 160px、移开与键盘聚焦均折叠）和 Key 链接，回归上一轮的 17 项界面流程。正式 EXE 以服务模式启动后确认页面已是新版，修改器搜索首查 7.6 秒（抓索引并落盘）、复查 0.004 秒。

## 2026-12-11 · 紫色配色、默认跟随系统、创意工坊修补与修改器

- **配色改为紫色系，主题默认跟随系统**。深色主色 `#9B8AE8`（155,138,232），浅色用同色系加深的 `#6A56CC` 以保证文字对比度，中性色带一点紫调。`preferences.theme` 缺省为 `system`：首屏绘制前就按系统取值，运行中系统切换深浅会实时跟随；设置里仍可固定浅色或深色。`app_web.py` 按系统主题取窗口底色，避免启动闪白。
- **创意工坊 / 更新自动修补入口已恢复**。设置页新增一行，显示当前状态、已补好与补不到的数量；弹窗里可看扫描次数、运行时长和最近的修补事件，并暂停或开启自动修补（`GET` / `POST /api/workshop-watch`）。数据全部来自后端 `workshop_watch`，界面不再展示示例数据。
- **修改器接入，全程不跳出当前界面**。工具页和游戏详情都能打开修改器弹窗：按游戏名搜索、查看详情里的可下载文件、下载并自动解压到程序目录的 `trainers/`，已下载的可在弹窗里打开或两步确认删除。下载走后台任务，弹窗内显示进度。
- **没有嵌入 Game-Cheats-Manager**。它是 GPL-3.0 的 Windows 桌面程序，只有图形界面安装包，没有 CLI、无头模式或可调用接口；开源仓库里的多源索引端点是空的（`SIGNED_URL_DOWNLOAD_ENDPOINT`、`CLIENT_API_KEY` 打包时才注入），照抄拿不到数据。所以只借鉴「搜索 → 详情 → 下载 → 解压 → 命名目录 → 本地库」这条流程，索引与下载用自建的 `trainer_manager.py`（flingtrainer.com 公开页面）。
- 修改器是第三方可执行文件，程序只下载和解压，不代替用户运行。上游站点偶尔会掐断连接，搜索或下载失败时界面会显示错误并可重试。

验证范围：单元测试 35 项、HTTP 契约冒烟 70 项、源码预检；无头浏览器实跑正式工作台的跟随系统主题、创意工坊修补弹窗与修改器搜索 / 详情 / 下载 / 打开 / 删除全流程（本地夹具 17 项，源码后端实跑 5 项）。真实站点在正式构建的 EXE 上跑通了搜索、详情与一次完整下载（Terraria，3.2 MB，已解压到 `trainers/`，验证后已删除）。未在真实 Steam 上验证内核注入、净化与客户端回退。

本节改动已并入上一节的正式包 `dist\SteamUnlock.exe`。

## 2026-12-11 · 净化、只读版本比对与真实 DLC / 创意工坊

- **净化 Steam**（设置 → Steam 客户端）已接入正式后端。安装内核、写 `steam.cfg`、写 Lua 时，把文件归属、sha256 和覆盖前的原始备份记入 `backup/unlock-ownership.json`。净化先做只读预检，只撤销能核实归属的写入：哈希与记录一致才处理，还原覆盖前的原文件或删除 Unlock 自己新建的文件。不按 DLL 文件名批量删除；没有记录或记录后被改过的文件一律不处理，并在预检里单独列出。默认保留 Lua，取消保留才移除能确认归属的 Lua。执行前整体备份到 `backup/cleanup-<时间戳>/`，任一步失败整体回滚。Steam 正在运行、有客户端操作或有准备任务时预检会拦截。
- **版本比对改为只读**。详情里的「比对版本」只比较本地 Lua 固定的清单号与 Steam 公开清单，并探测 Hub 是否有这些清单，结果区分：一致、有更新、Hub 缺版本、Key 无效、网络失败、公开渠道查不到。缺版本或 Key 无效时可直接查社区候选，预检核对 Lua 与清单后再应用。真正写入仍走「从 Hub 更新配置」。
- **真实 DLC / 创意工坊**。「管理 DLC」从 Steam 商店读取 DLC 名称与封面，并标出本地 Lua 是否登记了该 App ID（只读，纳入关系仍在 Lua 里改）。「管理 Mod」按 App ID 列出本机 `appworkshop_<appid>.acf` 记录的订阅；安装状态与目录由后端在磁盘上核实，「打开文件夹」由后端校验路径后打开。Steam 不在本机记录订阅时间，界面显示的是「本地记录时间」。
- 修改器入口在本节记录时仍不可用，现已接入，见上一节。
- 已按正式源码构建 `dist\SteamUnlock.exe`（含五个 payload 资源）；该包不含上一节的配色、创意工坊修补与修改器改动。

验证范围：源码预检、单元测试（review / packages / sources）、HTTP 契约冒烟 70 项、新接口沙箱测试，以及无头浏览器实跑正式工作台的版本比对、DLC、工坊与净化预检流程。未在真实 Steam 上验证内核注入、净化与客户端回退。

## 2026-12-11 · 统一工作台与离线体验壳

- 正式入口 `/`、`/index.html`、`/go` 加载 `webui/workbench.html`，兼容旧界面保留在 `/legacy`。正式版读取本地服务，不显示预览样例。
- 添加游戏改为弹窗搜索、选择结果、确认入库。游戏库滚动追加，支持筛选和封面/列表视图；游戏详情为浮层。侧栏随滚动收起，悬停展开；工具栏可打开并调整输出日志。
- 详情已接入真实 Lua 编辑和版本模式切换；保存前检查原文本是否已变更。设置支持 Steam 目录、Key、内核状态和主题。正式版的 Hub 更新是后台配置任务，不是独立只读比对。
- 「设置 → Steam 客户端」可回退到 2026 年 5 月 22 日版本并冻结客户端自动更新；运行中的 Steam、错误/缺失的目标清单和自定义 `steam.cfg` 会阻止回退。若客户端覆盖成功但冻结设置失败，会记录为部分成功。
- 「净化 Steam」、真实 DLC / 创意工坊数据及闭源修改器还未接入正式界面。离线版可体验净化和示例 DLC、创意工坊列表；不会操作 Steam。
- 离线体验壳采用原生 WinForms + WebView2，单一应用顶栏、Per-Monitor V2 DPI、启动按鼠标所在屏幕工作区居中，最大化避开任务栏。无需后端、管理员权限或 payload。正式 `app_web.py` 窗口没有迁移这套外壳。
- 前端源码及构建器归入项目目录，解压后即可重建正式页面和离线网页；源码压缩不调用 Git。

验证范围：源码预检、临时环境 HTTP 契约、本地界面夹具；离线 WebView2 壳已编译并在 150% 缩放下验证渲染、启动边界、最大化/还原。未用真实 payload 验证正式 EXE、内核和 Steam 客户端操作。

## 2026-12-10 · 旧版工作台

旧版保留 Lua / ZIP 导入预检、指定目标游戏、备份与撤销、配置包导出、社区候选、批量准备和修改器下载入口。它们没有全部迁入默认工作台；请勿把旧版功能当成新版已接入。详情见 [开发交接](docs/DEVELOPMENT_HANDOFF.md)。
