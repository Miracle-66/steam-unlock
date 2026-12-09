# -*- coding: utf-8 -*-
"""冻结版窗口自检：真的启动 dist\\SteamUnlock.exe，核对窗口位置并截一张图。

用法：python _check/frozen_window.py [tag]
"""
import ctypes
from ctypes import wintypes
import os
import subprocess
import sys
import time

from PIL import Image

ROOT = r"C:\Project\steam_unlock"
OUT = os.path.join(ROOT, "_check")
TAG = sys.argv[1] if len(sys.argv) > 1 else "frozen"
PORT = 8810
TITLE = "Steam Unlock"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


def work_area():
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def capture(hwnd, path):
    l, t, w, h = wintypes.RECT(), None, None, None
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    ok = user32.PrintWindow(hwnd, mdc, 2)      # PW_RENDERFULLCONTENT
    if not ok:
        user32.PrintWindow(hwnd, mdc, 0)
    class BMI(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]
    bi = BMI()
    bi.biSize = ctypes.sizeof(BMI)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    img.save(path)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    return ok, path


def screen_capture(hwnd, path):
    """直接抓屏幕上窗口所在区域：WebView2 走 DirectComposition，PrintWindow 经常抓不到。"""
    HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
    SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE = 0x0002, 0x0001, 0x0010
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    time.sleep(1.5)
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetDC(0)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, w, h, hdc, r.left, r.top, 0x00CC0020)   # SRCCOPY
    class BMI(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]
    bi = BMI()
    bi.biSize = ctypes.sizeof(BMI)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(0, hdc)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    return path


def webview2_procs():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq msedgewebview2.exe"],
                         capture_output=True, text=True, errors="replace").stdout
    return out.lower().count("msedgewebview2.exe")


def main():
    env = dict(os.environ)
    env.update({"SM_STEAM_DIR": os.path.join(OUT, "fakesteam"),
                "USERPROFILE": os.path.join(OUT, "home"),
                "SU_PORT": str(PORT)})
    env.pop("SU_NO_GUI", None)
    env.pop("SU_NO_WINDOW", None)
    proc = subprocess.Popen([os.path.join(ROOT, "dist", "SteamUnlock.exe")],
                            env=env, cwd=ROOT)
    hwnd = 0
    try:
        for _ in range(160):
            hwnd = user32.FindWindowW(None, TITLE)
            if hwnd:
                break
            time.sleep(0.25)
        if not hwnd:
            print("FROZEN_NO_WINDOW")
            return 2
        time.sleep(6)          # 等页面加载完、_decorate 摆好位置
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        wl, wt, ww, wh = work_area()
        inside = (r.left >= wl and r.top >= wt
                  and r.right <= wl + ww and r.bottom <= wt + wh)
        icon = user32.SendMessageW(hwnd, 0x007F, 1, 0)
        print("window=%s work=%s inside=%s icon=%s visible=%s webview2_procs=%d"
              % (rect, (wl, wt, ww, wh), inside, bool(icon),
                 user32.IsWindowVisible(hwnd), webview2_procs()))
        ok, path = capture(hwnd, os.path.join(OUT, "w_%s_window.png" % TAG))
        print("printwindow=%s %s" % (ok, path))
        print("screen=%s" % screen_capture(hwnd, os.path.join(OUT, "w_%s_screen.png" % TAG)))
        log = os.path.join(ROOT, "dist", "webui.log")
        print("webui.log=%s" % (open(log, encoding="utf-8", errors="replace").read()[:400]
                                if os.path.exists(log) else "none"))
        return 0 if inside and icon else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
