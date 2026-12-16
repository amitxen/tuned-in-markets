@echo off
rem Adds the VELA tab (the velax folder, web\velax.html, install-velax.bat, and the few tagged lines in app.py and web\index.html).
rem Apply apply-local-patch.bat and apply-rvol-patch.bat first: this patch sits on top of them. Stop the app first. Needs Git.
rem The chart library itself is not in the patch. After applying, run install-velax.bat once (needs Node.js).
rem To remove the VELA tab later: delete the velax folder, web\velax.html, web\velax and install-velax.bat, and take out the lines tagged VELAX in app.py and web\index.html.
cd /d "%~dp0"
set "P=local-patch\velax-tab.patch"
where git >nul 2>nul || (echo Git is needed to apply the patch: https://git-scm.com/download/win & pause & exit /b 1)
if not exist "%P%" (echo Cannot find %P% & pause & exit /b 1)

git apply --check --reverse --ignore-whitespace "%P%" >nul 2>nul && (echo The VELA tab is already in place. Nothing to do. & pause & exit /b 0)

rem An update leaves the velax files behind (it only overwrites upstream files): set them aside so the patch can add them cleanly.
if exist .velax-backup rmdir /s /q .velax-backup
mkdir .velax-backup
if exist velax move /y velax .velax-backup\velax >nul
if exist web\velax move /y web\velax .velax-backup\webvelax >nul
if exist web\velax.html move /y web\velax.html .velax-backup\velax.html >nul
if exist install-velax.bat move /y install-velax.bat .velax-backup\install-velax.bat >nul

git apply --ignore-whitespace --whitespace=nowarn "%P%"
if errorlevel 1 goto failed

rem Bring back the library that was already installed, so it does not have to be fetched again.
if exist .velax-backup\velax\node_modules move /y .velax-backup\velax\node_modules velax\node_modules >nul
if exist .velax-backup\webvelax\vendor (
  if exist web\velax\vendor rmdir /s /q web\velax\vendor
  move /y .velax-backup\webvelax\vendor web\velax\vendor >nul
)
rmdir /s /q .velax-backup
echo.
echo VELA tab applied.
if not exist web\velax\vendor\velax.bundle.js echo Now run install-velax.bat once to fetch the chart library, then start the app with run-keepalive.bat
if exist web\velax\vendor\velax.bundle.js echo If the VELA chart says its library is out of date, run install-velax.bat once more (safe to repeat), then start the app with run-keepalive.bat
pause
exit /b 0

:failed
echo.
echo The VELA patch did not apply cleanly: either the earlier patches have not been applied yet, or the update changed lines it also changes.
echo Putting the VELA files back so nothing is half-done. Ask Claude to rebuild local-patch\velax-tab.patch for the new version.
if exist .velax-backup\velax move /y .velax-backup\velax velax >nul
if exist .velax-backup\webvelax move /y .velax-backup\webvelax web\velax >nul
if exist .velax-backup\velax.html move /y .velax-backup\velax.html web\velax.html >nul
if exist .velax-backup\install-velax.bat move /y .velax-backup\install-velax.bat install-velax.bat >nul
rmdir /s /q .velax-backup
pause
exit /b 1
