@echo off
rem Double-click this to start the radio. The first time, it sets everything up.
rem Without a graphics card, run "start.bat --mock" for synthesizer songs.
cd /d "%~dp0"
title Feedback FM Lite
set HF_HUB_DISABLE_SYMLINKS_WARNING=1

where uv >nul 2>nul
if errorlevel 1 (
  echo The radio needs a free program called uv, which fetches Python and everything else.
  echo Install it from https://docs.astral.sh/uv/getting-started/installation/ and start this again.
  pause
  exit /b 1
)
uv sync --frozen --inexact --quiet
if errorlevel 1 goto failed
.venv\Scripts\python scripts\get_ready.py %*
if errorlevel 1 goto failed
.venv\Scripts\python scripts\start.py --open %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo The radio stopped. If that wasn't you, the reason is above.
pause
exit /b 1
