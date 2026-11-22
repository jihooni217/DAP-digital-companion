@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" 2>nul
if errorlevel 1 goto failed
if not exist "%~dp0runtime\pythonw.exe" goto failed
if not exist "%~dp0laptop\entry.py" goto failed
start "" /wait "%~dp0runtime\pythonw.exe" -I -B "%~dp0laptop\entry.py"
if errorlevel 1 goto failed
exit /b 0
:failed
echo Hangeoreum could not start. Error: launcher
echo Extract the entire ZIP to a new local folder and open this file there.
pause
exit /b 1
