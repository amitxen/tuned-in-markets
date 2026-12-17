@echo off
rem VELAX: fetches the Vela chart library and its Pine Script addon from npm (install scripts disabled), bundles them into one browser file
rem and saves it in web\velax\vendor. Safe to run again. Needs Node.js. Nothing outside velax\ and web\velax\ is touched.
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is needed for this one-time step: https://nodejs.org
  exit /b 1
)
pushd velax
call npm ci --ignore-scripts --no-audit --no-fund
if errorlevel 1 (
  popd
  echo npm install failed.
  exit /b 1
)
node patch-vela.js
if not exist ..\web\velax\vendor mkdir ..\web\velax\vendor
call node_modules\.bin\esbuild entry.js --bundle --format=iife --platform=browser --minify --legal-comments=eof --outfile=..\web\velax\vendor\velax.bundle.js --log-level=warning
if errorlevel 1 (
  popd
  echo Bundling failed.
  exit /b 1
)
node patch-bundle.js ..\web\velax\vendor\velax.bundle.js
copy /y node_modules\@luxalgo\vela\LICENSE ..\web\velax\vendor\LICENSE-vela-Apache-2.0.txt >nul
copy /y node_modules\@luxalgo\vela\NOTICE ..\web\velax\vendor\NOTICE-vela.txt >nul
copy /y node_modules\@luxalgo\vela-pinets\LICENSE ..\web\velax\vendor\LICENSE-vela-pinets-AGPL-3.0.txt >nul
popd
echo VELAX is installed. Reload the dashboard and open the VELA tab.
