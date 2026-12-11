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
RESTORE = []
CLEANUP = []


def backup_files():
    out = []
    for d in (agent.engine.LUA_DIR_OST, agent.engine.STPLUGIN_DIR):
        if os.path.isdir(d):
            out += [os.path.join(d, n) for n in os.listdir(d) if ".lua.bak-" in n]
    return out


def restore_fixture():
    """移除步骤会删掉夹具里的 lua；跑完写回去，夹具不会越跑越少。
    逆序写回，同一个文件有多份快照时最早的那份最终生效。"""
    for path, data in reversed(RESTORE):
        try:
            with open(path, "wb") as f:
                f.write(data)
        except Exception as e:
            note("RESTORE_FAIL %s %s" % (path, e))
    del RESTORE[:]
    for path in CLEANUP:
        try:
            os.remove(path)
        except Exception as e:
            note("CLEANUP_FAIL %s %s" % (path, e))
    del CLEANUP[:]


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


def wait(win, expr, tries=40, step=0.25):
    for _ in range(tries):
        if js(win, "return " + expr):
            return True
        time.sleep(step)
    return False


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
    finally:
        restore_fixture()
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
    o1 = js(win, "return document.getElementById('logdock').classList.contains('is-open')")
    h1 = js(win, "return document.querySelector('.log-body').clientHeight")
    js(win, "document.getElementById('btnExpand').click(); return 1")
    time.sleep(0.9)
    o2 = js(win, "return document.getElementById('logdock').classList.contains('is-open')")
    h2 = js(win, "return document.querySelector('.log-body').clientHeight")
    check("日志可展开收起", o1 and not o2 and h1 > h2 > 0,
          "open=%s/%s h0=%s h1=%s h2=%s" % (o1, o2, h0, h1, h2))

    # ---------- 无 Key 入库：搜索 → 确认，应给出失败提示 ----------
    probe = str((agent.list_rows() or [{}])[0].get("appid") or "1942280")
    js(win, """document.getElementById('appInput').value = '%s';
               document.getElementById('btnGo').click(); return 1""" % probe)
    for _ in range(80):
        time.sleep(0.5)
        if js(win, "return document.getElementById('bJob').textContent") != "搜索中":
            break
    js(win, "document.getElementById('btnConfirmGo').click(); return 1")
    for _ in range(80):
        time.sleep(0.5)
        if js(win, "return document.getElementById('bJob').textContent") not in ("提交中", "进行中"):
            break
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
        all: document.getElementById('navLibraryCount').textContent,
        hidden: document.getElementById('page-lib').hidden });""")
    check("库页面有行", lib["rows"] > 0 and not lib["hidden"], lib)
    check("封面/占位都渲染", lib["covers"] + lib["ph"] == lib["rows"],
          "img=%d ph=%d" % (lib["covers"], lib["ph"]))

    slim = js(win, """return JSON.stringify({
        stats: document.querySelectorAll('#page-lib .stats, #page-lib .stat').length,
        note: document.querySelectorAll('.sidebar-note').length,
        drop: document.querySelectorAll('#packageDrop').length,
        read: !!document.getElementById('btnReadFile'),
        help: !!document.getElementById('btnHelp'),
        cols: getComputedStyle(document.getElementById('libList')).gridTemplateColumns.split(' ').length,
        cover: Math.round(document.querySelector('#libList .row-cover, #libList .row-cover-ph').getBoundingClientRect().width) });""")
    check("统计卡与装饰卡已移除",
          slim["stats"] == 0 and slim["note"] == 0 and slim["drop"] == 0
          and slim["read"] and slim["help"], slim)
    check("封面收一档（≥3 列且不小于 160px）",
          slim["cols"] >= 3 and slim["cover"] >= 160,
          "cols=%d cover=%dpx" % (slim["cols"], slim["cover"]))

    js(win, "document.querySelector('#segFilter [data-filter=\"installed\"]').click(); return 1")
    time.sleep(0.4)
    inst = js(win, "return document.querySelectorAll('#libList .row').length")
    js(win, "document.querySelector('#segFilter [data-filter=\"all\"]').click(); return 1")
    time.sleep(0.4)
    allrows = js(win, "return document.querySelectorAll('#libList .row').length")
    check("筛选已安装", 0 < inst < allrows, "installed=%d all=%d" % (inst, allrows))

    target = js(win, "return document.querySelector('#libList .row').dataset.appid")
    js(win, """const s = document.getElementById('searchInput');
               s.value = '%s'; s.dispatchEvent(new Event('input')); return 1""" % target)
    time.sleep(0.4)
    found = js(win, "return document.querySelectorAll('#libList .row').length")
    js(win, """const s = document.getElementById('searchInput');
               s.value = ''; s.dispatchEvent(new Event('input')); return 1""")
    time.sleep(0.4)
    check("搜索按 App ID", found == 1, "appid=%s found=%d" % (target, found))

    # ---------- 右键菜单 ----------
    ctx_id = js(win, "return document.querySelector('#libList .row').dataset.appid")
    js(win, r"""const t = document.querySelector('#libList .row .row-title');
               t.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 300, clientY: 240}));
               return 1""")
    time.sleep(0.4)
    ctx = js(win, """const m = document.getElementById('ctxMenu'); const r = m.getBoundingClientRect();
        return JSON.stringify({
          hidden: m.hidden,
          items: [...m.querySelectorAll('.ctx-item')].map((b) => b.textContent.trim()),
          danger: m.querySelectorAll('.ctx-item.is-danger').length,
          focus: document.activeElement === m.querySelector('.ctx-item'),
          inView: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight });""")
    check("右键菜单在标题上弹出",
          (not ctx["hidden"]) and ctx["items"] == ["查看详情", "获取清单", "打开所在文件夹", "编辑 Lua", "移除"]
          and ctx["danger"] == 1 and ctx["focus"] and ctx["inView"], ctx)
    js(win, "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); return 1")
    time.sleep(0.3)
    check("Esc 关闭右键菜单", js(win, "return document.getElementById('ctxMenu').hidden"))
    js(win, """const t = document.querySelector('#libList .row .row-cover, #libList .row .row-cover-ph');
               t.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 12, clientY: 12}));
               return 1""")
    time.sleep(0.4)
    ctx2 = js(win, """const m = document.getElementById('ctxMenu'); const r = m.getBoundingClientRect();
        return JSON.stringify({ hidden: m.hidden, left: Math.round(r.left), top: Math.round(r.top) });""")
    check("右键菜单在封面上弹出", (not ctx2["hidden"]) and ctx2["left"] >= 0 and ctx2["top"] >= 0, ctx2)
    js(win, "document.querySelector('#ctxMenu [data-ctx=\"detail\"]').click(); return 1")
    wait(win, "!document.getElementById('drawer').hidden")
    dr = js(win, r"""return JSON.stringify({
        hidden: document.getElementById('drawer').hidden,
        inert: document.getElementById('app').inert,
        appid: (document.getElementById('detailBody').textContent.match(/App ID\s*(\d+)/) || [])[1] || '' });""")
    check("右键查看详情打开抽屉", (not dr["hidden"]) and dr["inert"] and dr["appid"] == ctx_id, dr)
    js(win, "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); return 1")
    time.sleep(0.3)
    check("Esc 关闭抽屉",
          js(win, "return document.getElementById('drawer').hidden && !document.getElementById('app').inert"))
    js(win, r"""const t = document.querySelector('#libList .row .row-title');
               t.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 300, clientY: 240}));
               return 1""")
    time.sleep(0.3)

    # ---------- Lua 编辑器 ----------
    js(win, "document.querySelector('#ctxMenu [data-ctx=\"lua\"]').click(); return 1")
    wait(win, "!document.getElementById('luaEditor').hidden")
    ed = js(win, """const t = document.getElementById('luaText');
        return JSON.stringify({
          hidden: document.getElementById('luaEditor').hidden,
          title: document.getElementById('luaTitle').textContent,
          path: document.getElementById('luaPath').textContent,
          lines: t.value.split('\\n').length,
          gutter: document.getElementById('luaGutter').childElementCount,
          inert: document.getElementById('app').inert,
          font: getComputedStyle(t).fontFamily });""")
    check("Lua 编辑器打开",
          (not ed["hidden"]) and ctx_id in ed["path"] and ed["lines"] > 1
          and ed["gutter"] == ed["lines"] and ed["inert"] and "monospace" in ed["font"], ed)
    js(win, r"""const t = document.getElementById('luaText');
               t.value = t.value + 'setManifestid(1, "1234567890123456780")\n';
               t.dispatchEvent(new Event('input')); return 1""")
    time.sleep(0.3)
    grown = js(win, "return document.getElementById('luaGutter').childElementCount")
    mode_js = r"""const t = document.getElementById('luaText');
        return JSON.stringify({ active: /^[ \t]*setManifestid\(/m.test(t.value),
                                commented: /^[ \t]*--[ \t]*setManifestid\(/m.test(t.value),
                                hint: document.getElementById('luaModeHint').textContent });"""
    js(win, "document.getElementById('btnLuaMode').click(); return 1")
    time.sleep(0.3)
    mode_off = js(win, mode_js)
    js(win, "document.getElementById('btnLuaMode').click(); return 1")
    time.sleep(0.3)
    mode_on = js(win, mode_js)
    check("切换版本模式注释/还原",
          grown == ed["lines"] + 1 and mode_off["commented"] and not mode_off["active"]
          and "自动" in mode_off["hint"] and mode_on["active"] and not mode_on["commented"]
          and "固定" in mode_on["hint"],
          "grown=%d off=%s on=%s" % (grown, mode_off, mode_on))
    js(win, "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); return 1")
    time.sleep(0.3)
    check("Esc 关闭编辑器",
          js(win, "return document.getElementById('luaEditor').hidden && !document.getElementById('app').inert"))

    # ---------- 保存 Lua：生成备份 + 重启提示（只点「稍后」，不重启 Steam） ----------
    for d in (agent.engine.LUA_DIR_OST, agent.engine.STPLUGIN_DIR):
        p = os.path.join(d, "%s.lua" % ctx_id)
        if os.path.exists(p):
            with open(p, "rb") as f:
                RESTORE.append((p, f.read()))
    baks_before = set(backup_files())
    js(win, r"""const t = document.querySelector('#libList .row .row-title');
               t.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 300, clientY: 240}));
               return 1""")
    time.sleep(0.3)
    js(win, "document.querySelector('#ctxMenu [data-ctx=\"lua\"]').click(); return 1")
    wait(win, "!document.getElementById('luaEditor').hidden")
    js(win, r"""const t = document.getElementById('luaText');
               t.value = t.value + '-- web_func\n';
               t.dispatchEvent(new Event('input')); return 1""")
    time.sleep(0.2)
    js(win, "document.getElementById('btnLuaSave').click(); return 1")
    wait(win, "document.getElementById('modal').classList.contains('is-open')")
    sv = js(win, """return JSON.stringify({
        open: document.getElementById('modal').classList.contains('is-open'),
        title: document.getElementById('modalTitle').textContent,
        ok: document.getElementById('modalOk').textContent,
        cancel: document.getElementById('modalCancel').textContent,
        info: document.getElementById('modalInfo').textContent,
        editor: document.getElementById('luaEditor').hidden });""")
    new_baks = [p for p in backup_files() if p not in baks_before]
    CLEANUP.extend(new_baks)
    check("保存后提示重启 Steam",
          sv["open"] and "重启 Steam" in sv["title"] and sv["ok"] == "立即重启 Steam"
          and sv["cancel"] == "稍后" and ".lua.bak-" in sv["info"] and sv["editor"]
          and len(new_baks) >= 1, "modal=%s baks=%d" % (sv, len(new_baks)))
    js(win, "document.getElementById('modalCancel').click(); return 1")
    time.sleep(0.8)
    later = js(win, """return JSON.stringify({
        open: document.getElementById('modal').classList.contains('is-open'),
        inert: document.getElementById('app').inert,
        log: document.getElementById('logScroll').textContent.slice(-300) });""")
    check("选「稍后」不重启 Steam",
          (not later["open"]) and (not later["inert"])
          and "已启动 Steam" not in later["log"] and "已结束 Steam" not in later["log"], later)

    # ---------- 移除一行 ----------
    n0 = js(win, "return document.querySelectorAll('#libList .row').length")
    appid = js(win, "return document.querySelector('#libList .row').dataset.appid")
    for d in (agent.engine.LUA_DIR_OST, agent.engine.STPLUGIN_DIR):
        p = os.path.join(d, "%s.lua" % appid)
        if os.path.exists(p):
            with open(p, "rb") as f:
                RESTORE.append((p, f.read()))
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
    rowinfo = js(win, """const r = document.querySelector('#libList .row');
        return JSON.stringify({ title: r.querySelector('.row-title').textContent,
                                appid: r.dataset.appid });""")
    js(win, "document.querySelector('#libList .row [data-act=\"trainer\"]').click(); return 1")
    time.sleep(1.5)
    tr = js(win, """return JSON.stringify({
        page: document.querySelector('#nav .seg-btn.is-active').dataset.page,
        v: document.getElementById('trInput').value });""")
    check("列表入口跳到下载页并预填",
          tr["page"] == "dl" and tr["v"] in (rowinfo["title"], rowinfo["appid"]), tr)

    # ---------- 侧边栏收起 ----------
    nav_js = r"""return JSON.stringify({
        w: innerWidth,
        collapsed: document.getElementById('app').classList.contains('is-nav-collapsed'),
        width: Math.round(document.querySelector('.sidebar').getBoundingClientRect().width),
        text: getComputedStyle(document.querySelector('#nav .seg-btn .nav-text')).display,
        active: document.querySelector('#nav .seg-btn.is-active').dataset.page,
        tip: getComputedStyle(document.querySelector('#nav .seg-btn.is-active'), '::after').content,
        expanded: document.getElementById('btnNavToggle').getAttribute('aria-expanded'),
        stored: (JSON.parse(localStorage.getItem('steam-unlock.preferences.v1') || '{}')).nav });"""
    nav0 = js(win, nav_js)
    js(win, "document.getElementById('btnNavToggle').click(); return 1")
    time.sleep(0.5)
    nav1 = js(win, nav_js)
    check("侧边栏默认展开",
          (not nav0["collapsed"]) and nav0["width"] == 212 and nav0["expanded"] == "true", nav0)
    check("收起成图标栏并保留当前页高亮",
          nav1["collapsed"] and nav1["width"] == 64 and nav1["text"] == "none"
          and nav1["active"] == "dl" and nav1["tip"] == '"工具"'
          and nav1["expanded"] == "false" and nav1["stored"] is True, nav1)

    # ---------- 书签小工具 /go 链路 ----------
    win.load_url("http://127.0.0.1:%d/go?appid=1942280" % agent.PORT)
    time.sleep(3.0)
    go = js(win, """return JSON.stringify({
        v: document.getElementById('appInput').value,
        badge: document.getElementById('bJob').textContent });""")
    check("/go 预填并自动提交", go["v"] == "1942280" and go["badge"] != "空闲", go)

    nav2 = js(win, nav_js)
    check("收起状态刷新后仍在", nav2["collapsed"] and nav2["width"] == 64, nav2)
    js(win, "state.navManual = null; savePrefs(); applyNav(); return 1")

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
