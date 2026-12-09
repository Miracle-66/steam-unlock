@echo off
chcp 65001 >nul
title Steam Unlock 本地服务
cd /d "%~dp0"

set "PY="
where python >nul 2>&1 && set "PY=python"
if not defined PY ( where py >nul 2>&1 && set "PY=py -3" )
if not defined PY (
    echo 没有找到 Python。请改用 SteamUnlock.exe，或先安装 Python 3.10+。
    pause
    exit /b 1
)

%PY% agent.py
echo.
echo 服务已停止。
pause
