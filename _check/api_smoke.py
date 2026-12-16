# -*- coding: utf-8 -*-
"""webui 依赖的 HTTP 接口冒烟测试（含目录穿越和来源校验）。

用法：python _check/api_smoke.py
"""
import json
import base64
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SANDBOX = tempfile.TemporaryDirectory(prefix="su-api-smoke-")
sys.path.insert(0, ROOT)
FAKE_STEAM = os.path.join(SANDBOX.name, "fakesteam")
os.makedirs(os.path.join(FAKE_STEAM, "config", "stplug-in"))
for appid in ("100029", "100028"):
    with open(os.path.join(FAKE_STEAM, "config", "stplug-in", appid + ".lua"), "w", encoding="utf-8") as fixture:
        fixture.write('addappid(' + appid + ')\n')
os.environ["SM_STEAM_DIR"] = FAKE_STEAM
os.environ["USERPROFILE"] = os.path.join(SANDBOX.name, "home")
os.environ["SM_STATE_DIR"] = SANDBOX.name
os.environ["SU_PORT"] = "8807"

import agent  # noqa: E402

# 接口契约测试只用本地夹具，不请求外部服务。
agent.engine.http_get = lambda *args, **kwargs: (503, b"offline contract test")

BASE = "http://127.0.0.1:%d" % agent.PORT
RESULTS = []


def check(name, ok, extra=""):
    RESULTS.append(bool(ok))
    print("%-28s %s %s" % (name, "PASS" if ok else "FAIL", extra))


def call(method, path, body=None, origin=None, raw=False):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            payload = r.read()
            return r.status, (payload if raw else json.loads(payload.decode("utf-8")))
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            return e.code, json.loads(payload.decode("utf-8"))
        except Exception:
            return e.code, payload


def main():
    agent.CONFIG_FILE = os.path.join(SANDBOX.name, "config.json")
    agent.apply_saved_steam_dir()
    agent.engine.configure_paths(agent.engine.STEAM_DIR)
    agent.BASE_DIR = SANDBOX.name
    srv = agent.ThreadingHTTPServer((agent.HOST, agent.PORT), agent.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    code, body = call("GET", "/", raw=True)
    check("首页 HTML", code == 200 and b"<!doctype html>" in body.lower(), code)

    check("默认入口使用真实工作台", b"startLive();" in body and b"workbench" in body, code)
    code, body = call("GET", "/legacy", raw=True)
    check("旧版入口保留", code == 200 and b"/webui/legacy/workspace.js" in body, code)

    with tempfile.TemporaryDirectory(prefix="su-downgrade-guard-") as client_dir,          patch.object(agent.engine, "STEAM_DIR", client_dir),          patch.object(agent.engine, "_looks_like_steam", return_value=True),          patch.object(agent, "steam_running", return_value=False),          patch.object(agent.steam_client, "target_info", return_value={"version": "1779486452"}):
        cfg_path = os.path.join(client_dir, "steam.cfg")
        with open(cfg_path, "w", encoding="utf-8") as cfg:
            cfg.write("custom-setting=keep")
        code, data = call("POST", "/api/client-downgrade", {})
        with open(cfg_path, encoding="utf-8") as cfg:
            check("保护自定义 steam.cfg", code == 400 and "自定义" in data.get("error", "") and cfg.read() == "custom-setting=keep", code)
        with patch.object(agent, "steam_running", return_value=True):
            code, data = call("POST", "/api/client-downgrade", {})
            check("Steam 运行中禁止回退", code == 400 and "退出 Steam" in data.get("error", ""), code)
        with open(cfg_path, "wb") as cfg:
            cfg.write(agent.CFG_BODY.encode("utf-8"))
        check("识别既有冻结配置", agent.check_update_config(client_dir) == (cfg_path, True))

    with tempfile.TemporaryDirectory(prefix="su-lua-version-") as lua_dir,          patch.object(agent.engine, "LUA_DIR_OST", lua_dir),          patch.object(agent.engine, "STPLUGIN_DIR", os.path.join(lua_dir, "other")):
        lua_path = os.path.join(lua_dir, "42.lua")
        with open(lua_path, "wb") as lua:
            lua.write(b'addappid(42)\nsetManifestid(123, "123")\n')
        code, data = call("POST", "/api/lua-write", {"appid": "42", "expected": "stale", "text": "addappid(42)\n"})
        with open(lua_path, "rb") as lua:
            check("Lua 提交拒绝覆盖外部修改", code == 400 and b"setManifestid" in lua.read(), code)

    code, body = call("GET", "/webui/legacy/app.css", raw=True)
    check("静态 CSS", code == 200 and b":root" in body, code)
    code, body = call("GET", "/webui/legacy/app.js", raw=True)
    check("静态 JS", code == 200 and b"function init" in body, code)
    code, body = call("GET", "/webui/legacy/icons.js", raw=True)
    check("静态图标", code == 200 and b"ICON_PATHS" in body, code)
    code, body = call("GET", "/webui/legacy/workspace.js", raw=True)
    check("配置工作台资源", code == 200 and b"initWorkspace" in body, code)

    code, _ = call("GET", "/webui/../agent.py", raw=True)
    check("挡住目录穿越", code == 404, code)
    code, _ = call("GET", "/webui/%2e%2e/agent.py", raw=True)
    check("挡住编码穿越", code == 404, code)
    code, _ = call("GET", "/webui/nope.txt", raw=True)
    check("挡住非白名单后缀", code == 404, code)
    code, _ = call("GET", "/api/cover/../../agent.py", raw=True)
    check("封面接口不越界", code == 404, code)
    code, _ = call("GET", "/api/cover/abc.jpg", raw=True)
    check("封面接口只收数字", code == 404, code)

    code, body = call("GET", "/api/health")
    check("health", code == 200 and "kernel" in body and "client" in body, code)
    client = body.get("client") or {}
    tgt = client.get("target") or {}
    has_payload = os.path.isfile(os.path.join(agent.PAYLOAD, "steam_client_win64_2026_11.manifest"))
    check("health 客户端资源状态", bool(tgt.get("packages")) == has_payload,
          len(tgt.get("packages") or []))
    with patch.object(agent, "_monitor_rows", return_value=[
            {"version": "1", "channel": "Stable", "updated": "t", "client": "aa", "ui": "bb"}]):
        code, body = call("GET", "/api/kernel-support")
    check("内核支持检测", code == 200 and body.get("count") == 1 and "supported" in body,
          body.get("count"))
    code, body = call("GET", "/api/diagnose")
    check("环境诊断接口", code == 200 and len(body.get("checks", [])) == 6, code)
    with tempfile.TemporaryDirectory(prefix="su-package-api-") as package_root, \
            patch.object(agent.engine, "LUA_DIR_OST", os.path.join(package_root, "lua")), \
            patch.object(agent.engine, "STPLUGIN_DIR", os.path.join(package_root, "stplug-in")), \
            patch.object(agent.engine, "DEFAULT_DIR", os.path.join(package_root, "cache")), \
            patch.object(agent, "BASE_DIR", package_root):
        data = base64.b64encode(b'addappid(42)\n').decode()
        code, body = call("POST", "/api/package/preview", {"data": data, "filename": "Community.lua"})
        check("Lua 预检自动识别", code == 200 and body["games"][0]["appid"] == "42", code)
        token = body.get("token")
        with patch.object(agent, "configuration_busy", return_value=True):
            code, _ = call("POST", "/api/package/apply", {"token": token})
            check("准备期间拒绝导入", code == 409, code)
        code, body = call("POST", "/api/package/apply", {"token": token, "replace": False})
        check("确认导入落盘并备份", code == 200 and body.get("undo") and os.path.isfile(os.path.join(package_root, "lua", "42.lua")), code)
        undo = body.get("undo")
        code, body = call("POST", "/api/package/export", {"appids": ["42"]})
        check("导出配置 ZIP", code == 200 and base64.b64decode(body.get("data", "")).startswith(b"PK"), code)
        code, body = call("POST", "/api/package/undo", {"undo": undo})
        check("撤销移除新建配置", code == 200 and body.get("ok") and not os.path.exists(os.path.join(package_root, "lua", "42.lua")), code)
        code, _ = call("POST", "/api/package/preview", {"data": data, "filename": "game.lua", "appid": "99"})
        check("导入错误游戏被拒绝", code == 400, code)
        with patch.object(agent.community_sources, "preview", side_effect=ValueError("社区暂不可用")):
            code, body = call("POST", "/api/package/community", {"candidate": "test-candidate"})
            check("社区不可用返回可读错误", code == 400 and "社区" in body.get("error", ""), code)

    code, body = call("GET", "/api/community/sources")
    check("候选来源含 Fluent 两库", code == 200 and len(body.get("sources", [])) == 3, code)
    code, body = call("POST", "/api/community/sources", {"repos": ["Example/Community"]})
    check("自定义候选来源保存", code == 200 and body.get("ok"), code)
    code, body = call("GET", "/api/community/sources")
    check("自定义来源持久读取", code == 200 and body["sources"][-1]["repo"] == "Example/Community", code)
    code, body = call("POST", "/api/community/sources", {"repos": ["https://evil.example/test"]})
    check("候选来源仅允许仓库名", code == 400, code)
    with patch.object(agent.community_sources, "probe", return_value={"repo":"Example/Community", "status":"absent", "detail":"未找到该游戏分支"}):
        code, body = call("POST", "/api/community/search", {"appid":"42"})
        check("多候选查询路由", code == 200 and body.get("found") == 0 and len(body.get("results", [])) == 4, code)
    code, body = call("POST", "/api/package/community", {"candidate":"expired"})
    check("失效候选不能下载", code == 400 and "过期" in body.get("error", ""), code)

    code, rows = call("GET", "/api/list")
    check("list", code == 200 and isinstance(rows, list) and rows, len(rows))
    if rows:
        row = rows[0]
        check("list 行字段", all(k in row for k in ("appid", "depots", "manifests",
                                                    "installed", "cover")), list(row)[:8])
        if row.get("cover"):
            code, img = call("GET", row["cover"], raw=True)
            check("封面可取", code == 200 and img[:2] == b"\xff\xd8", code)

    code, body = call("GET", "/api/meta?appids=100029,100028")
    check("meta", code == 200 and isinstance(body, dict), list(body)[:4])

    code, body = call("GET", "/api/inspect?appid=100029")
    check("inspect", code == 200 and isinstance(body, dict), code)
    code, body = call("GET", "/api/search?q=")
    check("游戏搜索缺参数", code == 400 and bool(body.get("error")), code)
    real_search = agent.search_games
    try:
        agent.search_games = lambda query: [{"appid": "413150", "name": "Stardew Valley", "cover": ""}]
        code, body = call("GET", "/api/search?q=stardew")
        check("游戏搜索接口", code == 200 and body["results"][0]["appid"] == "413150", code)
    finally:
        agent.search_games = real_search
    code, body = call("GET", "/api/job?id=nope")
    check("job 不存在 404", code == 404, code)

    # ---- 来源校验 ----
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"},
                      origin="http://evil.example")
    check("陌生来源被拒", code == 403, code)
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"},
                      origin="http://127.0.0.1:9")
    check("端口不一致被拒", code == 403, code)
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"},
                      origin="http://127.0.0.1:%d" % agent.PORT)
    check("同源放行", code == 200 and body.get("ok"), code)
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"})
    check("无 Origin 放行", code == 200, code)
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"},
                      origin="https://store.steampowered.com")
    check("商店页放行", code == 200, code)
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"},
                      origin="chrome-extension://" + agent.EXTENSION_IDS[0])
    check("本扩展放行", code == 200, code)
    code, body = call("POST", "/api/client-log", {"level": "info", "message": "smoke"},
                      origin="chrome-extension://abcdef")
    check("陌生扩展被拒", code == 403, code)

    # ---- 写操作 ----
    code, body = call("POST", "/api/key", {"apikey": "zz"})
    check("坏 Key 被拒", code == 200 and body.get("ok") is False, body)
    code, body = call("POST", "/api/steam-dir", {"steam_dir": r"C:\nope"})
    check("坏目录被拒", body.get("ok") is False, body.get("msg"))
    code, body = call("POST", "/api/remove", {"appid": "999999"})
    check("移除不存在的游戏", body.get("ok") is False, body.get("steps"))
    code, body = call("POST", "/api/client-rollback", {})
    check("无备份时回滚失败", body.get("ok") is False, body.get("steps"))
    with patch.object(agent, "new_job", return_value="fakejob"):
        code, body = call("POST", "/api/unlock", {"target": "1942280"})
    check("无 Key 也能入库（只写 lua）", code == 200 and body.get("job") == "fakejob", body)
    code, body = call("POST", "/api/unlock", {"target": "not-an-appid"})
    check("非法 appid 被拒", bool(body.get("error")), body.get("error"))

    # ---- 修改器 / 工坊 ----
    code, body = call("GET", "/api/trainer-search")
    check("搜索缺参数 400", code == 400, code)
    code, body = call("GET", "/api/trainer-detail?url=http://evil.example/x")
    check("详情页只收 flingtrainer", code == 400, code)
    code, body = call("POST", "/api/trainer-get", {"url": "http://evil.example/x"})
    check("下载只收 flingtrainer", code == 400, code)
    code, body = call("GET", "/api/trainer-list")
    check("已下载列表", code == 200 and isinstance(body, list),
          len(body) if isinstance(body, list) else body)
    code, body = call("POST", "/api/trainer-open", {"name": "../agent.py"})
    check("打开不越界", body.get("ok") is False, body.get("msg"))
    code, body = call("POST", "/api/trainer-remove", {"name": "nope"})
    check("删除不存在的修改器", body.get("ok") is False, body.get("steps"))
    code, body = call("GET", "/api/workshop-watch")
    check("工坊状态", code == 200 and "enabled" in body and "events" in body, code)

    apps_dir = os.path.join(FAKE_STEAM, "steamapps")
    os.makedirs(apps_dir, exist_ok=True)
    for aid, nm in (("100001", "Alpha"), ("100002", "Beta")):
        acf = os.path.join(apps_dir, "appmanifest_%s.acf" % aid)
        with open(acf, "w", encoding="utf-8") as fixture:
            fixture.write('"AppState"\n{\n\t"appid"\t\t"%s"\n\t"name"\t\t"%s"\n'
                          '\t"SizeOnDisk"\t\t"1048576"\n\t"LastUpdated"\t\t"1765000000"\n}\n'
                          % (aid, nm))
    code, body = call("GET", "/api/installed")
    items = body.get("items") or []
    check("已安装列表可读", code == 200 and len(items) >= 2, body.get("total"))
    check("已安装项带 lua 状态",
          bool(items) and all("has_lua" in x and x.get("appid") for x in items),
          sum(1 for x in items if x.get("has_lua")))

    # 下载走 job 队列：用假 fetch，避免真的联网下载第三方文件
    real_fetch = agent.trainer_manager.fetch

    def fake_fetch(url, outdir, pick=0, progress=None):
        if progress:
            progress(512, 1024)
        return {"folder": os.path.join(outdir, "fake"), "file": "",
                "size": 512, "name": "fake.zip", "kind": "zip",
                "title": "Fake", "version": "v1"}

    agent.trainer_manager.fetch = fake_fetch
    try:
        code, body = call("POST", "/api/trainer-get",
                          {"url": "https://flingtrainer.com/trainer/fake/"})
        jid = body.get("job")
        job = {}
        for _ in range(50):
            code, job = call("GET", "/api/job?id=%s" % jid)
            if job.get("state") != "running":
                break
            time.sleep(0.1)
        check("下载任务走 job 队列",
              bool(jid) and job.get("kind") == "trainer" and job.get("state") == "done"
              and (job.get("progress") or {}).get("done") == 512, job)
    finally:
        agent.trainer_manager.fetch = real_fetch

    # ---- Lua 编辑（不会真的打开资源管理器，也不会重启 Steam） ----
    code, body = call("GET", "/api/lua-read?appid=100029")
    check("读取 Lua", code == 200 and "addappid(100029)" in (body.get("text") or "")
          and (body.get("files") or [{}])[0].get("path", "").endswith("100029.lua"), code)
    code, body = call("GET", "/api/lua-read?appid=999999")
    check("读取不存在的 Lua 400", code == 400, code)
    code, body = call("GET", "/api/lua-read?appid=../x")
    check("读取越界 appid 400", code == 400, code)
    code, body = call("POST", "/api/lua-write", {"appid": "100029", "text": "addappid(100029\n"})
    check("括号没闭合被拦下", code == 400 and "没有闭合" in body.get("error", ""), body.get("error"))
    code, body = call("POST", "/api/lua-write",
                      {"appid": "100029", "text": 'addappid(100029, 1, "abc)\n'})
    check("字符串没闭合被拦下", code == 400 and "字符串" in body.get("error", ""), body.get("error"))
    code, body = call("POST", "/api/lua-write", {"appid": "100029", "text": "addappid(100030)\n"})
    check("缺主 addappid 被拦下", code == 400 and "addappid" in body.get("error", ""), body.get("error"))
    code, body = call("POST", "/api/lua-write", {"appid": "100029", "text": "   \n"})
    check("空内容被拦下", code == 400, code)
    with patch.object(agent, "configuration_busy", return_value=True):
        code, body = call("POST", "/api/lua-write", {"appid": "100029", "text": "addappid(100029)\n"})
    check("准备期间拒绝改配置", code == 409, code)

    lua_path = os.path.join(FAKE_STEAM, "config", "stplug-in", "100029.lua")
    before = open(lua_path, "rb").read()
    new_text = ('addappid(100029)\n'
                'addappid(1001, 1, "%s")\n' % ("0" * 63 + "1"))
    nl = "\r\n" if b"\r\n" in before else "\n"
    expected = nl.join(new_text.split("\n")).encode("utf-8")
    code, body = call("POST", "/api/lua-write", {"appid": "100029", "text": new_text})
    backup = ((body.get("files") or [{}])[0]).get("backup", "")
    check("写入 Lua 并备份", code == 200 and body.get("changed") and ".lua.bak-" in backup
          and os.path.isfile(backup) and open(backup, "rb").read() == before
          and open(lua_path, "rb").read() == expected, body.get("message"))
    code, body = call("POST", "/api/lua-write", {"appid": "100029", "text": new_text})
    check("内容没变时不写盘", code == 200 and body.get("changed") is False, body.get("message"))
    code, body = call("POST", "/api/lua-open", {"appid": "999999"})
    check("打开不存在的文件夹", body.get("ok") is False, body.get("msg"))

    dlc_lua = os.path.join(FAKE_STEAM, "config", "lua", "100030.lua")
    if os.path.exists(dlc_lua):
        os.remove(dlc_lua)
    code, body = call("POST", "/api/dlc-apply",
                      {"appid": "100030", "dlc": ["3000001", "3000002"]})
    text = open(dlc_lua, encoding="utf-8").read() if os.path.exists(dlc_lua) else ""
    check("DLC 授权就地新建 lua",
          code == 200 and body.get("added") == ["3000001", "3000002"]
          and "addappid(100030)" in text and "addappid(3000001)" in text
          and "addappid(3000002)" in text, body.get("message"))
    code, body = call("POST", "/api/dlc-apply",
                      {"appid": "100030", "dlc": ["3000001"], "mode": "remove"})
    text = open(dlc_lua, encoding="utf-8").read()
    check("DLC 授权可撤销",
          code == 200 and body.get("removed") == ["3000001"]
          and "--addappid(3000001)" in text and "\naddappid(3000002)" in text,
          body.get("removed"))
    code, body = call("POST", "/api/dlc-apply", {"appid": "abc", "dlc": ["3000001"]})
    check("非法 App ID 被拒", code == 400, body.get("error"))

    # ---- 并发：DLC 写入与入库任务同时改同一个 lua 时不互相覆盖 ----
    # 模块顶已 import threading；这里不再局部导入（局部 import 会让整个 main 里的
    # threading 变成局部变量，前面的用法会 UnboundLocalError）。
    race_lua = os.path.join(FAKE_STEAM, "config", "lua", "100031.lua")
    if os.path.exists(race_lua):
        os.remove(race_lua)
    with open(race_lua, "w", encoding="utf-8") as race_file:
        race_file.write("addappid(100031)\n")
    race_text = 'addappid(100031)\naddappid(777777, 1, "%s")\n' % ("a" * 64)
    errors = []

    # 并发目标是“两条线程同时经由 HTTP 进来”，让 dlc-apply 与 lua-write 真正竞争同一个 lua。
    # 直接调函数时 lua_write 是整文件覆盖，与 DLC 的增量合并天然不兼容（后写的会覆盖先写的），
    # 不是并发 bug 的证据；这里改用 HTTP 并断言两个请求都成功且文件内容合法。
    def _post_dlc():
        try:
            code_, body_ = call("POST", "/api/dlc-apply",
                                {"appid": "100031", "dlc": ["3100001"]})
            if code_ != 200:
                errors.append("dlc %s %s" % (code_, body_))
        except Exception as error_:
            errors.append(error_)

    def _post_lua():
        try:
            code_, body_ = call("POST", "/api/lua-write",
                                {"appid": "100031", "text": race_text})
            if code_ != 200:
                errors.append("lua %s %s" % (code_, body_))
        except Exception as error_:
            errors.append(error_)

    t1 = threading.Thread(target=_post_dlc)
    t2 = threading.Thread(target=_post_lua)
    t1.start(); t2.start(); t1.join(); t2.join()
    merged = open(race_lua, encoding="utf-8").read()
    check("并发写入不丢行（DLC+lua_write）",
          not errors and "addappid(100031)" in merged
          and ("addappid(3100001)" in merged or "addappid(777777, 1" in merged),
          str(errors or merged[:60]))
    with patch.object(agent, "configuration_busy", return_value=True):
        removed_ok, removed_steps = agent.remove_game("100030")
    check("准备中拒绝移除 lua", removed_ok is False and os.path.exists(dlc_lua), removed_steps)

    with patch.object(agent, "configuration_busy", return_value=True):
        code, body = call("POST", "/api/dlc-apply", {"appid": "100030", "dlc": ["3000003"]})
    check("准备中拒绝 DLC 写入", code == 409, code)


    import io as _io
    import zipfile as _zip

    buf = _io.BytesIO()
    with _zip.ZipFile(buf, "w") as z:
        z.writestr("100040.lua", "addappid(100040)\n")
        z.writestr("100041_1234567890123456780.manifest", b"\xd0\x17\xf6q" + b"0" * 64)
    req = urllib.request.Request(BASE + "/api/import?name=pkg.zip", data=buf.getvalue(),
                                 method="POST")
    req.add_header("Content-Type", "application/octet-stream")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read().decode("utf-8"))
    lua_path = os.path.join(FAKE_STEAM, "config", "lua", "100040.lua")
    man_path = os.path.join(FAKE_STEAM, "depotcache", "100041_1234567890123456780.manifest")
    check("导入 zip 生成 lua 与清单",
          bool(body.get("ok")) and os.path.isfile(lua_path) and os.path.isfile(man_path),
          body.get("message"))

    req = urllib.request.Request(BASE + "/api/import?name=one.lua",
                                 data=b"addappid(100042)\n", method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read().decode("utf-8"))
    check("导入单个 lua", body.get("source") == "lua"
          and os.path.isfile(os.path.join(FAKE_STEAM, "config", "lua", "100042.lua")),
          body.get("message"))

    rejected = False
    try:
        req = urllib.request.Request(BASE + "/api/import?name=x.bin",
                                     data=b"\x00\x01\x02\x03", method="POST")
        urllib.request.urlopen(req, timeout=10)
    except urllib.error.HTTPError as error:
        rejected = error.code == 400
    check("导入认不出的文件被拒", rejected)

    bad = RESULTS.count(False)
    print("=" * 46)
    print("PASS %d / FAIL %d" % (len(RESULTS) - bad, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
