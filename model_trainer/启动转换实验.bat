@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM 只检查 tkinter，缺它就完全没法启动，必须停下来让人看见
python -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ERROR] 没有找到可用的 Python + tkinter
    echo   请安装 Python 3.10+ 并在安装时勾选 tcl/tk
    echo.
    pause
    exit /b 1
)

python -c "import cv2, numpy, onnx, ultralytics" >nul 2>&1
if errorlevel 1 (
    echo 首次运行，正在安装依赖，请稍候...
    python -m pip install --quiet ultralytics onnxruntime onnx opencv-python ai-edge-litert
)

echo 正在启动模型转换实验界面...
start "" pythonw "%~dp0convert_experiment_gui.py"
exit /b 0
