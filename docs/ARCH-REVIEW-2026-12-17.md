# 审核手册 · 2026-12-17（内核对齐 1.5.8 / 无 Key 路径）

给下一个 AI / 审核 AI 用。目标：**不用翻全部代码，先看这份就能确认架构依赖、本轮改动、必须守住的不变量，再决定要不要深挖。**

测试与实测状态（本文件最后更新时的真实结果）：

- `python -u _check/api_smoke.py` → **PASS 83 / FAIL 0**
- `python -m unittest _check.test_review` → **12 tests OK**
- 实机：Steam 客户端 `1794536281`（2026-11-13 稳定版）、内核 OpenSteamTool **1.5.8**、`steam.cfg` 已写入冻结
- 实机无 Key 入库实测：`3797790`、`1366540` 两次都走通（内核从 `20770407` 取码注入 → Steam 自己下清单与内容）

---

## 1. 这轮改了什么（文件 → 行为）

| 文件 | 改动 | 为什么 |
|---|---|---|
| `payload/OpenSteamTool.dll` `dwmapi.dll` `xinput1_4.dll` | 1.4.8 → **1.5.8**（huanyuejue/OpenSteamTool fork，GPL-3.0） | 1.4.8 上游已停更；1.5.8 按客户端 sha 取 pattern、支持取码、热重载 lua |
| `payload/steam_client_win64_2026_05.manifest` → `steam_client_win64_2026_11.manifest` | 固定客户端改成**当前受支持的稳定版** `1794536281` | 1.5.x 不再内置特征，5 月版客户端不在 monitor 表里，回退过去内核直接失效 |
| `steam_client.py` / `scripts/check_build.py` / `_check/api_smoke.py` / 文档 | `MANIFEST_NAME` 与测试里的文件名同步成 `_2026_11` | 上一条的连带 |
| `agent.py` 新增 `_monitor_rows()` `current_client()` `kernel_support()` + `GET /api/kernel-support` | 读 `huanyuejue/steam-monitor` 的 README 表格（gh-proxy → raw，6h 缓存），按当前 `steamclient64.dll` sha256 判受支持 + 给出最新稳定/Beta 版本 | 「检测最新可支持版本」 |
| `agent.py` `_install_kernel()` | `write_cfg` 前先 `kernel_support()`：**不受支持就不写 `steam.cfg`**，并提示最新受支持稳定版 | 避免冻结在不受支持的客户端上 |
| `steam_manifest_cli.py` 新增 `MANIFEST_CODE_PROVIDERS` `MANIFEST_CDN_HOSTS` `provider_code()` `keyless_manifest()`，`dl_one()` 加无 Key 回退 | 无 Key 或 Hub 失败时：`20770407.xyz/manifest/<depot>/<gid>` 取码 → `cache*.steamcontent.com/depot/<d>/manifest/<g>/5/<code>` 下 zip 解出清单（校验 magic） | 工坊修补 / 版本核对不再被 Key 卡死 |
| `steam_manifest_cli.py` `process_appid(..., lua_only=False)` | `lua_only=True`：不调 `dl_one`，直接把全部 `(depot,gid)` 写进 lua | 无 Key 入库 |
| `agent.py` `run_job()` / `submit_unlock()` | 无 Key / Key 无效**不再报错**：`lua_only` 模式；`/api/unlock` 不再因缺 Key 返回 error | 上面那条的入口 |
| `workshop_watch.py` `_step()` | 删掉「无 Key 直接 return」，让 `dl_one` 自己回退无 Key 路径 | 工坊修补脱离 Key |
| `agent.py` `snapshot_check()` | 无 Key 时不再直接 `auth`，改用 `provider_code()` 探测前 4 个 depot 是否可得 | 版本核对脱离 Key |
| `agent.py` `key_status()` | 无 Key 文案改为「可选：内核 1.5.8 会自行取清单」 | 语义变了 |
| `_check/api_smoke.py` | 「无 Key 入库被拒」改为「无 Key 也能入库（只写 lua）」+ 新增「内核支持检测」 | 行为变化的契约测试 |
| `_check/test_review.py` | 新增 `test_no_key_runs_lua_only` | 同上 |
| `ARCHITECTURE.md` | 接口表补 `/api/kernel-support`、`/api/unlock` 新语义、`/api/install-kernel` 冻结条件；文件名同步 `_2026_11` | 主文档 |

---

## 2. 依赖总图（谁能不联网、谁要 Key）

```
                 ┌──────────────────────────── agent.py (HTTP :PORT, jobs, 全部业务胶水)
                 │   ├── kernel_support() ──> steam-monitor README (gh-proxy / raw，6h 缓存)   [无 Key]
                 │   ├── submit_unlock/run_job ──> steam_manifest_cli.process_appid(lua_only?)
                 │   ├── snapshot_check() ──> steamcmd.net + (Hub 有 Key | provider 取码)        [Key 可选]
                 │   ├── install_kernel() ──> payload/* + kernel_support() 决定是否写 steam.cfg
                 │   ├── workshop_watch(线程) ──> content_log ──> dl_one()
                 │   ├── steam_client ──> Steam CDN（客户端整包）                                  [无 Key]
                 │   └── trainer_manager ──> flingtrainer / gamezonelabs API / 本地 GCM db       [无 Key]
                 └── steam_manifest_cli.py (engine)
                        ├── api.steamcmd.net/v1/info/<appid>                 depot 列表/gid/size   [无 Key]
                        ├── raw.githubusercontent SteamAutoCracks keydb      depotkeys/apptokens   [无 Key]
                        ├── api.manifesthub2.filegear-sg.me/manifest        清单 (需 apikey)       [有 Key]
                        ├── 20770407.xyz/manifest/<depot>/<gid>             取 manifest code      [无 Key]
                        └── cache*.steamcontent.com/depot/<d>/manifest/<g>/5/<code>   清单 zip    [无 Key]
```

### 外部依赖表

| 依赖 | 谁在用 | 需要 Key | 失败后果 / 回退 |
|---|---|---|---|
| `api.steamcmd.net/v1/info/<appid>` | `engine.fetch_depots()` | 否 | 入库失败（「解析到 appid… 没有找到可用的公开清单」） |
| `SteamAutoCracks/{depotkeys,appaccesstokens}.json` | `engine.get_key_db()`，磁盘缓存 7 天 | 否 | lua 可能缺密钥，partial |
| `api.manifesthub2.filegear-sg.me/manifest` | `dl_one()`（有 Key）、`snapshot_check`（有 Key）、`probe_key()` | **是** | 403/400 → `dl_one` 自动回退无 Key 路径 |
| `20770407.xyz/manifest/<depot>/<gid>`、`manifest.opensteamtool.com/<gid>` | `engine.provider_code()`；**内核 1.5.8 自己**也调同一批 | 否 | `keyless_manifest` 返回失败 → `dl_one` 返回 fail；入库走内核取码则看内核的 failover |
| `cache1-lax1 / cache4-hkg1 / cache11-lax2 / cache3-lax1.steamcontent.com` | `keyless_manifest()` 下清单 zip | 否 | 同上 |
| `gh-proxy.com/raw…/huanyuejue/steam-monitor/main/README.md`（回退 raw.githubusercontent） | `agent._monitor_rows()` | 否 | 返回空表 → `kernel_support()["count"]==0` → **冻结照常执行**（见 §5 不变量 1 的说明） |
| Steam CDN `steamcdn-a.akamaihd.net/client/` | `steam_client.py` 恢复/回退客户端 | 否 | 回退失败返回步骤 |
| `store.steampowered.com` | 名称/封面/搜索 | 否 | 跳过 |
| Steam 内容 CDN（客户端自己下） | 内核注入 code 后 Steam 自行下载 | 否 | — |

> 结论：**Key 现在是可选项**。只有「想用 ManifestHub 下本地清单」或「本地没清单且 kernel/上游都不行」时才需要。

---

## 3. 五条业务流（改后的真实路径）

### 3.1 内核安装 + 冻结
`install_kernel(write_cfg, close_steam)` → `_install_kernel()`：

1. 逐文件拷 `KERNEL_FILES = [OpenSteamTool.dll, dwmapi.dll, xinput1_4.dll]` 到 Steam 根目录；已存在先备份 `<name>.bak-<ts>`；sha 相同则跳过；`record_ownership(dst,"kernel",...)`。
2. 若 `write_cfg`：
   - `sup = kernel_support()`（异常 → `None`）
   - `sup.count>0 且 not sup.supported` → `freeze_ok=False`，steps 里警告 + 给出 `latest_stable.version`，**不写 `steam.cfg`**
   - 否则（受支持 / 未知）→ 写 `CFG_BODY` 到 `steam.cfg`（已冻结则跳过，旧文件备份）。
3. `GET /api/kernel-support` 返回 `{current{version,client,ui}, supported, matched, count, latest_stable, latest, checked}`。

### 3.2 入库（有 Key / 无 Key）
`POST /api/unlock {target|appid, apikey?}` → `submit_unlock()` → `new_job(appid,key)` → `run_job()`：

```
key = 参数 or state.apikey（可为空）
ok_key,msg = probe_key(key) if key else (False,"未设置")
lua_only = not ok_key
engine.process_appid(key if ok_key else "", appid, DEFAULT_DIR, lua=True, lua_only=lua_only)
```

`process_appid`：`fetch_depots`（steamcmd）→ 若 `lua_only` 则 `got = 全部 (depot,gid)`，不下载；否则逐个 `dl_one()` → `sync_lua(got, keys, tokens)` 写 `addappid + 密钥 + setManifestid`（默认注释＝跟随最新）→ 返回 `完成：done/total`。

- 内核 1.5.8 侧：hook `ContentServerDirectory.GetManifestRequestCode`，**仅当 `LuaConfig::HasDepot(depot_id)`**（`DepotKeySet`，单参 `addappid(id)` 也会登记）时，向 `20770407` 等取 code 并把它注入回包；Steam 随即自己下清单与内容。
- 实测：`1366540`（1 depot / 4.9GB）日志
  `GetManifestRequestCode send: depot=1366541 gid=8461998519002294252 app_id=1366540` → `Manifest 20770407 status=200` → `injecting code=...` → `depotcache/1366541_8461998519002294252.manifest`（279,674 B）→ 开始下载。
- 默认 `opensteamtool.toml` 不存在 → 内核用内置默认（`manifest.url=20770407, failover=true`）。

### 3.3 DLC 管理
`dlc_apply(appid, ids, mode)`：只改 lua（`merge_dlc_text` → `lua_write`，加/注释 `addappid(<dlc>)`）。**不需要 Key、不拉清单**。内核侧同 3.2：`addappid(dlcid)` 会进 `DepotKeySet`，安装 DLC 时取码会被拦截。**本轮未改**。

### 3.4 创意工坊 / 更新清单修补（`workshop_watch.py` 线程）
扫 `logs/content_log.txt` 末尾 600KB，匹配 `BYldRequestDepotManifest(App, Depot, Manifest, branch): Failed to get manifest request code`；对新的 `(depot,gid)` 调 `dl_one(key, depot, gid, DEFAULT_DIR)`，失败按 `RETRY_DELAYS` 退避（最多 12 次）。

- 本轮改动：去掉 `if not key: return`，无 Key 时 `dl_one("", ...)` 走 provider+CDN 回退。
- 注意：内核 1.5.8 能拦截的（lua 里登记过的 depot）通常不会再在 content_log 里出现失败行；出现失败的多是**未登记 depot**（工坊物品 / 其它），仍由本线程补。

### 3.5 版本核对 `snapshot_check(appid)`
本地 lua 引用的 gid vs steamcmd public；随后探测前 4 个 depot 是否可得：
- 有 Key：ManifestHub（200 可 / 404 absent / 403 auth / 其它 network）
- **无 Key（本轮新增）**：`engine.provider_code(depot,gid)` 是否非空（空 → absent；异常 → network）
返回 `state: current|update|missing|partial|network|auth`。

### 3.6 客户端恢复/回退（`steam_client.py` + `start_client_restore`）
随包 manifest 改为 `steam_client_win64_2026_11.manifest`（= 当前稳定 `1794536281`）。回退目标必须永远是 **kernel_support 认可** 的版本，否则换完内核又失效。

---

## 4. 不变量（违反就会坏）

1. **冻结只在受支持时写 `steam.cfg`**。唯一例外：`kernel_support()` 拉不到 monitor（`count==0` 或异常）时按「未知」处理，仍会冻结（保守、与原行为一致）——审核时确认这是想要的。
2. **payload 的客户端 manifest 必须是内核支持的版本**；改它要同步：`steam_client.MANIFEST_NAME`、`scripts/check_build.py` 的 `PAYLOAD_FILES`、`_check/api_smoke.py` 里的文件名、`ARCHITECTURE.md` 与本文。
3. **所有会改写 Steam 目录的操作必须持 `CONFIG_LOCK`**（`lua_write` / `dlc_apply` / `import_package` 落盘 / `remove_game` / `install_kernel` / `start_client_restore` 检查 / `rollback_client` / `apply_cleanup`）。
4. **`dl_one` 落盘前必须校验魔数 `0x71F617D0`**，先写 `.part` 再 `os.replace`，绝不把错误页写进 depotcache。
5. **无 Key 路径只在「无 Key」或「Hub 尝试失败」时触发**，不覆盖 Hub 成功结果。
6. **`lua_only` 不得下载清单**，但必须仍通过 `sync_lua` 写出 `addappid + 密钥 + setManifestid`（注释状态遵 `pin` 语义）。
7. 测试夹具不得指向真实 Steam（`SM_STEAM_DIR` 沙箱）。实机操作只由用户/人工触发。

---

## 5. 审核清单（从这个顺序看最快）

- [ ] `agent.kernel_support()` / `_monitor_rows()`：正则与 README 表格匹配（当前 39 行，含 Stable/Beta）；stable 取 `int(version)` 最大；`current_client()` 读 `package/steam_client_win64.manifest` 的 `"version"` 与两个 DLL 的 sha256。
- [ ] `_install_kernel()` 的 `freeze_ok` 分支（`if sup and sup.get("count") and not sup.get("supported")`）与 steps 文案；确认「网络未知仍冻结」是否可以接受。
- [ ] `run_job()`：无 Key 时 `lua_only=True`、`process_appid` 带 `lua_only`；`summary.message` 走「已写入 lua；在 Steam 里点安装时由内核补清单」；`完成：done/total` 正则仍匹配 lua_only 打印。
- [ ] `submit_unlock()`：不再因无 Key 拒绝；`target` 非法仍 400。
- [ ] `process_appid(lua_only=True)`：`got` 包含全部 deps；`partial` 仍由缺密钥触发；不调用 `dl_one`。
- [ ] `engine.provider_code()` / `keyless_manifest()` / `dl_one()`：provider 顺序、CDN host 列表、zip 第一项取清单、非 zip 直接当清单、失败信息合并逻辑。
- [ ] `workshop_watch._step()`：无 Key 不再提前 return；`key` 仅用于返回 Hub 路径。
- [ ] `snapshot_check()`：`probed` 计数在分支前 +1；无 Key 时不会 `need_key`；状态机与旧版一致。
- [ ] `key_status()` 新文案。
- [ ] 测试：`api_smoke` 里「无 Key 也能入库（只写 lua）」「内核支持检测」；`test_review.test_no_key_runs_lua_only`。
- [ ] 全仓 `grep -rn "2026_05" --include=*.py --include=*.md .` 应无命中（除历史归档）。

---

## 6. 怎么跑验证

```bash
# 语法
python -m py_compile agent.py steam_manifest_cli.py workshop_watch.py steam_client.py

# 接口自检（沙箱夹具，不碰真实 Steam；会起临时服务）
python -u _check/api_smoke.py            # 期望 PASS 83 / FAIL 0

# 单测（需要 .venv-build 或任意带依赖的 python）
.venv-build/Scripts/python.exe -m unittest _check.test_review   # 期望 12 tests OK

# 打包（先移走旧 exe，脚本会重新生成 payload.zip）
mv dist/SteamUnlock.exe dist/_old.exe
.venv-build/Scripts/python.exe scripts/build_release.py
```

需要联网/真实 Steam 的手工验证（**不要放进自动测试**）：

```python
import agent, steam_manifest_cli as engine
agent.engine.configure_paths(agent.engine.STEAM_DIR)
agent.kernel_support(force=True)   # supported True，current.version=1794536281
engine.dl_one("", "4348910", "3075841873319504880", tmp)   # ok, magic d017f671
```

---

## 7. 已知风险 / 未决（审核时请重点看）

1. **硬编码上游**：`20770407.xyz` + 两个 provider、4 个 `cache*.steamcontent.com`。区域/封锁/换域名都会导致无 Key 回退失败；内核 1.5.8 自己有多 provider failover，我们的 `keyless_manifest` 只用了 2 个 provider、无 failover 退避。
2. **monitor README 格式依赖**：表格列变了 → `count=0` → 冻结照走（不报错）。是否要 fail-closed 值得讨论。
3. **前端仍按「必须有 Key」写的可能性**：本轮只动后端（`run_job/submit_unlock` 已放开）。`webui/workbench.live.js` / `webui/legacy/app.js` 的 Key 提示与按钮禁用若还拦着，需要前端 owner 一起改。
4. **`snapshot_check`**：有 Key 但 Key 过期时仍走 Hub → `auth`，没有自动回退 provider 探测；要不要改成和 `dl_one` 一样的回退。
5. **`keyless_manifest` 与内核取码重复**：内核已能取码，`lua_only` 不再需要本地清单；`dl_one` 的无 Key 回退主要用于工坊/未登记 depot/本地面板。两条路各自维护 provider 表，注意同步。
6. **冻结在 `1794536281`**：若后续新游戏要求更新 Steam，要么解冻升级（之后重新 `kernel_support` 确认）——内核 1.5.8 支持较新版本（monitor 表里有 Stable/Beta 记录）。
7. **未提供 `opensteamtool.toml`**：默认 `manifest.url=20770407, failover=true, log=debug`；要自定义需用户自己在 Steam 根目录放。
8. **`steam.cfg`**：目前由 `install_kernel(write_cfg=True)` 写入；仓库 `payload/steam.cfg` 是占位（66 B），真实内容由 `CFG_BODY` 常量生成。

---

## 8. 下一步可做（按价值排序）

1. 前端对齐：无 Key 可入库的状态文案 / 去掉 Key 阻断；展示 `/api/kernel-support`（受支持 / 有新版）。
2. `keyless_manifest` 加 provider failover 与 CDN host 自动发现（Steam ContentServerDirectory），或复用内核相同的多个 CDN 域名。
3. `snapshot_check` 在 Key 无效时回退 provider 探测。
4. 工坊清单修补实测（订阅一个工坊物品，删除 depotcache 对应清单后看 `workshop_watch` 是否用无 Key 路径补回）。
