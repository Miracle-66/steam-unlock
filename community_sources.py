"""独立实现的 GitHub 候选库查询。查询只读元数据，选择候选后才下载。"""
from concurrent.futures import ThreadPoolExecutor
import base64
import json
import re
import threading
import time
import urllib.error
import urllib.request
import uuid

import library_packages

BUILTINS = ('Auiowu/ManifestAutoUpdate', 'Satisl/MAU', 'SteamAutoCracks/ManifestHub')
REPO = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}')
CHOICES = {}
LOCK = threading.Lock()


def validate_custom(repos):
    if not isinstance(repos, list) or len(repos) > 5:
        raise ValueError('最多添加 5 个 GitHub 仓库，每行填写 owner/repo')
    out = []
    for repo in repos:
        if not isinstance(repo, str) or not REPO.fullmatch(repo.strip()) or '..' in repo:
            raise ValueError('GitHub 仓库格式应为 owner/repo，不要填写 URL 或路径')
        repo = repo.strip()
        if repo.lower() not in {r.lower() for r in BUILTINS + tuple(out)}:
            out.append(repo)
    return out


def sources(custom=None):
    return [{'repo':r, 'builtin': r in BUILTINS} for r in BUILTINS + tuple(validate_custom(custom or []))]


def request_json(path):
    request = urllib.request.Request('https://api.github.com/repos/' + path,
                                     headers={'User-Agent':'SteamUnlock/1.0', 'Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=6) as response:
        raw = response.read(2*1024*1024+1)
    if len(raw) > 2*1024*1024:
        raise ValueError('仓库索引过大，请使用手动导入')
    return json.loads(raw.decode('utf-8'))


def probe(appid, repo):
    result = {'repo':repo, 'status':'error'}
    try:
        branch = request_json(repo+'/branches/'+appid)
        commit = branch.get('commit') or {}
        sha = commit.get('sha', '')
        tree_sha = ((commit.get('commit') or {}).get('tree') or {}).get('sha', '')
        if not re.fullmatch(r'[a-f0-9]{40,64}', sha) or not re.fullmatch(r'[a-f0-9]{40,64}', tree_sha):
            raise ValueError('仓库返回的提交信息不完整')
        tree = request_json(repo+'/git/trees/'+tree_sha+'?recursive=1')
        if tree.get('truncated') or not isinstance(tree.get('tree'), list):
            raise ValueError('仓库索引不完整，请使用手动导入')
        paths = [f.get('path','') for f in tree['tree'] if f.get('type') == 'blob']
        lua = sum(p.lower().endswith('.lua') for p in paths)
        manifests = sum(bool(re.search(r'(?:^|/)\d+_\d{10,30}\.manifest$', p, re.I)) for p in paths)
        result.update(status='found', sha=sha, lua=lua, manifests=manifests,
                      kind='both' if lua and manifests else 'lua' if lua else 'manifest' if manifests else 'other',
                      updated_at=((commit.get('commit') or {}).get('author') or {}).get('date',''),
                      detail='找到 App ID 分支')
    except urllib.error.HTTPError as error:
        result.update(status='absent' if error.code == 404 else 'error',
                      detail='未找到该游戏分支' if error.code == 404 else 'GitHub 限流或拒绝请求，请稍后重试' if error.code in (403,429) else 'GitHub 请求失败（HTTP %s）' % error.code)
    except Exception as error:
        result['detail'] = str(error) if isinstance(error, ValueError) else '查询超时或网络不可用'
    return result


def search(appid, custom, directories):
    appid = str(appid)
    if not re.fullmatch(r'\d{1,12}', appid):
        raise ValueError('请输入有效 App ID')
    repos = [s['repo'] for s in sources(custom)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda repo: probe(appid, repo), repos))
    local = bool(library_packages.lua_paths(appid, directories))
    with LOCK:
        for token in list(CHOICES):
            if time.time()-CHOICES[token]['at'] > 900:
                del CHOICES[token]
        for result in results:
            if result['status'] != 'found':
                continue
            result['can_preview'] = bool(result['lua'] or result['manifests'] and local)
            result['local_lua'] = local
            token = uuid.uuid4().hex
            if len(CHOICES) >= 64:
                del CHOICES[min(CHOICES, key=lambda k: CHOICES[k]['at'])]
            CHOICES[token] = {'at':time.time(), 'appid':appid, 'repo':result['repo'], 'sha':result['sha'], 'lua':result['lua'],
                              'roots':tuple(map(str,directories))}
            result['candidate'] = token
            del result['sha']
    return {'appid':appid, 'results':results, 'found':sum(r['status']=='found' for r in results),
            'message':'查询只读取仓库索引。候选类型不代表完整性，选择后还会核对 Lua 和清单。'}


def preview(candidate, directories, cache):
    if not isinstance(candidate, str):
        raise ValueError('请先查询并选择一个候选来源')
    with LOCK:
        choice = CHOICES.get(candidate)
        if not choice or time.time()-choice['at'] > 900:
            raise ValueError('候选已过期，请重新查询')
        choice = dict(choice)
    if choice['roots'] != tuple(map(str,directories)):
        raise ValueError('Steam 目录已改变，请重新查询')
    fallback = None
    if not choice['lua']:
        paths = library_packages.lua_paths(choice['appid'], directories)
        if not paths:
            raise ValueError('该候选只有清单，请先导入该游戏的 Lua 配置')
        data = paths[0].read_bytes()
        if any(p.read_bytes() != data for p in paths[1:]):
            raise ValueError('两个配置目录中的 Lua 不一致，请先导入统一的 Lua，再补充清单')
        fallback = (choice['appid']+'.lua', data)
    url = 'https://codeload.github.com/%s/zip/%s' % (choice['repo'], choice['sha'])
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'SteamUnlock/1.0'}),timeout=12) as response:
            raw = response.read(library_packages.MAX_PACKAGE+1)
    except Exception as error:
        raise ValueError('候选包暂时无法下载；可手动导入已下载的 Lua / ZIP') from error
    if len(raw) > library_packages.MAX_PACKAGE:
        raise ValueError('候选包超过 8 MB，请手动选择所需文件')
    result = library_packages.preview_package(base64.b64encode(raw).decode('ascii'), directories, cache,
                                              'community.zip', choice['appid'], fallback_lua=fallback)
    result['source'] = choice['repo']
    result['using_local_lua'] = bool(fallback)
    return result
