# -*- coding: utf-8 -*-
r"""拉取指定版本的 Steam 客户端包（官方 CDN），覆盖回当前 Steam 目录。

Steam 客户端按「包」分发：package/steam_client_win64.manifest 列出每个包的
明文 zip 文件名（内容寻址，文件名里带 sha1）、大小和 sha256。包文件放在
https://steamcdn-a.akamaihd.net/client/ 上，只要 CDN 没清理就永远能取到，
所以只要手里有那份 manifest，就能把客户端还原到对应版本。

随包附带的是当前受内核支持的最新稳定版 manifest（2026-11-13，version 1794536281）。
换成它是因为内核 1.5.8 按客户端 sha256 取 pattern，5 月版客户端不在支持列表里。
覆盖前会把所有将被改写的文件备份到 exe 旁边的 backup/ 目录，可以整目录回滚。

zip 里的 size / CRC32 / 修改时间与 package/steam_client_win64.installed 里
记录的完全一致，解压时把修改时间也写回去，Steam 就不会认为文件被动过。
"""

import hashlib
import http.client
import os
import re
import shutil
import ssl
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

MANIFEST_NAME = "steam_client_win64_2026_11.manifest"
CDN_HOST = "steamcdn-a.akamaihd.net"
CDN_PATH = "/client/"
WORKERS = 6

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

_PKG = re.compile(r'"([A-Za-z0-9_]+)"\s*\{([^{}]*)\}', re.S)
_KV = re.compile(r'"([A-Za-z0-9_]+)"\s+"([^"]*)"')


# ------------------------------------------------------------------ 清单

def parse_manifest(text):
    """返回 (version, [{"name","file","size","sha2"}])。"""
    m = re.search(r'"version"\s+"(\d+)"', text)
    version = m.group(1) if m else ""
    pkgs = []
    for name, body in _PKG.findall(text):
        kv = dict(_KV.findall(body))
        if "file" not in kv or "sha2" not in kv:
            continue
        pkgs.append({"name": name, "file": kv["file"],
                     "size": int(kv.get("size") or 0),
                     "sha2": kv["sha2"].lower()})
    return version, pkgs


def target_manifest(payload_dir):
    p = os.path.join(payload_dir, MANIFEST_NAME)
    if not os.path.exists(p):
        return ""
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def target_info(payload_dir):
    """随包附带的目标版本信息；没有 manifest 返回 None。"""
    txt = target_manifest(payload_dir)
    if not txt:
        return None
    version, pkgs = parse_manifest(txt)
    if not pkgs:
        return None
    return {"version": version,
            "built": fmt_version(version),
            "packages": pkgs,
            "total_bytes": sum(p["size"] for p in pkgs)}


def installed_version(steam_dir):
    """当前 Steam 目录里记录的客户端包版本号。"""
    p = os.path.join(steam_dir, "package", "steam_client_win64.manifest")
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            m = re.search(r'"version"\s+"(\d+)"', f.read())
        return m.group(1) if m else ""
    except Exception:
        return ""


def fmt_version(version):
    """版本号是 Unix 时间戳；按 UTC 算日期，不随本机时区变化。"""
    return time.strftime("%Y-%m-%d", time.gmtime(int(version))) \
        if version.isdigit() else "未知"


# ------------------------------------------------------------------ 下载

class _Pool:
    """每个线程一条复用的 TLS 连接。握手在本机能占 1 秒左右，不复用很慢。"""

    def __init__(self, host=CDN_HOST):
        self.host = host
        self._local = threading.local()
        self._ctx = ssl.create_default_context()

    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = http.client.HTTPSConnection(self.host, timeout=60,
                                            context=self._ctx)
            self._local.conn = c
        return c

    def drop(self):
        c = getattr(self._local, "conn", None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
            self._local.conn = None

    def get(self, name, retries=4):
        """返回 (status, body)。429/5xx 退避重试。"""
        last = (0, b"")
        for attempt in range(retries):
            try:
                conn = self._conn()
                conn.request("GET", CDN_PATH + name,
                             headers={"User-Agent": UA,
                                      "Accept-Encoding": "identity"})
                resp = conn.getresponse()
                body = resp.read()
                if resp.status == 200:
                    return 200, body
                last = (resp.status, body)
                if resp.status in (400, 403, 404):
                    return resp.status, body
                wait = resp.getheader("Retry-After")
                time.sleep(min(float(wait) if wait and wait.isdigit()
                               else 2 + attempt * 3, 20))
            except Exception as e:
                self.drop()
                last = (0, str(e).encode("utf-8", "replace"))
                time.sleep(2 + attempt * 2)
        return last


def _safe_target(root, name):
    """把 zip 里的路径夹在 Steam 根目录内，防止 ../ 逃出去。"""
    norm = os.path.normpath(name.replace("/", os.sep))
    if norm.startswith("..") or os.path.isabs(norm):
        return None
    full = os.path.join(root, norm)
    if os.path.commonpath([os.path.abspath(root), os.path.abspath(full)]) \
            != os.path.abspath(root):
        return None
    return full


def _download_pkg(pool, pkg, cache_dir, progress, lock):
    path = os.path.join(cache_dir, pkg["file"])
    if os.path.exists(path) and os.path.getsize(path) == pkg["size"]:
        return path, "cached"
    status, body = pool.get(pkg["file"])
    if status != 200:
        raise RuntimeError("%s 下载失败（HTTP %s）" % (pkg["name"], status))
    if len(body) != pkg["size"]:
        raise RuntimeError("%s 大小不对：期望 %d，实际 %d"
                           % (pkg["name"], pkg["size"], len(body)))
    if hashlib.sha256(body).hexdigest() != pkg["sha2"]:
        raise RuntimeError("%s sha256 校验失败" % pkg["name"])
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, path)
    with lock:
        progress["done"] += pkg["size"]
    return path, "downloaded"


def _apply_pkg(root, backup_dir, zip_path, log):
    """解压一个包。已存在且会被改写的文件先备份。返回写入/备份的文件数。"""
    wrote = backed = 0
    with zipfile.ZipFile(zip_path) as z:
        for zi in z.infolist():
            if zi.is_dir():
                continue
            dst = _safe_target(root, zi.filename)
            if dst is None:
                log.append("[警告] 跳过越界路径 %s" % zi.filename)
                continue
            if os.path.exists(dst):
                bak = os.path.join(backup_dir,
                                   zi.filename.replace("/", os.sep))
                os.makedirs(os.path.dirname(bak), exist_ok=True)
                shutil.copy2(dst, bak)
                backed += 1
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".su-part"
            with z.open(zi) as src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            os.replace(tmp, dst)
            # zip 里的时间戳和 .installed 记录的一致，写回去 Steam 才不会当成改过
            ts = time.mktime(zi.date_time + (0, 0, -1))
            os.utime(dst, (ts, ts))
            wrote += 1
    return wrote, backed


# ------------------------------------------------------------------ 任务

def run_restore(job, steam_dir, payload_dir, backup_root, cache_dir, before_apply=None, after_apply=None):
    """在后台线程里跑。job 是可写字典，进度写进去供前端轮询。"""
    log = job["log"]
    try:
        info = target_info(payload_dir)
        if not info:
            raise RuntimeError("安装包里没有客户端清单 %s" % MANIFEST_NAME)
        if not os.path.isdir(steam_dir):
            raise RuntimeError("Steam 目录不存在：%s" % steam_dir)
        job["total"] = info["total_bytes"]
        log.append("目标版本：%s（%s）· %d 个包 · 共 %.0f MB"
                   % (info["version"], info["built"], len(info["packages"]),
                      info["total_bytes"] / 1024 ** 2))
        cur = installed_version(steam_dir)
        if cur:
            log.append("当前版本：%s（%s）" % (cur, fmt_version(cur)))

        os.makedirs(cache_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_dir = os.path.join(backup_root, "steam_client_%s" % stamp)
        pool = _Pool()
        lock = threading.Lock()
        job["progress"] = {"done": 0}

        log.append("开始下载（%d 条连接并发）…" % WORKERS)
        paths = {}
        with ThreadPoolExecutor(WORKERS) as ex:
            futs = {ex.submit(_download_pkg, pool, p, cache_dir,
                              job["progress"], lock): p
                    for p in info["packages"]}
            for fut, pkg in futs.items():
                paths[pkg["name"]] = fut.result()[0]
                log.append("  [就绪] %s" % pkg["name"])

        if before_apply:
            before_apply()
        log.append("下载完成，开始覆盖（备份目录 %s）" % backup_dir)
        wrote = backed = 0
        for pkg in info["packages"]:
            w, b = _apply_pkg(steam_dir, backup_dir, paths[pkg["name"]], log)
            wrote += w
            backed += b
            log.append("  [写入] %-24s %d 个文件" % (pkg["name"], w))

        src = os.path.join(payload_dir, MANIFEST_NAME)
        dst = os.path.join(steam_dir, "package", "steam_client_win64.manifest")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

        job["summary"] = {"version": info["version"], "built": info["built"],
                          "wrote": wrote, "backed": backed,
                          "backup_dir": backup_dir,
                          "elapsed": round(time.time() - job["started"], 1)}
        if after_apply:
            try:
                after_apply()
            except Exception as error:
                job["state"] = "partial"
                job["error"] = str(error)
                log.append("客户端已覆盖，但冻结更新失败：%s" % error)
                return
        job["state"] = "done"
        log.append("完成：写入 %d 个文件，备份 %d 个文件。" % (wrote, backed))
        log.append("如需回滚，用「回滚上次客户端」恢复到 %s" % backup_dir)
    except Exception as e:
        job["error"] = str(e)
        job["state"] = "error"
        log.append("失败：%s" % e)


def rollback(backup_dir, steam_dir):
    """把备份目录里的文件覆盖回去。返回 (ok, 步骤日志)。"""
    if not backup_dir or not os.path.isdir(backup_dir):
        return False, ["找不到备份目录：%s" % backup_dir]
    n = 0
    for dp, _dn, fn in os.walk(backup_dir):
        for f in fn:
            src = os.path.join(dp, f)
            rel = os.path.relpath(src, backup_dir)
            dst = _safe_target(steam_dir, rel)
            if dst is None:
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            n += 1
    return True, ["已从 %s 恢复 %d 个文件" % (backup_dir, n)]


def latest_backup(backup_root):
    """最近一次客户端备份目录；没有返回空串。"""
    try:
        cands = [os.path.join(backup_root, d) for d in os.listdir(backup_root)
                 if d.startswith("steam_client_")]
    except Exception:
        return ""
    cands = [c for c in cands if os.path.isdir(c)]
    return max(cands, key=os.path.getmtime) if cands else ""
