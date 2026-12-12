@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM 原来这份脚本是 UTF-8 带 BOM + LF 换行，cmd 解析会错位，双击一闪就退
python -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ERROR] 没有找到可用的 Python + tkinter
    echo   请安装 Python 3.10+ 并在安装时勾选 tcl/tk
    echo.
    pause
    exit /b 1
)

python -c "import ultralytics, cv2, numpy, matplotlib" >nul 2>&1
if errorlevel 1 (
    echo 首次运行，正在安装依赖，请稍候...
    python -m pip install --quiet ultralytics opencv-python matplotlib numpy
)

python experiment_tool.py
if errorlevel 1 (
    echo.
    echo 启动失败。可尝试：pip install ultralytics opencv-python matplotlib numpy
    pause
)
