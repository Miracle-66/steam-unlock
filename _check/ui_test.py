# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r"C:\Project\steam_unlock")
os.environ["SM_STEAM_DIR"] = r"C:\Project\steam_unlock\_check\fakesteam"
os.environ["USERPROFILE"] = r"C:\Project\steam_unlock\_check\home"
os.environ["SU_PORT"] = "8799"

import agent
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
import app_gui

agent.apply_saved_steam_dir()
agent.engine.configure_paths(agent.engine.STEAM_DIR)

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(app_gui.QSS)
win = app_gui.MainWindow()
win.show()

tag = sys.argv[1] if len(sys.argv) > 1 else "dpi100"
report = {}

def shot(name):
    win.grab().save(r"C:\Project\steam_unlock\_check\%s_%s.png" % (tag, name))

def s1():
    shot("main")
    report["window"] = [win.width(), win.height()]
    report["screen_avail"] = [win.screen().availableGeometry().width(),
                              win.screen().availableGeometry().height()]
    report["dpr"] = win.devicePixelRatioF()
    report["log_h"] = win.log.height()
    report["kernel_badge"] = win.b_kernel.text()
    report["key_badge"] = win.b_key.text()
    report["toggle_cfg_on"] = win.tg_cfg.isChecked()
    # 触发开关动画
    win.tg_kill.setChecked(True)

def s2():
    shot("toggled")
    report["toggle_knob_pos"] = round(win.tg_kill.get_knob(), 2)
    win.key_input.setText("abc")
    win._save_key()

def s3():
    report["key_err"] = "格式不对" in win.log.toPlainText()
    # 模拟窄窗口：验证不拉伸、日志自适应
    win.resize(470, 620)

def s4():
    shot("narrow")
    report["narrow_log_h"] = win.log.height()
    report["narrow_size"] = [win.width(), win.height()]
    win.resize(600, 900)

def s5():
    shot("tall")
    report["tall_log_h"] = win.log.height()
    resp, _ = agent.submit_unlock("620", "0" * 76)
    win._cur_job = resp.get("job")
    win.btn_go.setEnabled(False)
    win.bar.show()
    app_gui.set_badge(win.b_job, "进行中", "info")
    win._show_result("正在处理 appid 620 …")
    win._job_timer.start(300)

def s6():
    shot("job")
    report["job_badge"] = win.b_job.text()
    report["result"] = win.v_result.text()[:80]
    open(r"C:\Project\steam_unlock\_check\report_%s.json" % tag, "w",
         encoding="utf-8").write(json.dumps(report, ensure_ascii=False, indent=1))
    app.quit()

for ms, fn in ((2200, s1), (3200, s2), (4200, s3), (5000, s4), (5800, s5), (22000, s6)):
    QTimer.singleShot(ms, fn)
app.exec()