@echo off
rem Adds the RVOL tab (the rvx folder, web\rvol.html, and the few tagged lines in app.py and web\index.html).
rem Apply apply-local-patch.bat first: this patch sits on top of it. Stop the app first. Needs Git.
rem To remove the RVOL tab later: delete the rvx folder and web\rvol.html, and take out the lines tagged RVX in app.py and web\index.html.
cd /d "%~dp0"
set "P=local-patch\rvol-tab.patch"
where git >nul 2>nul || (echo Git is needed to apply the patch: https://git-scm.com/download/win & pause & exit /b 1)
if not exist "%P%" (echo Cannot find %P% & pause & exit /b 1)

git apply --check --reverse --ignore-whitespace "%P%" >nul 2>nul && (echo The RVOL tab is already in place. Nothing to do. & pause & exit /b 0)

rem An update leaves rvx and web\rvol.html behind (it only overwrites upstream files): set them aside so the patch can add them cleanly.
if exist .rvx-backup rmdir /s /q .rvx-backup
mkdir .rvx-backup
if exist rvx move /y rvx .rvx-backup\rvx >nul
if exist web\rvol.html move /y web\rvol.html .rvx-backup\rvol.html >nul

git apply --ignore-whitespace --whitespace=nowarn "%P%"
if errorlevel 1 goto failed
rmdir /s /q .rvx-backup
echo.
echo RVOL tab applied. Start the app with run-keepalive.bat
pause
exit /b 0

:failed
echo.
echo The RVOL patch did not apply cleanly: either apply-local-patch.bat has not been run yet, or the update changed lines it also changes.
echo Putting the RVOL files back so nothing is half-done. Ask Claude to rebuild local-patch\rvol-tab.patch for the new version.
if exist .rvx-backup\rvx move /y .rvx-backup\rvx rvx >nul
if exist .rvx-backup\rvol.html move /y .rvx-backup\rvol.html web\rvol.html >nul
rmdir /s /q .rvx-backup
pause
exit /b 1
