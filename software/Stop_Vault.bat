@echo off
chcp 65001 >nul
title RFID Vault - stop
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

rem Stops the running script (e.g. before uploading a sketch or using the Serial Monitor).
rem The vault gets locked. Autostart starts it again at the next sign-in.
%PY% rfid_vault.py stop
pause
