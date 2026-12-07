@echo off
chcp 65001 >nul
title RFID Vault - enable autostart
cd /d "%~dp0"

set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY (
    where python >nul 2>nul && set PY=python
)
if not defined PY (
    echo Python was not found. Install Python from python.org
    echo and tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

rem --- install packages if needed (only the first time) ---
%PY% -c "import serial" 2>nul
if errorlevel 1 (
    echo Installing pyserial ...
    %PY% -m pip install --user pyserial
)
%PY% -c "import winotify" 2>nul
if errorlevel 1 (
    echo Installing winotify for Windows notifications ...
    %PY% -m pip install --user winotify
)

echo.
%PY% rfid_vault.py autostart-on
echo.
echo Done. The vault now starts hidden every time you sign in.
echo Keep the Arduino IDE Serial Monitor closed.
pause
