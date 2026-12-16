# -*- coding: utf-8 -*-
r"""把一个游戏的全部 DLC 补齐：清单 + 授权行 + 密钥，写进主游戏的 lua。

用法：
    python fill_dlc.py                # 处理 config/lua 下所有游戏
    python fill_dlc.py 1227890        # 只处理指定游戏（可多个）
    python fill_dlc.py --dry          # 只列出会补什么，不下载不写文件

做法：DLC 在 Steam 里是独立 appid，但授权要写在主游戏 lua 里（社区 lua 也是这么写的）：
    addappid(<dlc_appid>)
    addappid(<dlc_depot>, 1, "<64位密钥>")
    --addappid(<dlc_depot>, 1, "<gid>")
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import steam_manifest_cli as engine  # noqa: E402


def app_node(appid):
    """拉取 appinfo 原始节点。"""
    code, body = engine.http_get(engine.STEAMCMD_INFO.format(appid=appid), retries=2)
    if code != 200:
        raise RuntimeError("HTTP %s" % code)
    data = json.loads(body.decode("utf-8")).get("data") or {}
    return data.get(str(appid)) or {}


def dlc_ids(node):
    """从 extended.listofdlc 解析 DLC appid 列表。"""
    raw = ((node.get("extended") or {}).get("listofdlc")) or ""
    return [x.strip() for x in str(raw).split(",") if x.strip().isdigit()]


def dlc_depots(node):
    """DLC 的内容 depot（跳过国服 realm 和没有公开清单的）。"""
    out = []
    for k, v in (node.get("depots") or {}).items():
        if not k.isdigit() or not isinstance(v, dict):
            continue
        m = (v.get("manifests") or {}).get("public")
        if not m or not m.get("gid"):
            continue
        cfg = v.get("config") or {}
        if cfg.get("realm") == "steamchina":
            continue
        out.append((k, str(m["gid"]), int(m.get("size") or 0)))
    return out


def update_lua(path, game_appid, items):
    """把 DLC 行并进主 lua。返回新增行数。"""
    txt = open(path, encoding="utf-8").read()
    lines = txt.splitlines()

    new_app, new_key, new_gid = [], [], []
    for it in items:
        if ("addappid(%s)" % it["appid"]) not in txt:
            new_app.append("addappid(%s)" % it["appid"])
        for depot, key, gid in it["depots"]:
            if key and ('addappid(%s, 1, "%s")' % (depot, key)) not in txt:
                new_key.append('addappid(%s, 1, "%s")' % (depot, key))
            if gid and ('--addappid(%s, 1, "%s")' % (depot, gid)) not in txt:
                new_gid.append('--addappid(%s, 1, "%s")' % (depot, gid))

    if not (new_app or new_key or new_gid):
        return 0

    # 1) 授权行：紧跟游戏自己的 addappid(<game>) 之后
    if new_app:
        idx = next((i for i, l in enumerate(lines)
                    if l.strip() == "addappid(%s)" % game_appid), 0)
        for j, l in enumerate(new_app):
            lines.insert(idx + 1 + j, l)

    # 2) 密钥行：插到 -- Manifests 之前；gid 行插到该标记之后
    mi = next((i for i, l in enumerate(lines)
               if l.strip().startswith("--") and "manifests" in l.lower()), None)
    if mi is None:
        lines += [""] + new_key + new_gid
    else:
        for j, l in enumerate(new_key):
            lines.insert(mi + j, l)
        mi += len(new_key)
        for j, l in enumerate(new_gid):
            lines.insert(mi + 1 + j, l)

    open(path, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    return len(new_app) + len(new_key) + len(new_gid)


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    engine.configure_paths(engine.STEAM_DIR)

    if argv:
        appids = argv
    else:
        appids = [os.path.splitext(f)[0] for f in sorted(os.listdir(engine.LUA_DIR_OST))
                  if re.fullmatch(r"\d+\.lua", f)]

    state = engine.load_state()
    apikey = (state.get("apikey") or "").strip()
    keys, _tokens = engine.get_key_db()

    print("共 %d 个游戏待检查%s\n" % (len(appids), "（dry 模式）" if dry else ""))
    total_new, total_dlc, missed = 0, 0, []

    for aid in appids:
        lua = os.path.join(engine.LUA_DIR_OST, "%s.lua" % aid)
        if not os.path.exists(lua):
            print("  %-9s 无 lua，跳过" % aid)
            continue
        try:
            node = app_node(aid)
            name = ((node.get("common") or {}).get("name")) or "?"
            ids = dlc_ids(node)
        except Exception as e:
            print("  %-9s %-24s 查询失败：%s" % (aid, "?", e))
            continue

        if not ids:
            print("  %-9s %-24s 无 DLC" % (aid, name[:24]))
            continue

        items, notes = [], []
        for did in ids:
            try:
                dn = app_node(did)
            except Exception as e:
                notes.append("%s 查询失败" % did)
                continue
            dname = ((dn.get("common") or {}).get("name")) or did
            deps = dlc_depots(dn)
            if not deps:
                items.append({"appid": did, "depots": []})
                notes.append("%s(%s) 无内容" % (did, dname[:14]))
                continue
            pairs = []
            for depot, gid, size in deps:
                key = keys.get(depot, "")
                if not (isinstance(key, str) and len(key) == 64):
                    missed.append((did, dname, depot))
                    key = ""
                pairs.append((depot, key, gid))
            items.append({"appid": did, "depots": pairs})
            notes.append("%s(%s) %d depot %.2f GB"
                         % (did, dname[:14], len(pairs), sum(s for _, _, s in deps) / 1024 ** 3))

        # 下载缺失清单
        if not dry and apikey:
            for it in items:
                for depot, key, gid in it["depots"]:
                    st, size, _p = engine.dl_one(apikey, depot, gid, engine.DEFAULT_DIR)
                    if st.startswith("fail"):
                        notes.append("清单失败 %s: %s" % (depot, st))

        n = update_lua(lua, aid, items) if not dry else 0
        total_new += n
        total_dlc += len(ids)
        print("  %-9s %-24s DLC %d 个 | %s%s"
              % (aid, name[:24], len(ids), "；".join(notes[:3]) + ("…" if len(notes) > 3 else ""),
                 ("  +%d 行" % n) if n else ""))

    print("\n" + "=" * 52)
    print("DLC 总数 %d，写入 lua 新增 %d 行" % (total_dlc, total_new))
    if missed:
        print("[!] 以下 DLC depot 缺密钥（会提示内容加密）：")
        for did, dname, depot in missed:
            print("    DLC %s (%s)  depot %s" % (did, dname[:20], depot))
    if dry:
        print("（dry 模式：未下载、未写文件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
