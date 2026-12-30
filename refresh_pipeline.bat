@echo off
setlocal
cd /d "%~dp0"
py "harvest_pima_bulk.py" --refresh
if errorlevel 1 python "harvest_pima_bulk.py" --refresh
pause
