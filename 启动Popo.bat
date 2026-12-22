@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Popo桌宠] 首次运行，正在创建虚拟环境并安装依赖...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 未检测到 Python 3，请先安装 Python 3.10+ 并勾选 Add Python to PATH。
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络连接。
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" main.py
if errorlevel 1 pause
