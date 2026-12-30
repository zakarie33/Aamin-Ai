@echo off
setlocal
cd /d "%~dp0"
echo Aamin AI - local demonstration
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if errorlevel 1 goto fail
)
if not exist ".env" copy ".env.example" ".env" >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo.
echo Open http://127.0.0.1:8000 in your browser.
echo To enable OpenRouter, configure the private .env file and restart.
echo.
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
  echo.
  echo The server stopped with an error. If the message above mentions port 8000, an older
  echo Aamin server is still running. Close its window, then run start.bat again.
  pause
)
exit /b 0
:fail
echo Setup failed. Check your Python installation and internet connection.
pause
exit /b 1
