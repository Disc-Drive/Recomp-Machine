@echo off
setlocal
echo Starting Recomp Machine
cd /d "%~dp0"
if errorlevel 1 goto failed
set "RECOMP_STARTUP_CONSOLE=1"
echo Starting Python
py -3 -u -X faulthandler app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Recomp Machine could not start.
echo Startup log: "%LOCALAPPDATA%\RecompMachine\startup.log"
pause
exit /b 1
