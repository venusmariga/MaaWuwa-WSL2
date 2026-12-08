@echo off
setlocal
cd /d "%~dp0" || exit /b 1
wsl.exe --distribution Ubuntu-22.04 --cd "%CD%" --exec bash ./tools/start_wsl.sh %*
set "launch_status=%ERRORLEVEL%"
if not "%launch_status%"=="0" (
    echo MaaWuwa WSL2 exited with code %launch_status%. See README.md for setup.
    pause
)
exit /b %launch_status%
