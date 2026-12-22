@echo off
rem One-time setup for Sophia. Creates .venv, installs packages, creates .env.
rem Every step is written to setup.log so problems can be read afterwards.
setlocal EnableExtensions
cd /d "%~dp0"
set "LOG=%~dp0setup.log"
echo ==== Sophia setup %date% %time% ==== > "%LOG%"

echo Looking for Python 3.10 or newer...
call :find_python
if not defined PY (
    echo.
    echo Python 3.10 or newer was NOT found.
    echo 1. Install it from https://www.python.org/downloads/
    echo 2. In the installer tick "Add python.exe to PATH".
    echo 3. Do not use the Microsoft Store version.
    echo 4. Close this window and run setup.bat again.
    echo Details were written to setup.log
    echo Python not found >> "%LOG%"
    goto :fail
)
echo Using Python: %PY%
%PY% --version >> "%LOG%" 2>&1

rem Recreate the virtual environment if it is missing or broken.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if errorlevel 1 (
        echo The existing .venv is broken. Recreating it...
        rmdir /s /q ".venv"
    )
)
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    %PY% -m venv .venv >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo Could not create the virtual environment. See setup.log
        goto :fail
    )
)

set "VPY=%~dp0.venv\Scripts\python.exe"
echo Installing packages. This can take several minutes...
"%VPY%" -m pip install --upgrade pip >> "%LOG%" 2>&1
"%VPY%" -m pip install -r requirements.txt >> "%LOG%" 2>&1
if errorlevel 1 (
    echo.
    echo Installing packages failed. The reason is at the end of setup.log
    echo Most often: no internet connection, or a proxy/firewall blocking pip.
    goto :fail
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Created .env - open it with Notepad to add keys if you want weather or email.
)

echo.
echo Setup complete. Double-click run.bat to start Sophia.
echo Double-click check.bat to see which features are ready.
echo ==== setup finished OK ==== >> "%LOG%"
pause
exit /b 0

:fail
echo.
echo Setup did not finish. Open setup.log for details.
echo ==== setup FAILED ==== >> "%LOG%"
pause
exit /b 1

rem ---- finds a working Python. The Microsoft Store alias fails the test and is skipped.
:find_python
set "PY="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (set "PY=py -3" & goto :eof)
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (set "PY=python" & goto :eof)
goto :eof
