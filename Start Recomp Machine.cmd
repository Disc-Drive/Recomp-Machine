@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 or newer with the Python launcher from python.org.
  pause
  exit /b 1
)
py -3 check_source.py
if errorlevel 1 (
  pause
  exit /b 1
)
py -3 app.py
if errorlevel 1 pause
