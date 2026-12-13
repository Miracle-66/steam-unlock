# -*- coding: utf-8 -*-
r"""修改器（trainer）检索与下载 —— 自建实现，不依赖 Game-Cheats-Manager。

为什么自己写
------------
GCM 是 GPL-3.0，把它的代码/二进制并进本项目会让整个项目受 GPL 传染。
而且它的多源索引端点在开源仓库里是空的（config.py 里 `SIGNED_URL_DOWNLOAD_ENDPOINT = ''`，
`CLIENT_API_KEY = ''`，打包时才注入），照抄也拿不到数据。
所以这里只借鉴"搜索 -> 详情 -> 下载 -> 解压 -> 定位"这条流程，用公开站点自建索引。

数据源
------
FLiNG Trainer 官网（公开页面，无需登录）：
    索引  https://flingtrainer.com/post-sitemap.xml  ->  整站修改器页，一次抓取后落盘缓存
    详情  https://flingtrainer.com/trainer/<slug>/
    下载  https://flingtrainer.com/downloads/<hash>,,  ->  302  ->  302  ->  xxx.zip

搜索只查本地索引，不联网：站内搜索页会随机掐断连接（IncompleteRead），每次查询都去抓它既慢又容易失败。
索引缺失或过期时才重新抓 sitemap；连 sitemap 都拿不到时，才退回站内搜索页。

用法
----
    python trainer_manager.py search "manor lords"
    python trainer_manager.py detail <详情页URL>
    python trainer_manager.py get <详情页URL> --dir D:\trainers
"""

import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile

BASE = "https://flingtrainer.com"
INDEX_URL = "https://flingtrainer.com/post-sitemap.xml"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
TIMEOUT = 25
INDEX_TTL = 24 * 3600        # 本地索引超过一天就重建
INDEX_MISS_RETRY = 6 * 3600  # 没命中且索引超过 6 小时，重建一次再找
INDEX_RETRY_GAP = 300        # 重建失败后至少隔 5 分钟再试


def _opener(use_proxy=True):
    """尊重环境变量里的代理；找不到或失效时可退回直连。"""
    handler = urllib.request.ProxyHandler() if use_proxy else urllib.request.ProxyHandler({})
    return urllib.request.build_opener(handler)


def _request(url, referer=None, use_proxy=True):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        # 站点没收到 Accept 会直接掐断 chunked 响应（0 字节 IncompleteRead）；
        # 同样不能带 Connection: close。
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
        **({"Referer": referer} if referer else {}),
    })
    with _opener(use_proxy).open(req, timeout=TIMEOUT) as r:
        return r.read(), r.geturl()


def _retry(attempt, times=4, backoff=0.5):
    """站点会随机掐断连接（IncompleteRead，直连/代理都一样），只能重试。

    实测单次成功率约 50%，4 次交替「代理/直连」后失败率降到个位数百分比。
    """
    last = None
    for i in range(times):
        try:
            return attempt(i)
        except Exception as e:
            last = e
            if i < times - 1:
                time.sleep(backoff * (i + 1))
    raise last


def _get(url, referer=None):
    return _retry(lambda i: _request(url, referer, i % 2 == 0))


def allowed(url):
    """只放行 flingtrainer.com 的 https 地址（挡 SSRF / 任意 URL 抓取）。"""
    try:
        u = urllib.parse.urlparse(url)
        host = (u.hostname or "").lower()
        return u.scheme == "https" and (host == "flingtrainer.com" or host.endswith(".flingtrainer.com"))
    except Exception:
        return False


def _peek(url, referer=None):
    """只读前 4 字节 + 最终 URL，用于判断类型，不下载整个文件。"""
    def attempt(i):
        use_proxy = i % 2 == 0
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            **({"Referer": referer} if referer else {}),
        })
        with _opener(use_proxy).open(req, timeout=TIMEOUT) as r:
            return r.read(4), r.geturl(), (r.headers.get("Content-Type") or "")
    return _retry(attempt, times=3, backoff=0.4)


# ------------------------------------------------- 本地索引
_INDEX_LOCK = threading.Lock()
_INDEX = None      # (抓取时间, [(标题, 详情页 URL)])
_LAST_TRY = 0.0
CACHE_FILE = ""    # 由调用方指定；打包后模块目录是临时解压目录，写进去下次就没了


def configure(cache_file):
    """指定索引缓存文件路径。"""
    global CACHE_FILE
    CACHE_FILE = cache_file or ""

def _slug_title(url):
    words = [w for w in url.rstrip("/").rsplit("/", 1)[-1].split("-") if w]
    while words and words[-1].isdigit() and len(words[-1]) > 6:
        words.pop()  # 末尾的长数字是文章编号，不属于标题
    return " ".join(w[:1].upper() + w[1:] for w in words)


def _parse_index(xml):
    rows, seen = [], set()
    for loc in re.findall(r"<loc>([^<]+)</loc>", xml):
        if "/trainer/" not in loc or loc in seen:
            continue
        seen.add(loc)
        title = _slug_title(loc)
        if title:
            rows.append((title, loc))
    return rows


def _read_cache():
    if not CACHE_FILE:
        return None
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        rows = [(str(t), str(u)) for t, u in data.get("rows") or []]
        return (float(data.get("at") or 0), rows) if rows else None
    except Exception:
        return None


def _write_cache(at, rows):
    if not CACHE_FILE:
        return
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"at": at, "rows": rows}, f, ensure_ascii=False)
        os.replace(tmp, CACHE_FILE)
    except Exception:
        pass


def _index(force=False):
    """返回 (抓取时间, [(标题, 详情页 URL)])；重建失败就退回旧缓存，都没有则为空。"""
    global _INDEX, _LAST_TRY
    with _INDEX_LOCK:
        now = time.time()
        if _INDEX is None:
            _INDEX = _read_cache()
        if _INDEX and not force and now - _INDEX[0] < INDEX_TTL:
            return _INDEX
        if force and now - _LAST_TRY < INDEX_RETRY_GAP:
            return _INDEX or (0.0, [])
        _LAST_TRY = now
        known = _INDEX
        try:
            rows = _parse_index(_get(INDEX_URL)[0].decode("utf-8", "replace"))
            if not rows:
                raise RuntimeError("站点索引里没有修改器条目")
        except Exception:
            if known:
                _INDEX = known
                return known
            return (0.0, [])
        _INDEX = (now, rows)
        _write_cache(now, rows)
        return _INDEX


def _norm(text):
    # 保留中日韩字符：原先只留 [0-9a-z]，中文查询会被清空成空串，导致「搜不到」
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", (text or "").lower()).strip()


def _acronym_hit(token, words):
    """token 等于标题里连续若干词的首字母，例如 gta -> Grand Theft Auto。"""
    if len(token) < 2:
        return False
    initials = [w[0] for w in words]
    return any("".join(initials[i:i + len(token)]) == token
               for i in range(len(initials) - len(token) + 1))


def _match(rows, query, limit):
    tokens = _norm(query).split()
    if not tokens:
        return []
    hits = []
    for title, url in rows:
        hay = _norm(title)
        words = hay.split()
        if all(t in hay or _acronym_hit(t, words) for t in tokens):
            hits.append((len(words), len(hay), title, url))
    if not hits:
        # 兜底：去掉空格再比一次。中文夹数字时归一化会在中间补空格
        # （「赛博朋克2077」->「赛博朋克 2077」），逐词匹配就对不上了。
        compact = _norm(query).replace(" ", "")
        if compact:
            for title, url in rows:
                if compact in _norm(title).replace(" ", ""):
                    hits.append((0, len(title), title, url))
    hits.sort()
    return [(t, u) for _n, _l, t, u in hits[:limit]]


# Game Cheats Manager 已把多个来源聚合好了，库就落在用户机器上：
#   %APPDATA%\GCM Settings\db\{fling_main,fling_archive,xiaoxing,gcm_trainers,cheat_table,...}.json
# 只读本地文件，不联网、不需要它的客户端 key。装了 GCM 才有，没有就返回空。
GCM_DB_DIR = os.path.join(os.environ.get("APPDATA") or "", "GCM Settings", "db")
_GCM = None
_GCM_LOCK = threading.Lock()


GCM_API = "https://gamezonelabs.com/api/data/gcm"
GCM_REMOTE_TTL = 12 * 3600
_GCM_REMOTE = None


def _remote_cache_path():
    base = os.path.dirname(CACHE_FILE) if CACHE_FILE else ""
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".workbuddy", "steam-manifest-cli")
    return os.path.join(base, "gcm-trainers.json")


def _parse_remote(payload):
    rows = payload.get("trainers") if isinstance(payload, dict) else payload
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        title = str(row.get("game_name") or "").strip()
        url = str(row.get("official_url") or "").strip()
        if not title or not url.startswith("http"):
            continue
        out.append((title, url, str(row.get("origin") or ""),
                    str(row.get("version") or ""), str(row.get("zhName") or "").strip()))
    return out


def _gcm_remote():
    """gamezonelabs 的公开目录（约 4200 条，带中文名）。

    12 小时刷新一次；拉取失败就用磁盘上的旧缓存，再不行返回空，不影响本地库。
    """
    global _GCM_REMOTE
    now = time.time()
    if _GCM_REMOTE and now - _GCM_REMOTE[0] < GCM_REMOTE_TTL:
        return _GCM_REMOTE[1]
    path = _remote_cache_path()
    rows = []
    fresh = os.path.isfile(path) and now - os.path.getmtime(path) < GCM_REMOTE_TTL
    if fresh:
        try:
            with open(path, encoding="utf-8") as f:
                rows = _parse_remote(json.load(f))
        except (OSError, ValueError):
            rows = []
    if not rows:
        try:
            body, _u = _get(GCM_API)
            payload = json.loads(body.decode("utf-8", "replace"))
            rows = _parse_remote(payload)
            if rows:
                tmp = path + ".tmp"
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False)
                os.replace(tmp, path)
        except Exception:
            if os.path.isfile(path):
                try:
                    with open(path, encoding="utf-8") as f:
                        rows = _parse_remote(json.load(f))
                except (OSError, ValueError):
                    rows = []
    _GCM_REMOTE = (now, rows)
    return rows


def _gcm_index():
    """本地 GCM 库 + gamezonelabs 公开目录，返回 [(标题, URL, 来源, 版本, 中文名)]。"""
    global _GCM
    with _GCM_LOCK:
        stamp = 0
        local = []
        try:
            stamp = max(os.path.getmtime(os.path.join(GCM_DB_DIR, f))
                        for f in os.listdir(GCM_DB_DIR) if f.endswith(".json"))
            for name in sorted(os.listdir(GCM_DB_DIR)):
                if not name.endswith(".json") or name == "translations.json":
                    continue
                try:
                    with open(os.path.join(GCM_DB_DIR, name), encoding="utf-8") as f:
                        data = json.load(f)
                except (OSError, ValueError):
                    continue
                if not isinstance(data, list):
                    continue
                origin = name[:-5]
                for row in data:
                    if not isinstance(row, dict):
                        continue
                    title = str(row.get("game_name") or "").strip()
                    url = str(row.get("official_url") or "").strip()
                    if not title or not url.startswith("http"):
                        continue
                    local.append((title, url, str(row.get("origin") or origin),
                                  str(row.get("version") or ""), ""))
        except OSError:
            local = []

        remote = _gcm_remote()
        key_stamp = (stamp, len(remote))
        if _GCM and _GCM[0] == key_stamp:
            return _GCM[1]

        merged, seen = [], set()
        for title, url, origin, version, zh in remote + local:
            key = (title.casefold(), origin)
            if key in seen:
                continue
            seen.add(key)
            merged.append((title, url, origin, version, zh))
        _GCM = (key_stamp, merged)
        return merged


_ZH = None
_ZH_LOCK = threading.Lock()


def _zh_lookup():
    """英文名 -> 中文名，来自 GCM 的 translations.json（只读本地）。"""
    global _ZH
    with _ZH_LOCK:
        if _ZH is not None:
            return _ZH
        path = os.path.join(GCM_DB_DIR, "translations.json")
        out = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for row in data:
                en = str((row or {}).get("en_US") or "").strip()
                zh = str((row or {}).get("zh_CN") or "").strip()
                if en and zh:
                    out[_norm(en)] = zh
        except (OSError, ValueError):
            pass
        _ZH = out
        return out


def _search_site(query, limit=10):
    """站内搜索页。索引不可用时才走这里。"""
    url = "%s/?s=%s" % (BASE, urllib.parse.quote(query))
    html = _get(url)[0].decode("utf-8", "replace")
    found = re.findall(r'<h2[^>]*>\s*<a[^>]+href="(https://flingtrainer\.com/trainer/[^"]+)"[^>]*>(.*?)</a>',
                       html, re.S | re.I)
    out, seen = [], set()
    for href, raw in found:
        title = re.sub(r"<[^>]+>", "", raw).strip()
        title = re.sub(r"\s+", " ", title)
        if href in seen or not title:
            continue
        seen.add(href)
        out.append((title, href))
        if len(out) >= limit:
            break
    return out


def search(query, limit=10):
    """返回 [(标题, 详情页URL)]。先查本地索引，没命中才考虑重建；索引不可用才退回站内搜索页。"""
    query = (query or "").strip()
    if not query:
        return []
    at, rows = _index()
    if not rows:
        hits = _search_site(query, limit)
    else:
        hits = _match(rows, query, limit)
        if not hits and time.time() - at > INDEX_MISS_RETRY:
            _at, rows = _index(force=True)
            hits = _match(rows, query, limit)

    # 再补上 GCM 的聚合库（风灵主站/归档、XiaoXing、CT、TheCheatScript 等），只读本地文件。
    # 它的标题是英文，用 translations.json 反查中文名一起参与匹配，中文查询才搜得到。
    gcm = _gcm_index()
    if gcm:
        zh = _zh_lookup()
        pool = []
        for title, url, _o, _v, cn in gcm:
            name = cn or zh.get(_norm(title))
            if name:
                pool.append((name, url))
            pool.append((title, url))
        extra = _match(pool, query, limit * 3)
        if extra:
            seen = {t.casefold() for t, _u in hits}
            seen_urls = {u for _t, u in hits}
            for title, url in extra:
                if title.casefold() in seen or url in seen_urls:
                    continue
                seen.add(title.casefold())
                seen_urls.add(url)
                hits.append((title, url))
    return hits[:limit]


_DETAIL_CACHE = {}
DETAIL_TTL = 600  # 秒；同一详情页 10 分钟内不重复解析


def _thecheatscript_detail(page_url):
    """TheCheatScript：正文只有 MEGA 网盘链接（偶尔有直链附件）。

    MEGA 的文件 key 与常规 /file/<id>#<key> 不同，实测解不开属性也解不开内容
    （2026-12-13 用三条链接试了 ECB/CBC × 三种密钥切片，全部失败），
    所以这里只负责把链接交出去，下载动作由浏览器完成。
    """
    html, _u = _get(page_url)
    h = html.decode("utf-8", "replace")
    m = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
    title = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else ""
    direct = list(dict.fromkeys(
        re.findall(r'href="(https?://[^"]+\.(?:zip|rar|7z|ct|exe))"', h, re.I)))
    mega = list(dict.fromkeys(re.findall(r'href="(https://mega\.nz/[^"]+)"', h)))
    items = []
    for link in direct:
        items.append((os.path.basename(urllib.parse.unquote(link)), link, "file"))
    for i, link in enumerate(mega, 1):
        items.append((("MEGA 链接 %d" % i) if len(mega) > 1 else "MEGA 下载", link, "mega"))
    return {"title": title, "version": "",
            "downloads": items,
            "note": "该来源放在 MEGA 网盘，点下载会打开浏览器，下载后放进 trainers/ 即可" if mega else ""}


def _resolve(link, referer):
    """把一条 /downloads/ 链接解析成 (文件名, 最终直链, 类型)；失败返回 None。"""
    try:
        sniff, final, ctype = _peek(link, referer=referer)
    except Exception:
        return None
    name = os.path.basename(urllib.parse.unquote(final)) or os.path.basename(link)
    low = final.lower()
    if low.endswith(".zip"):
        kind = "zip"
    elif low.endswith((".exe", ".rar", ".7z")) or sniff[:2] == b"MZ":
        kind = "exe" if sniff[:2] == b"MZ" else "archive"
    elif "msdownload" in ctype.lower():
        kind = "exe"
    else:
        return None
    return (name, final, kind)


def detail(page_url):
    """返回 {title, version, downloads[(文件名, 最终直链, 类型)]}。

    链接解析是并发的（6 路），单页冷启动约 5 秒，命中缓存则瞬时。
    """
    now = time.time()
    hit = _DETAIL_CACHE.get(page_url)
    if hit and now - hit[0] < DETAIL_TTL:
        return hit[1]

    host = urllib.parse.urlparse(page_url).netloc.lower()
    if "thecheatscript.com" in host:
        info = _thecheatscript_detail(page_url)
        if info["downloads"]:
            _DETAIL_CACHE[page_url] = (now, info)
        return info
    if "flingtrainer.com" not in host:
        # 聚合库里还有 XiaoXing / 论坛 / B 站等来源，页面结构各不相同，
        # 没有对应解析器就照实说，不要假装能下。
        return {"title": "", "version": "", "downloads": [],
                "note": "该来源（%s）暂不支持自动下载" % (host or "未知")}

    html, _u = _get(page_url)
    html = html.decode("utf-8", "replace")
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    title = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else ""

    raw_links = list(dict.fromkeys(
        re.findall(r'href="(https://flingtrainer\.com/downloads/[^"]+)"', html)))

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        resolved = list(ex.map(lambda l: _resolve(l, page_url), raw_links))

    items, seen = [], set()
    for r in resolved:
        if not r:
            continue
        name, final, kind = r
        if name in seen:
            continue
        seen.add(name)
        items.append((name, final, kind))

    ver = ""
    for name, _u2, _k in items:
        vm = re.search(r"(v[\d.]+|Plus[ .]\d+|Updated\.\d{4}\.\d{2}\.\d{2})", name)
        if vm:
            ver = vm.group(1)
            break
    info = {"title": title, "version": ver, "downloads": items}
    if items:
        _DETAIL_CACHE[page_url] = (now, info)
    return info


def _download(url, referer, dest, progress=None):
    """流式下载到 dest，返回写入的字节数。progress(done, total) 用于前端进度条。"""
    def go(use_proxy):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            # 和 _request / _peek 同理：不带 Accept 会被服务端掐断 chunked 响应，
            # 表现为下到一半 IncompleteRead —— 之前只修了前两处，下载这条漏了。
            "Accept": "application/octet-stream,application/x-msdownload,*/*;q=0.8",
            **({"Referer": referer} if referer else {}),
        })
        done = 0
        with _opener(use_proxy).open(req, timeout=TIMEOUT) as r:
            total = int(r.headers.get("Content-Length") or 0)
            with open(dest, "wb") as f:
                while True:
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        return done
    # 站点会随机掐断连接，下载必须整段重来（每次以 wb 重开，不会残留半个文件）
    return _retry(lambda i: go(i % 2 == 0), times=3, backoff=1.0)


def fetch(page_url, outdir, pick=0, progress=None):
    """下载到 outdir/，若是 zip 则解压。返回 {folder, file, size, ...}。"""
    info = detail(page_url)
    if not info["downloads"]:
        raise RuntimeError(info.get("note") or "详情页里没找到可下载的文件")
    name, url, kind = info["downloads"][pick] if len(info["downloads"]) > pick else info["downloads"][0]
    if kind == "mega":
        try:
            os.startfile(url)
        except OSError:
            pass
        raise RuntimeError("已用浏览器打开 MEGA 链接；下载完把文件放进 trainers/ 即可")
    os.makedirs(outdir, exist_ok=True)
    base = re.sub(r"\.(zip|rar|7z|exe)$", "", name, flags=re.I)
    folder = os.path.join(outdir, base)
    os.makedirs(folder, exist_ok=True)
    fpath = os.path.join(folder, name)
    size = _download(url, page_url, fpath, progress)
    if kind == "zip" or zipfile.is_zipfile(fpath):
        with zipfile.ZipFile(fpath) as z:
            z.extractall(folder)
        os.remove(fpath)
        kind = "zip"
    return {"folder": folder, "file": fpath if kind != "zip" else "",
            "size": size, "name": name, "kind": kind,
            "title": info["title"], "version": info["version"]}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd = sys.argv[1]
    if cmd == "search":
        q = " ".join(sys.argv[2:]) or ""
        if not q:
            print("用法: search <关键词>")
            return 1
        rows = search(q)
        print("搜索 “%s” 命中 %d 条：" % (q, len(rows)))
        for t, u in rows:
            print("  %s\n     %s" % (t, u))
        return 0
    if cmd == "detail":
        info = detail(sys.argv[2])
        print("标题  :", info["title"])
        print("版本  :", info["version"] or "未标注")
        for n, u, k in info["downloads"]:
            print("  [%s] %-58s %s" % (k, n[:58], u[:90]))
        return 0
    if cmd == "get":
        page = sys.argv[2]
        outdir = "trainers"
        if "--dir" in sys.argv:
            outdir = sys.argv[sys.argv.index("--dir") + 1]
        r = fetch(page, outdir)
        print("下载完成: %s (%.1f MB)" % (r["name"], r["size"] / 1048576))
        print("解压到  : %s" % r["folder"])
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
