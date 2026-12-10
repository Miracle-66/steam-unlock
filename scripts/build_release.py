"""从当前正式源码打包单文件 EXE。Windows / payload / 依赖缺失时立即停止。"""
from pathlib import Path
import os
import subprocess
import sys
import zipfile

from check_build import ROOT, PAYLOAD_FILES, source_check, resources_check, dependencies_check


def main():
    source_check()
    resources_check()
    dependencies_check()
    temporary = ROOT / 'payload.zip.tmp'
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in PAYLOAD_FILES:
                archive.write(ROOT / 'payload' / name, 'payload/' + name)
        os.replace(temporary, ROOT / 'payload.zip')
    finally:
        temporary.unlink(missing_ok=True)
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
                    'SteamUnlock.spec'], cwd=ROOT, check=True)
    exe = ROOT / 'dist' / 'SteamUnlock.exe'
    if not exe.is_file() or not exe.stat().st_size:
        raise ValueError('PyInstaller 未生成非空的 dist/SteamUnlock.exe')
    print('完成：%s（%d 字节）' % (exe, exe.stat().st_size))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print('打包失败：' + str(error), file=sys.stderr)
        sys.exit(1)
