#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
Steam 一键入库工具（ManifestHub2 + OpenSteamTool）
==================================================
贴一个 Steam 链接或 ID，自动完成入库所需的一切：
  1) 提 appid  →  2) 查 depotid/manifestid  →  3) 取解密密钥
  →  4) 生成 lua 到 OpenSteamTool 的 config/lua（自动填密钥）
  →  5) 下载清单到 depotcache

  * Steam 目录 ：自动探测（注册表 / 常见路径 / scoop）；找不到会问你一次并记住
  * lua 目录   ：<Steam>\config\lua（OpenSteamTool 自建；stplug-in 已有副本时一并同步）
  * 清单目录   ：<Steam>\depotcache
  * 清单命名   ：<depotid>_<manifestid>.manifest
  * 启动时显示上次使用时间；API Key 超过 24 小时会要求重新获取

用法：
    python steam_manifest_cli.py                  # 交互模式（贴链接即入库）
    python steam_manifest_cli.py <Steam链接>       # 直接贴链接
    python steam_manifest_cli.py 1859910          # 也可以直接给 ID
    python steam_manifest_cli.py 1859910 --pin    # 额外锁定到该版本（回退旧版本用）
    python steam_manifest_cli.py 1859910 --no-lua # 只下清单，不生成 lua
    python steam_manifest_cli.py 1859910 --force  # 已存在也重新下

入库完成后**需要重启 Steam** 才会看到新游戏。

交互模式内置命令： q 退出 | k 换 API Key | s 状态 | d 换目录 | l 开关 lua 生成
"""

import argparse
import glob
import io
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

# ---------------------------------------------------------------- 常量配置

def _autodetect_steam_dir():
    """自动找 Steam 安装目录（含 steam.exe 或 config 子目录的那个文件夹）。

    顺序：环境变量 SM_STEAM_DIR → Windows 注册表 → 常见安装路径 → scoop。
    这样换台机器不用改代码。
    """
    cands = []
    env = os.environ.get("SM_STEAM_DIR")
    if env:
        cands.append(env)

    # Windows 注册表（Valve 官方写法，最权威）
    try:
        import winreg
        for root, sub, val in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam",
                 "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(root, sub) as k:
                    p, _ = winreg.QueryValueEx(k, val)
                    if p:
                        cands.append(str(p))
            except OSError:
                pass
    except ImportError:
        pass

    # 常见安装路径
    la = os.environ.get("LOCALAPPDATA") or ""
    pf = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    pf64 = os.environ.get("ProgramFiles") or r"C:\Program Files"
    cands += [
        os.path.join(pf, "Steam"),
        os.path.join(pf64, "Steam"),
        r"D:\Steam", r"E:\Steam", r"D:\SteamLibrary", r"F:\Steam",
        os.path.join(la, "Steam") if la else "",
        r"C:\Steam", r"C:\Games\Steam",
    ]

    # scoop 安装（本机就是这种）
    for pat in (os.path.join(os.path.expanduser("~"), "scoop", "apps", "steam",
                             "current"),
                os.path.join(os.path.expanduser("~"), "scoop", "apps", "steam",
                             "*")):
        cands += glob.glob(pat)

    seen = set()
    for c in cands:
        if not c:
            continue
        c = os.path.normpath(c.replace("/", os.sep)).rstrip("\\/")
        if c.lower() in seen:
            continue
        seen.add(c.lower())
        if not os.path.isdir(c):
            continue
        if (os.path.exists(os.path.join(c, "steam.exe"))
                or os.path.isdir(os.path.join(c, "config"))
                or os.path.isdir(os.path.join(c, "steamapps"))):
            return c
    return None


STEAM_DIR = _autodetect_steam_dir() or r"C:\Program Files (x86)\Steam"
DEFAULT_DIR = os.environ.get("SM_DEPOTCACHE_DIR") or os.path.join(STEAM_DIR, "depotcache")
# OpenSteamTool 自建 lua 目录（**主目标**，它自己就写这里）
LUA_DIR_OST = os.environ.get("SM_LUA_DIR") or os.path.join(STEAM_DIR, "config", "lua")
# SteamTools 兼容目录（社区/wiki 惯例，格式略有差异，作为同步副本）
STPLUGIN_DIR = os.environ.get("SM_STPLUGIN_DIR") or os.path.join(STEAM_DIR, "config", "stplug-in")
CONFIG_VDF = os.path.join(STEAM_DIR, "config", "config.vdf")   # 解密密钥备份处


def configure_paths(steam_dir=None):
    """按最终确定的 Steam 目录重算所有派生路径（可在运行时改）。"""
    global STEAM_DIR, DEFAULT_DIR, LUA_DIR_OST, STPLUGIN_DIR, CONFIG_VDF
    STEAM_DIR = steam_dir or os.environ.get("SM_STEAM_DIR") or STEAM_DIR
    DEFAULT_DIR = (os.environ.get("SM_DEPOTCACHE_DIR")
                   or os.path.join(STEAM_DIR, "depotcache"))
    LUA_DIR_OST = (os.environ.get("SM_LUA_DIR")
                   or os.path.join(STEAM_DIR, "config", "lua"))
    STPLUGIN_DIR = (os.environ.get("SM_STPLUGIN_DIR")
                    or os.path.join(STEAM_DIR, "config", "stplug-in"))
    CONFIG_VDF = os.path.join(STEAM_DIR, "config", "config.vdf")

STATE_DIR = os.environ.get("SM_STATE_DIR") or os.path.join(
    os.path.expanduser("~"), ".workbuddy", "steam-manifest-cli")
STATE_FILE = os.path.join(STATE_DIR, "state.json")

KEY_URL = "https://manifesthub2.filegear-sg.me"
MANIFEST_API = "https://api.manifesthub2.filegear-sg.me/manifest"
STEAMCMD_INFO = "https://api.steamcmd.net/v1/info/{appid}"

# ManifestHub 公开的密钥库 / access token 库（用于自动生成可用的 lua）
KEYDB_URL = ("https://raw.githubusercontent.com/SteamAutoCracks/"
             "ManifestHub/main/depotkeys.json")
TOKENDB_URL = ("https://raw.githubusercontent.com/SteamAutoCracks/"
               "ManifestHub/main/appaccesstokens.json")
KEYDB_MAX_AGE = 7 * 86400    # 密钥库本地缓存有效期

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
KEY_TTL = 24 * 3600          # 免费 key 有效期 24 小时
STEAM_MANIFEST_MAGIC = 0x71F617D0


# ---------------------------------------------------------------- 小工具

def setup_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def hr(ch="-"): 
    print(ch * 58)


def human_ago(ts):
    if not ts:
        return "从未使用"
    d = max(0, time.time() - ts)
    if d < 60:
        return "刚刚"
    if d < 3600:
        return "%d 分钟前" % (d // 60)
    if d < 86400:
        return "%d 小时前" % (d // 3600)
    return "%d 天前" % (d // 86400)


def fmt_time(ts):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) if ts else "-"


def mask_key(k):
    if not k:
        return "(未设置)"
    return k[:10] + "..." + k[-6:] if len(k) > 20 else k


# ---------------------------------------------------------------- 状态文件

def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 网络

def http_get(url, timeout=45, retries=3, quiet=False):
    """返回 (status_code, body_bytes)。429/5xx 自动退避重试。"""
    last = (0, b"")
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
            except Exception:
                body = b""
            if e.code in (400, 403, 404):
                return e.code, body
            last = (e.code, body)
            if not quiet:
                print("   [重试 %d/%d] HTTP %s" % (attempt + 1, retries, e.code))
            time.sleep(3 + attempt * 4)
        except Exception as e:
            last = (0, str(e).encode())
            if not quiet:
                print("   [重试 %d/%d] %s" % (attempt + 1, retries, e))
            time.sleep(3 + attempt * 4)
    return last


def probe_key(apikey):
    """轻量校验：合法 key + 不存在的组合 -> 404；无效 key -> 403。"""
    url = "%s?%s" % (MANIFEST_API, urllib.parse.urlencode(
        {"apikey": apikey, "depotid": "1", "manifestid": "1"}))
    code, body = http_get(url, timeout=25, retries=2, quiet=True)
    txt = body.decode("utf-8", "replace")
    if code == 404 or code == 200:
        return True, "有效"
    if code == 403:
        if "required" in txt:
            return False, "未提供 Key"
        return False, "Key 无效或已过期"
    if code == 429:
        return True, "受限流影响，未能确认（先按有效处理）"
    return False, "校验失败 HTTP %s" % code


# ------------------------------------------------- 解密密钥库 / app token 库

_KEYDB_CACHE = None


def fetch_key_db(force=False):
    """下载（或读缓存）ManifestHub 的 depotkeys.json / appaccesstokens.json。
    返回 (keys_dict, tokens_dict)。缓存 7 天。"""
    os.makedirs(STATE_DIR, exist_ok=True)
    result = {}
    for name, url in (("depotkeys.json", KEYDB_URL),
                      ("appaccesstokens.json", TOKENDB_URL)):
        path = os.path.join(STATE_DIR, name)
        need = force or not os.path.exists(path)
        if not need and (time.time() - os.path.getmtime(path)) > KEYDB_MAX_AGE:
            need = True
        if need:
            print("  正在获取密钥库 %s（首次较慢，之后走缓存）..." % name)
            code, body = http_get(url, timeout=180)
            if code == 200 and body[:1] == b"{":
                with open(path, "wb") as f:
                    f.write(body)
            elif os.path.exists(path):
                print("   [!] %s 下载失败(HTTP %s)，改用本地缓存" % (name, code))
            else:
                print("   [!] %s 下载失败(HTTP %s)，本次跳过" % (name, code))
                result[name] = {}
                continue
        try:
            with open(path, encoding="utf-8") as f:
                result[name] = json.load(f)
        except Exception as e:
            print("   [!] 读取 %s 失败: %s" % (name, e))
            result[name] = {}
    return result.get("depotkeys.json", {}), result.get("appaccesstokens.json", {})


def get_key_db(force=False):
    global _KEYDB_CACHE
    if _KEYDB_CACHE is None or force:
        _KEYDB_CACHE = fetch_key_db(force)
    return _KEYDB_CACHE


# ---------------------------------------------------------------- lua 生成

def load_local_keys(appid):
    """从本机已有 lua 和 config.vdf 里收集解密密钥，避免误报"密钥缺失"。
    返回 {depotid: key}。本地密钥优先级高于公开库（不破坏正在生效的配置）。"""
    out = {}
    for d in (STPLUGIN_DIR, LUA_DIR_OST):
        p = os.path.join(d, "%s.lua" % appid)
        if not os.path.exists(p):
            continue
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for m in re.finditer(r'addappid\(\s*(\d+)\s*,\s*\d+\s*,\s*"([0-9a-fA-F]{64})"', txt):
            out[m.group(1)] = m.group(2).lower()
    # config.vdf: "depots" { "<depotid>" { "DecryptionKey" "<key>" } }
    if os.path.exists(CONFIG_VDF):
        try:
            txt = open(CONFIG_VDF, encoding="utf-8", errors="replace").read()
            for m in re.finditer(
                    r'"(\d+)"\s*\{\s*"DecryptionKey"\s*"([0-9a-fA-F]{64})"', txt):
                out.setdefault(m.group(1), m.group(2).lower())
        except Exception:
            pass
    return out


def detect_lua_dir(appid):
    """兼容旧调用：返回主目标目录（OpenSteamTool 自建目录）。"""
    return LUA_DIR_OST


def target_lua_dirs(appid, lua_dir=None):
    """返回本次要写入的 lua 目录列表。

    主目标固定是 OpenSteamTool 的自建目录 config/lua（它自己就写这里）；
    如果该 app 在 stplug-in 里已有 lua，则一并同步，避免留下互相矛盾的陈旧副本。
    """
    if lua_dir:
        return [lua_dir]
    dirs = [LUA_DIR_OST]
    if os.path.exists(os.path.join(STPLUGIN_DIR, "%s.lua" % appid)):
        dirs.append(STPLUGIN_DIR)
    return dirs


def detect_manifest_style(lines, lua_dir):
    """判断该 lua 文件里「固定清单版本」用的是哪种写法。

    OpenSteamTool 自建目录：  addappid(depotid, 1, "manifestid")
    SteamTools/stplug-in ：  setManifestid(depotid, "manifestid")
    以文件中**现有写法**为准；新建文件按目录惯例。
    """
    for ln in lines:
        if re.match(r'^(?:--)?\s*setManifestid\s*\(', ln.strip()):
            return "setManifestid"
        # 形如 addappid(12345, 1, "1234567890123456789") —— 第三参是纯数字短串 = 清单号
        if re.match(r'^(?:--)?\s*addappid\s*\(\s*\d+\s*,\s*\d+\s*,\s*"\d{10,30}"\s*\)',
                    ln.strip()):
            return "addappid"
    return "setManifestid" if lua_dir != LUA_DIR_OST else "addappid"


# 解密密钥行：addappid(depotid, flag, "<64 位 hex>")
_RE_KEYLINE = r'^(?:--)?\s*addappid\s*\(\s*%s\s*,\s*\d+\s*,\s*"[0-9a-fA-F]{64}"\s*\)'


def _canon(s):
    """规范化一行，便于"是否真的需要改写"的比较。

    把 `-- addappid(...)` 与 `--addappid(...)` 视为等价（只差一个空格），
    避免对用户已有文件产生纯格式差异的假改动 / 多余备份。
    注释状态本身仍保留（`--x` 与 `x` 不相等）。
    """
    s = s.strip()
    m = re.match(r'^--\s*(.*)$', s)
    prefix, core = ("--", m.group(1)) if m else ("", s)
    # 64 位十六进制密钥大小写无关：统一小写后比较，
    # 否则 load_local_keys 的小写化会被当成"改动"，反复重写并产生 .bak
    core = re.sub(r'"([0-9a-fA-F]{64})"',
                  lambda mm: '"%s"' % mm.group(1).lower(), core)
    return prefix + core


def sync_lua(appid, entries, comment=None, keys=None, tokens=None, lua_dir=None):
    """把「解密密钥 + 清单版本」写进 <lua_dir>/<appid>.lua。

    entries: [(depotid, gid), ...]
    comment: None = 保持该行原有的注释状态（新增行默认注释，最安全）
             False = 注释掉（不固定版本）
             True  = 取消注释（真正锁定到该 gid）
    只增改 addappid / addtoken / setManifestid 三类行，其余内容原样保留；改写前先备份。
    返回 (lua 路径, 改动行列表, 备份路径, 是否已存在)。
    """
    lua_dir = lua_dir or LUA_DIR_OST
    os.makedirs(lua_dir, exist_ok=True)
    path = os.path.join(lua_dir, "%s.lua" % appid)
    existed = os.path.exists(path)

    if existed:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        orig = list(lines)
        bak = None
    else:
        lines = ["addappid(%s)" % appid, ""]
        orig = list(lines)
        bak = None

    # 固定版本用哪种写法：以文件现有写法为准（新文件按目录惯例）
    style = detect_manifest_style(lines, lua_dir)

    keys = keys or {}
    tokens = tokens or {}
    changes = []

    def find(pattern):
        for i, ln in enumerate(lines):
            if re.match(pattern, ln.strip()):
                return i
        return None

    new_top_lines = []   # 新密钥 / addtoken 行 —— 插回 addappid 区，不落到文件末尾

    def manifest_marker():
        """返回「-- Manifests」分节标记所在行号；没有则 None。"""
        for i, ln in enumerate(lines):
            s = ln.strip().lower()
            if s.startswith("--") and "manifest" in s:
                return i
        return None

    def top_insert_index():
        """新密钥行插到哪：Manifests 段之前、最后一个 addappid 行之后。"""
        end = manifest_marker()
        if end is None:
            end = len(lines)
        idx = None
        for i in range(end):
            if re.match(r'^(?:--)?\s*addappid\s*\(', lines[i].strip()):
                idx = i
        return (idx + 1) if idx is not None else end

    # 需要 access token 的应用：addtoken(appid, token)
    tok = tokens.get(appid)
    if tok:
        pat = r'^(?:--)?\s*addtoken\s*\(\s*%s\s*,' % re.escape(appid)
        new = 'addtoken(%s, "%s")' % (appid, tok)
        i = find(pat)
        if i is None:
            new_top_lines.append(new)
            changes.append(new)
        elif _canon(lines[i]) != _canon(new):
            lines[i] = new
            changes.append(new)

    manifest_lines = []
    for depotid, gid in entries:
        # 1) 解密密钥行 addappid(depotid, 1, "<64位hex>")
        #    注意：必须用 64 位 hex 精确匹配，否则会误伤下面同名的「清单行」
        key = keys.get(depotid)
        if key:
            new = 'addappid(%s, 1, "%s")' % (depotid, key)
            i = find(_RE_KEYLINE % re.escape(depotid))
            mk = manifest_marker()
            if i is None:
                new_top_lines.append(new)
                changes.append(new)
            elif mk is not None and i > mk:
                # 密钥行被放进了 Manifests 段 —— 挪回 addappid 区
                del lines[i]
                new_top_lines.append(new)
                changes.append("(移动) " + new)
            elif _canon(lines[i]) != _canon(new):
                lines[i] = new
                changes.append(new)

        # 2) 固定版本行 —— 按该文件的既有写法生成
        if style == "setManifestid":
            body = 'setManifestid(%s, "%s")' % (depotid, gid)
            pat = r'^(?:--)?\s*setManifestid\s*\(\s*%s\s*,' % re.escape(depotid)
        else:
            # OpenSteamTool 写法：addappid(depotid, 1, "<清单号>")
            body = 'addappid(%s, 1, "%s")' % (depotid, gid)
            pat = (r'^(?:--)?\s*addappid\s*\(\s*%s\s*,\s*\d+\s*,\s*"\d{10,30}"\s*\)'
                   % re.escape(depotid))
        j = find(pat)

        if comment is True:
            want_commented = False          # 取消注释 = 真正锁定版本
        elif comment is False:
            want_commented = True           # 注释掉 = 跟随最新
        else:
            # None：保持原状；新增行默认注释（最安全）
            want_commented = True
            if j is not None:
                want_commented = lines[j].strip().startswith("--")
        new = ("--" + body) if want_commented else body

        if j is None:
            manifest_lines.append(new)
            changes.append(new)
        elif _canon(lines[j]) != _canon(new):
            lines[j] = new
            changes.append(new)

    # 新的密钥 / addtoken 行：插回 addappid 区（Manifests 段之前），不落到文件末尾
    if new_top_lines:
        idx = top_insert_index()
        for k, t in enumerate(new_top_lines):
            lines.insert(idx + k, t)

    # 新增的清单版本行统一挂到 "-- Manifests" 段下
    if manifest_lines:
        marker = manifest_marker()
        if marker is None:
            lines.append("")
            lines.append("-- Manifests")
            marker = len(lines) - 1
        for k, ml in enumerate(manifest_lines):
            lines.insert(marker + 1 + k, ml)

    if changes and not os.environ.get("SM_DRY_RUN"):
        if existed:
            bak = "%s.bak-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
            with open(bak, "w", encoding="utf-8") as f:
                f.write("\n".join(orig) + "\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return path, changes, bak, existed


# ---------------------------------------------------------------- 核心逻辑

def extract_appid(text):
    """从游戏链接/ID 里正则提取 appid。"""
    s = (text or "").strip().strip('"').strip("'")
    if not s:
        return None
    if "sharedfiles" in s or "workshop" in s or "?id=" in s:
        return None  # 创意工坊链接不是 appid
    patterns = [
        r"/app/(\d+)",                 # store.steampowered.com/app/1859910/...
        r"/appid/(\d+)",
        r"app[=/ ](\d+)",
        r"^(\d+)$",                    # 纯数字
    ]
    for p in patterns:
        m = re.search(p, s, re.I)
        if m:
            return m.group(1)
    m = re.search(r"(\d{2,9})", s)     # 兜底：串里任意一段数字
    return m.group(1) if m else None


def fetch_depots(appid, branch="public"):
    """返回 (game_name, [(depotid, branch, gid, size_bytes), ...])"""
    code, body = http_get(STEAMCMD_INFO.format(appid=appid), retries=3)
    if code != 200:
        raise RuntimeError("Steam 公开查询失败（HTTP %s）" % code)
    data = json.loads(body.decode("utf-8")).get("data", {})
    node = data.get(appid)
    if not node:
        raise RuntimeError("查不到 appid=%s（可能是不存在的 ID，或该应用需要私密 token）" % appid)
    if node.get("_missing_token"):
        raise RuntimeError("appid=%s 需要私密 access token，公开渠道拿不到清单" % appid)

    game = (node.get("common", {}) or {}).get("name") or "(未知)"
    out = []
    for depot_id, info in (node.get("depots") or {}).items():
        if not depot_id.isdigit() or not isinstance(info, dict):
            continue  # 跳过 baselanguages / branches 等非 depot 键
        for br, m in (info.get("manifests") or {}).items():
            if branch != "all" and br != branch:
                continue
            if m and m.get("gid"):
                out.append((depot_id, br, str(m["gid"]), int(m.get("size") or 0)))
    out.sort(key=lambda x: -x[3])
    return game, out


MANIFEST_CODE_PROVIDERS = (
    "https://20770407.xyz/manifest/{depot}/{gid}",
    "https://manifest.opensteamtool.com/{gid}",
)
MANIFEST_CDN_HOSTS = (
    "cache1-lax1.steamcontent.com",
    "cache4-hkg1.steamcontent.com",
    "cache11-lax2.steamcontent.com",
    "cache3-lax1.steamcontent.com",
)


def provider_code(depot, gid):
    """向上游取 manifest request code（与内核 1.5.x 同源，20770407 等）。取不到返回空串。"""
    for tmpl in MANIFEST_CODE_PROVIDERS:
        url = tmpl.format(depot=depot, gid=gid)
        try:
            code_txt, body = http_get(url, timeout=15, retries=1, quiet=True)
        except Exception:
            continue
        if code_txt != 200:
            continue
        txt = body.decode("ascii", "replace").strip()
        if txt.isdigit():
            return txt
    return ""


def keyless_manifest(depot, gid):
    """无 Key 拉清单：provider 取 manifest request code → Steam CDN 下载（zip 里的清单）。

    和内核 1.5.x 的取码用的是同一批上游（20770407 等），但这里由咱们自己下完整清单。
    返回 (bytes | None, 失败原因)。
    """
    code = provider_code(depot, gid)
    if not code:
        return None, "provider 取码失败"
    for host in MANIFEST_CDN_HOSTS:
        u = "https://%s/depot/%s/manifest/%s/5/%s" % (host, depot, gid, code)
        try:
            st, body = http_get(u, timeout=40, retries=1, quiet=True)
        except Exception:
            continue
        if st != 200:
            continue
        data = None
        try:
            zf = zipfile.ZipFile(io.BytesIO(body))
            data = zf.read(zf.namelist()[0])
        except Exception:
            data = body
        if len(data) >= 8 and struct.unpack("<I", data[:4])[0] == STEAM_MANIFEST_MAGIC:
            return data, ""
    return None, "CDN 无可用清单"


def dl_one(apikey, depotid, gid, outdir, force=False):
    """下载单个清单，返回 (状态, 字节数, 路径)。状态: ok / skip / fail:<msg>

    有 Key 走 ManifestHub；Key 缺失或 Hub 失败时回退「provider 取码 + Steam CDN」。
    """
    path = os.path.join(outdir, "%s_%s.manifest" % (depotid, gid))
    if os.path.exists(path) and not force:
        return "skip", os.path.getsize(path), path
    body, msg = None, ""
    if apikey:
        url = "%s?%s" % (MANIFEST_API, urllib.parse.urlencode(
            {"apikey": apikey, "depotid": depotid, "manifestid": gid}))
        code, resp = http_get(url)
        if code != 200:
            msg = resp.decode("utf-8", "replace")[:120]
        elif len(resp) < 8 or struct.unpack("<I", resp[:4])[0] != STEAM_MANIFEST_MAGIC:
            msg = "Hub 返回的不是合法 Steam 清单"
        else:
            body = resp
    if body is None:
        data, why = keyless_manifest(depotid, gid)
        if data:
            body = data
        else:
            return "fail:%s" % (msg or why), 0, path
    os.makedirs(outdir, exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, path)
    return "ok", len(body), path


def process_appid(apikey, appid, outdir, branch="public", force=False, sleep=1.5,
                  lua=False, pin=None, refresh_keys=False, lua_dir=None,
                  extra_keys=None, lua_only=False):
    """查清单并下载；lua=True 时同步生成 lua 插件。pin: None 保持原状 / True 锁定 / False 注释。
    extra_keys: {depotid: 64位hex} —— 手工指定的解密密钥，优先级最高。
    lua_only: 跳过本地清单下载，只写 lua。清单交给内核（OpenSteamTool 1.5.x）在安装时向上游取码。
    返回成功计数。"""
    print("  解析到 appid: %s" % appid)
    try:
        game, deps = fetch_depots(appid, branch)
    except Exception as e:
        print("  [错误] %s" % e)
        return 0
    print("  游戏: %s" % game)
    if not deps:
        print("  没有找到可用的公开清单（可能是新游戏、私密分支，或该分支无清单）")
        return 0
    print("  共 %d 个 depot/清单，开始下载到:\n    %s" % (len(deps), outdir))
    ok = 0
    got = []
    if lua_only:
        # 不下载清单：只把 depot + gid 交给 lua，安装时由内核向 20770407 等上游取 manifest code
        got = [(depotid, gid) for depotid, _br, gid, _size in deps]
        ok = len(got)
        print("  [i] 跳过本地清单下载（由内核在安装时取码），只写 lua")
    else:
        for depotid, br, gid, size in deps:
            status, n, path = dl_one(apikey, depotid, gid, outdir, force)
            tail = "%s_%s.manifest" % (depotid, gid)
            if status == "ok":
                ok += 1
                got.append((depotid, gid))
                print("   [下载] depot=%-9s gid=%-20s %8.1f KB  内容≈%.2f GB"
                      % (depotid, gid, n / 1024, size / 1024 ** 3))
            elif status == "skip":
                ok += 1
                got.append((depotid, gid))
                print("   [已存在] depot=%-9s gid=%-20s %s" % (depotid, gid, tail))
            else:
                print("   [失败] depot=%-9s gid=%-20s %s" % (depotid, gid, status[5:]))
            time.sleep(sleep)  # 防限流（间隔过小会触发 HTTP 429）
    print("  完成：%d/%d 个清单就绪" % (ok, len(deps)))

    # 手工指定的密钥：即使该 depot 的公开清单没下下来，也要把它写进 lua
    extra_keys = extra_keys or {}
    if extra_keys:
        gid_of = {}
        for depotid, _br, gid, _size in deps:
            gid_of.setdefault(depotid, gid)
        have = {d for d, _ in got}
        for depotid in extra_keys:
            if depotid not in have and depotid in gid_of:
                got.append((depotid, gid_of[depotid]))
                print("  [i] depot %s 清单未就绪，但你会手工提供密钥 —— 仍写入 lua"
                      % depotid)

    if lua and got:
        keys, tokens = get_key_db(force=refresh_keys)
        local = load_local_keys(appid)
        # 本地已有的密钥优先，避免覆盖正在生效的配置
        effective = dict(keys)
        effective.update(local)
        # 手工指定的密钥优先级最高（公开库/本地都比不过它）
        effective.update(extra_keys)

        dirs = target_lua_dirs(appid, lua_dir)
        for d in dirs:
            path, changes, bak, existed = sync_lua(appid, got, comment=pin,
                                                  keys=effective, tokens=tokens,
                                                  lua_dir=d)
            tag = "主目录" if d == LUA_DIR_OST else "同步副本"
            print("  lua[%s]：%s %s" % (tag, "更新" if existed else "新建",
                                       os.path.normpath(path)))
            if changes:
                for c in changes:
                    print("        %s" % c)
            else:
                print("        （本文件已是最新，无需改动）")
            if bak:
                print("        已备份原文件 -> %s" % os.path.normpath(bak))

        missing = [d for d, _ in got if not effective.get(d)]
        if missing:
            print("  [!] 有 %d 个 depot 公开库和本地都查不到密钥：%s"
                  % (len(missing), ", ".join(missing)))
            print("      这些 depot 需要你自己补 DecryptionKey，否则会提示"
                  "「内容仍处于加密状态」")
        if pin is True:
            print("  [i] lua 已取消注释 = 锁定到本次下载的版本。")
        else:
            print("  [i] lua 里版本行保持注释 = 跟随最新（入库用这个即可）。")
    return ok


# ---------------------------------------------------------------- Key 管理

def ensure_key(state, apikey=None, force_new=False, no_validate=False):
    """确保有一个可用的 key。返回 (key, 是否继续)。"""
    if apikey:
        state["apikey"] = apikey.strip()
        state["key_saved_at"] = time.time()
    key = state.get("apikey")
    saved = state.get("key_saved_at") or 0
    age = time.time() - saved if saved else None

    if not key:
        return prompt_new_key(state, "尚未设置 API Key")
    if force_new:
        return prompt_new_key(state, "按要求重新设置")

    # 超过 24 小时 -> 强制重新获取
    if age is not None and age >= KEY_TTL:
        return prompt_new_key(
            state, "API Key 已保存 %.1f 小时，超过 24 小时有效期" % (age / 3600))

    if no_validate:
        return key, True

    ok, why = probe_key(key)
    if ok:
        return key, True
    return prompt_new_key(state, "在线校验未通过（%s）" % why)


def prompt_new_key(state, reason):
    print("\n  [!] %s" % reason)
    print("      API Key 免费有效期 24 小时，请到下面这个地址重新获取：")
    print()
    print("      %s" % KEY_URL)          # 单独一行，终端里可直接点击
    print()
    try:
        new = input("  请输入新的 API Key: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None, False
    if not new:
        print("  [x] 未输入 Key，无法继续。")
        return None, False
    state["apikey"] = new
    state["key_saved_at"] = time.time()
    save_state(state)
    ok, why = probe_key(new)
    print("  [%s] Key 校验：%s" % ("+" if ok else "!", why))
    if not ok:
        ans = input("  校验未通过，仍要尝试使用吗？(y/N): ").strip().lower()
        if ans != "y":
            return None, False
    return new, True


def show_banner(state, key, key_ok_note, outdir, lua=False):
    hr("=")
    print("  Steam 清单下载工具 · ManifestHub2")
    hr("=")
    print("  上次使用  : %s（%s）" % (fmt_time(state.get("last_used_at")),
                                     human_ago(state.get("last_used_at"))))
    saved = state.get("key_saved_at")
    print("  API Key   : %s" % mask_key(state.get("apikey")))
    print("  保存于    : %s（%s）" % (fmt_time(saved), human_ago(saved)))
    if saved:
        left = KEY_TTL - (time.time() - saved)
        if left > 0:
            print("  剩余有效  : 约 %.1f 小时" % (left / 3600))
        else:
            print("  剩余有效  : 已过期")
    print("  Key 状态  : %s" % key_ok_note)
    print("  下载目录  : %s" % outdir)
    print("  lua 生成  : %s" % ("开启（写入 OpenSteamTool 的 config/lua，自动填解密密钥）"
                                if lua else "关闭（只下清单）"))
    if saved and (time.time() - saved) >= KEY_TTL - 2 * 3600:
        print("  [!] Key 即将到期，建议现在就到下面地址换一个新的：")
    else:
        print("  Key 失效后到这里重新获取（24 小时有效）：")
    print()
    print("      %s" % KEY_URL)          # 单独一行，终端里可直接点击打开
    print()
    hr("-")


# ---------------------------------------------------------------- 主流程

def _looks_like_steam(path):
    return (os.path.exists(os.path.join(path, "steam.exe"))
            or os.path.isdir(os.path.join(path, "config"))
            or os.path.isdir(os.path.join(path, "steamapps")))


def ensure_steam_dir(state, explicit=None):
    """确保 Steam 目录可用；探测不到就手工输一次并记住（换机器只做一次）。"""
    if explicit:
        configure_paths(explicit)
        state["steam_dir"] = STEAM_DIR
        save_state(state)
        print("  [i] 已使用并记住 Steam 目录：%s" % STEAM_DIR)
        return True

    if _looks_like_steam(STEAM_DIR):
        return True

    print("  [!] 没能自动找到 Steam 安装目录（当前猜测：%s）" % STEAM_DIR)
    print("      请找到含 steam.exe 的文件夹，把路径粘贴进来（只需设置一次，之后会记住）")
    try:
        p = input("  Steam 目录 > ").strip().strip('"').strip("'")
    except (EOFError, KeyboardInterrupt):
        print()
        print("  [x] 未提供 Steam 目录，无法写入 lua/depotcache。")
        return False
    if not p:
        print("  [x] 未提供 Steam 目录，无法继续。")
        return False
    configure_paths(p)
    if not _looks_like_steam(STEAM_DIR):
        print("  [!] 该目录里没看到 steam.exe / config / steamapps，仍按此路径继续（请自行确认）。")
    state["steam_dir"] = STEAM_DIR
    save_state(state)
    print("  [i] 已记住 Steam 目录：%s" % STEAM_DIR)
    return True


def interactive(state, args):
    # 本次生效的下载目录：--dir > 交互里 d 设置过的 > 默认
    outdir = args.dir or state.get("outdir") or DEFAULT_DIR
    apikey = args.apikey
    no_validate = args.no_validate
    # 生成 lua 默认开启；交互里用 l 命令可开关并记住
    lua = bool(state.get("lua", True)) and args.lua_on

    key, cont = ensure_key(state, apikey, force_new=args.newkey,
                           no_validate=no_validate)
    if not cont:
        return 1
    if no_validate:
        note = "未校验（已跳过在线检查）"
    else:
        note = None
        ok, why = probe_key(key)
        note = ("有效" if ok else "异常：%s" % why)
    save_state(state)

    show_banner(state, key, note or "有效", outdir, lua)
    print("  输入游戏 ID 或 Steam 链接即可下载")
    print("  命令: q 退出 | k 换 Key | s 状态 | d 换目录 | l 开关 lua 生成")
    hr("-")

    while True:
        try:
            raw = input("\n游戏 ID / 链接 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not raw:
            continue
        low = raw.lower()
        if low in ("q", "quit", "exit"):
            break
        if low == "s":
            show_banner(state, key, note or "有效", outdir, lua)
            continue
        if low == "k":
            key, cont = prompt_new_key(state, "手动更换 API Key")
            if not cont:
                continue
            save_state(state)
            ok, why = probe_key(key)
            note = "有效" if ok else "异常：%s" % why
            show_banner(state, key, note, outdir, lua)
            continue
        if low == "d":
            newdir = input("  新的下载目录（回车取消）: ").strip().strip('"')
            if newdir:
                outdir = newdir
                state["outdir"] = newdir
                save_state(state)
                print("  下载目录已改为: %s（已记住）" % newdir)
            continue
        if low == "l":
            lua = not lua
            state["lua"] = lua
            save_state(state)
            print("  自动生成/更新 lua 插件：%s" % ("开启" if lua else "关闭"))
            continue

        appid = extract_appid(raw)
        if not appid:
            print("  [!] 没能从输入里认出 appid，请贴游戏商店链接或直接输入数字 ID。")
            print("      （创意工坊链接暂不支持）")
            continue

        n = process_appid(key, appid, outdir, args.branch, args.force, args.sleep,
                          lua=lua, pin=args.pin_state,
                          refresh_keys=args.refresh_keys, lua_dir=args.lua_dir,
                          extra_keys=getattr(args, "extra_keys", None))
        state["last_used_at"] = time.time()
        save_state(state)
        if n:
            print("  → 清单已保存到 %s" % outdir)

    state["last_used_at"] = time.time()
    save_state(state)
    print("  再见。")
    return 0


# ------------------------------------------------------------ 一键更新检查

def fetch_app_meta(appid):
    """一次请求拿到 (游戏名, public buildid, {depot: gid})。匿名接口，不消耗 Key。"""
    code, body = http_get(STEAMCMD_INFO.format(appid=appid), retries=2)
    if code != 200:
        raise RuntimeError("Steam 公开查询失败（HTTP %s）" % code)
    node = ((json.loads(body.decode("utf-8")).get("data") or {}).get(appid)) or {}
    name = ((node.get("common") or {}).get("name")) or ""
    depots = node.get("depots") or {}
    br = (depots.get("branches") or {}).get("public") or {}
    gid_of = {}
    for did, info in depots.items():
        if not did.isdigit() or not isinstance(info, dict):
            continue
        m = (info.get("manifests") or {}).get("public")
        if m and m.get("gid"):
            gid_of[did] = str(m["gid"])
    return name, str(br.get("buildid") or ""), gid_of


def _lua_gids(appid):
    """lua 里记录过的清单号（兼容注释与未注释两种写法）。"""
    out = {}
    p = os.path.join(LUA_DIR_OST, "%s.lua" % appid)
    if not os.path.exists(p):
        return out
    try:
        txt = open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        return out
    for m in re.finditer(
            r'^(?:--)?\s*addappid\(\s*(\d+)\s*,\s*\d+\s*,\s*"(\d{10,30})"\s*\)',
            txt, re.M):
        out[m.group(1)] = m.group(2)
    return out


def _scan_all_lua():
    """列出 config/lua 里所有已入库的 appid（忽略 .bak）。"""
    out = []
    if not os.path.isdir(LUA_DIR_OST):
        return out
    for f in sorted(os.listdir(LUA_DIR_OST)):
        m = re.fullmatch(r"(\d+)\.lua", f)
        if m:
            out.append(m.group(1))
    return out


def _acf_info(appid):
    """读 appmanifest：buildid / StateFlags / 已装 depot 及其 manifest gid。"""
    p = os.path.join(STEAM_DIR, "steamapps", "appmanifest_%s.acf" % appid)
    if not os.path.exists(p):
        return None
    try:
        txt = open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        return None

    def one(k):
        m = re.search(r'"%s"\s+"([^"]*)"' % k, txt)
        return m.group(1) if m else ""

    depots = {}
    block = re.search(r'"InstalledDepots"\s*\{(.*?)\n\t\}', txt, re.S)
    if block:
        for m in re.finditer(r'"(\d+)"\s*\{\s*"manifest"\s*"(\d+)"', block.group(1)):
            depots[m.group(1)] = m.group(2)
    try:
        flags = int(one("StateFlags") or 0)
    except ValueError:
        flags = 0
    return {"buildid": one("buildid"), "flags": flags,
            "name": one("name"), "depots": depots}


def scan_updates():
    """扫描已入库游戏，用 buildid 判断是否真的有新版本。

    为什么不看清单文件在不在：Steam 装完后会**主动删除**用不到的清单
    （例如 macOS / 其它语言包），按"清单齐不齐"判断会大面积误报。
    返回 [{appid, game, state, acf, pub_build, detail, error}]
    state: ok / outdated / no_lua / not_installed / error
    """
    rows = []
    for appid in _scan_all_lua():
        row = {"appid": appid, "game": "", "state": "ok", "acf": None,
               "pub_build": "", "detail": "", "error": None}
        try:
            info = _acf_info(appid)
            row["acf"] = info
            name, pub, gid_of = fetch_app_meta(appid)
            row["game"] = (info or {}).get("name") or name or "(未知)"
            row["pub_build"] = pub
            lua_ok = os.path.exists(os.path.join(LUA_DIR_OST, "%s.lua" % appid))
            if not lua_ok:
                row["state"] = "no_lua"
                row["detail"] = "lua 不见了，授权会丢失"
            elif not info:
                # 没装过：buildid 无从比较，改用 lua 里记的 gid 和公开清单比
                stale = [d for d, g in _lua_gids(appid).items()
                         if gid_of.get(d) and gid_of[d] != g]
                if stale:
                    row["state"] = "outdated"
                    row["detail"] = ("未安装，但 %d 个 depot 的清单已过时，"
                                     "装之前必须先更新" % len(stale))
                else:
                    row["state"] = "not_installed"
                    row["detail"] = "已入库但没装"
            elif info["buildid"] and pub and info["buildid"] != pub:
                row["state"] = "outdated"
                row["detail"] = "build %s -> %s" % (info["buildid"], pub)
        except Exception as e:
            row["state"] = "error"
            row["error"] = str(e)
        rows.append(row)
    return rows


STATE_LABEL = {
    "ok": "[最新]",
    "outdated": "[待更新]",
    "no_lua": "[缺 lua]",
    "not_installed": "[未安装]",
    "error": "[查询失败]",
}


def run_update_all(args, outdir):
    """--update-all：先扫，再把真需要的更新掉。"""
    print("\n正在扫描 config/lua 里已入库的游戏（只查 buildid，不消耗 Key）…\n")
    rows = scan_updates()
    if not rows:
        print("config/lua 里还没有任何 lua，先用普通模式添加游戏。")
        return 0

    need = []
    for r in rows:
        name = (r["game"] or "?")[:30]
        label = STATE_LABEL.get(r["state"], "[?]")
        if r["state"] == "error":
            print("  %-9s %-30s %s %s" % (r["appid"], name, label, (r["error"] or "")[:40]))
        elif r["state"] == "ok":
            print("  %-9s %-30s %s" % (r["appid"], name, label))
        elif r["state"] == "not_installed":
            print("  %-9s %-30s %s（%s）" % (r["appid"], name, label, r["detail"]))
        else:
            need.append(r)
            print("  %-9s %-30s %s %s" % (r["appid"], name, label, r["detail"]))

    print("\n共 %d 个游戏，%d 个需要处理。" % (len(rows), len(need)))
    if not need:
        print("全部是最新，不需要动。")
        return 0
    if getattr(args, "dry", False):
        print("（dry 模式：只检查，没有下载任何东西）")
        return 0

    state = load_state()
    key, cont = ensure_key(state, args.apikey, args.newkey, args.no_validate)
    if not cont:
        return 1
    save_state(state)

    total = 0
    failed = []
    for i, r in enumerate(need, 1):
        print("\n[%d/%d] %s  %s" % (i, len(need), r["appid"], r["game"]))
        n = process_appid(key, r["appid"], outdir, args.branch, args.force,
                          args.sleep, lua=True, pin=args.pin_state,
                          refresh_keys=(args.refresh_keys and i == 1),
                          lua_dir=args.lua_dir, extra_keys=args.extra_keys)
        total += n
        if not n:
            failed.append(r["appid"])

    print("\n" + "=" * 46)
    print("一键更新完成：%d 个游戏，共 %d 个清单。目录: %s"
          % (len(need), total, outdir))
    if failed:
        print("[!] 这几个没成功，单独跑一次看详细日志：%s" % ", ".join(failed))
    print("重启 Steam 生效。")
    return 0


def run_lock(args, unlock=False):
    """--lock：把每个已装游戏固定到它**当前已装**的版本，Steam 不再追更新。
    --unlock：反过来，改回"跟随最新"。"""
    keys, tokens = get_key_db()
    done, skipped = 0, 0
    for appid in _scan_all_lua():
        info = _acf_info(appid)
        name = (info or {}).get("name") or appid
        if not info or not info.get("depots"):
            print("  %-9s %-28s 跳过（未安装，无版本可锁）" % (appid, name[:28]))
            skipped += 1
            continue
        entries = sorted(info["depots"].items(), key=lambda kv: int(kv[0]))
        path, changes, bak, existed = sync_lua(
            appid, entries, comment=(False if unlock else True),
            keys=keys, tokens=tokens, lua_dir=args.lua_dir)
        if changes:
            done += 1
            print("  %-9s %-28s %s %d 个 depot"
                  % (appid, name[:28], "解除锁定" if unlock else "已锁定", len(entries)))
        else:
            skipped += 1
            print("  %-9s %-28s 无变化" % (appid, name[:28]))
    print("\n完成：%d 个%s，%d 个跳过。重启 Steam 生效。"
          % (done, "解除锁定" if unlock else "锁定版本", skipped))
    return 0

def main():
    setup_stdout()
    ap = argparse.ArgumentParser(
        description="Steam 清单下载工具（ManifestHub2）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例:\n"
               "  python steam_manifest_cli.py\n"
               "  python steam_manifest_cli.py 1859910\n"
               "  python steam_manifest_cli.py https://store.steampowered.com/app/620/Portal_2/\n")
    ap.add_argument("targets", nargs="*", help="游戏 ID 或 Steam 链接（可多个；不填则进入交互模式）")
    ap.add_argument("--apikey", help="直接提供 API Key（会保存到状态文件）")
    ap.add_argument("--dir", default=None,
                    help="下载目录（仅本次生效），默认用 %s" % DEFAULT_DIR)
    ap.add_argument("--branch", default="public", help="分支，默认 public；all 表示全部分支")
    ap.add_argument("--force", action="store_true", help="已存在的清单也重新下载")
    ap.add_argument("--sleep", type=float, default=1.5,
                    help="每个清单之间的间隔秒数，默认 1.5（调小容易触发 429 限流）")
    ap.add_argument("--newkey", action="store_true", help="强制重新输入 API Key")
    ap.add_argument("--no-validate", action="store_true", help="跳过启动时的 Key 在线校验")
    ap.add_argument("--lua", action="store_true",
                    help="生成/更新 lua 插件（默认就开启，加此参数只为显式声明）")
    ap.add_argument("--no-lua", action="store_true",
                    help="只下清单，不生成 lua")
    ap.add_argument("--pin", action="store_true",
                    help="lua 里取消注释版本行 = 真正锁定到本次下载的版本（入库不需要）")
    ap.add_argument("--lua-comment", action="store_true",
                    help="lua 里把版本行写成注释（不固定版本，默认行为）")
    ap.add_argument("--lua-dir", default=None,
                    help="只写指定 lua 目录；默认写 OpenSteamTool 的 config/lua，"
                         "并在 stplug-in 已有副本时一并同步")
    ap.add_argument("--refresh-keys", action="store_true",
                    help="强制重新下载 ManifestHub 密钥库（默认 7 天缓存）")
    ap.add_argument("--steam-dir", default=None,
                    help="手动指定 Steam 安装目录（含 steam.exe 的文件夹）；会记住。"
                         "不填则自动探测")
    ap.add_argument("--key", action="append", default=[], metavar="DEPOTID=HEX",
                    help="手工指定解密密钥（可重复）。公开密钥库查不到时用，"
                         "例如 --key 686061=632bb9334c4d... 优先级最高")
    ap.add_argument("--update-all", action="store_true",
                    help="一键更新：扫描所有已入库游戏，把「游戏更新后清单过期」"
                         "的批量修好（只处理真需要的，最新的一律跳过）")
    ap.add_argument("--dry", action="store_true",
                    help="配合 --update-all 使用：只检查不下载，不消耗 API Key")
    ap.add_argument("--lock", action="store_true",
                    help="把已装游戏锁定在当前版本，Steam 不再自动更新"
                         "（根治「游戏一更新就失效」）")
    ap.add_argument("--unlock", action="store_true",
                    help="解除 --lock 的版本锁定，改回跟随最新")
    args = ap.parse_args()

    # 决定版本行的注释状态：--pin 优先，其次 --lua-comment，否则保持原状
    if args.pin:
        pin = True
    elif args.lua_comment:
        pin = False
    else:
        pin = None
    args.pin_state = pin
    # 生成 lua 默认开启（本工具的目标就是"贴链接即入库"）
    args.lua_on = not args.no_lua

    # 手工密钥：DEPOTID=HEX，校验格式
    extra_keys = {}
    for item in (args.key or []):
        if "=" not in item:
            print("[!] --key 格式应为 DEPOTID=HEX，已忽略：%s" % item)
            continue
        d, k = item.split("=", 1)
        d = d.strip()
        k = k.strip().strip('"').strip("'").lower()
        if not d.isdigit():
            print("[!] --key 的 depotid 必须是纯数字，已忽略：%s" % item)
            continue
        if not re.fullmatch(r'[0-9a-f]{64}', k):
            print("[!] --key 的密钥必须是 64 位十六进制，已忽略：%s" % item)
            continue
        extra_keys[d] = k
    if extra_keys:
        print("  [i] 已载入手工密钥 %d 条：%s"
              % (len(extra_keys), ", ".join(sorted(extra_keys))))
    args.extra_keys = extra_keys

    state = load_state()
    # 先确定 Steam 目录（命令行 > 记忆 > 自动探测），再据此算下载/lua 目录
    configure_paths(args.steam_dir or state.get("steam_dir"))
    if not ensure_steam_dir(state, args.steam_dir):
        return 1
    # 一次性 --dir 不改动记忆值；只有交互模式的 d 命令才会记住新目录
    outdir = args.dir or state.get("outdir") or DEFAULT_DIR

    # 一键更新：不需要 targets，先扫后修
    if args.update_all:
        return run_update_all(args, outdir)

    # 版本锁定 / 解锁
    if args.lock or args.unlock:
        return run_lock(args, unlock=bool(args.unlock))

    # 带了目标 -> 非交互批处理
    if args.targets:
        key, cont = ensure_key(state, args.apikey, args.newkey, args.no_validate)
        if not cont:
            return 1
        save_state(state)
        show_banner(state, key, "有效", outdir, args.lua_on)
        total = 0
        for t in args.targets:
            appid = extract_appid(t)
            if not appid:
                print("\n[!] 无法识别: %s" % t)
                continue
            print()
            total += process_appid(key, appid, outdir, args.branch,
                                   args.force, args.sleep,
                                   lua=args.lua_on,
                                   pin=args.pin_state,
                                   refresh_keys=args.refresh_keys,
                                   lua_dir=args.lua_dir,
                                   extra_keys=args.extra_keys)
        state["last_used_at"] = time.time()
        save_state(state)
        print("\n全部完成，共 %d 个清单。目录: %s" % (total, outdir))
        return 0

    return interactive(state, args)


if __name__ == "__main__":
    sys.exit(main())
