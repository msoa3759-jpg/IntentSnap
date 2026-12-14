@echo off
python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt
python download_models.py
pause
