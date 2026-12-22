@echo off
rem Starts Sophia. Run setup.bat first.
setlocal
cd /d "%~dp0"
set "VPY=%~dp0.venv312\Scripts\python.exe"
if not exist "%VPY%" (
    echo Sophia is not set up yet. Double-click setup.bat first.
    pause
    exit /b 1
)
"%VPY%" assistant.py
if errorlevel 1 (
    echo.
    echo Sophia stopped with an error. Read the message above.
    echo Run check.bat for a feature report, or open sophia.log.
    pause
)
