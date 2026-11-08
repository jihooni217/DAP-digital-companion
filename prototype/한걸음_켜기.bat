@echo off
rem Double-click to start the "Han Geoleum" prototype server (phone access on the same Wi-Fi).
rem Close this window to stop it. The API key is read from the user environment variable MODEL_B_API_KEY.
title Han Geoleum server
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 prototype\server.py --lan --open
) else (
    python prototype\server.py --lan --open
)
echo.
pause
