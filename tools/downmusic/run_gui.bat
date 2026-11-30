@echo off
cd /d "%~dp0"
python music_downloader_gui.py
if errorlevel 1 pause
