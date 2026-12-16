@echo off
rem Updates Tuned in Markets to the latest upstream version, then puts the local changes back on top.
rem Stop the app first (close the run-keepalive window). Keeps your .env, data and settings, like update.bat.
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe (echo Run install.bat first. & pause & exit /b 1)
.venv\Scripts\python tools\update.py
if errorlevel 1 (echo The update failed, so the patch was not applied. & pause & exit /b 1)
call apply-local-patch.bat
if errorlevel 1 exit /b 1
call apply-rvol-patch.bat
if errorlevel 1 exit /b 1
call apply-velax-patch.bat
