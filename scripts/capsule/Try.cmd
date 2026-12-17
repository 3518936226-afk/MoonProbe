@echo off
setlocal
cd /d "%~dp0"
set "NODE_DISABLE_COMPILE_CACHE=1"
node demo.mjs
set "rc=%ERRORLEVEL%"
if not "%~1"=="--batch" pause
exit /b %rc%
