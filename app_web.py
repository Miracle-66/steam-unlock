# -*- coding: utf-8 -*-
"""Steam Unlock 窗口外壳：用 WebView2 开一个没有地址栏的原生窗口装 webui。

尺寸策略和旧 Qt 版一致：初始大小按屏幕工作区（已排除任务栏）推导，任何情况下都不超出
工作区，所以不会盖住任务栏；窗口可以自由缩放，最小尺寸同样受工作区约束。

pywebview 不可用时回退到 Edge 的 --app 模式，再不行就开默认浏览器（界面是同一份）。
"""

import ctypes
from ctypes import wintypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE_DIR = getattr(sys, "_MEIPASS", HERE)
ICON = os.path.join(BUNDLE_DIR, "extension", "icons", "icon.ico")

TITLE = "Steam Unlock"
PREF_W, PREF_H = 1160, 880      # 逻辑像素
MIN_W, MIN_H = 520, 460
MARGIN = 24                     # 窗口离工作区边缘至少留这么多物理像素

WM_SETICON = 0x0080
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SPI_GETWORKAREA = 0x0030


def _dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # PER_MONITOR_DPI_AWARE
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _dpr():
    hdc = ctypes.windll.user32.GetDC(0)
    try:
        return ctypes.windll.gdi32.GetDeviceCaps(hdc, 88) / 96.0
    except Exception:
        return 1.0
    finally:
        ctypes.windll.user32.ReleaseDC(0, hdc)


def work_area():
    """主屏工作区（物理像素，已排除任务栏）。"""
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _outer_size():
    """想要的外框尺寸（物理像素），已按工作区裁剪。"""
    d = _dpr() or 1.0
    _, _, ww, wh = work_area()
    w = min(int(PREF_W * d), ww - MARGIN)
    h = min(int(PREF_H * d), wh - MARGIN)
    return max(w, min(int(MIN_W * d), ww)), max(h, min(int(MIN_H * d), wh))


def _logical_min():
    d = _dpr() or 1.0
    _, _, ww, wh = work_area()
    return int(min(MIN_W, ww / d)), int(min(MIN_H, wh / d))


def _hwnd():
    return ctypes.windll.user32.FindWindowW(None, TITLE)


def _set_icon(hwnd):
    if not os.path.exists(ICON):
        return
    user32 = ctypes.windll.user32
    for size, kind in ((32, 1), (16, 0)):        # ICON_BIG / ICON_SMALL
        hicon = user32.LoadImageW(None, ICON, 1, size, size, 0x00000010)
        if hicon:
            user32.SendMessageW(hwnd, WM_SETICON, kind, hicon)


def _decorate():
    """窗口建好后摆到工作区正中并换上程序图标。

    pywebview 给的 width/height 是逻辑像素，且不会自己避开任务栏，所以这里按外框尺寸
    直接调 SetWindowPos，保证不超出工作区。
    """
    hwnd = 0
    for _ in range(100):
        hwnd = _hwnd()
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return
    left, top, ww, wh = work_area()
    w, h = _outer_size()
    x = left + max(0, (ww - w) // 2)
    y = top + max(0, (wh - h) // 2)
    ctypes.windll.user32.SetWindowPos(hwnd, None, x, y, w, h,
                                      SWP_NOZORDER | SWP_NOACTIVATE)
    _set_icon(hwnd)


def _find_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
        if os.path.exists(p):
            return p
    return shutil.which("msedge")


def _block():
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def _edge_window(srv, url):
    edge = _find_edge()
    if not edge:
        webbrowser.open(url)
        _block()
        return
    left, top, ww, wh = work_area()
    w, h = _outer_size()
    profile = tempfile.mkdtemp(prefix="su_edge_")
    proc = subprocess.Popen([
        edge, "--app=" + url,
        "--window-size=%d,%d" % (w, h),
        "--window-position=%d,%d" % (left + max(0, (ww - w) // 2),
                                     top + max(0, (wh - h) // 2)),
        "--user-data-dir=" + profile,
    ])
    try:
        proc.wait()
    finally:
        srv.shutdown()


def _window_bg():
    """窗口底色跟随系统主题（AppsUseLightTheme），避免页面首帧闪错颜色。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "#f4f4f7" if int(light) else "#17171b"
    except Exception:
        return "#f2f4f8"


def run(srv):
    _dpi_aware()
    host, port = srv.server_address[0], srv.server_address[1]
    url = "http://%s:%d/" % (host, port)

    if os.environ.get("SU_NO_WINDOW"):
        webbrowser.open(url)
        _block()
        return

    try:
        import webview
    except Exception:
        _edge_window(srv, url)
        return

    mw, mh = _logical_min()
    w, h = _outer_size()
    d = _dpr() or 1.0
    try:
        webview.create_window(TITLE, url, width=int(w / d), height=int(h / d),
                              min_size=(mw, mh), text_select=True,
                              background_color=_window_bg())
        threading.Thread(target=_decorate, daemon=True).start()
        webview.start()
    except Exception:
        _edge_window(srv, url)
        return
    srv.shutdown()
