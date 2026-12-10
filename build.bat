@echo off
chcp 65001 >nul
title 构建 SteamUnlock.exe
cd /d "%~dp0"
set "SU_PY=python"
python -c "import sys" >nul 2>&1
if errorlevel 1 (
    set "SU_PY=py -3"
    py -3 -c "import sys" >nul 2>&1
    if errorlevel 1 (
        echo 请安装 Windows Python 3.12 x64，并勾选 Add Python to PATH。
        pause
        exit /b 1
    )
)

%SU_PY% scripts\check_build.py --resources-only
if errorlevel 1 goto failed
if not exist ".venv-build\Scripts\python.exe" (
    %SU_PY% -m venv .venv-build
    if errorlevel 1 goto failed
)
".venv-build\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto failed
".venv-build\Scripts\python.exe" scripts\build_release.py
if errorlevel 1 goto failed
echo.
echo 完成：dist\SteamUnlock.exe
echo 该文件包含正式界面、后端及你提供的 payload。
pause
exit /b 0

:failed
echo.
echo 构建已停止，请按上方错误修复；不要使用旧 dist 产物判断本次构建成功。
pause
exit /b 1
