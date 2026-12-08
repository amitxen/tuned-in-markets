@echo off
rem Starts Tuned in Markets and restarts it automatically if it ever exits or crashes.
rem Keep this window open (minimized is fine). Closing it, or pressing Ctrl+C, stops the app.
rem Restarts are logged with a time stamp in keepalive.log in this folder.
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe (echo Run install.bat first. & pause & exit /b 1)

rem Already running? Then do nothing, so two copies never fight over port 8810.
curl -s -m 3 -o nul http://localhost:8810/api/status && (echo Tuned in Markets is already running at http://localhost:8810 & timeout /t 5 >nul & exit /b 0)

echo Tuned in Markets is starting at http://localhost:8810 and will restart itself if it stops.
start "" /min cmd /c "timeout /t 6 /nobreak >nul & start http://localhost:8810"

:loop
echo %date% %time% start >> keepalive.log
.venv\Scripts\python -u app.py
echo %date% %time% app exited with code %errorlevel%, restarting in 10 seconds >> keepalive.log
echo App stopped. Restarting in 10 seconds... (Ctrl+C to quit)
timeout /t 10 /nobreak >nul
goto loop
