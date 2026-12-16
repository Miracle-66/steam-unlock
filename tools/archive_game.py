# -*- coding: utf-8 -*-
r"""给已入库的游戏做本地留档（lua + 清单 + acf + 还原说明）。

用法：
    python archive_game.py 1948280
    python archive_game.py 1948280 stacklands     # 指定目录名后缀

产物：
    backup\<appid>-<slug>\   1880330.lua / <depot>_<gid>.manifest / appmanifest_*.acf / restore.txt
    backup\<appid>-<slug>.zip

为什么留这个：游戏内容装在盘上，只要 lua + 清单在，Steam 就认为你拥有它。
家族共享失效、退款之后仍能启动；本机 acf 有丢失史，留档可随时还原。
"""

import hashlib
import os
import re
import shutil
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import steam_manifest_cli as engine  # noqa: E402

BACKUP = os.path.join(HERE, "backup")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_lua(path):
    """返回 [(depot, key_or_None, gid)]。

    密钥行在 addappid 区，gid 行在 -- Manifests 区，两段不连续，要分别提取。
    新游戏的 depot 可能**没有密钥**（公开库还没收录），这时 key 为 None，
    依然要留档——lua 和清单本身是有用的，补上密钥就能用。
    """
    txt = open(path, encoding="utf-8", errors="replace").read()
    keys = dict(re.findall(r'^addappid\((\d+),\s*1,\s*"([0-9a-fA-F]{64})"\)', txt, re.M))
    gids = dict(re.findall(r'^--addappid\((\d+),\s*1,\s*"(\d{10,30})"\)', txt, re.M))
    locked = dict(re.findall(r'^addappid\((\d+),\s*1,\s*"(\d{10,30})"\)', txt, re.M))
    gids.update({k: v for k, v in locked.items() if k not in gids})
    out = []
    for d in sorted(gids, key=int):
        out.append((d, keys.get(d.lower()) or keys.get(d), gids[d]))
    return out


def acf_name(appid):
    acf = os.path.join(engine.STEAM_DIR, "steamapps", "appmanifest_%s.acf" % appid)
    if not os.path.exists(acf):
        return None
    try:
        t = open(acf, encoding="utf-8", errors="replace").read()
        m = re.search(r'"name"\s+"([^"]+)"', t)
        return m.group(1) if m else None
    except Exception:
        return None


def slugify(name):
    s = re.sub(r"[\\/:*?\"<>|]", "", (name or "").strip())
    s = s.replace(" ", "-")
    return s.lower() or "game"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    appid = sys.argv[1].strip()
    slug = sys.argv[2] if len(sys.argv) > 2 else None

    lua = os.path.join(engine.LUA_DIR_OST, "%s.lua" % appid)
    if not os.path.exists(lua):
        print("[!] 找不到 lua：%s\n    先把游戏入库，再留档。" % lua)
        return 1

    pairs = parse_lua(lua)
    if not pairs:
        print("[!] lua 里没解析出 depot/gid，检查文件格式：%s" % lua)
        return 1

    if not slug:
        slug = slugify(acf_name(appid) or "")
        if slug in ("", "game"):
            slug = "app"

    dst = os.path.join(BACKUP, "%s-%s" % (appid, slug))
    force = "--force" in sys.argv

    files = [(lua, "%s.lua" % appid)]
    missing = []
    for depot, key, gid in pairs:
        m = os.path.join(engine.DEFAULT_DIR, "%s_%s.manifest" % (depot, gid))
        if os.path.exists(m):
            files.append((m, os.path.basename(m)))
        else:
            missing.append(os.path.basename(m))

    acf = os.path.join(engine.STEAM_DIR, "steamapps", "appmanifest_%s.acf" % appid)
    has_acf = os.path.exists(acf)
    if has_acf:
        files.append((acf, "appmanifest_%s.acf" % appid))

    # 防呆：Steam 会删除未安装游戏的 depotcache 清单。若本次能拿到的清单比旧归档少，
    # 直接覆盖等于把一份完整的档毁掉（踩过一次）。默认拒绝，必须显式 --force。
    def count_manifests(d):
        if not os.path.isdir(d):
            return -1
        return sum(1 for f in os.listdir(d) if f.endswith(".manifest"))

    existing = count_manifests(dst)
    will_have = len([1 for _s, n in files if n.endswith(".manifest")])
    if existing > will_have >= 0 and not force:
        print("[!] 已存在更完整的归档：%s 有 %d 个清单，本次只有 %d 个。"
              % (os.path.basename(dst), existing, will_have))
        print("    Steam 可能清掉了 depotcache。先把该游戏的清单补下，")
        print("    确实要覆盖旧档再加 --force。")
        return 1

    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst, exist_ok=True)

    rows = []
    for src, name in files:
        d = os.path.join(dst, name)
        shutil.copy2(src, d)
        rows.append((name, os.path.getsize(d), sha(d)))

    title = acf_name(appid) or appid
    L = ["%s — 本地留档" % title, "=" * 46,
         "appid        %s" % appid,
         "安装目录     <Steam>\\steamapps\\common\\%s" % (acf_name(appid) or "<按 acf 的 installdir>"),
         "", "depot / gid / 解密密钥", "-" * 46]
    for depot, key, gid in pairs:
        L.append("%-9s gid=%s" % (depot, gid))
        if key:
            L.append("           key=%s" % key)
        else:
            L.append("           key=（缺失！公开库还没有，需要自己补 64 位 hex）")
    L += ["", "文件放回哪里", "-" * 46,
          "%s.lua        -> <Steam>\\config\\lua\\" % appid,
          "<depot>_<gid>.manifest    -> <Steam>\\depotcache\\",
          "appmanifest_%s.acf  -> <Steam>\\steamapps\\  (装过才有)" % appid,
          "", "还原步骤", "-" * 46,
          "1. 完全退出 Steam（托盘图标右键 -> 退出）",
          "2. 按上表把文件复制回对应目录",
          "3. 启动 Steam",
          "", "注意", "-" * 46,
          "* 清单与 gid 绑定。游戏更新后 gid 变化，旧清单作废，重跑工具即可。",
          "* 想永远停在当前版本：把 lua 里对应 --addappid(...) 开头的 -- 去掉。",
          "* 不要卸载游戏，卸载会删掉内容文件。",
          "", "文件校验值（sha256）", "-" * 46]
    for name, size, h in rows:
        L.append("%-42s %9d B  %s" % (name, size, h))
    L += ["", "留档时间: " + time.strftime("%Y-%m-%d %H:%M")]

    with open(os.path.join(dst, "restore.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(L) + "\n")

    zp = os.path.join(BACKUP, "%s-%s.zip" % (appid, slug))
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(os.listdir(dst)):
            z.write(os.path.join(dst, f), "%s-%s/%s" % (appid, slug, f))

    print("留档: %s" % dst)
    for name, size, h in rows:
        print("  %-42s %9d B" % (name, size))
    print("  restore.txt")
    print("打包: %s  %.2f MB" % (os.path.basename(zp), os.path.getsize(zp) / 1048576))
    print("acf : %s" % ("已包含" if has_acf else "游戏还没安装，未包含"))
    if missing:
        print("[!] 缺清单（未下载过）：%s" % ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
