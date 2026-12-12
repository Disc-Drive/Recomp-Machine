@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; raise SystemExit(sys.version_info < (3,11))" >nul 2>nul
if not errorlevel 1 goto build_launcher
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" goto build_direct
echo Python 3.11 or newer is required for the initial local EXE build.
echo Windows Package Manager will install free Python 3.13 for the current user.
choice /C YN /M "Install Python and continue"
if errorlevel 2 exit /b 1
where winget >nul 2>nul
if errorlevel 1 (
  echo Windows App Installer is missing. Install it from Microsoft Store or install Python from python.org.
  pause
  exit /b 1
)
winget install --id Python.Python.3.13 --exact --source winget --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto failed
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" goto build_direct
echo Python setup finished. Restart this launcher to refresh PATH.
pause
exit /b 1
:build_launcher
py -3 build_windows.py
if errorlevel 1 goto failed
goto success
:build_direct
"%LOCALAPPDATA%\Programs\Python\Python313\python.exe" build_windows.py
if errorlevel 1 goto failed
:success
explorer "%~dp0dist"
pause
exit /b 0
:failed
echo Build or setup failed. Review the output above. Completed dependency downloads are retained.
pause
exit /b 1
