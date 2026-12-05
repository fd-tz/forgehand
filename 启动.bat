@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title Forgehand

echo.
echo   Forgehand - local-first multi-agent coding workshop
echo   Project: %CD%
echo.

python -m src.main
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo [!] Startup failed. Check Python 3.10+ and run: pip install -e .
  pause
  exit /b %RC%
)

echo.
echo Done. Double-click this file to start again.
pause
endlocal
