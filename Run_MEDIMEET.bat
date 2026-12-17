@echo off
cd /d "%~dp0"

echo Starting MEDIMEET...
echo.

if not exist "%~dp0venv\Scripts\python.exe" (
    echo Virtual environment not found!
    pause
    exit /b
)

"%~dp0venv\Scripts\python.exe" "%~dp0app.py"

echo.
echo MEDIMEET stopped or an error occurred.
pause