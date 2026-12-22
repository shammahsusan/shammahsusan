@echo off
rem Shows Python version, which packages are installed and which features are ready.
setlocal
cd /d "%~dp0"
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo Sophia is not set up yet. Double-click setup.bat first.
    pause
    exit /b 1
)
"%VPY%" -m sophia.check
pause
