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
    搜索  https://flingtrainer.com/?s=<关键词>
    详情  https://flingtrainer.com/trainer/<slug>/
    下载  https://flingtrainer.com/downloads/<hash>,,  ->  302  ->  302  ->  xxx.zip

用法
----
    python trainer_manager.py search "manor lords"
    python trainer_manager.py detail <详情页URL>
    python trainer_manager.py get <详情页URL> --dir D:\trainers
"""

import os
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile

BASE = "https://flingtrainer.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
TIMEOUT = 25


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


def search(query, limit=10):
    """返回 [(标题, 详情页URL)]。"""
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
    _DETAIL_CACHE[page_url] = (now, info)
    return info


def _download(url, referer, dest, progress=None):
    """流式下载到 dest，返回写入的字节数。progress(done, total) 用于前端进度条。"""
    def go(use_proxy):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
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
    try:
        return go(True)
    except Exception:
        # 代理不可用时兜底直连一次；dest 会被重新以 wb 打开，不会残留半个文件
        return go(False)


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
