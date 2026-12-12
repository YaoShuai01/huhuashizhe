@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动实验演示台...
python demo_lab.py %*
pause
