@echo off
setlocal
cd /d "%~dp0"

rem 源码方式启动：需要本机已安装 Python 3.10+ 与 Git。
rem 首次运行会自动安装依赖；数据存到项目目录 data\ 下。
cd /d "%~dp0backend"
python -m pip install -r requirements.txt
python -m app --port 8787
pause
