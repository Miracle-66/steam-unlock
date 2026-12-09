# -*- coding: utf-8 -*-
"""webui 依赖的 HTTP 接口冒烟测试（含目录穿越和来源校验）。

用法：python _check/api_smoke.py
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = r"C:\Project\steam_unlock"
sys.path.insert(0, ROOT)
os.environ["SM_STEAM_DIR"] = os.path.join(ROOT, "_check", "fakesteam")
os.environ["USERPROFILE"] = os.path.join(ROOT, "_check", "home")
os.environ["SU_PORT"] = "8807"

import agent  # noqa: E402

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
    agent.apply_saved_steam_dir()
    agent.engine.configure_paths(agent.engine.STEAM_DIR)
    srv = agent.ThreadingHTTPServer((agent.HOST, agent.PORT), agent.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    code, body = call("GET", "/", raw=True)
    check("首页 HTML", code == 200 and b"<!doctype html>" in body.lower(), code)

    code, body = call("GET", "/webui/app.css", raw=True)
    check("静态 CSS", code == 200 and b":root" in body, code)
    code, body = call("GET", "/webui/app.js", raw=True)
    check("静态 JS", code == 200 and b"function init" in body, code)
    code, body = call("GET", "/webui/icons.js", raw=True)
    check("静态图标", code == 200 and b"ICON_PATHS" in body, code)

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
    check("health 带客户端清单", len(tgt.get("packages") or []) == 19,
          len(tgt.get("packages") or []))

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
                      origin="chrome-extension://abcdef")
    check("扩展放行", code == 200, code)

    # ---- 写操作 ----
    code, body = call("POST", "/api/key", {"apikey": "zz"})
    check("坏 Key 被拒", code == 200 and body.get("ok") is False, body)
    code, body = call("POST", "/api/steam-dir", {"steam_dir": r"C:\nope"})
    check("坏目录被拒", body.get("ok") is False, body.get("msg"))
    code, body = call("POST", "/api/remove", {"appid": "999999"})
    check("移除不存在的游戏", body.get("ok") is False, body.get("steps"))
    code, body = call("POST", "/api/client-rollback", {})
    check("无备份时回滚失败", body.get("ok") is False, body.get("steps"))
    code, body = call("POST", "/api/unlock", {"target": "1942280"})
    check("无 Key 入库被拒", bool(body.get("error")), body.get("error"))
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

    bad = RESULTS.count(False)
    print("=" * 46)
    print("PASS %d / FAIL %d" % (len(RESULTS) - bad, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
