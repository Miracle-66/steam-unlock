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
    python agent.py              正常启动并自动开浏览器
    SU_NO_BROWSER=1 python agent.py   不自动开浏览器
    SU_PORT=8737                 自定义端口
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
import uuid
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
        out["msg"] = "还没有设置 Key"
    return out


# ------------------------------------------------------------- 内核安装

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
    """把内核复制进 Steam 根目录。返回步骤日志。"""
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

    for name in KERNEL_FILES:
        src = os.path.join(PAYLOAD, name)
        dst = os.path.join(root, name)
        if not os.path.exists(src):
            return False, steps + ["安装包缺少 %s，请重新下载完整版本。" % name]
        if os.path.exists(dst):
            try:
                if sha256_file(src) == sha256_file(dst):
                    steps.append("%s 已是最新，跳过" % name)
                    continue
            except Exception:
                pass
            bak = "%s.bak-%s" % (dst, time.strftime("%Y%m%d-%H%M%S"))
            try:
                shutil.copy2(dst, bak)
                steps.append("已备份原 %s -> %s" % (name, os.path.basename(bak)))
            except Exception as e:
                steps.append("[警告] 备份 %s 失败：%s" % (name, e))
        try:
            shutil.copy2(src, dst)
            steps.append("已写入 %s（%d KB）" % (name, os.path.getsize(dst) // 1024))
        except PermissionError:
            return False, steps + ["写入 %s 被拒绝。Steam 目录可能在 Program Files，"
                                   "请以管理员身份运行。" % name]
        except Exception as e:
            return False, steps + ["写入 %s 失败：%s" % (name, e)]

    if write_cfg:
        cfg_path = os.path.join(root, CFG_NAME)
        try:
            old = ""
            if os.path.exists(cfg_path):
                old = open(cfg_path, encoding="utf-8", errors="replace").read()
            if "BootStrapperInhibitAll" in old:
                steps.append("steam.cfg 已存在且已冻结更新，跳过")
            else:
                with open(cfg_path, "w", encoding="utf-8", newline="") as f:
                    f.write(CFG_BODY)
                steps.append("已写入 steam.cfg（冻结 Steam 更新，防止内核被覆盖）")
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
        JOBS[jid] = {"id": jid, "appid": str(appid), "state": "running",
                     "log": [], "summary": None, "error": None,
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
            ok, msg = engine.probe_key(apikey)
            if not ok:
                raise RuntimeError("API Key 无效或已过期（%s）。请到面板更新 Key。" % msg)
            print("开始处理 appid=%s" % appid)
            with library_packages.LOCK:
                engine.process_appid(apikey, appid, engine.DEFAULT_DIR, lua=True)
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
            raise RuntimeError("清单已下载，但本地配置未生成，请查看日志后重试。")
        partial = done < total or any("查不到密钥" in ln for ln in log)
        job["summary"] = {"ok": done, "total": total, "inspect": info,
                          "retry_target": appid,
                          "message": ("部分内容未就绪，请查看日志并重试。" if partial
                                      else "准备完成，等待 Steam 刷新。"),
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
    if not key:
        return {"error": "还没有设置 API Key，请先在上方保存"}, 200
    jid = new_job(appid, key)
    return {"job": jid, "appid": appid}, 200


def package_directories():
    return list(dict.fromkeys((engine.LUA_DIR_OST, engine.STPLUGIN_DIR)))


def configuration_busy():
    with JOBS_LOCK:
        return any(job.get("state") == "running" and job.get("kind", "unlock") == "unlock" for job in JOBS.values())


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
            if not info.get("name"):
                info["name"] = names.get(appid) or ""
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
    for appid in list(appids or [])[:limit]:
        appid = str(appid).strip()
        if not re.fullmatch(r"\d+", appid):
            continue
        info = {"name": names.get(appid) or "", "cover": cover_file(appid)}
        if not info["name"] or not info["cover"]:
            try:
                status, body = engine.http_get(
                    "%s?appids=%s&l=schinese&cc=cn" % (STORE_API, appid),
                    timeout=15, retries=1, quiet=True)
                data = {}
                if status == 200:
                    data = (json.loads(body.decode("utf-8", "replace"))
                            .get(appid) or {})
                if data.get("success") and isinstance(data.get("data"), dict):
                    d = data["data"]
                    if not info["name"] and d.get("name"):
                        info["name"] = str(d["name"]).strip()
                        names[appid] = info["name"]
                        dirty = True
                    if not info["cover"] and d.get("header_image"):
                        info["cover"] = _save_cover(appid, d["header_image"])
            except Exception:
                pass
        out[appid] = info
    if dirty:
        try:
            st["names"] = names
            engine.save_state(st)
        except Exception:
            pass
    return out


def search_games(query):
    """名称通过 Steam 商店搜索；链接与 ID 先解析再补元数据。"""
    query = str(query or "").strip()
    if not query or len(query) > 200:
        raise ValueError("请输入不超过 200 字的游戏名称、Steam 链接或 App ID。")
    appid = engine.extract_appid(query)
    if appid:
        meta = meta_rows([appid]).get(appid) or {}
        return [{"appid": appid, "name": meta.get("name") or "App ID " + appid,
                 "cover": meta.get("cover") or ""}]
    if "://" in query:
        raise ValueError("没有识别到游戏编号，请使用 Steam 游戏商店链接或名称。")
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
    with library_packages.LOCK:
        if expected is not None:
            with open(files[0], "rb") as source:
                current_text = source.read(LUA_MAX + 1).decode("utf-8-sig")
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
    return {"ok": True, "changed": True, "files": written,
            "message": "已保存 %d 个文件；重启 Steam 后生效" % len(written)}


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
        root = engine.STEAM_DIR
        if freeze_updates:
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
            job["log"].append("已禁止 Steam 客户端自动更新。")

        steam_client.run_restore(job, root, PAYLOAD, CLIENT_BACKUP, CLIENT_CACHE,
                                 before_apply=before_apply if freeze_updates else None,
                                 after_apply=after_apply if freeze_updates else None)
    finally:
        job["finished"] = time.time()
        CLIENT_OPERATION_LOCK.release()


def rollback_client():
    """把最近一次客户端备份覆盖回去。"""
    return steam_client.rollback(steam_client.latest_backup(CLIENT_BACKUP),
                                 engine.STEAM_DIR)


# ------------------------------------------------------------------ 修改器

TRAINER_DIR = os.path.join(BASE_DIR, "trainers")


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
        if (o.startswith("chrome-extension://")
                or o.startswith("moz-extension://")
                or o == "https://store.steampowered.com"):
            return True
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
            return self._static(os.path.join(WEBUI_DIR, "index.html"))
        if p.startswith("/webui/"):
            f = webui_file(p[len("/webui/"):])
            return self._static(f) if f else self._json({"error": "not found"}, 404)
        if p.startswith("/api/cover/"):
            appid = os.path.splitext(os.path.basename(p))[0]
            f = cover_file(appid) if re.fullmatch(r"\d+", appid) else ""
            return self._static(f) if f else self._json({"error": "not found"}, 404)
        if p == "/api/health":
            return self._json(health_snapshot())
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
        return self._json({"error": "not found"}, 404)

    # ---------- POST ----------
    def do_POST(self):
        if not self._origin_ok():
            return self._json({"error": "来源不被允许"}, 403)
        u = urlparse(self.path)
        p = u.path
        b = self._body()
        if not isinstance(b, dict) or b.get("_oversized"):
            return self._json({"error": "请求格式无效或文件超过 8 MB"}, 413)

        if p in ("/api/community/search", "/api/community/sources", "/api/package/preview", "/api/package/community", "/api/package/apply", "/api/package/export", "/api/package/undo"):
            try:
                if p in ("/api/package/apply", "/api/package/undo") and configuration_busy():
                    return self._json({"error": "游戏准备任务正在运行，请完成后再修改配置"}, 409)
                directories = package_directories()
                backup = os.path.join(BASE_DIR, "backup", "game-config")
                if p == "/api/community/search":
                    data = community_sources.search(b.get("appid", ""), load_config().get("community_repos", []), directories)
                elif p == "/api/community/sources":
                    repos = community_sources.validate_custom(b.get("repos"))
                    cfg = load_config(); cfg["community_repos"] = repos
                    library_packages.atomic_write(CONFIG_FILE, json.dumps(cfg, ensure_ascii=False, indent=2).encode('utf-8'))
                    data = {"ok":True, "sources":community_sources.sources(repos)}
                elif p == "/api/package/preview":
                    data = library_packages.preview_package(b.get("data"), directories, engine.DEFAULT_DIR, b.get("filename", ""), b.get("appid", ""))
                elif p == "/api/package/community":
                    data = community_sources.preview(b.get("candidate"), directories, engine.DEFAULT_DIR)
                elif p == "/api/package/undo":
                    data = library_packages.undo_package(b.get("undo"), directories, engine.DEFAULT_DIR, backup)
                elif p == "/api/package/apply":
                    data = library_packages.apply_package(b.get("token"), b.get("replace", False), directories, engine.DEFAULT_DIR, backup)
                else:
                    names = (engine.load_state() or {}).get("names") or {}
                    data = library_packages.export_package(b.get("appids"), directories, engine.DEFAULT_DIR, names)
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

        if p in ("/api/lua-write", "/api/lua-open", "/api/steam-restart"):
            try:
                if p == "/api/steam-restart":
                    ok, steps = restart_steam()
                    return self._json({"ok": ok, "steps": steps})
                if configuration_busy():
                    return self._json({"error": "游戏准备任务正在运行，请完成后再修改配置"}, 409)
                if p == "/api/lua-open":
                    ok, msg = open_lua_dir(b.get("appid"))
                    return self._json({"ok": ok, "msg": msg})
                return self._json(lua_write(b.get("appid"), b.get("text"), b.get("expected")))
            except (ValueError, UnicodeError) as error:
                return self._json({"error": str(error)}, 400)
            except OSError as error:
                return self._json({"error": "无法读写配置文件：%s" % error}, 500)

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
