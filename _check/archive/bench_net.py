# -*- coding: utf-8 -*-
"""实测：网络这 1~2.7 秒花在哪。urllib 每次新建连接 vs 复用连接 vs 并发。"""
import concurrent.futures as cf
import os
import ssl
import sys
import time
import urllib.request

sys.path.insert(0, r"C:\Project\steam_unlock")
sys.stdout.reconfigure(encoding="utf-8")

import httpx
import requests

import steam_manifest_cli as engine

UA = engine.UA
URLS = [engine.STEAMCMD_INFO.format(appid=a) for a in ("440", "570", "730", "240")]
N = 4


def bench(label, fn):
    t0 = time.perf_counter()
    fn()
    dt = time.perf_counter() - t0
    print("%-46s %8.0f ms  (%.0f ms/请求)"
          % (label, dt * 1000, dt * 1000 / N))
    return dt


def urllib_serial():
    for u in URLS:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()


def requests_session():
    s = requests.Session()
    s.headers["User-Agent"] = UA
    for u in URLS:
        s.get(u, timeout=30).content
    s.close()


def httpx_client():
    with httpx.Client(headers={"User-Agent": UA}, timeout=30) as c:
        for u in URLS:
            c.get(u).content


def httpx_parallel():
    with httpx.Client(headers={"User-Agent": UA}, timeout=30,
                      limits=httpx.Limits(max_connections=8)) as c:
        with cf.ThreadPoolExecutor(8) as ex:
            list(ex.map(lambda u: c.get(u).content, URLS))


def tls_handshake_only():
    """只测握手：连上、发 HTTP 头、立刻关掉，不等响应体。"""
    host = "api.steamcmd.net"
    ctx = ssl.create_default_context()
    t0 = time.perf_counter()
    with socket.create_connection((host, 443), timeout=30) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as ss:
            ss.sendall(b"HEAD / HTTP/1.1\r\nHost: %s\r\n\r\n" % host.encode())
            ss.recv(64)
    return time.perf_counter() - t0


import socket  # noqa: E402

print("目标: api.steamcmd.net  (%d 个不同 appid 的 info 接口)\n" % N)
bench("urllib 串行（现状：每次新建 TCP+TLS）", urllib_serial)
bench("requests.Session 串行（连接复用）", requests_session)
bench("httpx.Client 串行（连接复用）", httpx_client)
bench("httpx.Client 8 线程并发", httpx_parallel)
print()
for i in range(3):
    print("纯 TCP+TLS 握手 + 首字节: %.0f ms" % (tls_handshake_only() * 1000))
