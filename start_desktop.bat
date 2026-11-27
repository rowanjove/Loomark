@echo off
chcp 65001 >nul
title Loomark - Web Intelligence Engine

cd /d "%~dp0"

echo [*] 正在启动 Loomark 桌面客户端（客户端会自动拉起本机引擎）...
if not exist "dist_release\Loomark_Portable.exe" (
    echo [!] 未找到 dist_release\Loomark_Portable.exe ，请先执行 pnpm tauri build
    pause
    exit /b 1
)
start "" "dist_release\Loomark_Portable.exe"
