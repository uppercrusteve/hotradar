@echo off
cd /d "%~dp0.."
if not exist data mkdir data
set PYTHONUNBUFFERED=1
python -m hotradar run --quiet >> data/scheduler.log 2>&1
