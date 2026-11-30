@echo off
cd /d "%~dp0"

rem 优先使用带 tkinter 的 Python 3.14（本机 py launcher）
py -3.14 -c "import tkinter" >nul 2>nul
if %errorlevel%==0 (
    py -3.14 video_downloader_gui.py
    goto :end
)

rem 回退到 PATH 里的 python
python -c "import tkinter" >nul 2>nul
if %errorlevel%==0 (
    python video_downloader_gui.py
    goto :end
)

echo [错误] 未找到带 tkinter 的 Python。
echo 请安装 Python 3.8+ 并勾选 tcl/Tk 支持，然后运行 pip install yt-dlp
pause

:end
if errorlevel 1 pause
