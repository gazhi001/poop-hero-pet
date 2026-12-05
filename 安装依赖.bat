@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo 正在安装桌宠依赖，只需要装一次……
python -m pip install --upgrade PySide6-Essentials pillow numpy
if not %errorlevel%==0 (
    echo 官方源失败，改用清华镜像重试……
    python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple PySide6-Essentials pillow numpy
)

echo.
echo 装完了，双击「启动桌宠.bat」即可。
pause