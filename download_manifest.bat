@echo off
chcp 65001 >nul
title Steam Manifest Downloader
python "%~dp0steam_manifest_cli.py" %*
echo.
pause
