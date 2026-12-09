# Steam Unlock

本地 Steam 工具：把游戏的**清单（manifest）**与 lua 描述文件准备好，让客户端能安装、启动、使用创意工坊内容。

结构、接口契约与验证方式见 [ARCHITECTURE.md](ARCHITECTURE.md)；改代码前请先读它。

## 组成

| 模块 | 职责 |
|---|---|
| `agent.py` | 本地 HTTP 服务（仅 `127.0.0.1`）+ 全部业务：装内核、入库任务队列、已入库列表、封面缓存、客户端版本回退 |
| `app_web.py` | 窗口外壳（pywebview / Edge `--app` / 默认浏览器三级回退） |
| `webui/` | 纯静态前端（HTML + CSS + 原生 JS），只取数渲染，不含 Steam 逻辑 |
| `steam_manifest_cli.py` | 引擎：lua 生成、清单下载、公开密钥库、`state.json`、CLI |
| `steam_client.py` | Steam 客户端整包拉取 / 校验 / 覆盖 / 备份 / 回滚 |
| `workshop_watch.py` | 工坊与更新失败的清单自动修补（扫 `content_log`，按 depot+gid 补入 depotcache） |
| `trainer_manager.py` | 修改器检索与下载（抓 FLiNG 公开页面，自建实现，含 GPL 项目不含） |
| `archive_game.py` / `fill_dlc.py` | 入库留档、DLC 批量补全 |
| `build.bat` | PyInstaller 单文件打包 |

## 为什么仓库里没有 `payload/`

`payload/` 存放第三方内核 DLL 与 Steam 客户端包，体积大、不适合随仓库分发。
自行放置后重跑 `build.bat` 即可打包；`build.bat` 会把它压缩成 `payload.zip` 内嵌进 exe。

## 本地运行

```
python agent.py            # 起服务并开窗口
SU_NO_GUI=1 python agent.py  # 只起服务（调试 / 自检用）
```

## 自检

```
python _check/api_smoke.py    # 接口契约，基线 PASS 29 / FAIL 0
python _check/web_shot.py tag # 多尺寸截图，末尾 ALL_OK
python _check/web_func.py     # 真窗口交互，基线 PASS 28 / FAIL 0
```

测试使用 `_check/fakesteam` 与独立的 `USERPROFILE`，不会碰真实 Steam 目录。
