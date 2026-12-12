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
    return re.sub(r"[^0-9a-z]+", " ", (text or "").lower()).strip()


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
    hits.sort()
    return [(t, u) for _n, _l, t, u in hits[:limit]]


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
        return _search_site(query, limit)
    hits = _match(rows, query, limit)
    if hits:
        return hits
    if time.time() - at > INDEX_MISS_RETRY:
        _at, rows = _index(force=True)
        hits = _match(rows, query, limit)
    return hits


_DETAIL_CACHE = {}
DETAIL_TTL = 600  # 秒；同一详情页 10 分钟内不重复解析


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
        raise RuntimeError("详情页里没找到可下载的文件")
    name, url, kind = info["downloads"][pick] if len(info["downloads"]) > pick else info["downloads"][0]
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
