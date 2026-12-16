# -*- coding: utf-8 -*-
"""管理页自检：列表渲染、筛选/排序、名称与封面补全、28+ 条目的浏览密度、
窄窗口不出现横向滚动、按钮接线。

用法：python _check/ui_manage.py
网络全部用假的 http_get 顶替，不会真的访问商店接口。
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, r"C:\Project\steam_unlock")
FAKE = r"C:\Project\steam_unlock\_check\fakesteam"
os.environ["SM_STEAM_DIR"] = FAKE
os.environ["USERPROFILE"] = r"C:\Project\steam_unlock\_check\home"
os.environ["SU_PORT"] = "8798"

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

import agent
import app_gui

OUT = r"C:\Project\steam_unlock\_check"
LUA = os.path.join(FAKE, "config", "lua")
STPL = os.path.join(FAKE, "config", "stplug-in")
CACHE = os.path.join(FAKE, "depotcache")
APPS = os.path.join(FAKE, "steamapps")
for d in (LUA, STPL, CACHE, APPS):
    os.makedirs(d, exist_ok=True)

report = {"unit": {}}
NET_CALLS = []
N = 30                      # 条目数：验证 28+ 个游戏仍然好浏览
APPIDS = [str(100000 + i) for i in range(N)]
NO_COVER = {a for a in APPIDS if a.endswith("7")}     # 这几条故意不给封面


def lua_body(appid, depots):
    lines = ["addappid(%s)" % appid, ""]
    for i, dep in enumerate(depots):
        lines.append('addappid(%s, 1, "%s")' % (dep, "%064x" % (i + 1)))
    lines += ["", "-- Manifests"]
    for i, dep in enumerate(depots):
        lines.append('--addappid(%s, 1, "123456789012345678%d")' % (dep, i))
    return "\n".join(lines) + "\n"


def seed():
    for d in (LUA, STPL, CACHE, APPS):
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
    names = {}
    for i, appid in enumerate(APPIDS):
        depots = [str(int(appid) * 10 + k) for k in range(2 + i % 3)]
        d = STPL if i % 4 == 3 else LUA
        open(os.path.join(d, "%s.lua" % appid), "w", encoding="utf-8").write(
            lua_body(appid, depots))
        # 每 3 个里放 1 个清单没下全的（待补全）
        full = 0 if i % 3 == 2 else len(depots)
        for dep in depots[:full]:
            open(os.path.join(CACHE, "%s_1234567890123456780.manifest" % dep),
                 "wb").write(b"x")
        if i % 3 == 0:      # 已安装
            open(os.path.join(APPS, "appmanifest_%s.acf" % appid), "w",
                 encoding="utf-8").write(
                '"AppState"\n{\n\t"appid"\t\t"%s"\n\t"name"\t\t"本地名 %s"\n'
                '\t"StateFlags"\t\t"4"\n\t"SizeOnDisk"\t\t"%d"\n'
                '\t"buildid"\t\t"99887766"\n}\n'
                % (appid, appid, (i + 1) * 1073741824))
        if i % 5 == 0:
            names[appid] = "记住的名字 %s" % appid
    st = agent.engine.load_state()
    st["names"] = names
    agent.engine.save_state(st)
    if os.path.isdir(agent.COVER_DIR):
        shutil.rmtree(agent.COVER_DIR, ignore_errors=True)


agent.apply_saved_steam_dir()
agent.engine.configure_paths(agent.engine.STEAM_DIR)
seed()

QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(app_gui.QSS)

# ---- 造一张真 JPEG，冒充商店封面 ----
img = QImage(460, 215, QImage.Format_RGB32)
img.fill(QColor("#2B5D8C"))
JPG = os.path.join(OUT, "_cover_sample.jpg")
img.save(JPG, "JPG")
JPEG_BYTES = open(JPG, "rb").read()
report["unit"]["jpeg_bytes"] = len(JPEG_BYTES)


def fake_http_get(url, timeout=45, retries=3, quiet=False):
    NET_CALLS.append(url)
    if "appdetails" in url:
        appid = url.split("appids=")[1].split("&")[0]
        if appid == "404404":
            return 404, b"{}"
        payload = {appid: {"success": True, "data": {
            "name": "Store Name %s" % appid,
            "header_image": "https://example.invalid/%s.jpg" % appid}}}
        return 200, json.dumps(payload).encode("utf-8")
    if url.endswith(".jpg"):
        return 200, JPEG_BYTES
    return 404, b""


agent.engine.http_get = fake_http_get

# ---- 业务层单测：fetch_meta ----
meta = agent.fetch_meta(["4242", "404404"])
st = agent.engine.load_state()
report["unit"]["fetch_name"] = meta["4242"]["name"]
report["unit"]["fetch_cover_saved"] = bool(meta["4242"]["cover"]
                                           and os.path.exists(meta["4242"]["cover"]))
report["unit"]["name_in_state"] = (st.get("names") or {}).get("4242")
report["unit"]["miss_stays_empty"] = (not meta["404404"]["name"]
                                      and not meta["404404"]["cover"])
NET_CALLS.clear()
again = agent.fetch_meta(["4242"])
report["unit"]["cached_no_network"] = (len(NET_CALLS) == 0
                                       and again["4242"]["name"] == "Store Name 4242")
report["unit"]["cover_file_in_list"] = bool(agent.cover_file("4242"))
report["unit"]["limit"] = len(agent.fetch_meta(["11", "12", "13"], limit=2))
seed()   # 清掉单测写进去的封面，界面阶段全部走补全


# ---- 界面阶段：fetch_meta 换成不联网的桩 ----
def stub_fetch_meta(appids, limit=12):
    out = {}
    for appid in list(appids or [])[:limit]:
        path = os.path.join(agent.COVER_DIR, "%s.jpg" % appid)
        os.makedirs(agent.COVER_DIR, exist_ok=True)
        if appid not in NO_COVER:
            shutil.copyfile(JPG, path)
        out[str(appid)] = {"name": "商店名 %s" % appid, "cover": path}
    return out


agent.fetch_meta = stub_fetch_meta

win = app_gui.MainWindow()
win.show()


def pump(n=12, dt=0.05):
    for _ in range(n):
        app.processEvents()
        time.sleep(dt)


def shot(name):
    win.grab().save(os.path.join(OUT, "manage_%s.png" % name))


def rows():
    return [win.page_manage.box.itemAt(i).widget()
            for i in range(win.page_manage.box.count())
            if hasattr(win.page_manage.box.itemAt(i).widget(), "appid")]


def titles():
    return [w.title.text() for w in rows()]


def s1():
    win.btn_tab_lib.click()
    pump()


def s2():
    pm = win.page_manage
    rs = rows()
    report["rows"] = len(rs)
    report["titles"] = titles()[:6]
    report["summary"] = pm.summary.text()
    report["filters"] = {k: b.text() for k, b in pm.seg_filter.buttons.items()}
    report["sorts"] = {k: b.text() for k, b in pm.seg_sort.buttons.items()}
    report["covers"] = sum(1 for w in rs if not w.cover._pix.isNull())
    report["placeholders"] = sum(1 for w in rs if w.cover._pix.isNull())
    report["cover_size"] = [[rs[0].cover.width(), rs[0].cover.height()]] if rs else []
    report["row_h"] = [w.height() for w in rs[:3]]
    report["row_min"] = ([rs[0].minimumSizeHint().width(),
                          rs[0].minimumSizeHint().height()] if rs else None)
    report["missing_meta_after"] = pm.missing_meta()
    report["h_scroll_needed"] = (pm.minimumSizeHint().width()
                                 > win.scroll_lib.viewport().width())
    report["btn_visible"] = [(w.btn_update.isVisible(), w.btn_remove.isVisible())
                             for w in rs[:3]]
    sa = win.scroll_lib
    report["scroll"] = {
        "viewport_h": sa.viewport().height(),
        "widget_h": pm.height(),
        "hint_h": pm.sizeHint().height(),
        "min_h": pm.minimumSizeHint().height(),
        "vbar_max": sa.verticalScrollBar().maximum(),
        "visible_rows": sa.viewport().height() // (rs[0].height() if rs else 1),
    }
    report["bar_min_w"] = pm.bar.minimumSize().width()
    shot("default")


def s3():
    pm = win.page_manage
    seg = pm.seg_filter
    seg.buttons["missing"].click()
    pump(4)
    report["filter_missing"] = len(rows())
    seg.buttons["installed"].click()
    pump(4)
    report["filter_installed"] = len(rows())
    seg.buttons["todo"].click()
    pump(4)
    report["filter_todo"] = len(rows())
    seg.buttons["all"].click()
    pump(4)
    report["filter_all"] = len(rows())
    srt = pm.seg_sort
    srt.buttons["name"].click()
    pump(4)
    report["sort_name"] = titles()[:3]
    srt.buttons["size"].click()
    pump(4)
    report["sort_size"] = titles()[:3]
    srt.buttons["recent"].click()
    pump(4)
    report["sort_recent"] = titles()[:3]
    shot("sorted")
    win.resize(520, 460)
    pump(4)


def s4():
    pm = win.page_manage
    report["narrow_window"] = [win.width(), win.height()]
    report["narrow_h_scroll_needed"] = (pm.minimumSizeHint().width()
                                        > win.scroll_lib.viewport().width())
    report["narrow_bar_fits"] = pm.bar.minimumSize().width() <= pm.surface.width()
    report["narrow_buttons_visible"] = [(w.btn_update.isVisible(),
                                         w.btn_remove.isVisible()) for w in rows()[:3]]
    report["narrow_row_h"] = [w.height() for w in rows()[:3]]
    shot("narrow")
    win.resize(980, 700)
    pump(4)


def s5():
    # 更新按钮：没有 Key 时应记录错误并保持行可用
    rows()[0].btn_update.click()
    pump(4)


def s6():
    report["update_no_key_logged"] = "API Key" in win.log.toPlainText()
    report["row_enabled_after_fail"] = rows()[0].btn_update.isEnabled()
    ok, _steps = agent.remove_game(APPIDS[0])
    report["remove_ok"] = ok
    win._load_manage()
    pump(8)


def s7():
    report["rows_after_remove"] = len(rows())
    win.icons.refresh()
    report["icons_refresh_ok"] = True
    win.page_manage.set_rows([])
    pump(4)


def s8():
    report["empty_visible"] = win.page_manage.empty.isVisible()
    report["empty_text"] = win.page_manage.empty.text()
    report["bar_disabled_when_empty"] = not win.page_manage.bar_widget.isEnabled()
    shot("empty")
    win.btn_tab_home.click()
    pump(4)


def s9():
    report["home_active"] = not win._on_manage
    report["home_rows_ok"] = win.card_add.isVisible()
    shot("home")
    json.dump(report, open(os.path.join(OUT, "report_manage.json"), "w",
                           encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    app.quit()


STEPS = [s1, s2, s3, s4, s5, s6, s7, s8, s9]


def runner():
    """一步一步跑：上一步彻底结束后才排下一步，避免定时器在 pump 里嵌套触发。"""
    if not STEPS:
        app.quit()
        return
    STEPS.pop(0)()
    QTimer.singleShot(600, runner)


QTimer.singleShot(1200, runner)
app.exec()
