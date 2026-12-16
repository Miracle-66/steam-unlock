"""正式源码与 Windows 构建前置检查；不安装依赖、不修改 Steam。"""
import argparse
import importlib.metadata
from pathlib import Path
import platform
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD_FILES = ('OpenSteamTool.dll', 'dwmapi.dll', 'xinput1_4.dll', 'steam.cfg',
                 'steam_client_win64_2026_11.manifest')
# 正式入口（workbench）+ 兼容旧入口（legacy）一起进 EXE。
RUNTIME_WEBUI = ('workbench.html', 'workbench.live.js', 'legacy/index.html',
                 'legacy/app.css', 'legacy/icons.js', 'legacy/app.js', 'legacy/workspace.js')
LEGACY_ENTRY = 'webui/legacy/index.html'
WORKBENCH_ENTRY = 'webui/workbench.html'


def source_check():
    required = ['agent.py', 'app_web.py', 'steam_manifest_cli.py', 'steam_client.py',
                'library_packages.py', 'community_sources.py', 'workshop_watch.py',
                'trainer_manager.py', 'tools/archive_game.py', 'tools/fill_dlc.py',
                'SteamUnlock.spec', 'SteamUnlock.manifest', 'extension/icons/icon.ico',
                'requirements-build.txt', 'build.bat', 'scripts/build_release.py']
    required += ['webui/' + name for name in RUNTIME_WEBUI]
    for name in required:
        path = ROOT / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError('缺少正式源码或资源：' + name)
        if path.suffix == '.py':
            compile(path.read_text(encoding='utf-8-sig'), str(path), 'exec')
    html = (ROOT / LEGACY_ENTRY).read_text(encoding='utf-8')
    refs = re.findall(r'(?:src|href)="(/webui/[^"?#]+)', html)
    for ref in refs:
        if not (ROOT / ref.lstrip('/')).is_file():
            raise ValueError('正式 HTML 引用了缺失资源：' + ref)
    if any(name in html for name in ('preview.js', 'preview-packages.js')):
        raise ValueError('正式入口不能加载演示适配器')
    for name in ('app.css', 'icons.js', 'app.js', 'workspace.js'):
        if '/webui/legacy/' + name not in refs:
            raise ValueError('旧版入口未加载：' + name)
    workbench = (ROOT / WORKBENCH_ENTRY).read_text(encoding='utf-8')
    if 'startLive();' not in workbench or 'preview-packages.js' in workbench or 'connect-src \'self\'' not in workbench:
        raise ValueError('正式工作台未接入本地接口或误带预览适配器')
    for path in ROOT.glob('*.bat'):
        data = path.read_bytes()
        if b'\n' in data.replace(b'\r\n', b''):
            raise ValueError('Windows 批处理必须保留 CRLF：' + path.name)
    spec = (ROOT / 'SteamUnlock.spec').read_text(encoding='utf-8')
    if 'RUNTIME_WEBUI' not in spec or 'payload.zip' not in spec or 'community_sources' not in spec:
        raise ValueError('Spec 未包含正式界面、payload 或新增模块')
    print('PASS 正式源码、HTML 资源引用、批处理换行与 Spec 配置')


def resources_check():
    if sys.version_info < (3, 10) or sys.version_info >= (3, 15):
        raise ValueError('请使用 Windows CPython 3.10–3.14，推荐 3.12 x64')
    if platform.system() != 'Windows' or struct.calcsize('P') != 8:
        raise ValueError('EXE 必须在 Windows 64 位 Python 下构建')
    for name in PAYLOAD_FILES:
        path = ROOT / 'payload' / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError('请补上非空资源：payload/' + name)
    sys.path.insert(0, str(ROOT))
    from steam_client import target_info
    info = target_info(str(ROOT / 'payload'))
    if not info or not info.get('packages'):
        raise ValueError('客户端 manifest 无法解析：应为含 version / file / sha2 的 Valve 文本清单')
    print('PASS Windows x64、Python 版本与五个 payload 资源（客户端包 %d 个）' % len(info['packages']))


def dependencies_check():
    for line in (ROOT / 'requirements-build.txt').read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, wanted = line.split('==')
        try:
            actual = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            raise ValueError('构建依赖缺失：' + name) from None
        if actual != wanted:
            raise ValueError('%s 版本应为 %s，当前为 %s；请重新运行 build.bat' % (name, wanted, actual))
    print('PASS 固定版本的 pywebview / PyInstaller')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--source-only', action='store_true', help='无需 Windows / payload，仅检查源码')
    mode.add_argument('--resources-only', action='store_true', help='安装依赖前检查 Windows 和 payload')
    args = parser.parse_args()
    try:
        source_check()
        if not args.source_only:
            resources_check()
        if not args.source_only and not args.resources_only:
            dependencies_check()
    except (ValueError, OSError, SyntaxError) as error:
        print('FAIL ' + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
