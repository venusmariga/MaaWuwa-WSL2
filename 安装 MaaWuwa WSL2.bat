@echo off
setlocal
cd /d "%~dp0" || exit /b 1
wsl.exe --distribution Ubuntu-22.04 --cd "%CD%" --exec bash ./tools/setup_wsl.sh
set "setup_status=%ERRORLEVEL%"
if not "%setup_status%"=="0" echo Setup failed with code %setup_status%.
pause
exit /b %setup_status%
