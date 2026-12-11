# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

# 只打包正式入口及其资源，演示适配器不进入成品。
RUNTIME_WEBUI = ('index.html', 'app.css', 'icons.js', 'app.js', 'workspace.js', 'workbench.html')
webui_data = [(str(Path('webui') / name), 'webui') for name in RUNTIME_WEBUI]

a = Analysis(
    ['agent.py'],
    pathex=[],
    binaries=[],
    datas=[('payload.zip', '.'), ('extension/icons/icon.ico', 'extension/icons')] + webui_data,
    hiddenimports=['webview', 'library_packages', 'community_sources'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='SteamUnlock',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
    icon=['extension/icons/icon.ico'],
    manifest='SteamUnlock.manifest',
)
