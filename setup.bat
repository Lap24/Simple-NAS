@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Simple NAS - Setup

echo ==========================================
echo          Simple NAS - Setup
echo ==========================================
echo.

if not exist "app.py" (
    echo ERROR: app.py was not found in %CD%
    pause
    exit /b 1
)
if not exist "requirements.txt" (
    echo ERROR: requirements.txt was not found.
    pause
    exit /b 1
)

set "PYTHON_CMD="
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
    if not errorlevel 1 set "PYTHON_CMD=py -3"
)
if not defined PYTHON_CMD (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
        if not errorlevel 1 set "PYTHON_CMD=python"
    )
)
if not defined PYTHON_CMD (
    echo ERROR: Python 3.10 or newer is required.
    echo Install Python from https://www.python.org/downloads/windows/
    echo During installation, enable the option to add Python to PATH.
    pause
    exit /b 1
)

echo [1/4] Python version:
%PYTHON_CMD% --version
if errorlevel 1 goto :FAIL

echo.
echo [2/4] Creating virtual environment...
if not exist ".venv\Scripts\python.exe" (
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 goto :FAIL
) else (
    echo Existing virtual environment found.
)

echo.
echo [3/4] Installing/updating Python packages...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :FAIL
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :FAIL

echo.
echo [4/4] Preparing storage and checking FFmpeg...
if not exist "nas_storage" mkdir "nas_storage"
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo FFmpeg was not found. Video trimming will be unavailable until it is installed.
    where winget >nul 2>nul
    if not errorlevel 1 (
        choice /C YN /M "Install FFmpeg using winget now"
        if errorlevel 2 goto :FFMPEG_DONE
        winget install --id Gyan.FFmpeg.Shared --exact --source winget --accept-source-agreements --accept-package-agreements
        if errorlevel 1 echo WARNING: FFmpeg installation did not complete. You can install it later.
    ) else (
        echo Install FFmpeg manually and make sure ffmpeg is available on PATH.
    )
) else (
    echo FFmpeg is installed.
)

:FFMPEG_DONE
echo.
echo ==========================================
echo              SETUP COMPLETE
echo ==========================================
echo.
echo Run start.bat to launch Simple NAS.
echo Storage folder: %CD%\nas_storage
echo.
pause
exit /b 0

:FAIL
echo.
echo ERROR: Setup failed. Check the message above and try again.
pause
exit /b 1
