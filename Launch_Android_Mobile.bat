@echo off
title Ink2Excel Android Mobile Server
cls
echo =====================================================================
echo   Ink2Excel Android Mobile Mode
echo =====================================================================
echo.
echo Starting local mobile server for Android phones...
echo.
"%~dp0.venv\Scripts\python.exe" "%~dp0run.py" --mobile --port 8080
pause
