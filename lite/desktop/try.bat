@echo off
rem Opens the app from this folder, without installing it. It uses the songs, models and settings of the installed app.
rem Close the installed app first: only one can be open at a time.
cd /d "%~dp0.."
uv sync --frozen --inexact --quiet --group app
if errorlevel 1 (
  echo It needs uv: https://docs.astral.sh/uv/getting-started/installation/
  pause
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe -m desktop
