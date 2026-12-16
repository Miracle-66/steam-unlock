# -*- coding: utf-8 -*-
"""诊断：管理页里哪些换行标签把 sizeHint 撑高，导致滚动区多出空白。"""
import os
import sys

sys.path.insert(0, r"C:\Project\steam_unlock")
os.environ["SM_STEAM_DIR"] = r"C:\Project\steam_unlock\_check\fakesteam"
os.environ["USERPROFILE"] = r"C:\Project\steam_unlock\_check\home"

from PySide6.QtWidgets import QApplication, QLabel

import app_gui
from su_ui.manage import ManagePage
from su_ui.widgets import IconRegistry

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(app_gui.QSS)

rows = [
    {"appid": "105600", "name": "Test Game 105600", "depots": 1, "manifests": 0,
     "installed": True, "acf": {"size": 2147483648}},
    {"appid": "1942280", "name": "Remembered Name 1942280", "depots": 2,
     "manifests": 1, "installed": False},
    {"appid": "620", "name": "", "depots": 1, "manifests": 0, "installed": False},
]

page = ManagePage(IconRegistry(1.0))
page.resize(900, 600)
page.set_rows(rows)
app.processEvents()
page.resize(900, 600)
app.processEvents()

print("page hint/min/actual:", page.sizeHint().height(),
      page.minimumSizeHint().height(), page.height())
print("card hint/min/actual:", page.card.sizeHint().height(),
      page.card.minimumSizeHint().height(), page.card.height())


def dump(w, tag):
    print("--", tag, "sizeHint", w.sizeHint(), "min", w.minimumSizeHint(),
          "hfw(900)", w.heightForWidth(900), "actual", w.size())


def walk(lay, depth=0):
    for i in range(lay.count()):
        it = lay.itemAt(i)
        w = it.widget()
        sub = it.layout()
        pad = "  " * depth
        if w is not None:
            print("%sW %s hint=%s min=%s hfw=%s hidden=%s text=%r"
                  % (pad, type(w).__name__, it.sizeHint(),
                     w.minimumSizeHint(), it.heightForWidth(900), w.isHidden(),
                     w.text()[:20] if hasattr(w, "text") else ""))
        elif sub is not None:
            print("%sL %s hint=%s hfw=%s"
                  % (pad, type(sub).__name__, sub.sizeHint(),
                     sub.heightForWidth(900)))
            walk(sub, depth + 1)
        else:
            print("%sS spacer hint=%s" % (pad, it.sizeHint()))


walk(page.card.outer)
walk(page.card.body)
