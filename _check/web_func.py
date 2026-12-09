# -*- coding: utf-8 -*-
"""webui 功能自检：真的开一个 pywebview 窗口，点遍主要动作，核对界面和后端结果。

用法：python _check/web_func.py
"""
import ctypes
from ctypes import wintypes
import json
import os
import sys
import threading
import time

ROOT = r"C:\Project\steam_unlock"
sys.path.insert(0, ROOT)
os.environ["SM_STEAM_DIR"] = os.path.join(ROOT, "_check", "fakesteam")
os.environ["USERPROFILE"] = os.path.join(ROOT, "_check", "home")
os.environ["SU_PORT"] = "8805"

import agent      # noqa: E402
import app_web    # noqa: E402

LOGFILE = os.path.join(ROOT, "webui.log")
PROG = os.path.join(ROOT, "_check", "_webfunc.log")
RESULTS = []


def note(msg):
    with open(PROG, "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
        f.flush()


def check(name, ok, extra=""):
    RESULTS.append(bool(ok))
    note("CHECK %s %s %s" % (name, "PASS" if ok else "FAIL", extra))
    print("%-30s %s %s" % (name, "PASS" if ok else "FAIL", extra), flush=True)


def js(win, body):
    note("JS> " + " ".join(body.split())[:90])
    r = win.evaluate_js("JSON.stringify((() => {%s})())" % body)
    note("JS< %r" % (r if not isinstance(r, str) else r[:90]))
    val = json.loads(r) if isinstance(r, str) else r
    if isinstance(val, str) and val[:1] in ("{", "["):
        try:
            val = json.loads(val)
        except Exception:
            pass
    return val


def rect(hwnd):
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def driver():
    import webview
    win = None
    for _ in range(150):
        if webview.windows:
            win = webview.windows[0]
            break
        time.sleep(0.1)
    if win is None:
        check("窗口创建", False, "pywebview 没有窗口")
        return
    try:
        steps(win)
    except Exception as e:
        import traceback
        note("DRIVER_ERROR " + traceback.format_exc())
        check("驱动脚本无异常", False, repr(e)[:200])
    try:
        win.destroy()
    except Exception:
        pass


def steps(win):
    for _ in range(120):
        try:
            if js(win, "return document.readyState") == "complete":
                break
        except Exception:
            pass
        time.sleep(0.25)
    time.sleep(2.5)          # 等 _decorate 摆好窗口、health 回来

    # ---------- 窗口位置 / 图标 ----------
    hwnd = ctypes.windll.user32.FindWindowW(None, app_web.TITLE)
    check("窗口句柄", bool(hwnd))
    if hwnd:
        l, t, w, h = rect(hwnd)
        wl, wt, ww, wh = app_web.work_area()
        inside = l >= wl and t >= wt and l + w <= wl + ww and t + h <= wt + wh
        check("窗口在工作区内", inside, "rect=%s work=%s" % ((l, t, w, h), (wl, wt, ww, wh)))
        ew, eh = app_web._outer_size()
        check("窗口尺寸符合推导", abs(w - ew) <= 2 and abs(h - eh) <= 2,
              "want=%dx%d got=%dx%d" % (ew, eh, w, h))
        big = ctypes.windll.user32.SendMessageW(hwnd, 0x007F, 1, 0)   # WM_GETICON
        check("窗口图标已设置", bool(big))

    # ---------- 基础渲染 ----------
    base = js(win, """
      const c = document.getElementById('btnClient').getBoundingClientRect();
      const m = document.getElementById('main');
      return JSON.stringify({
        w: innerWidth, h: innerHeight, dpr: devicePixelRatio,
        icons: document.querySelectorAll('svg.ico').length,
        hscroll: document.documentElement.scrollWidth > innerWidth || m.scrollWidth > m.clientWidth + 1,
        clientBottom: Math.round(c.bottom), clientVisible: c.bottom <= innerHeight && c.top >= 0,
        clientText: document.getElementById('btnClientText').textContent,
        vdir: document.getElementById('vDir').textContent,
        admin: document.getElementById('dAdmin').className,
        kernel: document.getElementById('bKernel').textContent,
        logCount: document.getElementById('logCount').textContent,
      });""")
    check("DPR 与窗口一致", abs(base["dpr"] - (app_web._dpr() or 1)) < 0.01,
          "js=%s win32=%s" % (base["dpr"], app_web._dpr()))
    check("图标已注水", base["icons"] >= 20, "svg=%d" % base["icons"])
    check("无横向滚动", not base["hscroll"])
    check("降级按钮首屏可见", base["clientVisible"],
          "bottom=%d h=%d" % (base["clientBottom"], base["h"]))
    check("降级按钮文案", base["clientText"] == "回退到 2026-05 客户端", base["clientText"])
    check("Steam 目录已回显", "fakesteam" in base["vdir"], base["vdir"])
    check("管理员圆点着色", "ok" in base["admin"] or "warn" in base["admin"], base["admin"])

    # ---------- 客户端弹层（只开不点确认，不真的下载） ----------
    before = len(agent.JOBS)
    js(win, "document.getElementById('btnClient').click(); return 1")
    time.sleep(0.5)
    md = js(win, """return JSON.stringify({
        open: document.getElementById('modal').classList.contains('is-open'),
        title: document.getElementById('modalTitle').textContent,
        ok: document.getElementById('modalOk').textContent });""")
    check("客户端确认弹层", md["open"] and "2026-05" in md["title"], md)
    js(win, "document.getElementById('modalCancel').click(); return 1")
    time.sleep(0.4)
    closed = js(win, "return document.getElementById('modal').classList.contains('is-open')")
    check("取消后弹层关闭且未起任务", (not closed) and len(agent.JOBS) == before)

    # ---------- 开关 ----------
    js(win, "document.getElementById('tgKill').click(); return 1")
    time.sleep(0.2)
    on = js(win, "return document.getElementById('tgKill').getAttribute('aria-checked')")
    js(win, "document.getElementById('tgKill').click(); return 1")
    time.sleep(0.2)
    off = js(win, "return document.getElementById('tgKill').getAttribute('aria-checked')")
    check("开关可切换", on == "true" and off == "false", "%s/%s" % (on, off))

    # ---------- 书签折叠 ----------
    js(win, "document.querySelector('.fold > summary').click(); return 1")
    time.sleep(0.3)
    opened = js(win, "return document.querySelector('.fold').open")
    js(win, "document.querySelector('.fold > summary').click(); return 1")
    time.sleep(0.3)
    check("书签小工具可折叠", opened and not js(win, "return document.querySelector('.fold').open"))

    # ---------- 安装内核（本机 Steam 在跑时后端会拒绝，这是正确行为） ----------
    js(win, "document.getElementById('btnKernel').click(); return 1")
    for _ in range(60):
        time.sleep(0.5)
        if not js(win, "return document.getElementById('btnKernel').disabled"):
            break
    st = agent.kernel_state()
    badge = js(win, "return document.getElementById('bKernel').textContent")
    logtext = js(win, "return document.getElementById('logScroll').textContent")
    refused = "Steam 正在运行" in logtext
    check("安装内核有明确结果",
          st["ready"] or refused,
          "ready=%s refused=%s badge=%s" % (st["ready"], refused, badge))
    check("安装后按钮恢复", not js(win, "return document.getElementById('btnKernel').disabled"))
    if st["ready"]:
        check("内核徽标更新", badge not in ("未安装", "—"), badge)

    # ---------- 日志 dock ----------
    lc = js(win, """return JSON.stringify({
        count: document.getElementById('logCount').textContent,
        lines: document.querySelectorAll('#logScroll > *').length });""")
    check("日志有内容", lc["lines"] > 0, lc)
    h0 = js(win, "return document.querySelector('.log-body').clientHeight")
    js(win, "document.getElementById('btnExpand').click(); return 1")
    time.sleep(0.9)
    h1 = js(win, "return document.querySelector('.log-body').clientHeight")
    js(win, "document.getElementById('btnExpand').click(); return 1")
    time.sleep(0.9)
    h2 = js(win, "return document.querySelector('.log-body').clientHeight")
    check("日志可展开收起", h1 != h0 and h2 == h0,
          "h0=%s h1=%s h2=%s" % (h0, h1, h2))

    # ---------- 无 Key 入库：应给出失败提示 ----------
    js(win, """document.getElementById('appInput').value = '1942280';
               document.getElementById('btnGo').click(); return 1""")
    time.sleep(2.0)
    add = js(win, """return JSON.stringify({
        badge: document.getElementById('bJob').textContent,
        result: document.getElementById('result').hidden ? '' :
                document.getElementById('resultText').textContent,
        btn: document.getElementById('btnGo').disabled });""")
    check("无 Key 入库给出提示",
          (add["badge"] == "失败" or add["result"]) and "来源不被允许" not in add["result"],
          add)

    # ---------- 库页面 ----------
    js(win, "document.querySelector('#nav [data-page=\"lib\"]').click(); return 1")
    for _ in range(40):
        time.sleep(0.4)
        n = js(win, "return document.querySelectorAll('#libList .row').length")
        if n:
            break
    lib = js(win, """return JSON.stringify({
        rows: document.querySelectorAll('#libList .row').length,
        covers: document.querySelectorAll('#libList img.row-cover').length,
        ph: document.querySelectorAll('#libList .row-cover-ph').length,
        all: document.getElementById('stAll').textContent,
        hidden: document.getElementById('page-lib').hidden });""")
    check("库页面有行", lib["rows"] > 0 and not lib["hidden"], lib)
    check("封面/占位都渲染", lib["covers"] + lib["ph"] == lib["rows"],
          "img=%d ph=%d" % (lib["covers"], lib["ph"]))

    js(win, "document.querySelector('#segFilter [data-filter=\"installed\"]').click(); return 1")
    time.sleep(0.4)
    inst = js(win, "return document.querySelectorAll('#libList .row').length")
    js(win, "document.querySelector('#segFilter [data-filter=\"all\"]').click(); return 1")
    time.sleep(0.4)
    allrows = js(win, "return document.querySelectorAll('#libList .row').length")
    check("筛选已安装", 0 < inst < allrows, "installed=%d all=%d" % (inst, allrows))

    js(win, """const s = document.getElementById('searchInput');
               s.value = '100027'; s.dispatchEvent(new Event('input')); return 1""")
    time.sleep(0.4)
    found = js(win, "return document.querySelectorAll('#libList .row').length")
    js(win, """const s = document.getElementById('searchInput');
               s.value = ''; s.dispatchEvent(new Event('input')); return 1""")
    time.sleep(0.4)
    check("搜索按 App ID", found == 1, "found=%d" % found)

    # ---------- 移除一行 ----------
    n0 = js(win, "return document.querySelectorAll('#libList .row').length")
    appid = js(win, "return document.querySelector('#libList .row').dataset.appid")
    js(win, "document.querySelector('#libList .row [data-act=\"remove\"]').click(); return 1")
    time.sleep(0.5)
    mo = js(win, """return JSON.stringify({
        open: document.getElementById('modal').classList.contains('is-open'),
        title: document.getElementById('modalTitle').textContent,
        text: document.getElementById('modalText').textContent });""")
    check("移除确认弹层", mo["open"] and appid in mo["text"], mo)
    js(win, "document.getElementById('modalOk').click(); return 1")
    for _ in range(40):
        time.sleep(0.4)
        n1 = js(win, "return document.querySelectorAll('#libList .row').length")
        if n1 and n1 != n0:
            break
    check("移除后列表减少", n1 == n0 - 1, "%d -> %d (appid %s)" % (n0, n1, appid))

    # ---------- 下载页 ----------
    js(win, "document.querySelector('#nav [data-page=\"dl\"]').click(); return 1")
    time.sleep(1.5)
    dl = js(win, """return JSON.stringify({
        hidden: document.getElementById('page-dl').hidden,
        nav: document.querySelector('#nav .seg-btn.is-active').dataset.page,
        done: document.querySelectorAll('#trDone .trow').length,
        watch: document.getElementById('bWatch').textContent,
        hscroll: document.getElementById('main').scrollWidth >
                 document.getElementById('main').clientWidth + 1 });""")
    api_rows = len(agent.trainer_rows())
    check("下载页可打开", (not dl["hidden"]) and dl["nav"] == "dl", dl)
    check("已下载列表与后端一致", dl["done"] == api_rows,
          "ui=%d api=%d" % (dl["done"], api_rows))
    check("下载页无横向滚动", not dl["hscroll"], dl["hscroll"])

    # ---------- 库列表「修改器」入口 ----------
    js(win, "document.querySelector('#nav [data-page=\"lib\"]').click(); return 1")
    for _ in range(40):
        time.sleep(0.4)
        if js(win, "return document.querySelectorAll('#libList .row').length"):
            break
    rowname = js(win, "return document.querySelector('#libList .row .row-title').textContent")
    js(win, "document.querySelector('#libList .row [data-act=\"trainer\"]').click(); return 1")
    time.sleep(1.5)
    tr = js(win, """return JSON.stringify({
        page: document.querySelector('#nav .seg-btn.is-active').dataset.page,
        v: document.getElementById('trInput').value });""")
    check("列表入口跳到下载页并预填", tr["page"] == "dl" and tr["v"] == rowname, tr)

    # ---------- 书签小工具 /go 链路 ----------
    win.load_url("http://127.0.0.1:%d/go?appid=1942280" % agent.PORT)
    time.sleep(3.0)
    go = js(win, """return JSON.stringify({
        v: document.getElementById('appInput').value,
        badge: document.getElementById('bJob').textContent });""")
    check("/go 预填并自动提交", go["v"] == "1942280" and go["badge"] != "空闲", go)

    # ---------- 前端报错回传 ----------
    errs = ""
    if os.path.exists(LOGFILE):
        with open(LOGFILE, encoding="utf-8", errors="replace") as f:
            errs = f.read().strip()
    check("前端无 JS 报错", not errs, errs[:300])

    try:
        win.destroy()
    except Exception:
        pass


def main():
    if os.path.exists(LOGFILE):
        os.remove(LOGFILE)
    if os.path.exists(PROG):
        os.remove(PROG)
    note("start")
    agent.apply_saved_steam_dir()
    agent.engine.configure_paths(agent.engine.STEAM_DIR)
    srv = agent.ThreadingHTTPServer((agent.HOST, agent.PORT), agent.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=driver, daemon=True).start()

    def watchdog():
        time.sleep(240)
        note("WATCHDOG 超时，强制退出")
        os._exit(3)

    threading.Thread(target=watchdog, daemon=True).start()
    app_web.run(srv)
    time.sleep(0.5)
    bad = RESULTS.count(False)
    note("finish PASS %d FAIL %d" % (len(RESULTS) - bad, bad))
    print("=" * 50)
    print("PASS %d / FAIL %d" % (len(RESULTS) - bad, bad))
    sys.stdout.flush()
    os._exit(1 if bad or not RESULTS else 0)


if __name__ == "__main__":
    main()
