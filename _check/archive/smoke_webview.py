# -*- coding: utf-8 -*-
"""pywebview 冒烟测试：窗口能不能开、JS 桥能不能回调 Python。"""
import sys
import threading
import time

import webview

GOT = []


class Api:
    def ping(self, msg):
        GOT.append(msg)
        print("PING %r" % msg, flush=True)


HTML = """<!doctype html><meta charset=utf-8>
<body style="font:14px 'Segoe UI';padding:24px">
<h3 id=t>pywebview smoke</h3>
<script>
window.addEventListener('pywebviewready', function () {
  window.pywebview.api.ping('hello from js');
  document.getElementById('t').textContent = 'bridge ok';
});
</script></body>"""


def closer(win):
    for _ in range(60):
        time.sleep(0.5)
        if GOT:
            break
    print("GOT=%r" % (GOT,), flush=True)
    win.destroy()


if __name__ == "__main__":
    win = webview.create_window("smoke", html=HTML, width=640, height=420,
                                js_api=Api())
    threading.Thread(target=closer, args=(win,), daemon=True).start()
    webview.start()
    print("EXIT got=%d" % len(GOT), flush=True)
    sys.exit(0 if GOT else 1)
