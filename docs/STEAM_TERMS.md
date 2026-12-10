# App ID、Depot、Manifest、Lua 和密钥

## 各自是什么

| 名词 | 含义 | 与本项目的关系 |
| --- | --- | --- |
| App ID | 产品/游戏编号 | 查询入口、Lua 主配置文件名 |
| Depot ID | 一组内容的编号，例如主体、语言、系统版本、DLC、共享内容 | 一个游戏可能关联多个 Depot |
| Manifest ID / GID | 某个 Depot 某一版本内容快照的编号 | 指向版本；编号本身不是清单文件 |
| Depot manifest | 文件与分块索引，包含路径、大小、哈希等信息 | 常见文件名为 depot_gid.manifest，放在 depotcache |
| Depot key | 对相关数据解密所需的密钥 | 不能从 Manifest ID 或清单推导出来 |
| Lua | 第三方插件接受的声明配置，可能写 App ID、Depot key、Manifest ID、token | 不是 Steam 官方的所有权证明，也不是游戏内容 |
| ManifestHub API Key | 第三方清单服务的访问凭证 | 与 Depot key、Steam 账号权限是不同东西 |
| appmanifest_*.acf | Steam 本地安装状态描述 | 与 Depot manifest、插件 Lua 分开 |

可以这样看关系：App ID → 适用的 Depot → 每个 Depot 的 Manifest ID → 对应二进制清单 → 下载/校验所需分块。Depot key 与账号/服务权限是另一组必要条件；Lua 把插件需要的关联和参数组织起来。

因此「先拿正确 manifest，就能生成正确 Lua」不完整：还需要正确的 App ID→Depot 映射、适用平台/分支/语言、相应密钥和插件格式。清单齐全也不等于可下载、可解密或获得游戏权限。

## Unlock 的 Hub 路径拿到什么

steam_manifest_cli.py 的 fetch_depots 从 SteamCMD 信息服务取 App ID→Depot/Manifest ID；dl_one 调用 ManifestHub 的 /manifest 接口，使用 API Key 下载二进制 .manifest，并检查 Steam 清单 magic。process_appid 再结合公开/本地/补充 Depot key 等信息生成 Lua。

所以你从这个 Hub 下载的是实际 Depot manifest；同时生成的 Lua 是另一个文件。payload/steam_client_win64_2026_05.manifest 则是 Steam 客户端包描述，尽管后缀相同，用途和格式都不同。

## Fluent 为何能跳过这份 API Key

Fluent 存在多种来源：社区 ZIP/Lua、公开映射与密钥数据生成 Lua，以及另外的清单镜像/下载码接口。它不一定在每次操作时下载实际 Depot manifest，也不一定访问 Unlock 使用的 ManifestHub 服务。

不使用这份 API Key，只能说明它走了另一条来源路径；不能据此推断它不需要 Depot key、匹配清单或任何第三方服务。

## 社区为何常分享 Lua

Lua 体积小，易分享、替换和审阅；一些插件允许不固定 Manifest ID、之后另行获取适用清单，有些分享者则单独提供清单包。因此一份 Lua 可能足够用于某种插件流程，也可能仍缺清单或其他数据。不能把 Lua 文件和 manifest 文件混为一谈。

## 「缺失 Depot」可能指什么

- 配置没写入游戏需要的 Depot，或者映射到了错误平台、语言、分支。
- 已有 Depot/Manifest ID，但没有匹配的二进制清单。
- 清单存在，但缺对应密钥、下载授权或可用内容源。
- 游戏更新后引用过时，或共享内容/DLC 关联不完整。

本次预检能判断 Lua 引用的清单是否在包内/缓存中；它不联网证明完整 Depot 集合，也不验证密钥和实际下载权限。界面的「缺少清单」是较窄、可证实的结果。

## 本次候选库接入

使用 GitHub 的 App ID 分支和文件树识别候选，内置 Fluent 的 Auiowu/ManifestAutoUpdate、Satisl/MAU，额外保留 SteamAutoCracks/ManifestHub，可添加自定义仓库。

结果分为仅 Lua、仅清单、Lua+清单、其他数据；先查询，再下载选中提交的 ZIP，预检后确认写入。仅清单候选沿用本地 Lua，只保留它引用的匹配清单；本地两个 Lua 不一致时先统一。

2026-12-10 的只读查询中，部分仓库/分支列表受到 GitHub 403 限流，Satisl/MAU 的分支列表返回了数字分支。来源覆盖随时间变化，403 不能解释为仓库没有游戏，main 分支也不能替代完整覆盖判断。
