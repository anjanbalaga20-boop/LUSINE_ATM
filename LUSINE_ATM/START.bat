@echo off
title LUSINE ATM - Starting
cd /d "%~dp0"
echo.
echo  ==========================================
echo        LUSINE ATM  -  STARTING
echo  ==========================================
echo.

REM ---- find Python ----
set PY=python
%PY% --version >nul 2>nul || set PY=py
%PY% --version >nul 2>nul
if errorlevel 1 (
    echo  ERROR: Python is not installed.
    echo  Install it from https://www.python.org/downloads/
    echo  and tick "Add Python to PATH", then double-click START.bat again.
    pause
    exit /b 1
)

REM ---- first time: create the environment ----
if not exist "myenv\Scripts\activate.bat" (
    echo  [1/3] Creating environment ^(first time only^) ...
    %PY% -m venv myenv
    if errorlevel 1 (
        echo  ERROR: could not create the environment.
        pause
        exit /b 1
    )
)
call "myenv\Scripts\activate.bat"

REM ---- first time: install packages ----
python -c "import flask, mysql.connector, dotenv, werkzeug" >nul 2>nul
if errorlevel 1 (
    echo  [2/3] Installing required packages ^(first time only, needs internet^) ...
    python -m pip install -r requirements.txt
    python -c "import flask, mysql.connector, dotenv, werkzeug" >nul 2>nul
    if errorlevel 1 (
        echo.
        echo  ERROR: packages could not be installed. Check your internet and try again.
        pause
        exit /b 1
    )
)

REM ---- database + admin ----
echo  [3/3] Checking database ...
python setup_database.py
if errorlevel 1 (
    echo.
    echo  Fix the problem above, then double-click START.bat again.
    pause
    exit /b 1
)

REM ---- open the browser a moment after the server starts ----
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:5000"

title LUSINE ATM - RUNNING  (close this window to stop)
echo.
echo  ==========================================
echo   WEBSITE IS RUNNING:  http://127.0.0.1:5000
echo   Keep this window open. Close it to stop.
echo  ==========================================
echo.
python app.py
echo.
echo  The server stopped. See any error above.
pause
