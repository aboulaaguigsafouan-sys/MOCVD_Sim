@echo off
setlocal
cd /d "%~dp0"

python -m PyInstaller --noconfirm --clean --onefile --windowed --name MOCVD-Simulator mocvd_gui_interactive.py
if errorlevel 1 exit /b %errorlevel%

echo Built dist\MOCVD-Simulator.exe
