# -*- coding: utf-8 -*-
"""沙箱验证：客户端拉取/覆盖/回滚全流程。真实 CDN 下载，但只写临时目录。"""
import os
import shutil
import sys
import tempfile
import threading
import time

sys.path.insert(0, r"C:\Project\steam_unlock")
sys.stdout.reconfigure(encoding="utf-8")

import steam_client as sc

PAYLOAD = r"C:\Project\steam_unlock\payload"
OK = []
BAD = []


def check(label, cond, extra=""):
    (OK if cond else BAD).append(label)
    print("  %s %s %s" % ("PASS" if cond else "FAIL", label, extra))


print("=== 1. 清单解析 ===")
info = sc.target_info(PAYLOAD)
check("解析出 19 个包", info and len(info["packages"]) == 19,
      "实际 %s" % (len(info["packages"]) if info else None))
check("版本号 1779486452", info and info["version"] == "1779486452",
      info["version"] if info else "")
check("目标日期 2026-05-22", info and info["built"] == "2026-05-22",
      info["built"] if info else "")
check("总大小 ~338MB", info and 340e6 < info["total_bytes"] < 370e6,
      "%.1f MB" % (info["total_bytes"] / 1024 ** 2 if info else 0))

print()
print("=== 2. 路径逃逸防护 ===")
root = tempfile.mkdtemp(prefix="su_root_")
check("拒绝 ../", sc._safe_target(root, "../../evil.dll") is None)
check("拒绝绝对路径", sc._safe_target(root, "C:/Windows/evil.dll") is None)
check("接受正常路径", sc._safe_target(root, "bin/cef/x.dll") is not None)

print()
print("=== 3. 真实下载 + sha256 校验（2 个小包）===")
small = sorted(info["packages"], key=lambda p: p["size"])[:2]
cache = tempfile.mkdtemp(prefix="su_cache_")
pool = sc._Pool()
lock = threading.Lock()
prog = {"done": 0}
paths = {}
t0 = time.perf_counter()
for p in small:
    path, how = sc._download_pkg(pool, p, cache, prog, lock)
    paths[p["name"]] = path
    print("    %-22s %8.1f KB  %s" % (p["name"], p["size"] / 1024, how))
check("下载成功且校验通过", len(paths) == 2)
check("进度累计正确", prog["done"] == sum(p["size"] for p in small),
      "%d" % prog["done"])
print("    耗时 %.1f s" % (time.perf_counter() - t0))

print()
print("=== 4. 覆盖 + 备份 + 时间戳还原 ===")
# 造两个会被覆盖的旧文件
victims = {}
for p in small:
    import zipfile
    with zipfile.ZipFile(paths[p["name"]]) as z:
        for zi in z.infolist():
            if zi.is_dir():
                continue
            dst = sc._safe_target(root, zi.filename)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(b"OLD CONTENT")
            victims[zi.filename] = (dst, zi.date_time)
            break

backup = os.path.join(tempfile.mkdtemp(prefix="su_bak_"), "steam_client_x")
log = []
wrote = backed = 0
for p in small:
    w, b = sc._apply_pkg(root, backup, paths[p["name"]], log)
    wrote += w
    backed += b
check("写入了文件", wrote > 0, "wrote=%d" % wrote)
check("备份了被覆盖的文件", backed == len(victims), "backed=%d" % backed)
check("没有越界告警", not any("越界" in x for x in log), str(log[:2]))
for rel, (dst, dt) in victims.items():
    body = open(dst, "rb").read()
    check("已不是旧内容 %s" % rel, body != b"OLD CONTENT")
    want = time.mktime(dt + (0, 0, -1))
    got = os.path.getmtime(dst)
    check("mtime 与 zip 一致 %s" % rel, abs(got - want) < 2,
          "差 %.1f s" % abs(got - want))
    bakf = os.path.join(backup, rel.replace("/", os.sep))
    check("备份里是旧内容 %s" % rel,
          os.path.exists(bakf) and open(bakf, "rb").read() == b"OLD CONTENT")

print()
print("=== 5. 回滚 ===")
ok, steps = sc.rollback(backup, root)
check("回滚返回成功", ok, str(steps))
for rel, (dst, _dt) in victims.items():
    check("已恢复旧内容 %s" % rel,
          open(dst, "rb").read() == b"OLD CONTENT")

print()
print("=== 6. 整条任务流程（只放 2 个小包）===")
orig = sc.target_info
sc.target_info = lambda d: {"version": info["version"], "built": info["built"],
                            "packages": small,
                            "total_bytes": sum(p["size"] for p in small)}
root2 = tempfile.mkdtemp(prefix="su_root2_")
os.makedirs(os.path.join(root2, "package"), exist_ok=True)
job = {"id": "t", "appid": "", "state": "running", "log": [], "summary": None,
       "error": None, "total": 0, "progress": {"done": 0}, "started": time.time()}
sc.run_restore(job, root2, PAYLOAD, tempfile.mkdtemp(prefix="su_bk2_"), cache)
sc.target_info = orig
check("任务状态 done", job["state"] == "done", job.get("error") or "")
check("写入了 package 清单", os.path.exists(
    os.path.join(root2, "package", "steam_client_win64.manifest")))
check("summary 有备份目录", bool((job.get("summary") or {}).get("backup_dir")))

print()
print("=== 结果: %d 通过 / %d 失败 ===" % (len(OK), len(BAD)))
for b in BAD:
    print("   失败:", b)
for d in (root, cache, root2):
    shutil.rmtree(d, ignore_errors=True)
sys.exit(1 if BAD else 0)
