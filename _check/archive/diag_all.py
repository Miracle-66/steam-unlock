# -*- coding: utf-8 -*-
"""诊断：各窗口尺寸下三张卡片是否被压缩/裁切。"""
import os
import sys

sys.path.insert(0, r"C:\Project\steam_unlock")
os.environ["SM_STEAM_DIR"] = r"C:\Project\steam_unlock\_check\fakesteam"
os.environ["USERPROFILE"] = r"C:\Project\steam_unlock\_check\home"
os.environ["SU_PORT"] = "8799"

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import agent
import app_gui

agent.apply_saved_steam_dir()
agent.engine.configure_paths(agent.engine.STEAM_DIR)

QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(app_gui.QSS)
win = app_gui.MainWindow()
win.show()

CARDS = ("card_add", "card_kernel", "card_key")


def check(tag):
    print("== %s  window=%dx%d wide=%s viewport=%s" % (
        tag, win.width(), win.height(), win._wide, win.scroll.viewport().size()))
    bad = False
    for name in CARDS:
        c = getattr(win, name)
        g, hint, mn = c.geometry(), c.sizeHint(), c.minimumSizeHint()
        clipped_h = g.height() < mn.height()
        clipped_w = g.width() < mn.width()
        flag = ""
        if clipped_h or clipped_w:
            flag = "  <-- CLIPPED"
            bad = True
        print("   %-12s geo=%-22s hint=%-14s min=%-14s%s" % (
            name, "(%d,%d %dx%d)" % (g.x(), g.y(), g.width(), g.height()),
            "%dx%d" % (hint.width(), hint.height()),
            "%dx%d" % (mn.width(), mn.height()), flag))
    print("   h_scroll=%s v_scroll=%s" % (
        win.scroll.horizontalScrollBar().isVisible(),
        win.scroll.verticalScrollBar().isVisible()))
    return bad


def run():
    bad = False
    for w, h in ((819, 620), (1160, 880), (980, 700), (720, 560),
                 (700, 560), (640, 520), (520, 460)):
        win.resize(w, h)
        app.processEvents()
        bad |= check("%dx%d" % (w, h))
        win.grab().save(r"C:\Project\steam_unlock\_check\v2_sz_%dx%d.png" % (w, h))

    win.resize(819, 620)
    win._show_result('<b style="color:#146C2E;">完成</b> · 清单 12/12 · 耗时 3.4s<br>'
                     'lua <span style="color:#146C2E;">已写入</span> · 清单落盘 12/12',
                     "ok")
    win.bar.show()
    app.processEvents()
    bad |= check("819x620 + result")
    win.grab().save(r"C:\Project\steam_unlock\_check\v2_sz_result.png")

    win.dir_row.setVisible(True)
    app.processEvents()
    bad |= check("819x620 + dir_row")
    win.grab().save(r"C:\Project\steam_unlock\_check\v2_sz_dirrow.png")

    win.dir_row.setVisible(False)
    win.v_dir.setText("D:\\Program Files (x86)\\SteamLibrary\\steamapps\\common\\"
                      "Some Very Long Game Folder Name\\steam.exe")
    app.processEvents()
    for w, h in ((819, 620), (720, 560), (520, 460)):
        win.resize(w, h)
        app.processEvents()
        bad |= check("long path %dx%d" % (w, h))
        win.grab().save(r"C:\Project\steam_unlock\_check\v2_sz_long_%dx%d.png" % (w, h))

    win.resize(819, 620)
    for i in range(win.file_grid.count()):
        wdg = win.file_grid.itemAt(i).widget()
        if wdg is not None:
            wdg.setText(wdg.text().replace("缺失", "安装包缺失"))
    app.processEvents()
    bad |= check("long chips 819x620")
    win.grab().save(r"C:\Project\steam_unlock\_check\v2_sz_longchips.png")
    win.resize(720, 560)
    app.processEvents()
    bad |= check("long chips 720x560")
    win.grab().save(r"C:\Project\steam_unlock\_check\v2_sz_longchips_720.png")

    print("\nRESULT: %s" % ("CLIPPED" if bad else "all cards fit"))
    app.quit()


QTimer.singleShot(2600, run)
app.exec()
