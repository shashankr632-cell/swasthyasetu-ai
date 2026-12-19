@echo off
title SwasthyaSetu AI Server
echo Stopping any old server on port 8000...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000 " ^| findstr "LISTENING"') do (
  echo Killing old PID %%a
  taskkill /F /PID %%a >nul 2>&1
)
timeout /t 1 /nobreak >nul
echo Starting fresh SwasthyaSetu AI server...
python run.py
