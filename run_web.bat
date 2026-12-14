@echo off
color 0F
title Driver Intent AI - web app
cd /d "%~dp0"

rem 1) find a Python that already has the packages: this folder's .venv, or the .venv of a neighbouring (older) folder
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (
  for /d %%D in ("..\*") do (
    if not defined PY if exist "%%~D\.venv\Scripts\python.exe" set "PY=%%~D\.venv\Scripts\python.exe"
  )
)
if defined PY (
  "%PY%" -c "import cv2, mediapipe, vosk, numpy" >nul 2>nul
  if errorlevel 1 set "PY="
)

rem 2) nothing usable found: install once (needs internet)
if not defined PY (
  echo.
  echo First run: installing the needed packages. This needs INTERNET.
  echo Connect to your normal Wi-Fi now, not the robot Wi-Fi. Then reconnect to the robot afterwards.
  echo.
  python -m venv .venv
  if errorlevel 1 (
    echo Python is not installed or not on PATH. Install Python 3.10 or 3.11 from python.org and tick Add to PATH.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Install failed. Check the internet connection and run this file again.
    pause
    exit /b 1
  )
  set "PY=.venv\Scripts\python.exe"
  echo.
  echo Install finished. Reconnect to the ROBOT Wi-Fi, then press a key to start.
  pause
)

"%PY%" web_app.py %*
echo.
echo ===== Program ended. Read any error above. =====
pause
