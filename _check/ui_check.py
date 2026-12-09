# -*- coding: utf-8 -*-
"""界面自检：窗口尺寸是否守住工作区、布局在窄/矮窗口下是否可用。

用法：python _check/ui_check.py [tag]
截图输出到 _check/v2_<tag>_*.png，报告写到 _check/report_v2_<tag>.json
"""
import json
import os
import sys

sys.path.insert(0, r"C:\Project\steam_unlock")
os.environ["SM_STEAM_DIR"] = r"C:\Project\steam_unlock\_check\fakesteam"
os.environ["USERPROFILE"] = r"C:\Project\steam_unlock\_check\home"
os.environ["SU_PORT"] = "8799"

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import agent
import app_gui

TAG = sys.argv[1] if len(sys.argv) > 1 else "run"
OUT = r"C:\Project\steam_unlock\_check"

agent.apply_saved_steam_dir()
agent.engine.configure_paths(agent.engine.STEAM_DIR)

QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(app_gui.QSS)
win = app_gui.MainWindow()
win.show()

report = {"dpr": win.devicePixelRatioF(),
          "screen_avail": [win.screen().availableGeometry().width(),
                           win.screen().availableGeometry().height()]}
steps = []


def shot(name):
    win.grab().save(os.path.join(OUT, "v2_%s_%s.png" % (TAG, name)))


class FakeScreen:
    def __init__(self, w, h):
        self._r = QRect(0, 0, w, h)

    def availableGeometry(self):
        return self._r


def check_fit(w, h, label):
    win.screen = lambda: FakeScreen(w, h)
    win._fit_window()
    app.processEvents()
    geo = win.geometry()
    ok = geo.width() <= w and geo.height() <= h
    report.setdefault("fit", []).append({
        "case": label, "work_area": [w, h], "window": [geo.width(), geo.height()],
        "fits": ok, "min": [win.minimumWidth(), win.minimumHeight()],
        "log_expanded": win.log_panel.is_expanded(),
        "wide": win._wide,
        "content_min_w": win.content.minimumSizeHint().width(),
        "viewport_w": win.scroll.viewport().width(),
        "h_scroll_needed": win.content.minimumSizeHint().width() > win.scroll.viewport().width(),
    })
    shot("fit_%dx%d" % (w, h))


def s1():
    shot("default")
    report["window"] = [win.width(), win.height()]
    report["kernel_badge"] = win.b_kernel.text()
    report["key_badge"] = win.b_key.text()
    report["log_visible"] = win.log.isVisible()
    report["log_h"] = win.log.height()


def s2():
    check_fit(1920, 1032, "1920x1080@100%")
    check_fit(1536, 806, "1920x1080@125%")
    check_fit(1280, 648, "1920x1080@150%")
    check_fit(1097, 546, "1920x1080@175%")
    check_fit(960, 513, "1920x1080@200%")
    check_fit(1366, 728, "1366x768@100%")
    check_fit(1093, 580, "1366x768@125%")
    check_fit(910, 472, "1366x768@150%")
    check_fit(780, 400, "1366x768@175%")
    check_fit(683, 340, "1366x768@200%")
    check_fit(1463, 775, "2560x1440@175%")


def s3():
    del win.screen
    win._fit_window()
    win.resize(win.minimumWidth(), win.minimumHeight())
    app.processEvents()
    shot("minimum")
    report["minimum_window"] = [win.width(), win.height()]
    report["min_content_w"] = win.content.minimumSizeHint().width()
    report["min_viewport_w"] = win.scroll.viewport().width()
    report["min_h_scroll_needed"] = (
        win.content.minimumSizeHint().width() > win.scroll.viewport().width())
    for name in ("btn_kernel", "btn_key", "btn_go", "btn_refresh"):
        b = getattr(win, name)
        report["visible_" + name] = b.isVisible()


def s4():
    win.showMaximized()
    app.processEvents()


def s5():
    shot("maximized")
    avail = win.screen().availableGeometry()
    geo = win.geometry()
    report["maximized"] = {"window": [geo.width(), geo.height()],
                           "avail": [avail.width(), avail.height()],
                           "inside_work_area": (geo.width() <= avail.width()
                                                and geo.height() <= avail.height())}
    win.showNormal()
    win.resize(980, 700)
    app.processEvents()


def s6():
    shot("wide")
    report["wide"] = win._wide
    win.log_panel.btn_expand.click()
    app.processEvents()
    report["log_after_toggle_expanded"] = win.log_panel.is_expanded()
    report["log_h_expanded"] = win.log.height()
    win.log_panel.btn_expand.click()
    app.processEvents()
    report["log_after_toggle_collapsed"] = win.log_panel.is_expanded()
    report["log_visible_collapsed"] = win.log.isVisible()
    shot("log_collapsed")
    win.log_panel.btn_expand.click()
    app.processEvents()


def s7():
    win.log_panel.append_lines([
        ("已写入 OpenSteamTool.dll（1024 KB）", "ok"),
        ("[警告] 备份 xinput1_4.dll 失败：拒绝访问", "warn"),
        ("写入 dwmapi.dll 被拒绝，请以管理员身份运行", "error"),
        ("普通信息行", "info"),
    ])
    win._show_result('<b style="color:#146C2E;">完成</b> · 清单 12/12 · 耗时 3.4s<br>'
                     'lua <span style="color:#146C2E;">已写入</span> · 清单落盘 12/12',
                     "ok")
    app.processEvents()


def s8():
    shot("final")
    report["log_lines"] = win.log_panel.count.text()
    json.dump(report, open(os.path.join(OUT, "report_v2_%s.json" % TAG), "w",
                           encoding="utf-8"), ensure_ascii=False, indent=1)
    app.quit()


STEPS = [s1, s2, s3, s4, s5, s6, s7, s8]


def runner():
    if not STEPS:
        return
    STEPS.pop(0)()
    QTimer.singleShot(500, runner)


QTimer.singleShot(1500, runner)
app.exec()
