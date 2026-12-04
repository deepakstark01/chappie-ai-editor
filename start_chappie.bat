@echo off
rem Start Chappie. Double-click = type-to-chat. "start_chappie.bat voice" = talk by mic.
title CHAPPIE
chcp 65001 >nul
cd /d "%~dp0"

rem Make sure Ollama (Gemma) is running.
curl -s -o nul http://localhost:11434/api/tags
if errorlevel 1 (
    echo Ollama band hai, start kar raha hoon...
    start "" /min ollama serve
    timeout /t 5 /nobreak >nul
)

if /i "%~1"=="voice" (
    ".venv\Scripts\python.exe" chappie.py
) else (
    ".venv\Scripts\python.exe" chappie.py --text
)

echo.
echo Chappie band ho gaya.
pause
