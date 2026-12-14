@echo off
color 0F
title Driver Intent AI
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
) else (
    python main.py
)
echo.
echo ===== Program ended. Read any error above. =====
pause
