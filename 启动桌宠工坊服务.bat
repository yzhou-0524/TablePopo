@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [猫咪桌宠工坊] 正在启动本地 2D 模型生成、8 套换装与真实 EXE 打包服务 (http://127.0.0.1:8765)...
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" backend\server.py
) else (
    python backend\server.py
)
if errorlevel 1 pause
