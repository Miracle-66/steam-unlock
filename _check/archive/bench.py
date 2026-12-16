# -*- coding: utf-8 -*-
"""实测：真实数据下各关键路径的耗时与内存。只读，不改任何用户状态。"""
import json
import os
import sys
import time

sys.path.insert(0, r"C:\Project\steam_unlock")
sys.stdout.reconfigure(encoding="utf-8")

import psutil

import agent
import steam_manifest_cli as engine

agent.apply_saved_steam_dir()
engine.configure_paths(engine.STEAM_DIR)

PROC = psutil.Process(os.getpid())


def rss_mb():
    return PROC.memory_info().rss / 1024 ** 2


def timeit(label, fn, repeat=1):
    t0 = time.perf_counter()
    out = None
    for _ in range(repeat):
        out = fn()
    dt = (time.perf_counter() - t0) / repeat
    print("%-34s %9.1f ms   rss=%6.1f MB" % (label, dt * 1000, rss_mb()))
    return out, dt


print("=== Steam 目录: %s" % engine.STEAM_DIR)
print("=== lua=%d  depotcache=%d  keydb=%.1f MB"
      % (len(os.listdir(engine.LUA_DIR_OST)),
         len(os.listdir(engine.DEFAULT_DIR)),
         os.path.getsize(os.path.join(engine.STATE_DIR, "depotkeys.json"))
         / 1024 ** 2))
print()

print("--- 单项原语 ---")
timeit("is_admin()", agent.is_admin, 5)
timeit("steam_running()  [tasklist 子进程]", agent.steam_running, 3)
timeit("sha256_file(OpenSteamTool.dll)", lambda: agent.sha256_file(
    os.path.join(agent.PAYLOAD, "OpenSteamTool.dll")), 3)
timeit("kernel_state()  [3x sha256]", agent.kernel_state, 3)
timeit("inspect(单个 appid)", lambda: agent.inspect(
    sorted(os.listdir(engine.LUA_DIR_OST))[0].split(".")[0]), 20)

print()
print("--- 组合路径（界面刷新一次会跑这些）---")
timeit("health_snapshot()  冷", agent.health_snapshot, 1)
timeit("health_snapshot()  再跑", agent.health_snapshot, 1)
rows, dt_list = timeit("list_added()  40 个游戏", agent.list_added, 1)
print("    rows=%d" % len(rows))

print()
print("--- 密钥库 ---")
kd = os.path.join(engine.STATE_DIR, "depotkeys.json")
age_d = (time.time() - os.path.getmtime(kd)) / 86400
print("    depotkeys.json 缓存年龄 %.1f 天（>7 天会重新下载）" % age_d)
timeit("json.load(depotkeys.json 15.6MB)", lambda: json.load(open(kd, encoding="utf-8")), 1)
timeit("get_key_db()  第二次(进程内缓存)", engine.get_key_db, 1)

print()
print("--- 网络原语（真实端点）---")
timeit("http_get steamcmd info 冷", lambda: engine.http_get(
    engine.STEAMCMD_INFO.format(appid="440"), timeout=25, retries=1, quiet=True), 1)
timeit("http_get steamcmd info 热", lambda: engine.http_get(
    engine.STEAMCMD_INFO.format(appid="570"), timeout=25, retries=1, quiet=True), 1)
timeit("probe_key()", lambda: engine.probe_key(
    (engine.load_state().get("apikey") or "")), 1)
timeit("fetch_depots(440)", lambda: engine.fetch_depots("440"), 1)

print()
print("=== 峰值内存 %.1f MB" % rss_mb())
