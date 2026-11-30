@echo off
cd /d "%~dp0"

rem Use Python 3.14 (has tkinter)
py -3.14 -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    py -3.14 video_downloader_gui.py
    goto :end
)

rem Fallback to PATH python
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    python video_downloader_gui.py
    goto :end
)

echo [ERROR] No Python with tkinter found.
echo Install Python 3.8+ (with tcl/Tk) then run: pip install yt-dlp
pause
goto :end

:end
if errorlevel 1 pause
