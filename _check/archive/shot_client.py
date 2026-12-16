# -*- coding: utf-8 -*-
"""内核卡片「客户端版本」区块的截图自检。

用法：python _check/shot_client.py [tag]
"""
import os
import sys

sys.path.insert(0, r"C:\Project\steam_unlock")
os.environ["SM_STEAM_DIR"] = r"C:\Project\steam_unlock\_check\fakesteam"
os.environ["USERPROFILE"] = r"C:\Project\steam_unlock\_check\home"
os.environ["SU_PORT"] = "8799"

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import agent  # noqa: E402
import app_gui  # noqa: E402

TAG = sys.argv[1] if len(sys.argv) > 1 else "client"
OUT = r"C:\Project\steam_unlock\_check"
WIN_W = int(os.environ.get("SU_W", "1160"))
WIN_H = int(os.environ.get("SU_H", "900"))

agent.apply_saved_steam_dir()
agent.engine.configure_paths(agent.engine.STEAM_DIR)

QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(app_gui.QSS)
win = app_gui.MainWindow()
win.show()
win.resize(WIN_W, WIN_H)


def s1():
    win.refresh_health()


def s2():
    bar = win.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    app.processEvents()


def s3():
    win.grab().save(os.path.join(OUT, "v2_%s_full.png" % TAG))
    card = win.v_client.parentWidget()
    while card is not None and card.objectName() != "card":
        card = card.parentWidget()
    if card is None:
        card = win.v_client.parentWidget()
    card.grab().save(os.path.join(OUT, "v2_%s_card.png" % TAG))
    print("client_text=%r" % win.v_client.text())
    print("btn_client_enabled=%s text=%r" % (win.btn_client.isEnabled(),
                                             win.btn_client.text()))
    print("btn_rollback_enabled=%s text=%r" % (win.btn_rollback.isEnabled(),
                                               win.btn_rollback.text()))
    print("scroll_max=%d viewport_h=%d content_h=%d" % (
        win.scroll.verticalScrollBar().maximum(),
        win.scroll.viewport().height(), win.content.height()))
    print("hscroll_needed=%s" % (
        win.scroll.horizontalScrollBar().maximum() > 0))
    app.quit()


STEPS = [s1, s2, s3]


def runner():
    if not STEPS:
        return
    STEPS.pop(0)()
    QTimer.singleShot(700, runner)


QTimer.singleShot(1500, runner)
app.exec()
