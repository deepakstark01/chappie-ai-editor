@echo off
rem Start Chappie's web interface: open the printed address on the phone.
title CHAPPIE WEB - DO NOT CLOSE
chcp 65001 >nul
cd /d "%~dp0"

rem Make sure Ollama (Gemma) is running.
curl -s -o nul http://localhost:11434/api/tags
if errorlevel 1 (
    echo Ollama band hai, start kar raha hoon...
    start "" /min ollama serve
    timeout /t 5 /nobreak >nul
)

".venv\Scripts\python.exe" chappie_web.py

echo.
echo Chappie web band ho gaya.
pause
