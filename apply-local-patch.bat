@echo off
rem Puts the local changes back on top of a fresh copy of the upstream files (run it after update.bat, or use update-with-patch.bat which does both):
rem   - India only: the US engine, the SEC contact form and the US screens are removed
rem   - Smart Money tiles show each stock's RVOL and sector (leading sector in yellow, lagging sector in red)
rem Stop the app first. Needs Git (https://git-scm.com/download/win).
cd /d "%~dp0"
set "P=local-patch\local-changes.patch"
where git >nul 2>nul || (echo Git is needed to apply the patch: https://git-scm.com/download/win & pause & exit /b 1)
if not exist "%P%" (echo Cannot find %P% & pause & exit /b 1)

rem Already applied? Then there is nothing to do.
git apply --check --reverse --ignore-whitespace "%P%" >nul 2>nul && (echo The local changes are already in place. Nothing to do. & pause & exit /b 0)

rem An update puts the US files back and leaves lt\yahoo.py (which the patch adds): set them aside, so the patch can be checked cleanly.
if exist .patch-backup rmdir /s /q .patch-backup
mkdir .patch-backup\lt .patch-backup\tools
if exist us move /y us .patch-backup\us >nul
if exist lt\sec.py move /y lt\sec.py .patch-backup\lt\sec.py >nul
if exist lt\yahoo.py move /y lt\yahoo.py .patch-backup\lt\yahoo.py >nul
if exist tools\setup_contact.py move /y tools\setup_contact.py .patch-backup\tools\setup_contact.py >nul

git apply --ignore-whitespace --whitespace=nowarn "%P%"
if errorlevel 1 goto failed
rmdir /s /q .patch-backup
echo.
echo Local changes applied. Start the app with run-keepalive.bat
pause
exit /b 0

:failed
echo.
echo The patch did not apply cleanly: the update changed lines that the patch also changes.
echo Putting the US files back so nothing is half-done. Ask Claude to rebuild the patch for the new version
echo ^(give it local-patch\local-changes.patch and the updated folder^).
if exist .patch-backup\us move /y .patch-backup\us us >nul
if exist .patch-backup\lt\sec.py move /y .patch-backup\lt\sec.py lt\sec.py >nul
if exist .patch-backup\lt\yahoo.py move /y .patch-backup\lt\yahoo.py lt\yahoo.py >nul
if exist .patch-backup\tools\setup_contact.py move /y .patch-backup\tools\setup_contact.py tools\setup_contact.py >nul
rmdir /s /q .patch-backup
pause
exit /b 1
