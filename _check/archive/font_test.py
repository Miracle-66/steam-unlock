# -*- coding: utf-8 -*-
"""实验：同样 13px 逻辑字号，落在整数设备像素 vs 小数设备像素的清晰度对比。"""
import os
import sys

sys.path.insert(0, r"C:\Project\steam_unlock")
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QFont
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
app = QApplication([])
dpr = app.primaryScreen().devicePixelRatio()
print("dpr", dpr)

w = QWidget()
w.setStyleSheet("background:#FFFFFF;")
lay = QVBoxLayout(w)
lay.setContentsMargins(16, 16, 16, 16)
lay.setSpacing(10)

TEXT = "Steam Unlock 添加游戏 内核管理 12/12"
rows = []


def add(tag, font):
    lab = QLabel("%s  %s" % (tag, TEXT))
    lab.setFont(font)
    lay.addWidget(lab)
    rows.append((tag, lab))


f_px13 = QFont("Segoe UI")
f_px13.setPixelSize(13)
add("13px -> %.2f dev" % (13 * dpr), f_px13)

f_px12 = QFont("Segoe UI")
f_px12.setPixelSize(12)
add("12px -> %.2f dev" % (12 * dpr), f_px12)

f_px16 = QFont("Segoe UI")
f_px16.setPixelSize(16)
add("16px -> %.2f dev" % (16 * dpr), f_px16)


def snap_pt(px):
    dev = max(1, round(px * dpr))
    return dev * 72.0 / (96.0 * dpr), dev


pt, dev = snap_pt(13)
f_pt = QFont("Segoe UI")
f_pt.setPointSizeF(pt)
add("snap13 -> %d dev" % dev, f_pt)

w.resize(560, 260)
w.show()
app.processEvents()
w.grab().save(r"C:\Project\steam_unlock\_check\font_test.png")
print("saved")
