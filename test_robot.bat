@echo off
cd /d "%~dp0"
echo WHEELS OFF THE GROUND before you continue!
pause
if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" robot_test.py) else (python robot_test.py)
pause
