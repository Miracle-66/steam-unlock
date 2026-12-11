# -*- coding: utf-8 -*-
"""webui 截图自检：起一个无窗口的后端，用无头 Edge 按不同窗口尺寸/DPR 截图。

用法：python _check/web_shot.py [tag]
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = r"C:\Project\steam_unlock"
OUT = os.path.join(ROOT, "_check")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 8801
TAG = sys.argv[1] if len(sys.argv) > 1 else "web"

ENV = dict(os.environ)
ENV["SM_STEAM_DIR"] = os.path.join(OUT, "fakesteam")
ENV["USERPROFILE"] = os.path.join(OUT, "home")
ENV["SU_PORT"] = str(PORT)
ENV["SU_NO_GUI"] = "1"

# (名称, 宽, 高, DPR)
SHOTS = [
    ("default", 1147, 803, 1.0),
    ("min", 520, 460, 1.0),
    ("narrow", 700, 560, 1.0),
    ("auto", 880, 700, 1.0),
    ("wide", 1920, 1032, 1.0),
    ("dpr175", 1147, 803, 1.75),
    ("dpr200", 1147, 803, 2.0),
]


def wait_health(timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/api/health" % PORT,
                                        timeout=2) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            time.sleep(0.3)
    return None


def shot(name, w, h, dpr, url=None):
    out = os.path.join(OUT, "w_%s_%s.png" % (TAG, name))
    if os.path.exists(out):
        os.remove(out)
    prof = os.path.join(OUT, "_edgeprof_%s_%s" % (TAG, name))
    cmd = [
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-first-run", "--no-default-browser-check",
        "--user-data-dir=" + prof,
        "--window-size=%d,%d" % (w, h),
        "--force-device-scale-factor=%s" % dpr,
        "--virtual-time-budget=6000",
        "--screenshot=" + out,
        url or ("http://127.0.0.1:%d/" % PORT),
    ]
    err = ""
    for attempt in range(2):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            err = p.stderr or ""
            break
        except subprocess.TimeoutExpired:
            err = "timeout after 90s (attempt %d)" % (attempt + 1)
    ok = os.path.exists(out) and os.path.getsize(out) > 1000
    print("%-9s %4dx%-4d dpr=%-4s -> %s %s" % (name, w, h, dpr,
                                               "OK" if ok else "FAIL",
                                               os.path.getsize(out) if ok else
                                               err[:200]))
    return ok


def main():
    srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "agent.py")],
                           env=ENV, cwd=ROOT, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
    try:
        h = wait_health()
        if not h:
            print("BACKEND_FAILED")
            print(srv.stdout.read()[:3000])
            return 2
        print("health steam_ok=%s kernel=%s" % (h.get("steam_ok"),
                                                (h.get("kernel") or {}).get("ready")))
        ok = True
        for name, w, hh, dpr in SHOTS:
            ok = shot(name, w, hh, dpr) and ok
        # 库页面
        ok = shot("lib", 1147, 803, 1.0,
                  "http://127.0.0.1:%d/?page=lib" % PORT) and ok
        ok = shot("libwide", 1920, 1032, 1.0,
                  "http://127.0.0.1:%d/?page=lib" % PORT) and ok
        # 下载页面
        ok = shot("dl", 1147, 803, 1.0,
                  "http://127.0.0.1:%d/?page=dl" % PORT) and ok
        ok = shot("dlmin", 520, 460, 1.0,
                  "http://127.0.0.1:%d/?page=dl" % PORT) and ok
        print("ALL_OK" if ok else "SOME_FAILED")
        return 0 if ok else 1
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()


if __name__ == "__main__":
    sys.exit(main())
