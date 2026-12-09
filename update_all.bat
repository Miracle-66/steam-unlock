@echo off
chcp 65001 >nul
title Steam 一键更新
cd /d "%~dp0"
set "PY="
where python >nul 2>&1 && set "PY=python"
if not defined PY ( where py >nul 2>&1 && set "PY=py -3" )
if not defined PY ( echo 没有找到 Python。 & pause & exit /b 1 )

%PY% steam_manifest_cli.py --update-all %*
echo.
pause
