# 开发交接

## 当前状态

源项目位置：D:\Project\test\steam-unlock。交付包是该目录同步完成后的当前文件快照，保留所有正式修改，不依赖未提交 Git diff。参考 Fluent-Install 与原备份未修改。payload 和运行状态不包含在源码包中。

先读 UPDATES.md 和 BUILD_WINDOWS.md。不要用社区候选结果或缺失项归零推断游戏一定可用；真实验收需要你的 payload 和 Windows 环境。

## 修改落点

| 需求 | 文件 |
| --- | --- |
| 页面结构、入口与文案 | webui/index.html |
| 主题、布局、轻动效 | webui/app.css |
| 游戏搜索、库渲染、详情、原有业务 | webui/app.js |
| 配置包、候选选择、队列、诊断、日志 | webui/workspace.js |
| HTTP 路由与原有业务 | agent.py |
| Lua/ZIP 识别、预检、写入、备份撤销、导出 | library_packages.py |
| GitHub 来源校验、分支/树查询、候选令牌、下载 | community_sources.py |
| Hub 下载、映射/密钥与 Lua 生成 | steam_manifest_cli.py |
| 客户端包解析、下载、覆盖/回滚 | steam_client.py |
| 窗口与 WebView2 | app_web.py |
| EXE 资源收集 | SteamUnlock.spec |
| 构建检查/打包 | scripts/check_build.py、scripts/build_release.py、build.bat |

## 新增接口

- GET /api/community/sources：内置/自定义来源。
- POST /api/community/sources，{repos:["owner/repo"]}：保存到 config.json.community_repos。
- POST /api/community/search，{appid}：并发查询各来源，返回状态、数量、类型、时间、candidate。
- POST /api/package/community，{candidate}：按服务器记录的提交下载，再预检；旧的 {appid} 请求不再适用。
- POST /api/package/preview，{data:base64,filename,appid?:目标}：独立 Lua/ZIP 预检。
- POST /api/package/apply，{token,replace:boolean}：确认写入。
- POST /api/package/undo，{undo}；POST /api/package/export，{appids:[...]}。
- GET /api/diagnose：环境诊断。

候选与预检令牌在内存中，15 分钟有效，重启服务后需重新查询/预检。候选绑定配置目录；下载固定提交以避免查询后分支变化。配置备份在 BASE_DIR/backup/game-config/<时间戳>/，含 index.json 和旧文件，撤销会校验后续文件变化。

## 导入边界

8 MB 压缩包，16 MB 解压内容，最多 1000 项，单 Lua 1 MB。支持 UTF-8（含 BOM）、常用单/双引号、注释与空格；只接受 addappid、setManifestid、addtoken 声明。不执行 Lua，不支持 RAR/7z 和任意脚本；其他格式先解压取 Lua 或转为 ZIP。清单按文件名匹配、检查非空，尚未全面解析二进制内容。

社区 ZIP 不含 Lua 时，仅候选来源内部可使用已有 Lua 补齐引用清单；普通用户上传的纯清单 ZIP 仍要求 Lua。这是当前范围，后续可增加明确的“补齐当前游戏清单”入口。

## 下一步可做

1. 在真实 payload 下编译并验证窗口、WebView2、DLL 兼容性和配置替换。
2. 为已知游戏核对 Depot 映射、密钥和清单版本，分别显示缺少哪类数据。
3. 候选仓库可能改用目录或其他分支规则，目前仅支持 App ID 分支；可逐来源增加策略。
4. 按实际反馈调整包体上限；目前大包引导手动选择需要的文件。
5. 可增加清单内容解析与核对，并保留限流/网络错误的独立状态。

## 验证记录

2026-12-10：19 配置包 + 15 来源 + 11 搜索/任务测试全部通过；53 HTTP 契约检查通过。测试为临时目录与模拟外部网络；正式 HTML 的资源引用、Python 语法、CRLF 批处理和 Spec 已检查。EXE 构建和真实游戏运行尚未验证。

项目内预览适配器只用于回归，不能代替真实接口验证。源码模式与冻结模式都使用相同正式 HTML 和业务模块。新增资源时同步更新 Spec 的 RUNTIME_WEBUI 和源码打包脚本。
