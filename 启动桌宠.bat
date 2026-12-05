@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0main.py"
    exit /b
)

where python >nul 2>nul
if %errorlevel%==0 (
    start "" python "%~dp0main.py"
    exit /b
)

echo 没找到 Python，请先双击「安装依赖.bat」，或安装 Python 3.10+ 并勾选 Add to PATH。
pause