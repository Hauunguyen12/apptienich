@echo off
cd /d "%~dp0"
if exist "%~dp0start_silent.vbs" (
    start "" wscript.exe "%~dp0start_silent.vbs"
) else (
    start "" pythonw.exe run.py
)
exit
