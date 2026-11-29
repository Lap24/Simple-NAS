@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Simple NAS - Start

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: The virtual environment was not found.
    echo Run setup.bat first.
    echo.
    pause
    exit /b 1
)

echo ==========================================
echo          Simple NAS - Starting
echo ==========================================
echo.
echo Open http://localhost:5000 in your browser.
echo Other devices on your LAN can use this PC's local IP address.
echo Press Ctrl+C to stop the server.
echo.

".venv\Scripts\python.exe" app.py
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo Simple NAS stopped with exit code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
