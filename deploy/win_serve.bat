@echo off
cd /d "%~dp0.."
if not exist data mkdir data
set PYTHONUNBUFFERED=1
python -m hotradar serve >> data/api.log 2>&1
