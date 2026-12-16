# -*- coding: utf-8 -*-
r"""清单监听：自动补下 Steam 下载失败的清单，修掉"无互联网连接 / 内容仍加密"。

原理
----
Steam 下载内容前要先向服务器申请「manifest request code」。没有真授权时这一步会
失败（Access Denied），UI 上表现为「无互联网连接」「内容仍然处于加密状态」。
但如果 depotcache 里已经有那份清单，Steam 就跳过申请，直接去 CDN 拉内容——而
CDN 拉内容不需要拥有证明。所以：**把清单提前放到本地，就能绕过这一步。**
（游戏本体、创意工坊物品都适用，我们已经手动验证过。）

用法
----
    python watch_manifest.py              # 常驻监听，每 4 秒扫一次
    python watch_manifest.py --once       # 只扫一次，补完就退出
    python watch_manifest.py --interval 2 # 自定义间隔（秒）
    python watch_manifest.py --since 60   # 首次只处理最近 60 分钟的记录

补好的清单会在下个 Steam 重试周期生效（它自己每 30 秒左右重试一次），不用重启。
"""

import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import steam_manifest_cli as engine  # noqa: E402

STATE_FILE = os.path.join(HERE, "_manifest_watch.json")
LINE_RE = re.compile(
    r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\].*?"
    r"BYldRequestDepotManifest\(App: (\d+), Depot: (\d+), Manifest: (\d+), branch: ([^)]*)\)"
    r": Failed to get manifest request code",
    re.S)
TAIL_BYTES = 600 * 1024
MAX_TRIES = 3


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            return json.load(open(STATE_FILE, encoding="utf-8"))
        except Exception:
            pass
    return {"done": {}, "tries": {}}


def save_state(st):
    try:
        json.dump(st, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass


def read_log_tail(path, nbytes=TAIL_BYTES):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > nbytes:
                f.seek(size - nbytes)
                f.readline()
            return f.read().decode("utf-8", "replace")
    except Exception:
        return ""


def scan(log_path, since_ts):
    """返回最近失败的 [(appid, depot, gid, branch, 秒级时间戳)]，按时间升序去重。"""
    text = read_log_tail(log_path)
    out, seen = [], set()
    for m in LINE_RE.finditer(text):
        stamp, app, depot, gid, branch = m.groups()
        try:
            ts = int(time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S")))
        except ValueError:
            continue
        if ts < since_ts:
            continue
        key = (depot, gid)
        if key in seen:
            continue
        seen.add(key)
        out.append((app, depot, gid, branch.strip(), ts))
    out.sort(key=lambda x: x[4])
    return out


def main():
    ap = argparse.ArgumentParser(description="自动补下 Steam 失败的清单")
    ap.add_argument("--once", action="store_true", help="只扫一次")
    ap.add_argument("--interval", type=float, default=4.0, help="轮询间隔秒数")
    ap.add_argument("--since", type=int, default=20, help="首次只处理最近 N 分钟")
    args = ap.parse_args()

    log = os.path.join(engine.STEAM_DIR, "logs", "content_log.txt")
    if not os.path.exists(log):
        print("[!] 找不到 content_log.txt：%s" % log)
        return 1

    state = load_state()
    key = (engine.load_state().get("apikey") or "").strip()
    if not key:
        print("[!] 没有 API Key，先把 Key 存进状态（工具跑一次即可）")
        return 1

    first_cut = int(time.time()) - args.since * 60
    print("监听：%s" % log)
    print("depotcache：%s" % engine.DEFAULT_DIR)
    print("间隔 %.0f 秒，Ctrl+C 结束\n" % args.interval)

    fixed_total = 0
    started = time.time()
    while True:
        items = scan(log, first_cut)
        acted = 0
        for app, depot, gid, branch, ts in items:
            k = "%s_%s" % (depot, gid)
            if k in state["done"]:
                continue
            tries = state["tries"].get(k, 0)
            if tries >= MAX_TRIES:
                continue
            path = os.path.join(engine.DEFAULT_DIR, "%s_%s.manifest" % (depot, gid))
            if os.path.exists(path):
                state["done"][k] = "exists"
                acted += 1
                continue
            st, size, _p = engine.dl_one(key, depot, gid, engine.DEFAULT_DIR)
            stamp = time.strftime("%H:%M:%S")
            if st == "ok":
                state["done"][k] = "ok"
                fixed_total += 1
                acted += 1
                print("[%s] 补好  app=%s depot=%s gid=%s  %.0f KB"
                      % (stamp, app, depot, gid, (size or 0) / 1024))
            elif st == "skip":
                state["done"][k] = "exists"
            else:
                state["tries"][k] = tries + 1
                msg = st[:50].replace("\n", " ")
                print("[%s] 失败  depot=%s gid=%s  第 %d/%d 次  %s"
                      % (stamp, depot, gid, tries + 1, MAX_TRIES, msg))
            save_state(state)

        save_state(state)
        if args.once:
            print("\n本次处理完毕，累计补下 %d 个清单（%.0f 秒）"
                  % (fixed_total, time.time() - started))
            return 0
        if not acted:
            sys.stdout.write(".")
            sys.stdout.flush()
        time.sleep(max(1.0, args.interval))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已停止")
