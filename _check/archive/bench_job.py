# -*- coding: utf-8 -*-
"""实测：真实入库路径（下载清单）耗时对比。输出目录用临时目录，不动用户 depotcache。

对比三种传输方式，同一个游戏同一批 depot：
  A. 现状：urllib 每次新建连接 + 每次之间 sleep 1.5s
  B. 连接复用（requests.Session），仍串行、仍 sleep
  C. 连接复用 + 8 线程并发，不 sleep
"""
import concurrent.futures as cf
import os
import shutil
import struct
import sys
import tempfile
import time

sys.path.insert(0, r"C:\Project\steam_unlock")
sys.stdout.reconfigure(encoding="utf-8")

import requests

import steam_manifest_cli as engine

st = engine.load_state()
KEY = st.get("apikey")
APPID = sys.argv[1] if len(sys.argv) > 1 else "440"
UA = engine.UA

t0 = time.perf_counter()
game, deps = engine.fetch_depots(APPID)
print("游戏: %s  depot 数: %d  (查询耗时 %.0f ms)"
      % (game, len(deps), (time.perf_counter() - t0) * 1000))
print("清单体积合计: %.1f MB"
      % (sum(d[3] for d in deps) / 1024 ** 2 if deps else 0))
print()

URL = lambda depotid, gid: "%s?%s" % (engine.MANIFEST_API, __import__(
    "urllib.parse", fromlist=["x"]).urlencode(
        {"apikey": KEY, "depotid": depotid, "manifestid": gid}))


def valid(body):
    return len(body) >= 8 and struct.unpack("<I", body[:4])[0] == engine.STEAM_MANIFEST_MAGIC


def run_a(outdir):
    """现状。"""
    ok = 0
    t = time.perf_counter()
    for depotid, br, gid, size in deps:
        code, body = engine.http_get(URL(depotid, gid))
        if code == 200 and valid(body):
            with open(os.path.join(outdir, "%s_%s.manifest" % (depotid, gid)), "wb") as f:
                f.write(body)
            ok += 1
        time.sleep(1.5)
    return ok, time.perf_counter() - t


def run_b(outdir):
    """连接复用，仍串行仍 sleep。"""
    ok = 0
    t = time.perf_counter()
    with requests.Session() as s:
        s.headers["User-Agent"] = UA
        for depotid, br, gid, size in deps:
            r = s.get(URL(depotid, gid), timeout=45)
            if r.status_code == 200 and valid(r.content):
                with open(os.path.join(outdir, "%s_%s.manifest" % (depotid, gid)), "wb") as f:
                    f.write(r.content)
                ok += 1
            time.sleep(1.5)
    return ok, time.perf_counter() - t


def run_c(outdir):
    """连接复用 + 8 线程并发，不 sleep。"""
    t = time.perf_counter()
    ok = 0
    lock = __import__("threading").Lock()

    def one(d):
        depotid, br, gid, size = d
        with requests.Session() as s:
            s.headers["User-Agent"] = UA
            r = s.get(URL(depotid, gid), timeout=45)
        if r.status_code == 200 and valid(r.content):
            with open(os.path.join(outdir, "%s_%s.manifest" % (depotid, gid)), "wb") as f:
                f.write(r.content)
            return 1
        return 0

    with cf.ThreadPoolExecutor(8) as ex:
        for n in ex.map(one, deps):
            ok += n
    return ok, time.perf_counter() - t


for name, fn in (("A 现状 urllib+新建连接+sleep", run_a),
                 ("B 连接复用+sleep", run_b),
                 ("C 连接复用+8并发+不sleep", run_c)):
    d = tempfile.mkdtemp(prefix="su_bench_")
    try:
        ok, dt = fn(d)
        print("%-30s 成功 %2d/%2d   %7.1f s   (%.0f ms/depot)"
              % (name, ok, len(deps), dt, dt * 1000 / max(1, len(deps))))
    finally:
        shutil.rmtree(d, ignore_errors=True)
