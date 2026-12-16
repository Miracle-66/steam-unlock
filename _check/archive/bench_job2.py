# -*- coding: utf-8 -*-
"""实测：连接复用 + 受限并发 + 限流退避，找出不丢成功率的最快档。

同一游戏同一批 depot，输出到临时目录。
"""
import concurrent.futures as cf
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import Counter

sys.path.insert(0, r"C:\Project\steam_unlock")
sys.stdout.reconfigure(encoding="utf-8")

import requests

import steam_manifest_cli as engine

KEY = engine.load_state().get("apikey")
APPID = sys.argv[1] if len(sys.argv) > 1 else "1868140"
UA = engine.UA

game, deps = engine.fetch_depots(APPID)
print("游戏: %s  depot 数: %d\n" % (game, len(deps)))

codes = Counter()
lock = threading.Lock()


def url(depotid, gid):
    return "%s?%s" % (engine.MANIFEST_API, urllib.parse.urlencode(
        {"apikey": KEY, "depotid": depotid, "manifestid": gid}))


def valid(b):
    return len(b) >= 8 and struct.unpack("<I", b[:4])[0] == engine.STEAM_MANIFEST_MAGIC


def fetch(sess, depotid, gid, outdir, retries=3):
    for attempt in range(retries):
        try:
            r = sess.get(url(depotid, gid), timeout=45)
        except Exception as e:
            with lock:
                codes["exc"] += 1
            time.sleep(2 + attempt * 2)
            continue
        with lock:
            codes[r.status_code] += 1
        if r.status_code == 200 and valid(r.content):
            with open(os.path.join(outdir, "%s_%s.manifest" % (depotid, gid)), "wb") as f:
                f.write(r.content)
            return 1
        if r.status_code in (400, 403, 404):
            return 0
        wait = float(r.headers.get("Retry-After") or (2 + attempt * 3))
        time.sleep(min(wait, 20))
    return 0


def run(workers, stagger, sleep_between):
    codes.clear()
    outdir = tempfile.mkdtemp(prefix="su_bench_")
    t = time.perf_counter()
    ok = 0
    sem = threading.Semaphore(workers)

    def one(i_d):
        i, (depotid, br, gid, size) = i_d
        time.sleep(i * stagger)          # 错开起步，避免瞬间打满
        with sem:
            with requests.Session() as s:
                s.headers["User-Agent"] = UA
                return fetch(s, depotid, gid, outdir)

    try:
        with cf.ThreadPoolExecutor(max(1, workers)) as ex:
            for n in ex.map(one, list(enumerate(deps))):
                ok += n
        dt = time.perf_counter() - t
        print("并发=%-2d 错峰=%.2fs 间隔=%.1fs   成功 %2d/%2d   %6.1f s   "
              "(%.0f ms/depot)   状态码 %s"
              % (workers, stagger, sleep_between, ok, len(deps), dt,
                 dt * 1000 / len(deps), dict(codes)))
    finally:
        shutil.rmtree(outdir, ignore_errors=True)


for workers, stagger in ((2, 0.0), (3, 0.3), (4, 0.4), (6, 0.5)):
    run(workers, stagger, 0)
