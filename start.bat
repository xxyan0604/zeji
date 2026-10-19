@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   Zeji service starting...
echo   Chat : http://127.0.0.1:8000/chat
echo   Form : http://127.0.0.1:8000/
echo   Admin: http://127.0.0.1:8000/admin
echo   Press Ctrl+C to stop
echo ============================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    py -3.12 app.py
) else (
    "C:\Program Files (x86)\Python\Python312\python.exe" app.py
)

echo.
echo Service stopped.
pause
