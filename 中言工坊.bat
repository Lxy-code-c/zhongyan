@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto nopython

python "%~dp0zhongyan.py" %*
if errorlevel 1 pause
exit /b 0

:nopython
echo.
echo Python not found. Please install Python 3.8+ from https://www.python.org/downloads/
echo Remember to tick "Add python.exe to PATH" during installation.
echo.
pause
exit /b 1
