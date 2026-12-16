# -*- coding: utf-8 -*-
r"""工坊 / 更新清单自动修补（后台线程）

背景
----
Steam 下载前要向服务器申请「manifest request code」。没有真授权时这一步必然失败，
界面表现为「内容仍然处于加密状态」或「无互联网连接」，日志里是：

    BYldRequestDepotManifest(App: X, Depot: Y, Manifest: Z, ...)
    : Failed to get manifest request code, 'Access Denied'

但如果 depotcache 里已经有那份清单，Steam 就跳过申请，直接去 CDN 拉内容——
CDN 拉内容不需要拥有证明。所以把清单提前放进本地，就能让下载正常进行。

这一点对游戏本体更新和创意工坊物品同样成立（实测：4348910 的 7 个物品、
杀塔2 的工坊与更新，都是补完清单后立刻转为 Downloading）。

本模块只做一件事：盯着 content_log，把失败行里的 depot+gid 补下来。
不含任何前端逻辑；对外只有 start / stop / status / set_enabled。
"""

import os
import re
import threading
import time
from collections import deque

import steam_manifest_cli as engine

LINE_RE = re.compile(
    r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\].*?"
    r"BYldRequestDepotManifest\(App: (\d+), Depot: (\d+), Manifest: (\d+), branch: ([^)]*)\)"
    r": Failed to get manifest request code",
    re.S)

TAIL_BYTES = 600 * 1024

# 清单库收录新物品有延迟（几分钟到几小时），所以不能"试几次就放弃"。
# 第一次立刻试，之后按下面的间隔退避，单条最多试 MAX_TRIES 次。
RETRY_DELAYS = [0, 20, 45, 90, 180, 300, 600, 900, 1800]
MAX_TRIES = 12


def _read_tail(path, nbytes=TAIL_BYTES):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > nbytes:
                f.seek(size - nbytes)
                f.readline()
            return f.read().decode("utf-8", "replace")
    except Exception:
        return ""


class WorkshopWatcher(threading.Thread):
    def __init__(self, interval=4.0, since_min=20, keep_events=40):
        super().__init__(name="workshop-watch", daemon=True)
        self.interval = max(1.0, float(interval))
        self.since_min = since_min
        self.keep = keep_events
        self._stop_evt = threading.Event()
        self._lock = threading.Lock()
        self._done = set()
        self._tries = {}
        self._next_at = {}
        self.enabled = True
        self.fixed = 0
        self.failed = 0
        self.scans = 0
        self.events = deque(maxlen=keep_events)
        self.started_at = time.time()

    # ---------- 对外 ----------
    def stop(self):
        self._stop_evt.set()

    def status(self):
        with self._lock:
            return {
                "enabled": self.enabled,
                "running": self.is_alive() and not self._stop_evt.is_set(),
                "fixed": self.fixed,
                "failed": self.failed,
                "scans": self.scans,
                "since_h": round((time.time() - self.started_at) / 3600, 2),
                "events": list(self.events),
            }

    # ---------- 内部 ----------
    def _log(self, kind, msg, **extra):
        ev = {"t": time.strftime("%H:%M:%S"), "kind": kind, "msg": msg}
        ev.update(extra)
        with self._lock:
            self.events.append(ev)

    def _scan(self, since_ts):
        log = os.path.join(engine.STEAM_DIR, "logs", "content_log.txt")
        text = _read_tail(log)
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

    def run(self):
        cut = int(time.time()) - self.since_min * 60
        while not self._stop_evt.is_set():
            if self.enabled:
                try:
                    self._step(cut)
                except Exception as e:  # 线程不能死
                    self._log("error", "监听异常：%s" % e)
                self.scans += 1
                cut = int(time.time()) - self.since_min * 60
            self._stop_evt.wait(self.interval)

    def _step(self, since_ts):
        state = engine.load_state()
        key = (state.get("apikey") or "").strip()
        # 没有 Key 也继续：dl_one 会回退到「provider 取码 + Steam CDN」
        for app, depot, gid, branch, _ts in self._scan(since_ts):
            k = "%s_%s" % (depot, gid)
            if k in self._done:
                continue
            tries = self._tries.get(k, 0)
            if tries >= MAX_TRIES:
                continue
            if time.time() < self._next_at.get(k, 0):
                continue
            path = os.path.join(engine.DEFAULT_DIR, "%s_%s.manifest" % (depot, gid))
            if os.path.exists(path):
                self._done.add(k)
                continue
            st, size, _p = engine.dl_one(key, depot, gid, engine.DEFAULT_DIR)
            if st == "ok":
                self._done.add(k)
                self.fixed += 1
                self._log("fixed", "补好清单", app=app, depot=depot, gid=gid,
                          kb=round((size or 0) / 1024))
            elif st == "skip":
                self._done.add(k)
            else:
                self._tries[k] = tries + 1
                delay = RETRY_DELAYS[min(tries + 1, len(RETRY_DELAYS) - 1)]
                self._next_at[k] = time.time() + delay
                self.failed += 1
                self._log("failed", "清单暂未收录，%d 秒后重试" % delay,
                          depot=depot, gid=gid, attempt=tries + 1, why=st[:40])


_W = None
_LOCK = threading.Lock()


def start(interval=4.0, since_min=20):
    """幂等启动。已启动则直接返回现有实例。"""
    global _W
    with _LOCK:
        if _W is not None and _W.is_alive() and not _W._stop_evt.is_set():
            return _W
        _W = WorkshopWatcher(interval=interval, since_min=since_min)
        _W.start()
        return _W


def stop():
    global _W
    with _LOCK:
        if _W is not None:
            _W.stop()
            _W = None


def status():
    w = _W
    if w is None:
        return {"enabled": False, "running": False, "fixed": 0, "failed": 0,
                "scans": 0, "since_h": 0.0, "events": [], "msg": "未启动"}
    return w.status()


def set_enabled(on):
    w = _W
    if w is None:
        return status()
    w.enabled = bool(on)
    return w.status()
