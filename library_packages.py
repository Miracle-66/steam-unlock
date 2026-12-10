"""本地游戏配置：Lua / ZIP 预检、导入、备份撤销与导出。只处理数据，不运行 Lua。"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import threading
import time
import uuid
import zipfile

MAX_PACKAGE = 8 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_FILES = 1000
LOCK = threading.RLock()
PLANS = {}
REF = re.compile(r'^(?P<indent>[ \t]*)(?P<comment>--[ \t]*)?(?P<body>(?:setManifestid\(\s*\d+\s*,\s*"\d{10,30}"\s*\)|addappid\(\s*\d+\s*,\s*\d+\s*,\s*"\d{10,30}"\s*\)))(?P<tail>[ \t]*;?[ \t]*(?:--[^\r\n]*)?)$', re.M)
REF_ID = re.compile(r'(?:setManifestid|addappid)\(\s*(\d+)\s*,\s*(?:\d+\s*,\s*)?"(\d{10,30})"')
DATA_LINE = re.compile(r'(?:addappid\(\s*\d+\s*(?:,\s*\d+\s*(?:,\s*"(?:[a-fA-F0-9]{64}|\d{10,30})"\s*)?)?\)|setManifestid\(\s*\d+\s*,\s*"\d{10,30}"\s*\)|addtoken\(\s*\d+\s*,\s*"?\d+"?\s*\))\s*;?\s*(?:--.*)?')


def parsing_text(text):
    text = re.sub(r'--\[\[[\s\S]*?\]\]', '', text.replace('\r\n', '\n'))
    text = re.sub(r'\b(addappid|setManifestid|addtoken)[ \t]+\(', r'\1(', text)
    return re.sub(r"'([a-fA-F0-9]+)'", r'"\1"', text)


def refs(text):
    text = parsing_text(text)
    return {m.group(1): m.group(2) for m in REF_ID.finditer("\n".join(m.group('body') for m in REF.finditer(text)))}


def mode(text):
    text = parsing_text(text)
    lines = list(REF.finditer(text))
    if not lines:
        return "unavailable"
    active = sum(not m.group('comment') for m in lines)
    return "auto" if not active else "fixed" if active == len(lines) else "mixed"


def lua_paths(appid, directories):
    if not re.fullmatch(r'\d{1,12}', str(appid)):
        raise ValueError("App ID 格式无效")
    return [Path(d) / (str(appid) + '.lua') for d in directories if (Path(d) / (str(appid) + '.lua')).is_file()]


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def current(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("目标文件是符号链接，无法替换")
    return path.read_bytes() if path.exists() else None


def atomic_write(path, data):
    path = Path(path)
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.su-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_files(files, backup_root):
    """持久备份包括新文件；失败时还原全部已写入项。"""
    files = [(Path(p), data) for p, data in files]
    stamp = time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8]
    backup = Path(backup_root) / stamp
    originals, written, index = {}, [], []
    with LOCK:
        for n, (path, data) in enumerate(files):
            originals[path] = current(path)
            index.append({"path": str(path), "old": '%04d.bin' % n if originals[path] is not None else None, "after": digest(data)})
        backup.mkdir(parents=True, exist_ok=False)
        for entry, (path, _) in zip(index, files):
            if entry["old"]:
                (backup / entry["old"]).write_bytes(originals[path])
        (backup / 'index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding='utf-8')
        try:
            for path, data in files:
                atomic_write(path, data)
                written.append(path)
        except Exception:
            for path in reversed(written):
                atomic_write(path, originals[path])
            raise
    return str(backup)


def undo_package(backup_id, directories, cache, backup_root):
    if not isinstance(backup_id, str) or not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{8}', backup_id):
        raise ValueError("备份标识无效")
    folder = Path(backup_root) / backup_id
    with LOCK:
        if (folder / 'undone').exists() or not (folder / 'index.json').is_file():
            raise ValueError("备份不存在或已经撤销")
        index = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
        roots = {Path(p).resolve() for p in directories}
        files = []
        for entry in index:
            path = Path(entry['path'])
            is_lua = path.parent.resolve() in roots and re.fullmatch(r'\d{1,12}\.lua', path.name)
            is_manifest = path.parent.resolve() == Path(cache).resolve() and re.fullmatch(r'\d{1,12}_\d{10,30}\.manifest', path.name)
            if not (is_lua or is_manifest):
                raise ValueError("Steam 目录已改变，无法撤销这份备份")
            if digest(current(path)) != entry['after']:
                raise ValueError("导入后文件发生变化；为保留后续修改，本次不能直接撤销")
            previous = entry['old']
            if previous and not re.fullmatch(r'\d{4}\.bin', previous):
                raise ValueError("备份索引无效")
            files.append((path, (folder / previous).read_bytes() if previous else None))
        write_files(files, backup_root)
        (folder / 'undone').write_text('ok', encoding='utf-8')
    return {"ok": True, "message": "已撤销导入，恢复原有配置；重启 Steam 后查看"}


def export_package(appids, directories, cache, names=None):
    if not isinstance(appids, list) or not 1 <= len(appids) <= 100:
        raise ValueError("请选择 1–100 个游戏")
    files, missing, games, total = {}, [], [], 0
    for appid in dict.fromkeys(map(str, appids)):
        paths = lua_paths(appid, directories)
        if not paths:
            raise ValueError("没有找到 App ID %s 的配置" % appid)
        # 包保留一份配置，导入时同步到已配置的两个目录。
        data = paths[0].read_bytes()
        files['games/%s.lua' % appid] = data
        text = data.decode('utf-8-sig')
        games.append({"appid": appid, "name": (names or {}).get(appid, ''), "mode": mode(text)})
        for depot, gid in refs(text).items():
            name = '%s_%s.manifest' % (depot, gid)
            path = Path(cache) / name
            if path.is_file():
                files['manifests/' + name] = path.read_bytes()
            else:
                missing.append(name)
    total = sum(len(data) for data in files.values())
    if total > MAX_EXPANDED:
        raise ValueError("所选配置包超过 16 MB，请减少游戏数量")
    files['package.json'] = json.dumps({"format": "steam-unlock-package", "version": 1, "games": games, "missing": sorted(set(missing))}, ensure_ascii=False, indent=2).encode('utf-8')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
    if out.tell() > MAX_PACKAGE:
        raise ValueError("压缩包超过 8 MB，请减少游戏数量")
    return {"filename": 'steam-unlock-%s.zip' % time.strftime('%Y%m%d-%H%M%S'), "data": base64.b64encode(out.getvalue()).decode('ascii'), "games": games, "files": len(files), "missing": sorted(set(missing))}


def identify_lua(data, filename):
    if len(data) > 1024 * 1024:
        raise ValueError("Lua 配置不能超过 1 MB")
    try:
        text = data.decode('utf-8-sig')
    except UnicodeError as error:
        raise ValueError("Lua 配置需要 UTF-8 编码，请另存为 UTF-8 后重试") from error
    parsed = parsing_text(text)
    for line in parsed.splitlines():
        line = line.strip()
        if line and not line.startswith('--') and not DATA_LINE.fullmatch(line):
            raise ValueError("Lua 包含不支持的语句：%s；支持 addappid、setManifestid 和 addtoken 配置" % filename)
    candidates = re.findall(r'^[ \t]*addappid\(\s*(\d{1,12})(?:\s*,|\s*\))', parsed, re.M)
    if not candidates:
        raise ValueError("Lua 中找不到主游戏 addappid(App ID)：%s" % filename)
    appid = candidates[0]
    named = re.fullmatch(r'(\d{1,12})\.lua', filename, re.I)
    if named and named.group(1) != appid:
        raise ValueError("Lua 文件名与主 App ID 不一致：%s" % filename)
    return appid, text


def preview_package(encoded, directories, cache, filename="", target="", fallback_lua=None):
    if not directories:
        raise ValueError("请先在设置中指定 Steam 目录")
    if not isinstance(encoded, str) or len(encoded) > MAX_PACKAGE * 4 // 3 + 8:
        raise ValueError("文件不能超过 8 MB")
    if target and not re.fullmatch(r'\d{1,12}', str(target)):
        raise ValueError("目标 App ID 格式无效")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception as error:
        raise ValueError("文件内容无效，请重新选择") from error
    if len(raw) > MAX_PACKAGE:
        raise ValueError("文件不能超过 8 MB")
    files, games, references, expanded, ignored = {}, [], set(), 0, 0
    entries = []
    if raw.startswith(b'PK'):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                items = archive.infolist()
                if len(items) > MAX_FILES:
                    raise ValueError("包内文件过多")
                for item in items:
                    path = PurePosixPath(item.filename.replace('\\', '/'))
                    if path.is_absolute() or '..' in path.parts or any(':' in p for p in path.parts) or (item.external_attr >> 16) & 0o170000 == 0o120000:
                        raise ValueError("包内包含无效路径或符号链接")
                    if item.is_dir():
                        continue
                    expanded += item.file_size
                    if expanded > MAX_EXPANDED:
                        raise ValueError("解压后的配置包不能超过 16 MB")
                    if path.suffix.lower() == '.lua' or re.fullmatch(r'\d{1,12}_\d{10,30}\.manifest', path.name, re.I):
                        entries.append((path.name, archive.read(item)))
                    else:
                        ignored += 1
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as error:
            raise ValueError("ZIP 无法读取或已加密，请使用普通 ZIP 或直接选择 Lua") from error
    else:
        if not str(filename).lower().endswith('.lua'):
            raise ValueError("请选择 Lua 文件或 ZIP 压缩包")
        entries = [(PurePosixPath(filename.replace('\\', '/')).name, raw)]
        expanded = len(raw)
    if fallback_lua and not any(name.lower().endswith('.lua') for name, _ in entries):
        entries.append(fallback_lua)
    for name, data in entries:
        if name.lower().endswith('.lua'):
            appid, text = identify_lua(data, name)
            if target and str(target) != appid:
                raise ValueError("文件属于 App ID %s，当前选择的是 %s；没有替换任何文件" % (appid, target))
            canonical = appid + '.lua'
            if canonical in files:
                if files[canonical] == data:
                    ignored += 1
                    continue
                raise ValueError("包内有两份不同的 App ID %s 配置，请保留需要的一份" % appid)
            found = refs(text)
            needed = {'%s_%s.manifest' % pair for pair in found.items()}
            references.update(needed)
            paths = lua_paths(appid, directories)
            old = paths[0].read_text(encoding='utf-8-sig', errors='replace') if paths else ''
            before = refs(old)
            games.append({"appid": appid, "mode": mode(text), "depots": len(found), "conflict": bool(paths),
                          "changed": any(current(p) != data for p in paths) if paths else True,
                          "changed_refs": sum(before.get(d) != gid for d, gid in found.items()),
                          "removed_refs": sum(d not in found for d in before),
                          "source_file": name, "needed": sorted(needed)})
            files[canonical] = data
        else:
            canonical = name.lower()
            if not data:
                raise ValueError("清单文件为空：%s" % name)
            if canonical in files and files[canonical] != data:
                raise ValueError("包内有两份不同的清单：%s" % name)
            files[canonical] = data
    if not games:
        raise ValueError("没有找到游戏 Lua；支持独立 Lua 或包含 Lua 的 ZIP")
    extra = [n for n in files if n.endswith('.manifest') and n not in references]
    for name in extra:
        del files[name]
    ignored += len(extra)
    missing = sorted(n for n in references if n not in files and not (Path(cache) / n).is_file())
    snapshot = {}
    for game in games:
        game['missing'] = sum(n in missing for n in game['needed'])
        game['included'] = sum(n in files for n in game['needed'])
        game['cached'] = sum(n not in files and (Path(cache) / n).is_file() for n in game['needed'])
        for directory in directories:
            p = Path(directory) / (game['appid'] + '.lua')
            snapshot[str(p)] = digest(current(p))
    for name in references & files.keys():
        p = Path(cache) / name
        snapshot[str(p)] = digest(current(p))
    token = uuid.uuid4().hex
    with LOCK:
        for key in list(PLANS):
            if time.time() - PLANS[key]['at'] > 900:
                del PLANS[key]
        if len(PLANS) >= 3:
            del PLANS[min(PLANS, key=lambda key: PLANS[key]['at'])]
        PLANS[token] = {"at": time.time(), "files": files, "games": games, "snapshot": snapshot,
                        "roots": tuple(map(str, directories)) + (str(cache),)}
    return {"token": token, "games": games, "files": len(files), "bytes": expanded,
            "conflicts": sum(g['conflict'] for g in games), "missing": missing, "ignored": ignored}


def apply_package(token, replace, directories, cache, backup_root):
    if not isinstance(token, str) or not re.fullmatch(r'[a-f0-9]{32}', token):
        raise ValueError("预检标识无效，请重新选择配置")
    if not isinstance(replace, bool):
        raise ValueError("替换选项无效")
    with LOCK:
        plan = PLANS.get(token)
        if not plan or time.time() - plan['at'] > 900:
            raise ValueError("预检已过期，请重新选择配置")
        if plan['roots'] != tuple(map(str, directories)) + (str(cache),):
            raise ValueError("Steam 目录已改变，请重新预检")
        if any(digest(current(p)) != value for p, value in plan['snapshot'].items()):
            raise ValueError("预检后本地配置发生变化，请重新预检")
        allowed = [g for g in plan['games'] if replace or not lua_paths(g['appid'], directories)]
        if not allowed:
            raise ValueError("游戏配置已存在；请勾选替换已有配置")
        files, needed = [], set()
        for game in allowed:
            name = game['appid'] + '.lua'
            data = plan['files'][name]
            for directory in directories:
                p = Path(directory) / name
                if current(p) != data:
                    files.append((p, data))
            needed.update(game['needed'])
        for name in sorted(needed):
            if name in plan['files'] and current(Path(cache) / name) != plan['files'][name]:
                files.append((Path(cache) / name, plan['files'][name]))
        backup = write_files(files, backup_root) if files else ''
        del PLANS[token]
    return {"ok": True, "games": [g['appid'] for g in allowed], "files": len(files),
            "backup": backup, "undo": Path(backup).name if backup else "",
            "message": "已导入 %s 个游戏的配置；%s" % (len(allowed), "重启 Steam 后查看" if files else "文件与本地一致，无需替换")}
