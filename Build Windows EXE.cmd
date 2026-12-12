@echo off
cd /d "%~dp0"
py -3 build_windows.py
if errorlevel 1 (
  echo Build failed. Review the output above.
  pause
  exit /b 1
)
explorer "%~dp0dist"
pause
