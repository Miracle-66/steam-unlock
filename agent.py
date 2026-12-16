# -*- coding: utf-8 -*-
r"""
Steam Unlock 本地服务
=====================

给「浏览器扩展 / 自带网页面板」提供落盘后端。职责三件事：

  1. 自动探测 Steam 安装目录（环境变量 -> 注册表 -> 常见路径 -> scoop glob）
  2. 一键安装内核：把 payload/ 里的 OpenSteamTool.dll / xinput1_4.dll
     （以及可选的 steam.cfg）复制进 Steam 根目录
  3. 调 engine（steam_manifest_cli）生成 lua + 下载清单

设计约束：
  * 只监听 127.0.0.1，不对外暴露；不做任何远程调用。
  * 写 Steam 目录时若在 Program Files 下会自动申请管理员（见打包参数 --uac-admin）。
  * 所有耗时任务走 job 队列，HTTP 立刻返回，前端轮询进度。

启动：
    python agent.py              正常启动并打开原生窗口（pywebview / Edge）
    SU_NO_GUI=1 python agent.py  只跑 HTTP 服务，不开窗口
    SU_NO_WINDOW=1 python agent.py  不开 pywebview，用默认浏览器打开页面
    SU_PORT=8737                 自定义端口

正式入口 `webui/workbench.html`，兼容旧入口 `/legacy`（`webui/legacy/index.html`）。
并发：所有改写 Steam 目录的操作共用 `CONFIG_LOCK`（`library_packages.LOCK`，
可重入）；`configuration_busy()` 是外部（含测试）表达“忙”的唯一判定入口。
来源：`_origin_ok()` 只放行回环同源、`https://store.steampowered.com` 与本仓库
扩展的固定 ID（`EXTENSION_IDS`）。
"""

import ctypes
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import steam_manifest_cli as engine  # noqa: E402
import steam_client  # noqa: E402
import workshop_watch  # noqa: E402
import trainer_manager  # noqa: E402
import library_packages  # noqa: E402
import community_sources  # noqa: E402

PORT = int(os.environ.get("SU_PORT", "8737"))
HOST = "127.0.0.1"

# PyInstaller 单文件模式：__file__ 在临时解压目录（每次运行都变），
# 只读资源（payload）跟它走，可写文件（config.json）必须放回 exe 旁边。
FROZEN = bool(getattr(sys, "frozen", False))
BUNDLE_DIR = getattr(sys, "_MEIPASS", HERE)
BASE_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else HERE


def _resolve_payload():
    """冻结模式从 payload.zip 解压到私有目录。

    不能直接把散装的 dwmapi.dll/xinput1_4.dll 交给 PyInstaller：
    它会把同名"系统 DLL"收集到包根目录，运行时遮蔽真实系统 DLL，
    导致 Qt 等组件加载失败。zip 内的文件不会被二进制分析。
    """
    if not FROZEN:
        return os.path.join(HERE, "payload")
    import zipfile
    dst = os.path.join(BUNDLE_DIR, "_payload")
    os.makedirs(dst, exist_ok=True)
    with zipfile.ZipFile(os.path.join(BUNDLE_DIR, "payload.zip")) as z:
        for info in z.infolist():
            name = os.path.basename(info.filename)
            if not name:
                continue
            target = os.path.join(dst, name)
            if os.path.exists(target) and os.path.getsize(target) == info.file_size:
                continue
            with open(target, "wb") as f:
                f.write(z.read(info))
    return dst


PAYLOAD = _resolve_payload()
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
WEBUI_DIR = os.path.join(BUNDLE_DIR, "webui")

# 需要复制到 Steam 根目录的内核文件（顺序有意义：先主内核，再代理加载器）
# dwmapi.dll 与 xinput1_4.dll 都是代理加载器，Steam 不同版本加载的入口不同，
# 两个都要给，缺一个在某些机器上会"看起来装好了但没生效"。
KERNEL_FILES = ["OpenSteamTool.dll", "dwmapi.dll", "xinput1_4.dll"]
CFG_NAME = "steam.cfg"
CFG_BODY = ("BootStrapperInhibitAll=enable\r\n"
            "BootStrapperForceSelfUpdate=disable\r\n")

JOBS = {}
JOBS_LOCK = threading.Lock()
_PROBE_CACHE = {"at": 0, "ok": None, "msg": ""}
# 本仓库 extension/ 的固定扩展 ID（由 extension/manifest.json 的 key 派生）。
EXTENSION_IDS = ("xntjcsuufvykyqoh",)


# ------------------------------------------------------------------ 小工具

def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def steam_running():
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq steam.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            creationflags=0x08000000).stdout
        return "steam.exe" in out.lower()
    except Exception:
        return False


def kill_steam():
    try:
        subprocess.run(["taskkill", "/IM", "steam.exe", "/F"],
                       capture_output=True, text=True, timeout=20,
                       creationflags=0x08000000)
        time.sleep(2.0)
        return True
    except Exception:
        return False


def load_config():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def apply_saved_steam_dir():
    """把 config.json / state.json 里记住的 Steam 目录应用到 engine。"""
    cfg = load_config()
    candidates = [os.environ.get("SM_STEAM_DIR"), cfg.get("steam_dir")]
    try:
        candidates.append(engine.load_state().get("steam_dir"))
    except Exception:
        pass
    for c in candidates:
        if c and engine._looks_like_steam(c):
            engine.configure_paths(c)
            return c
    return engine.STEAM_DIR


def probe_cached(apikey):
    """带 60 秒缓存的 Key 校验，避免前端每次刷新都打一次网络。"""
    now = time.time()
    if _PROBE_CACHE["ok"] is not None and now - _PROBE_CACHE["at"] < 60:
        return _PROBE_CACHE["ok"], _PROBE_CACHE["msg"]
    ok, msg = engine.probe_key(apikey)
    _PROBE_CACHE.update({"at": now, "ok": ok, "msg": msg})
    return ok, msg


def key_status():
    st = engine.load_state()
    key = (st.get("apikey") or "").strip()
    saved = st.get("key_saved_at") or 0
    age_h = (time.time() - saved) / 3600 if saved else None
    out = {"has_key": bool(key), "masked": (key[:10] + "…" + key[-4:]) if key else "",
           "age_h": round(age_h, 1) if age_h is not None else None,
           "valid": None, "msg": ""}
    if key:
        ok, msg = probe_cached(key)
        out["valid"], out["msg"] = ok, msg
    else:
        out["msg"] = "还没有设置 Key（可选：内核 1.5.8 会自行取清单）"
    return out


# ------------------------------------------------------------- 内核安装

MONITOR_README_URLS = (
    "https://gh-proxy.com/https://raw.githubusercontent.com/huanyuejue/steam-monitor/main/README.md",
    "https://raw.githubusercontent.com/huanyuejue/steam-monitor/main/README.md",
)
_SUPPORT = {"at": 0.0, "rows": []}
SUPPORT_TTL = 6 * 3600
_ROW_RE = re.compile(
    r"^\|\s*(\d{7,12})\s*\|\s*(Stable|Beta)\s*\|([^|]*)\|"
    r"[^|]*\(pattern/steamclient/([0-9a-f]{64})\.toml\)[^|]*\|"
    r"[^|]*\(pattern/steamui/([0-9a-f]{64})\.toml\)", re.M)


def _monitor_rows(force=False):
    """从 steam-monitor 的 README 解析受支持客户端表：[{version, channel, updated, client, ui}]。"""
    now = time.time()
    if not force and _SUPPORT["rows"] and now - _SUPPORT["at"] < SUPPORT_TTL:
        return _SUPPORT["rows"]
    for url in MONITOR_README_URLS:
        try:
            code, body = engine.http_get(url, timeout=20, retries=1, quiet=True)
            if code != 200:
                continue
            text = body.decode("utf-8", "replace")
            rows = [{"version": m.group(1), "channel": m.group(2),
                     "updated": m.group(3).strip(), "client": m.group(4),
                     "ui": m.group(5)} for m in _ROW_RE.finditer(text)]
            if rows:
                _SUPPORT["rows"] = rows
                _SUPPORT["at"] = now
                return rows
        except Exception:
            continue
    return _SUPPORT["rows"]


def current_client():
    """当前 Steam 客户端的版本号与两个 DLL 的 sha256。"""
    root = engine.STEAM_DIR
    out = {"version": "", "client": "", "ui": ""}
    for key, name in (("client", "steamclient64.dll"), ("ui", "steamui.dll")):
        path = os.path.join(root, name)
        if os.path.isfile(path):
            try:
                out[key] = sha256_file(path)
            except Exception:
                pass
    try:
        with open(os.path.join(root, "package", "steam_client_win64.manifest"),
                  encoding="utf-8", errors="replace") as f:
            m = re.search(r'"version"\s+"(\d+)"', f.read(200000))
        if m:
            out["version"] = m.group(1)
    except OSError:
        pass
    return out


def kernel_support(force=False):
    """内核能不能支持当前 Steam 客户端；同时给出最新受支持版本。"""
    cur = current_client()
    rows = _monitor_rows(force)
    matched = next((r for r in rows if r["client"] and r["client"] == cur["client"]), None)
    stable = [r for r in rows if r["channel"] == "Stable"]
    return {
        "current": cur,
        "supported": bool(matched),
        "matched": matched,
        "count": len(rows),
        "latest_stable": max(stable, key=lambda r: int(r["version"])) if stable else None,
        "latest": max(rows, key=lambda r: int(r["version"])) if rows else None,
        "checked": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def kernel_state():
    """返回内核是否已就位，以及和 payload 里的版本是否一致。"""
    root = engine.STEAM_DIR
    items = []
    for name in KERNEL_FILES:
        dst = os.path.join(root, name)
        src = os.path.join(PAYLOAD, name)
        item = {"name": name, "present": os.path.exists(dst),
                "same": None, "size": None, "payload_missing": not os.path.exists(src)}
        if item["present"]:
            item["size"] = os.path.getsize(dst)
            if os.path.exists(src):
                try:
                    item["same"] = sha256_file(dst) == sha256_file(src)
                except Exception:
                    item["same"] = None
        items.append(item)
    cfg_path = os.path.join(root, CFG_NAME)
    cfg_ok = False
    if os.path.exists(cfg_path):
        try:
            body = open(cfg_path, encoding="utf-8", errors="replace").read()
            cfg_ok = "BootStrapperInhibitAll" in body
        except Exception:
            cfg_ok = False
    ready = all(i["present"] and (i["same"] is not False) for i in items)
    return {"steam_dir": root, "steam_ok": engine._looks_like_steam(root),
            "files": items, "cfg": cfg_ok, "ready": ready}


def install_kernel(write_cfg=True, close_steam=False):
    """把内核复制进 Steam 根目录。返回步骤日志。

    整个安装（含杀 Steam）在 CONFIG_LOCK 内，且有其它改动 Steam 目录的操作在跑时拒绝。
    """
    with CONFIG_LOCK:
        if configuration_busy():
            return False, ["有操作正在改写 Steam 目录，请完成后再安装内核。"]
        return _install_kernel(write_cfg=write_cfg, close_steam=close_steam)


def _install_kernel(write_cfg=True, close_steam=False):
    """把内核复制进 Steam 根目录。调用方需持有 CONFIG_LOCK。返回步骤日志。"""
    steps = []
    root = engine.STEAM_DIR
    if not engine._looks_like_steam(root):
        return False, ["找不到 Steam 目录：%s" % root,
                       "请先启动一次 Steam，或在面板里手动填写 Steam 安装路径。"]

    if steam_running():
        if close_steam:
            steps.append("检测到 Steam 正在运行，正在关闭…")
            if not kill_steam():
                return False, steps + ["自动关闭 Steam 失败，请手动退出后重试。"]
            steps.append("Steam 已关闭")
        else:
            return False, steps + ["Steam 正在运行，DLL 被占用无法替换。",
                                   "请先完全退出 Steam（托盘右键 -> 退出）再点安装。"]

    if not is_admin():
        steps.append("[提示] 当前没有管理员权限，若 Steam 装在 Program Files 会写入失败。")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    for name in KERNEL_FILES:
        src = os.path.join(PAYLOAD, name)
        dst = os.path.join(root, name)
        if not os.path.exists(src):
            return False, steps + ["安装包缺少 %s，请重新下载完整版本。" % name]
        original = ""
        existed = os.path.exists(dst)
        if existed:
            try:
                if sha256_file(src) == sha256_file(dst):
                    steps.append("%s 已是最新，跳过" % name)
                    record_ownership(dst, "kernel")
                    continue
            except Exception:
                pass
            bak = "%s.bak-%s" % (dst, stamp)
            try:
                shutil.copy2(dst, bak)
                original = bak
                steps.append("已备份原 %s -> %s" % (name, os.path.basename(bak)))
            except Exception as e:
                steps.append("[警告] 备份 %s 失败：%s；覆盖后无法还原原文件" % (name, e))
        try:
            shutil.copy2(src, dst)
            steps.append("已写入 %s（%d KB）" % (name, os.path.getsize(dst) // 1024))
        except PermissionError:
            return False, steps + ["写入 %s 被拒绝。Steam 目录可能在 Program Files，"
                                   "请以管理员身份运行。" % name]
        except Exception as e:
            return False, steps + ["写入 %s 失败：%s" % (name, e)]
        if not record_ownership(dst, "kernel", original=original,
                                unbacked=bool(existed and not original)):
            steps.append("[警告] 未能记录 %s 的归属信息，净化时不会处理它" % name)

    freeze_ok = True
    if write_cfg:
        try:
            sup = kernel_support()
        except Exception:
            sup = None
        if sup and sup.get("count") and not sup.get("supported"):
            freeze_ok = False
            cur = sup.get("current") or {}
            steps.append("[警告] 当前 Steam 客户端（%s / %s…）不在内核支持列表里，未冻结更新。"
                         % (cur.get("version") or "未知版本", (cur.get("client") or "")[:12]))
            lt = sup.get("latest_stable") or sup.get("latest") or {}
            if lt:
                steps.append("受支持的最新稳定版是 %s；请先让 Steam 更新，再重新安装内核并冻结。"
                             % lt.get("version"))
    if write_cfg and freeze_ok:
        cfg_path = os.path.join(root, CFG_NAME)
        try:
            old = ""
            if os.path.exists(cfg_path):
                old = open(cfg_path, encoding="utf-8", errors="replace").read()
            if "BootStrapperInhibitAll" in old:
                steps.append("steam.cfg 已存在且已冻结更新，跳过")
            else:
                original = ""
                if os.path.exists(cfg_path):
                    bak = "%s.bak-%s" % (cfg_path, stamp)
                    try:
                        shutil.copy2(cfg_path, bak)
                        original = bak
                        steps.append("已备份原 steam.cfg -> %s" % os.path.basename(bak))
                    except Exception as e:
                        steps.append("[警告] 备份 steam.cfg 失败：%s；未覆盖现有配置" % e)
                        original = None
                if original is None:
                    pass
                else:
                    with open(cfg_path, "w", encoding="utf-8", newline="") as f:
                        f.write(CFG_BODY)
                    steps.append("已写入 steam.cfg（冻结 Steam 更新，防止内核被覆盖）")
                    record_ownership(cfg_path, "cfg", original=original)
        except Exception as e:
            steps.append("[警告] 写入 steam.cfg 失败：%s" % e)

    # 确保两个数据目录存在
    for d in (engine.LUA_DIR_OST, engine.STPLUGIN_DIR, engine.DEFAULT_DIR):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
    steps.append("内核安装完成。请启动 Steam 后再添加游戏。")
    return True, steps


# ------------------------------------------------------------- 状态检查

def inspect(appid):
    appid = str(appid)
    lua_path = ""
    for d in (engine.LUA_DIR_OST, engine.STPLUGIN_DIR):
        p = os.path.join(d, "%s.lua" % appid)
        if os.path.exists(p):
            lua_path = p
            break
    out = {"appid": appid, "lua": bool(lua_path),
           "lua_path": lua_path or os.path.join(engine.LUA_DIR_OST, "%s.lua" % appid),
           "depots": 0, "manifests": 0, "acf": None, "installed": False,
           "name": "", "buildid": "", "mtime": 0.0,
           "attention": False, "status_note": "尚未验证"}
    out["mode"] = "unavailable"
    if lua_path:
        try:
            out["mtime"] = os.path.getmtime(lua_path)
            with open(lua_path, encoding="utf-8") as source:
                txt = source.read()
            deps = set(re.findall(r'^[ \t]*addappid\(\s*(\d+)\s*,\s*\d+\s*,\s*"[0-9a-fA-F]{64}"\s*\)', library_packages.parsing_text(txt), re.M))
            out["depots"] = len(deps)
            gids = library_packages.refs(txt)
            out["mode"] = library_packages.mode(txt)
            out["manifests"] = sum(
                1 for d in gids if os.path.isfile(
                    os.path.join(engine.DEFAULT_DIR, "%s_%s.manifest" % (d, gids[d]))))
            out["status_note"] = "配置已保存；缓存数量不代表安装可用性"
        except Exception:
            out["attention"] = True
            out["status_note"] = "本地配置无法读取，请检查后重试"
    acf = os.path.join(engine.STEAM_DIR, "steamapps", "appmanifest_%s.acf" % appid)
    if os.path.exists(acf):
        try:
            with open(acf, encoding="utf-8", errors="replace") as source:
                t = source.read()
            sf = re.search(r'"StateFlags"\s+"(\d+)"', t)
            sz = re.search(r'"SizeOnDisk"\s+"(\d+)"', t)
            nm = re.search(r'"name"\s+"([^"]*)"', t)
            bi = re.search(r'"buildid"\s+"([^"]*)"', t)
            flags = int(sf.group(1)) if sf else 0
            out["acf"] = {"stateflags": flags,
                          "size": int(sz.group(1)) if sz else 0}
            out["installed"] = bool(flags & 4)
            out["name"] = nm.group(1) if nm else ""
            out["buildid"] = bi.group(1) if bi else ""
        except Exception:
            pass
    if out["installed"] and not out["attention"]:
        out["status_note"] = "Steam 已安装；清单缓存可能由 Steam 自动清理"
    with JOBS_LOCK:
        recent = [j for j in JOBS.values() if str(j.get("appid")) == appid
                  and j.get("state") in ("done", "partial", "error")
                  and j.get("kind", "unlock") == "unlock"]
        last = max(recent, key=lambda j: j.get("finished") or j.get("started", 0),
                   default=None)
    if last and last["state"] != "done" and (last.get("finished") or last.get("started", 0)) >= out["mtime"]:
        out["attention"] = True
        out["status_note"] = "最近处理未完成，请重试并查看任务结果"
    return out


# --------------------------------------------------------------- 任务队列

def new_job(appid, apikey):
    jid = uuid.uuid4().hex[:12]
    with JOBS_LOCK:
        busy = any(job.get("state") == "running" and job.get("kind", "unlock") == "unlock"
                   for job in JOBS.values())
        JOBS[jid] = {"id": jid, "appid": str(appid), "state": "running",
                     "log": ["另有一个准备任务正在运行，已排队等待。"] if busy else [],
                     "summary": None, "error": None,
                     "started": time.time(), "finished": None}
    threading.Thread(target=run_job, args=(jid, apikey, str(appid)),
                     daemon=True).start()
    return jid


def _remember_name(appid, log):
    """入库时引擎会打印游戏名；记进 state，列表页就不必再联网查。"""
    name = ""
    for ln in log:
        m = re.search(r"游戏[:：]\s*(.+)$", ln)
        if m:
            name = m.group(1).strip()
    if not name:
        return
    try:
        st = engine.load_state()
        names = st.get("names")
        if not isinstance(names, dict):
            names = {}
        if names.get(appid) != name:
            names[appid] = name
            st["names"] = names
            engine.save_state(st)
    except Exception:
        pass


def run_job(jid, apikey, appid):
    job = JOBS[jid]
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            ok_key, msg = (engine.probe_key(apikey) if apikey else (False, "未设置"))
            lua_only = not ok_key
            print("开始处理 appid=%s" % appid)
            if lua_only:
                print("[提示] 没有可用的 API Key（%s）：跳过本地清单下载，只写 lua；"
                      "清单由内核在安装时向 20770407 取码。" % msg)
            with CONFIG_LOCK:
                engine.process_appid(apikey if ok_key else "", appid, engine.DEFAULT_DIR,
                                     lua=True, lua_only=lua_only)
        log = [ln.rstrip() for ln in buf.getvalue().splitlines() if ln.strip()]
        _remember_name(appid, log)
        m = None
        for ln in log:
            mm = re.search(r"完成：(\d+)/(\d+)", ln)
            if mm:
                m = mm
        total = int(m.group(2)) if m else 0
        done = int(m.group(1)) if m else 0
        if not total or done == 0:
            raise RuntimeError("清单一个都没下到，通常是 Key 失效或该游戏无公开清单。")
        info = inspect(appid)
        if not info["lua"]:
            raise RuntimeError("处理完成，但本地 lua 配置未生成，请查看日志后重试。")
        try:
            for path in lua_files(appid):
                record_ownership(path, "lua", appid=appid)
        except Exception:
            pass
        partial = done < total or any("查不到密钥" in ln for ln in log)
        done_text = ("已写入 lua；在 Steam 里点安装时由内核补清单。" if lua_only
                     else "准备完成，等待 Steam 刷新。")
        job["summary"] = {"ok": done, "total": total, "inspect": info,
                          "retry_target": appid,
                          "message": ("部分内容未就绪，请查看日志并重试。" if partial
                                      else done_text),
                          "elapsed": round(time.time() - job["started"], 1)}
        job["state"] = "partial" if partial else "done"
    except Exception as e:
        log = [ln.rstrip() for ln in buf.getvalue().splitlines() if ln.strip()]
        job["log"] = log
        job["error"] = str(e)
        job["state"] = "error"
    else:
        job["log"] = log
    finally:
        job["finished"] = time.time()


# ------------------------------------------------------- 公共业务（GUI/HTTP 共用）

INSTALL_LOCK = threading.Lock()


def health_snapshot():
    return {
        "ok": True, "port": PORT,
        "steam_dir": engine.STEAM_DIR,
        "steam_ok": engine._looks_like_steam(engine.STEAM_DIR),
        "lua_dir": engine.LUA_DIR_OST,
        "cache_dir": engine.DEFAULT_DIR,
        "admin": is_admin(),
        "kernel": kernel_state(),
        "key": key_status(),
        "client": client_status(),
        "steam_running": steam_running(),
    }


def set_steam_dir(d):
    d = (d or "").strip().strip('"').strip("'")
    d = os.path.normpath(d.replace("/", os.sep)) if d else ""
    if not d or not os.path.isdir(d):
        return False, "目录不存在：%s" % d
    if not engine._looks_like_steam(d):
        return False, "该目录里没有 steam.exe / config / steamapps，请确认路径"
    engine.configure_paths(d)
    cfg = load_config()
    cfg["steam_dir"] = d
    save_config(cfg)
    st = engine.load_state()
    st["steam_dir"] = d
    engine.save_state(st)
    return True, "已记住 Steam 目录：%s" % d


def save_key(key):
    key = (key or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{76}", key):
        return False, "格式不对：Key 是 76 位十六进制"
    ok, msg = engine.probe_key(key)
    if not ok:
        return False, "校验失败：%s" % msg
    st = engine.load_state()
    st["apikey"] = key
    st["key_saved_at"] = time.time()
    engine.save_state(st)
    _PROBE_CACHE.update({"at": time.time(), "ok": True, "msg": "有效"})
    return True, "Key 已保存，有效期约 24 小时。\n" + key[:10] + "…"


def submit_unlock(target, apikey=None):
    target = (target or "").strip()
    if not target:
        return {"error": "缺少 appid 或链接"}, 400
    appid = engine.extract_appid(target)
    if not appid:
        return {"error": "无法从输入里识别 appid"}, 400
    key = (apikey or "").strip()
    if not key:
        key = (engine.load_state().get("apikey") or "").strip()
    # 没装 Key 也放行：走「只写 lua」路径，清单由内核 OpenSteamTool 1.5.x 在安装时取码
    jid = new_job(appid, key)
    return {"job": jid, "appid": appid}, 200


def package_directories():
    return list(dict.fromkeys((engine.LUA_DIR_OST, engine.STPLUGIN_DIR)))


def _package_route(p, b):
    """社区候选 / 配置包路由的实现，供 Handler 与测试共用。"""
    directories = package_directories()
    backup = os.path.join(BASE_DIR, "backup", "game-config")
    if p == "/api/community/search":
        return community_sources.search(b.get("appid", ""), load_config().get("community_repos", []), directories)
    if p == "/api/community/sources":
        repos = community_sources.validate_custom(b.get("repos"))
        cfg = load_config(); cfg["community_repos"] = repos
        library_packages.atomic_write(CONFIG_FILE, json.dumps(cfg, ensure_ascii=False, indent=2).encode('utf-8'))
        return {"ok":True, "sources":community_sources.sources(repos)}
    if p == "/api/package/preview":
        return library_packages.preview_package(b.get("data"), directories, engine.DEFAULT_DIR, b.get("filename", ""), b.get("appid", ""))
    if p == "/api/package/community":
        return community_sources.preview(b.get("candidate"), directories, engine.DEFAULT_DIR)
    if p == "/api/package/undo":
        return library_packages.undo_package(b.get("undo"), directories, engine.DEFAULT_DIR, backup)
    if p == "/api/package/apply":
        return library_packages.apply_package(b.get("token"), b.get("replace", False), directories, engine.DEFAULT_DIR, backup)
    names = (engine.load_state() or {}).get("names") or {}
    return library_packages.export_package(b.get("appids"), directories, engine.DEFAULT_DIR, names)


def configuration_busy():
    """是否真的有会改写 Steam 目录的操作在运行（准备任务 / 客户端 / 内核）。

    测试会把这个函数替换成 Mock 来表达「忙」，所以所有写入口都走它判定。
    """
    return bool(_busy_reason())


# 所有会改写 Steam 目录（lua / 清单 / 客户端 / 配置 / 内核）的操作共用这把可重入锁。
# 入库任务在 library_packages.LOCK 下跑，所以这里直接复用它，读-改-写才能互斥。
CONFIG_LOCK = library_packages.LOCK


def _busy_reason():
    with JOBS_LOCK:
        if any(job.get("state") == "running" and job.get("kind", "unlock") == "unlock"
               for job in JOBS.values()):
            return "准备"
    if _lock_held(CLIENT_OPERATION_LOCK):
        return "客户端"
    if _lock_held(INSTALL_LOCK):
        return "内核"
    return ""


def _lock_held(lock):
    """非阻塞探测锁是否被占用：先试 acquire(blocking=False)。

    acquire 失败且是 threading.Lock 时退回 locked()；Mock 的 acquire 调用不记录返回值，
    这里保守返回“被占用”以避免把真实占用误判为空闲。
    """
    fn = getattr(lock, "acquire", None)
    if not callable(fn):
        return False
    try:
        got = fn(blocking=False)
    except TypeError:
        got = None
    except Exception:
        got = False
    if got is None:
        probed = getattr(lock, "locked", None)
        if callable(probed):
            try:
                probed = probed()
            except Exception:
                probed = None
            if isinstance(probed, bool):
                return probed
        return True
    if got:
        try:
            lock.release()
        except Exception:
            pass
        return False
    return True


def diagnose_environment():
    h = health_snapshot()
    kernel = h.get("kernel") or {}
    key = h.get("key") or {}
    checks = [
        {"name": "Steam 目录", "status": "ok" if h.get("steam_ok") else "error", "detail": h.get("steam_dir") or "未检测到", "next": "在设置中指定包含 steam.exe 的目录", "page": "settings"},
        {"name": "安装资源", "status": "warn" if any(f.get("payload_missing") for f in kernel.get("files", [])) else "ok", "detail": "缺少 payload；配置包管理仍可使用" if any(f.get("payload_missing") for f in kernel.get("files", [])) else "payload 可用", "next": "补充 payload 后可安装或修复内核", "page": "settings"},
        {"name": "内核状态", "status": "ok" if kernel.get("ready") else "warn", "detail": "内核已就绪" if kernel.get("ready") else "内核尚未就绪", "next": "查看内核文件状态", "page": "settings"},
        {"name": "API Key", "status": "ok" if key.get("valid") else "warn", "detail": "Key 有效" if key.get("valid") else "常规清单下载需要有效 Key；社区获取和配置导入不需要 Key", "next": "常规下载可到设置保存 Key，也可在配置包页从社区获取", "page": "settings"},
        {"name": "写入权限", "status": "ok" if h.get("admin") else "warn", "detail": "管理员权限" if h.get("admin") else "普通用户；受保护的 Steam 目录可能无法写入", "next": "遇到权限错误时，以管理员身份运行", "page": "settings"},
        {"name": "Steam 进程", "status": "warn" if h.get("steam_running") else "ok", "detail": "Steam 正在运行；安装内核前需要退出" if h.get("steam_running") else "Steam 未运行", "next": "完成配置操作后重启 Steam", "page": "settings"},
    ]
    return {"checked_at": time.time(), "checks": checks, "issues": sum(c["status"] != "ok" for c in checks)}


def list_added():
    """列出已入库的游戏（两个 lua 目录里的 <appid>.lua），最近写入的排前面。

    只读本地文件，不发任何网络请求。
    """
    try:
        st = engine.load_state() or {}
    except Exception:
        st = {}
    names = st.get("names") if isinstance(st.get("names"), dict) else {}
    rows, seen = [], set()
    for d in (engine.LUA_DIR_OST, engine.STPLUGIN_DIR):
        try:
            files = os.listdir(d)
        except Exception:
            continue
        for f in files:
            m = re.fullmatch(r"(\d+)\.lua", f)
            if not m or m.group(1) in seen:
                continue
            appid = m.group(1)
            seen.add(appid)
            info = inspect(appid)
            cached_name = names.get(appid) or ""
            # acf 里是 Steam 的官方名（常为英文），缓存里有中文名时用中文
            if not info.get("name") or (cached_name and _has_cjk(cached_name)
                                        and not _has_cjk(info.get("name"))):
                info["name"] = cached_name or info.get("name") or ""
            info["cover"] = cover_file(appid)
            rows.append(info)
    rows.sort(key=lambda r: -(r.get("mtime") or 0))
    return rows


COVER_DIR = os.path.join(engine.STATE_DIR, "covers")
STORE_API = "https://store.steampowered.com/api/appdetails"


def cover_file(appid):
    """已缓存的封面路径；没缓存过返回空串。"""
    p = os.path.join(COVER_DIR, "%s.jpg" % appid)
    return p if os.path.exists(p) else ""


def _save_cover(appid, url):
    try:
        status, body = engine.http_get(url, timeout=20, retries=1, quiet=True)
    except Exception:
        return ""
    if status != 200 or len(body) < 512 or body[:2] != b"\xff\xd8":
        return ""
    try:
        os.makedirs(COVER_DIR, exist_ok=True)
        tmp = os.path.join(COVER_DIR, "%s.part" % appid)
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, os.path.join(COVER_DIR, "%s.jpg" % appid))
    except Exception:
        return ""
    return cover_file(appid)


def english_name(appid):
    """取游戏的英文名（商店接口 l=english），结果缓存进 state.names_en。

    state.names 里的名字是本地化过的（例如 4115450 -> 影之刃零），而修改器站只有
    英文标题，所以中文名搜不到时必须换成英文名再搜一次。
    """
    if not re.fullmatch(r"\d+", appid or ""):
        return ""
    st = engine.load_state() or {}
    cache = st.get("names_en") if isinstance(st.get("names_en"), dict) else {}
    if cache.get(appid):
        return cache[appid]
    try:
        code, body = engine.http_get(
            "https://store.steampowered.com/api/appdetails?appids=%s&l=english&cc=us" % appid,
            retries=2)
        if code == 200:
            d = json.loads(body.decode("utf-8", "replace")).get(appid) or {}
            nm = ((d.get("data") or {}).get("name")) or ""
            if nm:
                cache[appid] = nm
                st["names_en"] = cache
                engine.save_state(st)
                return nm
    except Exception:
        pass
    return ""


def trainer_search(kw, appid=""):
    """先按关键词搜；没结果且给了 appid 时，用英文名兜底再搜一次。"""
    tried, results = [], []
    if kw:
        tried.append(kw)
        results = trainer_manager.search(kw)
    if not results and appid:
        en = english_name(appid)
        if en and en not in tried:
            tried.append(en)
            results = trainer_manager.search(en)
    return tried, results


def _has_cjk(text):
    """名称里有没有中日韩字符——用来判断「这个中文名是不是比缓存里的英文名更好」。"""
    return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))


def fetch_meta(appids, limit=12):
    """给列表补名称和封面：查 Steam 商店接口，名称记进 state，封面落到本地缓存。

    两样都有的 appid 不会联网。一次最多处理 limit 个，返回 {appid: {...}}，
    没处理到的留给调用方下一轮再要。
    """
    out = {}
    try:
        st = engine.load_state() or {}
    except Exception:
        st = {}
    names = st.get("names") if isinstance(st.get("names"), dict) else {}
    dirty = False
    todo = []
    for appid in list(appids or [])[:limit]:
        appid = str(appid).strip()
        if not re.fullmatch(r"\d+", appid):
            continue
        cached = names.get(appid) or ""
        info = {"name": cached, "cover": cover_file(appid)}
        out[appid] = info
        # 名字是英文但商店可能有中文时，也去问一次（缓存里英文名不会自己变成中文）
        if not info["cover"] or not cached or not _has_cjk(cached):
            todo.append(appid)

    if todo:
        # 先批量取名字与封面地址（商店接口支持一次 20 个），再并发下载图片。
        # 之前是每个游戏一次请求 + 串行下图，30 多个游戏要等半分钟。
        details = _store_appdetails(todo)
        pending_cover = []
        for appid in todo:
            info = out[appid]
            d = details.get(appid) or {}
            name = str(d.get("name") or "").strip()
            old = names.get(appid) or ""
            if name and (not old or (not _has_cjk(old) and _has_cjk(name))):
                info["name"] = name
                names[appid] = name
                dirty = True
            if d.get("header_image") and not info["cover"]:
                pending_cover.append((appid, d["header_image"]))
        if pending_cover:
            with ThreadPoolExecutor(max_workers=8) as pool:
                for (appid, _u), saved in zip(
                        pending_cover, pool.map(lambda it: _save_cover(*it), pending_cover)):
                    if saved:
                        out[appid]["cover"] = saved
    if dirty:
        try:
            st["names"] = names
            engine.save_state(st)
        except Exception:
            pass
    return out


def search_games(query):
    """名称通过 Steam 商店搜索；链接与纯 App ID 先解析再补元数据。

    只有「纯数字 App ID」或「明确的 Steam 链接」才跳过名称搜索；像 "Left 4 Dead 2"
    这种标题里带数字的查询必须走商店搜索，不能被 extract_appid 的兜底正则误判成 appid。
    """
    query = str(query or "").strip()
    if not query or len(query) > 200:
        raise ValueError("请输入不超过 200 字的游戏名称、Steam 链接或 App ID。")
    appid = ""
    if query.isdigit() and 1 <= len(query) <= 12:
        appid = query
    elif "://" in query and ("steampowered.com" in query.lower()
                             or "steamcommunity.com" in query.lower()):
        appid = engine.extract_appid(query) or ""
    if "://" in query and not appid:
        raise ValueError("没有识别到游戏编号，请使用 Steam 游戏商店链接或名称。")
    if appid:
        meta = meta_rows([appid]).get(appid) or {}
        return [{"appid": appid, "name": meta.get("name") or "App ID " + appid,
                 "cover": meta.get("cover") or ""}]
    status, body = engine.http_get(
        "https://store.steampowered.com/api/storesearch/?" + urlencode(
            {"term": query, "l": "schinese", "cc": "CN"}),
        timeout=12, retries=1, quiet=True)
    if status != 200:
        raise RuntimeError("Steam 搜索暂时不可用（HTTP %s），可以改用商店链接或 App ID。" % status)
    data = json.loads(body.decode("utf-8"))
    rows, seen = [], set()
    for item in data.get("items", [])[:20]:
        appid = str(item.get("id") or "")
        if not appid.isdigit() or appid in seen:
            continue
        seen.add(appid)
        cover = str(item.get("tiny_image") or "")
        rows.append({"appid": appid, "name": str(item.get("name") or "App ID " + appid),
                     "cover": cover if cover.startswith("https://") else ""})
    return rows


def remove_game(appid):
    """移除一个已入库的游戏：删除它的 lua 授权文件。返回 (ok, 步骤日志)。"""
    appid = str(appid or "").strip()
    if not re.fullmatch(r"\d+", appid):
        return False, ["appid 不合法：%s" % appid]
    removed = []
    with CONFIG_LOCK:
        if configuration_busy():
            return False, ["有操作正在改写 Steam 目录，请完成后再移除。"]
        for d in (engine.LUA_DIR_OST, engine.STPLUGIN_DIR):
            p = os.path.join(d, "%s.lua" % appid)
            if not os.path.exists(p):
                continue
            try:
                os.remove(p)
            except Exception as e:
                return False, ["删除 %s 失败：%s" % (p, e)]
            removed.append(p)
    if not removed:
        return False, ["没有找到 appid %s 的 lua 文件" % appid]
    steps = ["已移除 appid %s" % appid]
    steps += ["  已删除 %s" % os.path.normpath(p) for p in removed]
    steps.append("depotcache 里已下载的清单保留；重启 Steam 后授权失效。")
    return True, steps


# ------------------------------------------------------------- Lua 编辑

LUA_MAX = 1024 * 1024


def lua_files(appid):
    """这个 appid 实际存在的 lua 副本，config/lua 在前。"""
    appid = str(appid or "").strip()
    if not re.fullmatch(r"\d{1,12}", appid):
        raise ValueError("App ID 格式无效")
    files = []
    for d in package_directories():
        p = os.path.join(d, "%s.lua" % appid)
        if os.path.isfile(p):
            files.append(p)
    return files


def lua_balance_problem(text):
    """只查括号和字符串是否闭合，不做语法解析。返回问题描述，没有问题返回空串。"""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    line = 1
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if text.startswith("--[[", i):
            end = text.find("]]", i + 4)
            if end < 0:
                return "第 %d 行的多行注释 --[[ 没有闭合" % line
            line += text.count("\n", i, end + 2)
            i = end + 2
            continue
        if text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch in "\"'":
            j = i + 1
            closed = False
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == ch:
                    closed = True
                    break
                if text[j] == "\n":
                    break
                j += 1
            if not closed:
                return "第 %d 行的字符串没有闭合" % line
            i = j + 1
            continue
        if ch in "([{":
            stack.append((ch, line))
        elif ch in ")]}":
            if not stack or stack[-1][0] != pairs[ch]:
                return "第 %d 行的 %s 没有与之配对的括号" % (line, ch)
            stack.pop()
        i += 1
    if stack:
        return "第 %d 行的 %s 没有闭合" % (stack[-1][1], stack[-1][0])
    return ""


def lua_read(appid):
    files = lua_files(appid)
    if not files:
        raise ValueError("没有找到 App ID %s 的 lua 文件" % appid)
    primary = files[0]
    with open(primary, "rb") as f:
        raw = f.read()
    if len(raw) > LUA_MAX:
        raise ValueError("Lua 配置超过 1 MB，无法在界面里编辑")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError as error:
        raise ValueError("Lua 不是 UTF-8 编码，无法在界面里编辑") from error
    return {"appid": str(appid), "path": primary, "text": text,
            "mode": library_packages.mode(text),
            "files": [{"path": p, "mtime": os.path.getmtime(p)} for p in files]}


def lua_write(appid, text, expected=None):
    """写入 lua 的多个副本。

    整个读-校验-写都在 CONFIG_LOCK 里完成，避免与入库任务的并发写入互相覆盖。
    """
    with CONFIG_LOCK:
        files = lua_files(appid)
        if not files:
            raise ValueError("没有找到 App ID %s 的 lua 文件" % appid)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("内容不能为空")
        with open(files[0], "rb") as f:
            old = f.read()
        body = text.replace("\r\n", "\n").replace("\r", "\n")
        problem = lua_balance_problem(body)
        if problem:
            raise ValueError(problem)
        if not re.search(r"addappid\(\s*%s\s*[,)]" % re.escape(str(appid)),
                         library_packages.parsing_text(body)):
            raise ValueError("缺少主游戏 addappid(%s)，保存后游戏库里会找不到它" % appid)
        newline = "\r\n" if b"\r\n" in old else "\n"
        data = newline.join(body.split("\n")).encode("utf-8")
        if old.startswith(b"\xef\xbb\xbf"):
            data = b"\xef\xbb\xbf" + data
        if len(data) > LUA_MAX:
            raise ValueError("Lua 配置不能超过 1 MB")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        written = []
        if expected is not None:
            try:
                current_text = old.decode("utf-8-sig")
            except UnicodeError:
                current_text = None
            if current_text != expected:
                raise ValueError("Lua 已在其他位置修改，请重新打开后再保存。")
        for path in files:
            with open(path, "rb") as f:
                current = f.read()
            if current == data:
                continue
            backup = "%s.bak-%s" % (path, stamp)
            with open(backup, "wb") as f:
                f.write(current)
            library_packages.atomic_write(path, data)
            written.append({"path": path, "backup": backup})
    if not written:
        return {"ok": True, "changed": False, "files": [],
                "message": "内容没有变化"}
    for item in written:
        record_ownership(item["path"], "lua", original=item["backup"],
                         appid=str(appid))
    return {"ok": True, "changed": True, "files": written,
            "message": "已保存 %d 个文件；重启 Steam 后生效" % len(written)}


DLC_MAX = 200
DLC_SECTION = "-- DLC"


def _dlc_line_re(item):
    return re.compile(r"^(\s*)(--)?\s*addappid\s*\(\s*%s\s*[,)]" % re.escape(item))


def _find_appid_line(lines, item):
    """返回 (行号, 是否被注释)；没有返回 (None, False)。"""
    pat = _dlc_line_re(item)
    for i, line in enumerate(lines):
        m = pat.match(line)
        if m:
            return i, bool(m.group(2))
    return None, False


def merge_dlc_text(text, appid, ids, mode="add"):
    """在 lua 文本里增删 DLC 的授权行，只动 addappid，不碰 depot / setManifestid。

    实测（2026-12-12，鬼谷八荒 1468810）：本体已拥有时，仅写 addappid(dlc) 就能让
    游戏认 DLC，不需要枚举 depot、不需要清单——所以这里刻意不查任何网络。
    """
    lines = (text or "").split("\n")
    added, removed = [], []

    base_idx, base_commented = _find_appid_line(lines, str(appid))
    if base_idx is None:
        lines.insert(0, "addappid(%s)" % appid)
    elif base_commented:
        lines[base_idx] = re.sub(r"^(\s*)--\s*", r"\1", lines[base_idx])

    if mode == "remove":
        for item in ids:
            idx, commented = _find_appid_line(lines, item)
            if idx is None or commented:
                continue
            lines[idx] = re.sub(r"^(\s*)", r"\1--", lines[idx])
            removed.append(item)
    else:
        pending = []
        for item in ids:
            idx, commented = _find_appid_line(lines, item)
            if idx is None:
                pending.append(item)
            elif commented:
                lines[idx] = re.sub(r"^(\s*)--\s*", r"\1", lines[idx])
                added.append(item)
        if pending:
            while lines and not lines[-1].strip():
                lines.pop()
            if not any(l.strip() == DLC_SECTION for l in lines):
                lines.append("")
                lines.append(DLC_SECTION)
            for item in pending:
                lines.append("addappid(%s)" % item)
                added.append(item)

    body = "\n".join(lines)
    if not body.endswith("\n"):
        body += "\n"
    return body, added, removed


IMPORT_MAX = 64 * 1024 * 1024
IMPORT_ENTRIES = 800
LUA_NAME_RE = re.compile(r"^(\d{1,12})\.lua$", re.I)
MANIFEST_NAME_RE = re.compile(r"^(\d{1,12})_(\d+)\.manifest$", re.I)


def _import_targets():
    """导入落点：lua 放 config/lua（首选项），清单放 depotcache。"""
    lua_dir = engine.LUA_DIR_OST
    depot_dir = engine.DEFAULT_DIR
    return lua_dir, depot_dir


def _write_with_backup(path, data, stamp):
    """有旧文件就先备份成 .bak-<时间戳>，再原子覆盖。返回备份路径（无旧文件为空串）。"""
    backup = ""
    if os.path.isfile(path):
        with open(path, "rb") as f:
            old = f.read()
        if old == data:
            return ("", False)
        backup = "%s.bak-%s" % (path, stamp)
        with open(backup, "wb") as f:
            f.write(old)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    library_packages.atomic_write(path, data)
    return (backup, True)


def import_package(data, filename=""):
    """识别外部包（zip / 单个 lua），写进 config/lua 与 depotcache。

    目前认得的形态，按内容判断而不是只看扩展名：
      · zip 里混着 <appid>.lua 与 <depot>_<gid>.manifest（Walftech / Hub 这类导出包）
      · 单个 .lua 文件
      · zip 里带目录前缀（config/lua/…、depotcache/…、steam_settings/…）也只取文件名
    其它条目一律跳过并在结果里列出来，不猜。
    """
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("文件是空的")
    if len(data) > IMPORT_MAX:
        raise ValueError("文件超过 %d MB" % (IMPORT_MAX // 1048576))

    luas, manifests, skipped = [], [], []
    is_zip = data[:2] == b"PK"
    if is_zip:
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as error:
            raise ValueError("不是有效的 zip：%s" % error)
        items = [i for i in zf.infolist() if not i.filename.endswith("/")]
        if len(items) > IMPORT_ENTRIES:
            raise ValueError("压缩包里条目太多（%d），只支持 %d 个以内" % (len(items), IMPORT_ENTRIES))
        for item in items:
            base = os.path.basename(item.filename.replace("\\", "/"))
            if not base or base.startswith("."):
                continue
            low = base.lower()
            if low.endswith(".lua"):
                luas.append((base, zf.read(item)))
            elif low.endswith(".manifest") and MANIFEST_NAME_RE.match(base):
                manifests.append((base, zf.read(item)))
            elif low.endswith(".manifest"):
                skipped.append("%s（清单名不是 <depot>_<gid>.manifest）" % base)
            elif "__macosx" in item.filename.lower() or low == ".ds_store":
                continue
            else:
                skipped.append(base)
    else:
        low = (filename or "").lower()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            raise ValueError("既不是 zip，也不是 UTF-8 文本的 lua")
        base = os.path.basename(filename or "import.lua")
        if not (low.endswith(".lua") or "addappid" in text):
            raise ValueError("认不出这个文件：既不是 zip，也不像 lua")
        if not LUA_NAME_RE.match(base):
            m = re.search(r"addappid\s*\(\s*(\d{1,12})", text)
            if not m:
                raise ValueError("lua 里找不到 addappid(<appid>)")
            base = "%s.lua" % m.group(1)
        luas.append((base, data))

    if not luas and not manifests:
        raise ValueError("包里没有可导入的 lua 或清单；跳过了：%s" % ("、".join(skipped[:5]) or "无"))

    lua_dir, depot_dir = _import_targets()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_lua, out_manifest, owned = [], [], []

    # 整个解析后的落盘阶段在 CONFIG_LOCK 内，和入库任务、DLC 写入互斥。
    with CONFIG_LOCK:
        for base, blob in luas:
            m = LUA_NAME_RE.match(base)
            if not m:
                skipped.append(base)
                continue
            appid = m.group(1)
            try:
                text = blob.decode("utf-8-sig")
            except UnicodeError:
                skipped.append("%s（不是 UTF-8）" % base)
                continue
            if not re.search(r"addappid\s*\(\s*%s\s*[,)]" % re.escape(appid), text):
                skipped.append("%s（缺少 addappid(%s)）" % (base, appid))
                continue
            problem = lua_balance_problem(text)
            if problem:
                skipped.append("%s（%s）" % (base, problem))
                continue
            path = os.path.join(lua_dir, "%s.lua" % appid)
            backup, changed = _write_with_backup(path, text.replace("\r\n", "\n").encode("utf-8"), stamp)
            if changed:
                owned.append((path, "lua", backup, appid))
            out_lua.append({"appid": appid, "path": path, "backup": backup, "changed": changed})

        for base, blob in manifests:
            m = MANIFEST_NAME_RE.match(base)
            path = os.path.join(depot_dir, base)
            backup, changed = _write_with_backup(path, blob, stamp)
            if changed:
                owned.append((path, "manifest", backup, m.group(1)))
            out_manifest.append({"name": base, "path": path, "backup": backup,
                                 "changed": changed, "size": len(blob)})
    for path, kind, backup, appid in owned:
        record_ownership(path, kind, original=backup, appid=appid)

    total = len(out_lua) + len(out_manifest)
    if not total:
        raise ValueError("没有可导入的内容；跳过：%s" % ("、".join(skipped[:5]) or "无"))
    return {"ok": True, "source": "zip" if is_zip else "lua", "filename": filename,
            "lua": out_lua, "manifests": out_manifest, "skipped": skipped,
            "message": "已导入 %d 个文件（lua %d、清单 %d）%s"
                       % (total, len(out_lua), len(out_manifest),
                          "；重启 Steam 后生效" if out_lua else "")}


def dlc_apply(appid, ids, mode="add"):
    """只写授权：把选中的 DLC 加进（或注释掉）对应 lua，然后返回结果。

    整个读-合并-写都在 CONFIG_LOCK 内，避免和入库任务同时改同一个 lua 时丢掉对方的行。
    """
    appid = str(appid or "").strip()
    if not re.fullmatch(r"\d{1,12}", appid):
        raise ValueError("App ID 格式无效")
    ids = [str(x).strip() for x in (ids or [])]
    ids = [x for x in dict.fromkeys(ids) if re.fullmatch(r"\d{1,12}", x)]
    if not ids:
        raise ValueError("没有可处理的 DLC App ID")
    if len(ids) > DLC_MAX:
        raise ValueError("一次最多处理 %d 个 DLC" % DLC_MAX)
    ids = [x for x in ids if x != appid]

    with CONFIG_LOCK:
        files = lua_files(appid)
        if files:
            with open(files[0], "rb") as f:
                text = f.read().decode("utf-8-sig")
            expected_text = text
            new_text, added, removed = merge_dlc_text(text, appid, ids, mode)
            if new_text == text:
                return {"ok": True, "changed": False, "appid": appid, "mode": mode,
                        "added": [], "removed": [], "files": [],
                        "message": "内容没有变化"}
            res = lua_write(appid, new_text, expected=expected_text)
        else:
            base_dir = package_directories()[0]
            new_text, added, removed = merge_dlc_text("", appid, ids, mode)
            path = os.path.join(base_dir, "%s.lua" % appid)
            os.makedirs(base_dir, exist_ok=True)
            library_packages.atomic_write(path, new_text.encode("utf-8"))
            record_ownership(path, "lua", appid=appid)
            res = {"ok": True, "changed": True, "files": [{"path": path, "backup": ""}],
                   "message": "已创建 lua；重启 Steam 后生效"}

    res.update({"appid": appid, "mode": mode, "added": added, "removed": removed})
    return res


def open_lua_dir(appid):
    files = lua_files(appid)
    if not files:
        return False, "没有找到 App ID %s 的 lua 文件" % appid
    folder = os.path.dirname(files[0])
    try:
        os.startfile(folder)
    except Exception as e:
        return False, "打开文件夹失败：%s" % e
    return True, folder


def restart_steam():
    steps = []
    if steam_running():
        if not kill_steam():
            return False, ["无法结束 Steam 进程，请手动重启 Steam"]
        steps.append("已结束 Steam 进程")
    exe = os.path.join(engine.STEAM_DIR, "steam.exe")
    if not os.path.isfile(exe):
        return False, steps + ["没有找到 steam.exe：%s" % exe]
    try:
        os.startfile(exe)
    except Exception as e:
        return False, steps + ["启动 Steam 失败：%s" % e]
    steps.append("已启动 Steam")
    return True, steps


# ------------------------------------------------------- Steam 客户端版本

CLIENT_CACHE = os.path.join(engine.STATE_DIR, "client_pkgs")
CLIENT_BACKUP = os.path.join(BASE_DIR, "backup")
CLIENT_OPERATION_LOCK = threading.Lock()
PINNED_CLIENT_VERSION = "1779486452"


def client_status():
    """随包附带的目标客户端版本 + 当前 Steam 目录里的版本 + 有没有可回滚的备份。"""
    info = steam_client.target_info(PAYLOAD)
    cur = steam_client.installed_version(engine.STEAM_DIR)
    return {
        "target": info,
        "current": cur,
        "current_built": steam_client.fmt_version(cur) if cur else "",
        "backup": steam_client.latest_backup(CLIENT_BACKUP),
    }


def start_client_restore(freeze_updates=False):
    """起一个后台任务拉取并覆盖目标版本的客户端包。返回 job id。"""
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "appid": "", "kind": "client", "state": "running",
           "log": [], "summary": None, "error": None, "total": 0,
           "progress": {"done": 0}, "started": time.time(), "finished": None}
    if not CLIENT_OPERATION_LOCK.acquire(blocking=False):
        raise ValueError("已有 Steam 客户端操作正在运行。")
    try:
        with CONFIG_LOCK:
            if _busy_reason() in ("准备", "内核"):
                raise ValueError("有操作正在改写 Steam 目录，请完成后再回退客户端。")
            if freeze_updates:
                root = engine.STEAM_DIR
                if not engine._looks_like_steam(root):
                    raise ValueError("没有找到有效的 Steam 安装目录。")
                if steam_running():
                    raise ValueError("请先完全退出 Steam，再确认回退。")
                target = steam_client.target_info(PAYLOAD) or {}
                if target.get("version") != PINNED_CLIENT_VERSION:
                    raise ValueError("安装包未包含指定的 2026 年 5 月 22 日客户端清单。")
                check_update_config(root)
        with JOBS_LOCK:
            JOBS[jid] = job
        threading.Thread(target=_run_client, args=(job, root, freeze_updates), daemon=True).start()
    except Exception:
        CLIENT_OPERATION_LOCK.release()
        raise
    return jid


def check_update_config(root):
    """Do not overwrite a user-owned/custom Steam configuration."""
    path = os.path.join(root, CFG_NAME)
    if os.path.lexists(path):
        if os.path.islink(path) or not os.path.isfile(path):
            raise ValueError("steam.cfg 不是普通文件，已停止。")
        with open(path, "rb") as file:
            content = file.read(64 * 1024 + 1)
        if content.replace(b"\r\n", b"\n").strip() != CFG_BODY.encode().replace(b"\r\n", b"\n").strip():
            raise ValueError("检测到自定义 steam.cfg，为避免覆盖已有设置，未执行回退。")
        return path, True
    return path, False


def _run_client(job, root, freeze_updates=False):
    started = False
    try:
        def before_apply():
            if steam_running():
                raise ValueError("下载期间 Steam 已启动，未覆盖客户端。")
            check_update_config(root)

        def after_apply():
            path, exists = check_update_config(root)
            if not exists:
                with open(path, "xb") as file:
                    file.write(CFG_BODY.encode("utf-8"))
            record_ownership(path, "cfg")
            job["log"].append("已禁止 Steam 客户端自动更新。")

        steam_client.run_restore(job, root, PAYLOAD, CLIENT_BACKUP, CLIENT_CACHE,
                                 before_apply=before_apply if freeze_updates else None,
                                 after_apply=after_apply if freeze_updates else None)
        started = True
    finally:
        job["finished"] = time.time()
        CLIENT_OPERATION_LOCK.release()


def rollback_client():
    """把最近一次客户端备份覆盖回去。"""
    with CONFIG_LOCK:
        if configuration_busy():
            return False, ["有操作正在改写 Steam 目录，请完成后再回滚。"]
        return steam_client.rollback(steam_client.latest_backup(CLIENT_BACKUP),
                                     engine.STEAM_DIR)


# ------------------------------------------------------------------ 修改器

TRAINER_DIR = os.path.join(BASE_DIR, "trainers")
trainer_manager.configure(os.path.join(engine.STATE_DIR, "trainer-index.json"))


def _trainer_path(name):
    """把修改器目录名解析成真实路径；只认 trainers/ 下的一级目录，挡住穿越。"""
    name = (name or "").strip()
    if not name or name in (".", "..") or any(c in name for c in '\\/:*?"<>|'):
        return ""
    path = os.path.normpath(os.path.join(TRAINER_DIR, name))
    if os.path.dirname(path) != os.path.normpath(TRAINER_DIR) or not os.path.isdir(path):
        return ""
    return path


def trainer_rows():
    """已下载的修改器：trainers/ 下每个一级目录一行，按最后修改时间倒序。"""
    rows = []
    try:
        names = os.listdir(TRAINER_DIR)
    except Exception:
        return rows
    for name in names:
        path = _trainer_path(name)
        if not path:
            continue
        size, files, mtime = 0, 0, os.path.getmtime(path)
        for root, _dirs, fs in os.walk(path):
            for f in fs:
                fp = os.path.join(root, f)
                try:
                    size += os.path.getsize(fp)
                    mtime = max(mtime, os.path.getmtime(fp))
                    files += 1
                except Exception:
                    pass
        rows.append({"name": name, "path": path, "size": size,
                     "files": files, "mtime": mtime})
    rows.sort(key=lambda r: -r["mtime"])
    return rows


def start_trainer_get(url, pick=0):
    """起一个后台任务下载修改器，返回 job id。"""
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "appid": "", "kind": "trainer", "state": "running",
           "log": [], "summary": None, "error": None, "total": 0,
           "progress": {"done": 0}, "started": time.time(), "finished": None}
    with JOBS_LOCK:
        JOBS[jid] = job
    threading.Thread(target=_run_trainer, args=(job, url, pick), daemon=True).start()
    return jid


def _run_trainer(job, url, pick):
    def prog(done, total):
        job["progress"] = {"done": done}
        if total:
            job["total"] = total

    try:
        r = trainer_manager.fetch(url, TRAINER_DIR, pick, progress=prog)
        job["log"] = ["已下载 %s（%.1f MB）" % (r["name"], r["size"] / 1048576.0),
                      "位置：%s" % r["folder"]]
        if r.get("kind") == "zip":
            job["log"].append("压缩包已自动解压。")
        job["summary"] = r
        job["state"] = "done"
    except Exception as e:
        job["error"] = str(e)
        job["state"] = "error"
    finally:
        job["finished"] = time.time()


def remove_trainer(name):
    path = _trainer_path(name)
    if not path:
        return False, ["没有这个修改器：%s" % name]
    try:
        shutil.rmtree(path)
    except Exception as e:
        return False, ["删除失败：%s" % e]
    return True, ["已删除 %s" % path]


def open_trainer(name):
    path = _trainer_path(name)
    if not path:
        return False, "没有这个修改器：%s" % name
    try:
        os.startfile(path)
    except Exception as e:
        return False, "打开失败：%s" % e
    return True, "已在资源管理器里打开"


# ------------------------------------------------- 归属记录 / 净化 / 只读比对

OWNERSHIP_FILE = os.path.join(BASE_DIR, "backup", "unlock-ownership.json")
OWNERSHIP_LOCK = threading.Lock()
WORKSHOP_API = ("https://api.steampowered.com/ISteamRemoteStorage/"
                "GetPublishedFileDetails/v1/")
WORKSHOP_COVER_DIR = os.path.join(engine.STATE_DIR, "covers", "workshop")


def _ownership_load():
    try:
        with open(OWNERSHIP_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {"version": 1, "files": {}}
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return {"version": 1, "files": {}}
    return data


def record_ownership(path, kind, original=None, appid="", unbacked=False):
    """记下 Unlock 写过的文件：写入后的哈希，以及被覆盖文件的备份位置。

    没有这条记录的文件，净化时一律不碰——不按文件名猜测归属。
    """
    path = os.path.normpath(path)
    try:
        digest = sha256_file(path)
        size = os.path.getsize(path)
    except Exception:
        return False
    with OWNERSHIP_LOCK:
        data = _ownership_load()
        entry = data["files"].get(path) or {}
        if original is None:
            original = entry.get("original")
        data["files"][path] = {
            "kind": kind, "sha256": digest, "size": size,
            "original": original or "", "appid": str(appid or ""),
            "unbacked": bool(unbacked) or bool(entry.get("unbacked")),
            "recorded_at": time.time()}
        try:
            library_packages.atomic_write(
                OWNERSHIP_FILE,
                json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        except Exception:
            return False
    return True


def _inside_root(path, root):
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(root)]) \
            == os.path.abspath(root)
    except Exception:
        return False


def _cfg_is_ours(path):
    try:
        with open(path, "rb") as f:
            body = f.read(64 * 1024 + 1)
    except Exception:
        return False
    return body.replace(b"\r\n", b"\n").strip() \
        == CFG_BODY.encode("utf-8").replace(b"\r\n", b"\n").strip()


def cleanup_plan(keep_lua=True):
    """净化预检：列出能核实归属的写入，以及明确不会处理的文件。只读，不改任何东西。"""
    root = engine.STEAM_DIR
    blocked = []
    if not engine._looks_like_steam(root):
        blocked.append("没有找到有效的 Steam 安装目录。")
    if steam_running():
        blocked.append("Steam 正在运行，请先完全退出 Steam。")
    mutating = _busy_reason()
    if mutating:
        blocked.append("%s操作正在运行，请完成后再净化。" % (
            {"准备": "游戏准备任务", "客户端": "Steam 客户端",
             "内核": "内核安装"}.get(mutating, mutating)))

    data = _ownership_load()
    items, owned = [], set()
    for path, entry in sorted(data["files"].items()):
        p = os.path.normpath(path)
        kind = entry.get("kind") or ""
        item = {"path": p, "name": os.path.basename(p), "kind": kind,
                "action": "skip", "reason": "", "appid": entry.get("appid") or "",
                "original": entry.get("original") or ""}
        items.append(item)
        if not _inside_root(p, root):
            item["reason"] = "不在当前 Steam 目录内，不会处理"
            continue
        owned.add(os.path.normcase(os.path.abspath(p)))
        if not os.path.isfile(p):
            item["reason"] = "文件已不存在"
            item["action"] = "gone"
            continue
        try:
            current = sha256_file(p)
        except Exception:
            item["reason"] = "无法读取文件，不会处理"
            continue
        if current != entry.get("sha256"):
            item["reason"] = "记录之后被修改过，无法确认归属，不会处理"
            continue
        if kind == "cfg":
            if not _cfg_is_ours(p):
                item["reason"] = "内容与 Unlock 写入的不一致，不会处理"
                continue
            item["action"] = "restore" if item["original"] and os.path.isfile(item["original"]) else "remove"
            item["reason"] = "恢复被覆盖的原配置" if item["action"] == "restore" else "删除 Unlock 写入的配置"
        elif kind == "kernel":
            if entry.get("unbacked"):
                item["reason"] = "覆盖前没能备份原文件，无法安全还原，不会处理"
                continue
            item["action"] = "restore" if item["original"] and os.path.isfile(item["original"]) else "remove"
            item["reason"] = "还原覆盖前的原文件" if item["action"] == "restore" else "删除 Unlock 写入的内核文件"
        elif kind == "lua":
            if keep_lua:
                item["action"] = "keep"
                item["reason"] = "按选择保留 Lua"
            else:
                item["action"] = "remove"
                item["reason"] = "删除 Unlock 写入的 Lua"
        else:
            item["reason"] = "未知的记录类型，不会处理"

    unverified = []
    for name in KERNEL_FILES + [CFG_NAME]:
        p = os.path.join(root, name)
        if os.path.isfile(p) and os.path.normcase(os.path.abspath(p)) not in owned:
            unverified.append({"path": p, "name": name,
                               "reason": "没有 Unlock 写入记录，不会按文件名删除"})
    actionable = [i for i in items if i["action"] in ("restore", "remove")]
    return {"steam_dir": root, "keep_lua": bool(keep_lua), "blocked": blocked,
            "items": items, "unverified": unverified, "actionable": len(actionable),
            "message": ("没有可核实的 Unlock 写入记录，净化不会改动任何文件。"
                        if not actionable else
                        "将处理 %d 个可核实的文件；其余文件保持原样。" % len(actionable))}


def apply_cleanup(keep_lua=True):
    """执行净化。逐个备份当前内容，失败时整体回滚。返回 (ok, 步骤日志, 预检结果)。

    预检与写入都在 CONFIG_LOCK 内完成，避免预检后被并发写入改掉归属判断。
    """
    with CONFIG_LOCK:
        plan = cleanup_plan(keep_lua)
        if plan["blocked"]:
            return False, list(plan["blocked"]), plan
        todo = [i for i in plan["items"] if i["action"] in ("restore", "remove")]
        if not todo:
            return False, ["没有可核实的 Unlock 写入需要撤销，未改动任何文件。"], plan
        return _apply_cleanup(plan, todo)


def _apply_cleanup(plan, todo):
    """调用方需持有 CONFIG_LOCK。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = os.path.join(BASE_DIR, "backup", "cleanup-%s" % stamp)
    steps, index, done = [], [], []
    try:
        os.makedirs(backup_dir, exist_ok=False)
        for n, item in enumerate(todo):
            bak = os.path.join(backup_dir, "%04d-%s" % (n, item["name"]))
            shutil.copy2(item["path"], bak)
            index.append({"path": item["path"], "backup": bak,
                          "action": item["action"], "original": item["original"]})
        with open(os.path.join(backup_dir, "index.json"), "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)
        for item in todo:
            if item["action"] == "restore" and os.path.isfile(item["original"]):
                shutil.copy2(item["original"], item["path"])
                steps.append("已还原 %s" % item["name"])
            else:
                os.remove(item["path"])
                steps.append("已删除 %s" % item["name"])
            done.append(item)
    except Exception as error:
        for entry in reversed(index):
            try:
                if os.path.isfile(entry["backup"]):
                    shutil.copy2(entry["backup"], entry["path"])
            except Exception:
                pass
        return False, steps + ["净化失败，已恢复原状：%s" % error], plan

    with OWNERSHIP_LOCK:
        data = _ownership_load()
        for item in done:
            data["files"].pop(os.path.normpath(item["path"]), None)
        try:
            library_packages.atomic_write(
                OWNERSHIP_FILE,
                json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        except Exception:
            steps.append("[警告] 归属记录未能更新")
    steps.append("本次改动已备份到 %s" % backup_dir)
    if keep_lua:
        steps.append("Lua 配置按选择保留。")
    steps.append("Steam 客户端的自动更新已恢复；重启 Steam 后生效。")
    return True, steps, plan


# --------------------------------------------------------- 只读快照比对

def snapshot_check(appid):
    """只读比对：本地 Lua 固定的清单号 vs Steam 公开的当前清单号，并探测 Hub 是否有这些清单。

    不写任何文件。state 区分 current / update / missing / partial / auth / network /
    unavailable，缺版本与网络、权限失败不会混在一起。
    """
    appid = str(appid or "").strip()
    if not re.fullmatch(r"\d{1,12}", appid):
        raise ValueError("App ID 格式无效")
    files = lua_files(appid)
    local_refs = {}
    if files:
        try:
            with open(files[0], encoding="utf-8-sig", errors="replace") as f:
                local_refs = library_packages.refs(f.read())
        except Exception:
            local_refs = {}
    cached = sum(1 for d, g in local_refs.items()
                 if os.path.isfile(os.path.join(engine.DEFAULT_DIR,
                                                "%s_%s.manifest" % (d, g))))
    out = {"appid": appid, "checked_at": time.time(), "need_key": False,
           "key_url": engine.KEY_URL,
           "local": {"depots": len(local_refs), "cached": cached, "lua": bool(files)},
           "remote": {"depots": 0, "name": ""},
           "changed": [], "missing": [],
           "hub": {"probed": 0, "absent": [], "auth": False, "network": False},
           "state": "network", "message": ""}
    try:
        name, deps = engine.fetch_depots(appid)
    except Exception as error:
        text = str(error)
        if "HTTP" in text:
            out["state"] = "network"
            out["message"] = "Steam 公开清单查询失败（%s），无法比对。" % text
        else:
            out["state"] = "unavailable"
            out["message"] = "Steam 公开渠道没有这个 App ID 的清单信息（%s）。" % text
        return out
    out["remote"] = {"depots": len(deps), "name": name}
    remote = {}
    for depotid, _branch, gid, _size in deps:
        remote.setdefault(depotid, gid)
    for depotid, gid in sorted(remote.items()):
        if depotid not in local_refs:
            out["missing"].append({"depot": depotid, "remote": gid})
        elif local_refs[depotid] != gid:
            out["changed"].append({"depot": depotid, "local": local_refs[depotid],
                                   "remote": gid})

    key = (engine.load_state().get("apikey") or "").strip()
    for depotid, _branch, gid, _size in deps[:4]:
        out["hub"]["probed"] += 1
        if key:
            url = "%s?%s" % (engine.MANIFEST_API, urlencode(
                {"apikey": key, "depotid": depotid, "manifestid": gid}))
            try:
                code, _body = engine.http_get(url, timeout=25, retries=1, quiet=True)
            except Exception:
                code = 0
            if code == 200:
                continue
            if code == 404:
                out["hub"]["absent"].append(depotid)
            elif code == 403:
                out["hub"]["auth"] = True
            else:
                out["hub"]["network"] = True
        else:
            # 没有 Key 不再直接放弃：用内核同一批 provider（20770407 等）判断清单是否可得
            try:
                got = bool(engine.provider_code(depotid, gid))
            except Exception:
                got = None
            if got:
                continue
            if got is None:
                out["hub"]["network"] = True
            else:
                out["hub"]["absent"].append(depotid)

    hub = out["hub"]
    if hub["auth"] and not hub["absent"]:
        out["state"] = "auth"
        out["need_key"] = True
        out["message"] = "Hub Key 无效或已过期，无法确认 Hub 版本；可以先查社区候选。"
    elif hub["absent"] and len(hub["absent"]) == hub["probed"]:
        out["state"] = "missing"
        out["message"] = "Hub 没有这个游戏所需的清单版本；本地配置未改动，可以查社区候选。"
    elif hub["absent"]:
        out["state"] = "partial"
        out["message"] = "Hub 缺少 %d 个 depot 的清单；可以查社区候选补齐。" % len(hub["absent"])
    elif hub["network"]:
        out["state"] = "network"
        out["message"] = "Hub 查询失败或被限流，这次无法确认版本；稍后重试。"
    elif out["changed"] or out["missing"]:
        out["state"] = "update"
        out["message"] = "Steam 公开清单已变化：%d 个 depot 需要更新，%d 个本地未登记。" % (
            len(out["changed"]), len(out["missing"]))
    else:
        out["state"] = "current"
        out["message"] = "本地固定版本与 Steam 公开清单一致。"
    return out


# ------------------------------------------------------------ 真实 DLC

def _store_appdetails(appids, lang="schinese", cc="cn"):
    out = {}
    ids = [str(a) for a in appids if re.fullmatch(r"\d{1,12}", str(a or ""))]
    for i in range(0, len(ids), 20):
        chunk = ids[i:i + 20]
        url = "%s?%s" % (STORE_API, urlencode(
            {"appids": ",".join(chunk), "l": lang, "cc": cc}))
        try:
            status, body = engine.http_get(url, timeout=20, retries=1, quiet=True)
        except Exception:
            continue
        if status != 200:
            continue
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for aid, node in data.items():
            if isinstance(node, dict) and node.get("success") \
                    and isinstance(node.get("data"), dict):
                out[str(aid)] = node["data"]
    return out


def dlc_rows(appid):
    """Steam 商店登记的真实 DLC：名称、封面，以及本地 Lua 是否登记了这个 App ID。"""
    appid = str(appid or "").strip()
    if not re.fullmatch(r"\d{1,12}", appid):
        raise ValueError("App ID 格式无效")
    base = _store_appdetails([appid]).get(appid)
    if base is None:
        raise RuntimeError("Steam 商店接口没有返回这个 App ID 的数据。")
    ids = list(dict.fromkeys(str(x) for x in (base.get("dlc") or [])
                             if str(x).isdigit()))
    if not ids:
        return {"appid": appid, "items": [], "total": 0, "truncated": False,
                "source": "store", "message": "Steam 商店没有登记这个游戏的 DLC。"}
    shown = ids[:120]
    details = _store_appdetails(shown)
    try:
        st = engine.load_state() or {}
    except Exception:
        st = {}
    cache = st.get("dlc") if isinstance(st.get("dlc"), dict) else {}
    parsed = ""
    try:
        files = lua_files(appid)
        if files:
            with open(files[0], encoding="utf-8-sig", errors="replace") as f:
                parsed = library_packages.parsing_text(f.read())
    except Exception:
        parsed = ""
    lua_lines = parsed.split("\n")
    items, dirty = [], False
    for did in shown:
        info = details.get(did) or {}
        entry = cache.get(did) if isinstance(cache.get(did), dict) else {}
        name = str(info.get("name") or entry.get("name") or "").strip()
        cover = cover_file(did)
        if not cover and info.get("header_image"):
            cover = _save_cover(did, info["header_image"])
        if name and entry.get("name") != name:
            entry["name"] = name
            dirty = True
        if entry:
            cache[did] = entry
        found, commented = _find_appid_line(lua_lines, did)
        items.append({
            "appid": did, "name": name or "App ID " + did,
            "cover": cover_url(did) if cover else "",
            "configured": found is not None and not commented})
    if dirty:
        try:
            st["dlc"] = cache
            engine.save_state(st)
        except Exception:
            pass
    return {"appid": appid, "items": items, "total": len(ids),
            "truncated": len(ids) > len(shown), "source": "store",
            "message": "名称与封面来自 Steam 商店；「已纳入」表示本地 Lua 登记了这个 App ID。"}


# -------------------------------------------------------- 创意工坊订阅

def _vdf_parse(text):
    """极简 VDF 解析，够读 appworkshop_<appid>.acf。返回嵌套 dict。"""
    n = len(text)

    def block(i):
        out = {}
        while i < n:
            while i < n and text[i] in " \t\r\n":
                i += 1
            if i >= n:
                break
            if text[i] == "}":
                return out, i + 1
            if text[i] != '"':
                i += 1
                continue
            key, i = quoted(i)
            while i < n and text[i] in " \t\r\n":
                i += 1
            if i < n and text[i] == "{":
                out[key], i = block(i + 1)
            elif i < n and text[i] == '"':
                out[key], i = quoted(i)
            else:
                i += 1
        return out, i

    def quoted(i):
        j, buf = i + 1, []
        while j < n and text[j] != '"':
            if text[j] == "\\" and j + 1 < n:
                buf.append(text[j + 1])
                j += 2
                continue
            buf.append(text[j])
            j += 1
        return "".join(buf), j + 1

    data, _ = block(0)
    return data


def workshop_cover_file(pid):
    p = os.path.join(WORKSHOP_COVER_DIR, "%s.jpg" % pid)
    return p if os.path.isfile(p) else ""


def _save_workshop_cover(pid, url):
    path = os.path.join(WORKSHOP_COVER_DIR, "%s.jpg" % pid)
    if os.path.isfile(path):
        return path
    try:
        status, body = engine.http_get(url, timeout=20, retries=1, quiet=True)
    except Exception:
        return ""
    if status != 200 or len(body) < 512 or body[:2] != b"\xff\xd8":
        return ""
    try:
        os.makedirs(WORKSHOP_COVER_DIR, exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, path)
    except Exception:
        return ""
    return path


def _workshop_details(ids):
    """公开接口取标题、预览图和创建/更新时间；不需要 Web API Key。"""
    if not ids:
        return {}
    form = [("itemcount", str(len(ids)))]
    form += [("publishedfileids[%d]" % i, pid) for i, pid in enumerate(ids)]
    try:
        request = urllib.request.Request(
            WORKSHOP_API, data=urlencode(form).encode("utf-8"),
            headers={"User-Agent": engine.UA})
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except Exception:
        return {}
    out = {}
    for row in (payload.get("response") or {}).get("publishedfiledetails") or []:
        pid = str(row.get("publishedfileid") or "")
        if pid:
            out[pid] = row
    return out


def installed_rows():
    """Steam 已安装的游戏（读 steamapps/appmanifest_*.acf）。

    与「已入库」（list_added，只看 lua）完全分开：这里回答的是「Steam 里装了什么」，
    用来给已购买但没入库的游戏补 DLC 授权——那条路径不需要 depot，也不需要先入库。
    """
    base = os.path.join(engine.STEAM_DIR, "steamapps")
    try:
        files = os.listdir(base)
    except OSError as error:
        raise RuntimeError("读不到 Steam 的 steamapps 目录：%s" % error)
    rows = []
    for name in files:
        m = re.fullmatch(r"appmanifest_(\d+)\.acf", name)
        if not m:
            continue
        appid = m.group(1)
        try:
            text = open(os.path.join(base, name), "rb").read().decode("utf-8", "replace")
            parsed = _vdf_parse(text)
        except (OSError, UnicodeError):
            continue
        node = parsed.get("AppState") if isinstance(parsed, dict) else None
        if not isinstance(node, dict):
            continue
        try:
            size = int(node.get("SizeOnDisk") or 0)
        except (TypeError, ValueError):
            size = 0
        try:
            updated = int(node.get("LastUpdated") or 0)
        except (TypeError, ValueError):
            updated = 0
        try:
            lua = bool(lua_files(appid))
        except ValueError:
            lua = False
        rows.append({"appid": appid, "name": str(node.get("name") or "").strip(),
                     "size": size, "updated": updated, "has_lua": lua,
                     "cover": cover_url(appid), "installed": True})
    rows.sort(key=lambda r: -(r.get("updated") or 0))
    return {"steam_dir": engine.STEAM_DIR, "items": rows, "total": len(rows),
            "message": "来自 Steam 的已安装列表，与「已入库」无关；"
                       "这里加的 DLC 会写进 config/lua，重启 Steam 后生效。"}


def workshop_rows(appid):
    """本机 Steam 记录的创意工坊订阅：安装状态与路径由后端核实，不使用演示路径。"""
    appid = str(appid or "").strip()
    if not re.fullmatch(r"\d{1,12}", appid):
        raise ValueError("App ID 格式无效")
    acf = os.path.join(engine.STEAM_DIR, "steamapps", "appworkshop_%s.acf" % appid)
    if not os.path.isfile(acf):
        return {"appid": appid, "items": [], "source": "local",
                "message": "本机没有这个游戏的创意工坊记录（未订阅或未安装）。"}
    try:
        with open(acf, encoding="utf-8", errors="replace") as f:
            data = _vdf_parse(f.read())
    except Exception as error:
        raise RuntimeError("无法读取创意工坊记录：%s" % error)
    node = data.get("appworkshop_%s" % appid)
    if not isinstance(node, dict):
        node = next((v for v in data.values() if isinstance(v, dict)), {})
    installed = node.get("WorkshopItemsInstalled") \
        if isinstance(node.get("WorkshopItemsInstalled"), dict) else {}
    depots = node.get("InstalledDepots") \
        if isinstance(node.get("InstalledDepots"), dict) else {}
    ids = sorted(set(installed) | set(depots),
                 key=lambda x: int(x) if str(x).isdigit() else 0)
    content_root = os.path.join(engine.STEAM_DIR, "steamapps", "workshop",
                                "content", appid)
    details = _workshop_details(ids[:100])
    items = []
    for pid in ids[:100]:
        folder = os.path.join(content_root, str(pid))
        on_disk = os.path.isdir(folder)
        info = installed.get(pid) if isinstance(installed.get(pid), dict) else {}
        depot = depots.get(pid) if isinstance(depots.get(pid), dict) else {}
        recorded = info.get("timeupdated") or depot.get("timeupdated") or 0
        try:
            recorded = int(recorded)
        except Exception:
            recorded = 0
        row = details.get(str(pid)) or {}
        title = str(row.get("title") or "").strip()
        cover = ""
        if row.get("preview_url"):
            cover = "/api/workshop-cover/%s.jpg" % pid \
                if _save_workshop_cover(str(pid), row["preview_url"]) else ""
        try:
            created = int(row.get("time_created") or 0)
        except Exception:
            created = 0
        items.append({
            "id": str(pid), "name": title or "创意工坊项目 " + pid,
            "creator": str(row.get("creator") or ""),
            "cover": cover, "installed": on_disk,
            "path": folder if on_disk else "",
            "size": int(info.get("size") or 0) if str(info.get("size") or "").isdigit() else 0,
            "recorded_at": recorded, "created_at": created,
            "time_label": "本地记录时间"})
    return {"appid": appid, "items": items, "source": "local",
            "message": "订阅与安装状态来自本机 Steam 记录；封面与标题来自 Steam 公开接口。"
                       "Steam 不在本机记录订阅时间，这里显示的是本地记录时间。"}


def open_workshop_item(appid, pid):
    appid = str(appid or "").strip()
    pid = str(pid or "").strip()
    if not re.fullmatch(r"\d{1,12}", appid) or not re.fullmatch(r"\d{1,20}", pid):
        return False, "参数不合法"
    root = os.path.join(engine.STEAM_DIR, "steamapps", "workshop", "content", appid)
    folder = os.path.normpath(os.path.join(root, pid))
    if not _inside_root(folder, root) or not os.path.isdir(folder):
        return False, "本机没有这个创意工坊项目的安装目录"
    try:
        os.startfile(folder)
    except Exception as error:
        return False, "打开文件夹失败：%s" % error
    return True, folder


# ------------------------------------------------------------------ 页面

_STATIC_CTYPE = {".html": "text/html; charset=utf-8",
                 ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8",
                 ".svg": "image/svg+xml",
                 ".png": "image/png",
                 ".jpg": "image/jpeg",
                 ".ico": "image/x-icon"}


def webui_file(rel):
    """把 /webui/ 下的相对路径解析成真实文件，挡住目录穿越。"""
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        return None
    path = os.path.join(WEBUI_DIR, *rel.split("/"))
    if not os.path.isfile(path):
        return None
    if os.path.splitext(path)[1].lower() not in _STATIC_CTYPE:
        return None
    return path


def cover_url(appid):
    return "/api/cover/%s.jpg" % appid if cover_file(appid) else ""


def list_rows():
    """已入库列表，封面换成前端能直接用的 URL。"""
    rows = list_added()
    for r in rows:
        r["cover"] = cover_url(r.get("appid"))
    return rows


def meta_rows(appids):
    out = fetch_meta(appids)
    for appid, info in out.items():
        if info.get("cover"):
            info["cover"] = cover_url(appid)
    return out


def client_log(level, message):
    """前端把 JS 报错回传到这里；打包后没有控制台，出问题只能靠日志文件。"""
    try:
        path = os.path.join(BASE_DIR, "webui.log")
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s [%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                      level, str(message)[:2000]))
    except Exception:
        pass
    return True


class Handler(BaseHTTPRequestHandler):
    server_version = "SteamUnlock/1.0"

    def log_message(self, fmt, *args):
        pass  # 静音，避免控制台被 GET 刷屏

    # ---------- 基础 ----------
    def _origin_ok(self):
        o = self.headers.get("Origin")
        if not o:
            return True  # 书签跳转 / curl / 同源，无 Origin
        if o == "https://store.steampowered.com":
            return True
        if o.startswith(("chrome-extension://", "moz-extension://")):
            # 只放行本仓库 extension/ 里的扩展。manifest.json 通过固定 key 得到稳定 ID
            # （xntjcsuufvykyqoh）；其它扩展即使已安装也不能调用写接口。
            ext_id = o.split("://", 1)[1].split("/", 1)[0].lower()
            return ext_id in EXTENSION_IDS
        # webui 自己发的请求：Origin 必须和回环地址上的 Host 完全一致，
        # 只比 Host 会让 DNS 重绑定的页面冒充同源，所以先把 Host 限死在回环。
        host = (self.headers.get("Host") or "").lower()
        if not host.startswith(("127.0.0.1", "localhost", "[::1]")):
            return False
        return o.lower() in ("http://" + host, "https://" + host)

    def _cors(self):
        o = self.headers.get("Origin")
        if o and self._origin_ok():
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            if n > 12 * 1024 * 1024:
                return {"_oversized": True}
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---------- GET ----------
    def _static(self, path):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            return self._json({"error": "not found"}, 404)
        return self._send(200, data,
                          _STATIC_CTYPE[os.path.splitext(path)[1].lower()])

    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        q = parse_qs(u.query)
        if p in ("/", "/index.html", "/go", "/workbench"):
            return self._static(os.path.join(WEBUI_DIR, "workbench.html"))
        if p == "/legacy":
            return self._static(os.path.join(WEBUI_DIR, "legacy", "index.html"))
        if p.startswith("/webui/"):
            f = webui_file(p[len("/webui/"):])
            return self._static(f) if f else self._json({"error": "not found"}, 404)
        if p.startswith("/api/cover/"):
            appid = os.path.splitext(os.path.basename(p))[0]
            f = cover_file(appid) if re.fullmatch(r"\d+", appid) else ""
            return self._static(f) if f else self._json({"error": "not found"}, 404)
        if p == "/api/health":
            return self._json(health_snapshot())
        if p == "/api/kernel-support":
            try:
                return self._json(kernel_support(force=bool(q.get("force"))))
            except Exception as error:
                return self._json({"error": str(error)}, 502)
        if p == "/api/inspect":
            return self._json(inspect((q.get("appid") or [""])[0]))
        if p == "/api/list":
            return self._json(list_rows())
        if p == "/api/diagnose":
            return self._json(diagnose_environment())
        if p == "/api/community/sources":
            try:
                return self._json({"sources":community_sources.sources(load_config().get("community_repos", []))})
            except ValueError as error:
                return self._json({"error":str(error)}, 400)
        if p == "/api/search":
            try:
                rows = search_games((q.get("q") or [""])[0])
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except Exception as e:
                return self._json({"error": str(e)}, 502)
            return self._json({"results": rows})
        if p == "/api/meta":
            ids = [x for x in (q.get("appids") or [""])[0].split(",") if x]
            return self._json(meta_rows(ids))
        if p == "/api/job":
            jid = (q.get("id") or [""])[0]
            with JOBS_LOCK:
                job = JOBS.get(jid)
            if not job:
                return self._json({"error": "任务不存在"}, 404)
            return self._json({k: job.get(k) for k in
                               ("id", "appid", "kind", "state", "log", "summary",
                                "error", "progress", "total")})
        if p == "/api/workshop-watch":
            return self._json(workshop_watch.status())
        if p == "/api/trainer-search":
            kw = (q.get("q") or [""])[0].strip()
            aid = (q.get("appid") or [""])[0].strip()
            if not kw and not aid:
                return self._json({"error": "缺少 q 或 appid 参数"}, 400)
            try:
                tried, rows = trainer_search(kw, aid)
            except Exception as e:
                return self._json({"error": "搜索失败：%s" % e}, 502)
            return self._json({"query": kw, "appid": aid, "tried": tried,
                               "results": [{"title": t, "url": u} for t, u in rows]})
        if p == "/api/trainer-detail":
            url = (q.get("url") or [""])[0].strip()
            if not trainer_manager.allowed(url):
                return self._json({"error": "只支持 flingtrainer.com 的详情页"}, 400)
            try:
                info = trainer_manager.detail(url)
            except Exception as e:
                return self._json({"error": "解析失败：%s" % e}, 502)
            return self._json({"title": info.get("title") or "",
                               "version": info.get("version") or "",
                               "downloads": [{"name": n, "url": u, "kind": k}
                                             for n, u, k in info.get("downloads") or []]})
        if p == "/api/trainer-list":
            return self._json(trainer_rows())
        if p == "/api/lua-read":
            try:
                return self._json(lua_read((q.get("appid") or [""])[0]))
            except (ValueError, UnicodeError) as error:
                return self._json({"error": str(error)}, 400)
            except OSError as error:
                return self._json({"error": "无法读取配置文件：%s" % error}, 500)
        if p == "/api/cleanup-plan":
            keep = (q.get("keep_lua") or ["1"])[0] != "0"
            return self._json(cleanup_plan(keep))
        if p == "/api/snapshot-check":
            try:
                return self._json(snapshot_check((q.get("appid") or [""])[0]))
            except ValueError as error:
                return self._json({"error": str(error)}, 400)
        if p == "/api/dlc":
            try:
                return self._json(dlc_rows((q.get("appid") or [""])[0]))
            except ValueError as error:
                return self._json({"error": str(error)}, 400)
            except Exception as error:
                return self._json({"error": str(error)}, 502)
        if p == "/api/installed":
            try:
                return self._json(installed_rows())
            except RuntimeError as error:
                return self._json({"error": str(error)}, 502)
            except OSError as error:
                return self._json({"error": str(error)}, 500)
        if p == "/api/workshop":
            try:
                return self._json(workshop_rows((q.get("appid") or [""])[0]))
            except ValueError as error:
                return self._json({"error": str(error)}, 400)
            except Exception as error:
                return self._json({"error": str(error)}, 502)
        if p.startswith("/api/workshop-cover/"):
            pid = os.path.splitext(os.path.basename(p))[0]
            f = workshop_cover_file(pid) if re.fullmatch(r"\d{1,20}", pid) else ""
            return self._static(f) if f else self._json({"error": "not found"}, 404)
        return self._json({"error": "not found"}, 404)

    # ---------- POST ----------
    def do_POST(self):
        if not self._origin_ok():
            return self._json({"error": "来源不被允许"}, 403)
        u = urlparse(self.path)
        p = u.path
        if p == "/api/import":
            # 整包上传：直接读原始字节，不走 JSON
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                n = 0
            if n <= 0:
                return self._json({"error": "没有收到文件"}, 400)
            if n > IMPORT_MAX:
                return self._json({"error": "文件超过 %d MB" % (IMPORT_MAX // 1048576)}, 413)
            name = (urlparse(self.path).query and
                    urllib.parse.parse_qs(u.query).get("name", [""])[0]) or \
                   self.headers.get("X-Filename") or ""
            try:
                data = self.rfile.read(n)
            except OSError as error:
                return self._json({"error": "读取上传内容失败：%s" % error}, 500)
            with CONFIG_LOCK:
                if configuration_busy():
                    return self._json({"error": "其它操作正在改写 Steam 目录，请完成后再导入"}, 409)
                try:
                    return self._json(import_package(data, name))
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                except OSError as error:
                    return self._json({"error": "写入失败：%s" % error}, 500)

        b = self._body()
        if not isinstance(b, dict) or b.get("_oversized"):
            return self._json({"error": "请求格式无效或文件超过 8 MB"}, 413)

        if p in ("/api/community/search", "/api/community/sources", "/api/package/preview", "/api/package/community", "/api/package/apply", "/api/package/export", "/api/package/undo"):
            if p in ("/api/package/apply", "/api/package/undo"):
                with CONFIG_LOCK:
                    if configuration_busy():
                        return self._json({"error": "其它操作正在改写 Steam 目录，请完成后再修改配置"}, 409)
                    try:
                        data = _package_route(p, b)
                    except (ValueError, UnicodeError) as error:
                        return self._json({"error": str(error)}, 400)
                    except OSError as error:
                        return self._json({"error": "无法读写配置文件：%s" % error}, 500)
                return self._json(data)
            try:
                data = _package_route(p, b)
            except (ValueError, UnicodeError) as error:
                return self._json({"error": str(error)}, 400)
            except OSError as error:
                return self._json({"error": "无法读写配置文件：%s" % error}, 500)
            return self._json(data)

        if p == "/api/install-kernel":
            with INSTALL_LOCK:
                ok, steps = install_kernel(bool(b.get("write_cfg", True)),
                                           bool(b.get("close_steam", False)))
            return self._json({"ok": ok, "steps": steps,
                               "kernel": kernel_state()})
        if p == "/api/steam-dir":
            ok, msg = set_steam_dir(b.get("steam_dir"))
            return self._json({"ok": ok, "msg": msg,
                               "steam_dir": engine.STEAM_DIR})

        if p == "/api/key":
            ok, msg = save_key(b.get("apikey"))
            return self._json({"ok": ok, "msg": msg})

        if p == "/api/unlock":
            resp, code = submit_unlock(b.get("target") or b.get("appid"),
                                       b.get("apikey"))
            return self._json(resp, code)

        if p == "/api/remove":
            ok, steps = remove_game(str(b.get("appid") or ""))
            return self._json({"ok": ok, "steps": steps})

        if p in ("/api/client-restore", "/api/client-downgrade"):
            try:
                return self._json({"job": start_client_restore(freeze_updates=p == "/api/client-downgrade")})
            except (ValueError, OSError) as error:
                return self._json({"error": str(error)}, 400)

        if p == "/api/client-rollback":
            ok, steps = rollback_client()
            return self._json({"ok": ok, "steps": steps})

        if p == "/api/client-log":
            client_log(b.get("level") or "error", b.get("message") or "")
            return self._json({"ok": True})

        if p == "/api/workshop-watch":
            return self._json(workshop_watch.set_enabled(bool(b.get("enabled", True))))

        if p == "/api/trainer-get":
            url = (b.get("url") or "").strip()
            if not trainer_manager.allowed(url):
                return self._json({"error": "只支持 flingtrainer.com 的详情页"}, 400)
            try:
                pick = int(b.get("pick") or 0)
            except Exception:
                pick = 0
            return self._json({"job": start_trainer_get(url, pick)})

        if p == "/api/trainer-remove":
            ok, steps = remove_trainer(b.get("name"))
            return self._json({"ok": ok, "steps": steps})

        if p == "/api/trainer-open":
            ok, msg = open_trainer(b.get("name"))
            return self._json({"ok": ok, "msg": msg})

        if p == "/api/dlc-apply":
            try:
                with CONFIG_LOCK:
                    if configuration_busy():
                        return self._json({"error": "操作正在改写 Steam 目录，请完成后再修改配置"}, 409)
                    return self._json(dlc_apply(b.get("appid"), b.get("dlc") or [],
                                                b.get("mode") or "add"))
            except ValueError as error:
                return self._json({"error": str(error)}, 400)
            except OSError as error:
                return self._json({"error": "无法读写配置文件：%s" % error}, 500)

        if p in ("/api/lua-write", "/api/lua-open", "/api/steam-restart"):
            try:
                if p == "/api/steam-restart":
                    ok, steps = restart_steam()
                    return self._json({"ok": ok, "steps": steps})
                with CONFIG_LOCK:
                    if configuration_busy():
                        return self._json({"error": "操作正在改写 Steam 目录，请完成后再修改配置"}, 409)
                    if p == "/api/lua-open":
                        ok, msg = open_lua_dir(b.get("appid"))
                        return self._json({"ok": ok, "msg": msg})
                    return self._json(lua_write(b.get("appid"), b.get("text"), b.get("expected")))
            except (ValueError, UnicodeError) as error:
                return self._json({"error": str(error)}, 400)
            except OSError as error:
                return self._json({"error": "无法读写配置文件：%s" % error}, 500)

        if p == "/api/client-cleanup":
            try:
                ok, steps, plan = apply_cleanup(bool(b.get("keep_lua", True)))
            except (ValueError, OSError) as error:
                return self._json({"error": str(error)}, 400)
            return self._json({"ok": ok, "steps": steps, "plan": plan,
                               "kernel": kernel_state()})
        if p == "/api/workshop-open":
            ok, msg = open_workshop_item(b.get("appid"), b.get("id"))
            return self._json({"ok": ok, "msg": msg})

        return self._json({"error": "not found"}, 404)


def main():
    # --windowed 打包下 stdout/stderr 是 None，兜底防裸 print 崩溃
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    apply_saved_steam_dir()
    engine.configure_paths(engine.STEAM_DIR)
    try:
        workshop_watch.start()  # 工坊/更新清单自动修补；失败不影响主流程
    except Exception:
        pass

    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    if os.environ.get("SU_NO_GUI"):
        url = "http://%s:%d/" % (HOST, PORT)
        print("=" * 58)
        print(" Steam Unlock 本地服务已启动（纯服务模式）")
        print(" 地址      : %s" % url)
        print(" Steam 目录: %s" % engine.STEAM_DIR)
        print(" lua 目录  : %s" % engine.LUA_DIR_OST)
        print(" 管理员    : %s" % ("是" if is_admin() else "否"))
        print(" 内核      : %s" % ("就绪" if kernel_state()["ready"] else "未安装"))
        print("=" * 58)
        print(" Ctrl+C 退出。")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\n已退出。")
        return

    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        import app_web
        app_web.run(srv)
    except Exception:
        import traceback
        try:
            with open(os.path.join(BASE_DIR, "crash.log"), "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except Exception:
            pass
        print("图形界面启动失败（详见 crash.log），回退到纯服务模式。")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
