@echo off
chcp 65001 >nul
title 打包 SteamUnlock.exe
cd /d "%~dp0"

python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo 正在安装 PyInstaller...
    python -m pip install --upgrade pyinstaller || (echo 安装失败 & pause & exit /b 1)
)

echo 正在打包...
python -c "import zipfile; z=zipfile.ZipFile('payload.zip','w',zipfile.ZIP_DEFLATED); [z.write('payload/'+n,'payload/'+n) for n in ['OpenSteamTool.dll','dwmapi.dll','xinput1_4.dll','steam.cfg','steam_client_win64_2026_05.manifest']]; z.close()"
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name SteamUnlock ^
  --uac-admin ^
  --manifest "SteamUnlock.manifest" ^
  --icon "extension\icons\icon.ico" ^
  --add-data "payload.zip;." ^
  --add-data "extension\icons\icon.ico;extension\icons" ^
  --add-data "webui;webui" ^
  --hidden-import webview ^
  agent.py
if errorlevel 1 ( echo 打包失败 & pause & exit /b 1 )

echo.
echo 完成：dist\SteamUnlock.exe
echo 把这个 exe 单独发给朋友即可（内核已内置）。
pause
