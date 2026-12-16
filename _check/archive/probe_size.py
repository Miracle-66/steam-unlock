# -*- coding: utf-8 -*-
"""探测 pywebview 窗口尺寸的语义：传入的 width/height 是逻辑像素还是物理像素。"""
import ctypes
from ctypes import wintypes
import threading
import time

import webview

user32 = ctypes.windll.user32


def work_area():
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


def find_rect(title):
    hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        return None
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def dpr():
    hdc = user32.GetDC(0)
    gdi = ctypes.windll.gdi32
    try:
        return gdi.GetDeviceCaps(hdc, 88) / 96.0   # LOGPIXELSX / 96
    finally:
        user32.ReleaseDC(0, hdc)


class Api:
    def report(self, inner_w, inner_h, dpr_js):
        print("JS innerWidth=%s innerHeight=%s devicePixelRatio=%s"
              % (inner_w, inner_h, dpr_js), flush=True)


HTML = """<!doctype html><meta charset=utf-8><body>
<script>
window.addEventListener('pywebviewready', function () {
  window.pywebview.api.report(window.innerWidth, window.innerHeight,
                              window.devicePixelRatio);
});
</script></body>"""

TITLE = "probe-size"
GOT = []


def prober(win):
    time.sleep(3)
    print("work_area=%s dpr_win32=%.3f" % (work_area(), dpr()), flush=True)
    print("window_rect=%s" % (find_rect(TITLE),), flush=True)
    time.sleep(1)
    win.destroy()


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception as e:
        print("dpi awareness:", e)
    win = webview.create_window(TITLE, html=HTML, width=1160, height=880, js_api=Api())
    threading.Thread(target=prober, args=(win,), daemon=True).start()
    webview.start()
