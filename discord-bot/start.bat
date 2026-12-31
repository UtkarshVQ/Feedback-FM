@echo off
rem Double-click this to start the Discord bot. The first time, it installs what it needs and asks for the bot's token.
cd /d "%~dp0"
title Feedback FM for Discord

where uv >nul 2>nul
if errorlevel 1 (
  echo The bot needs a free program called uv, which fetches Python and everything else.
  echo Install it from https://docs.astral.sh/uv/getting-started/installation/ and start this again.
  pause
  exit /b 1
)
uv sync --frozen --no-dev --inexact --quiet
if errorlevel 1 goto failed
.venv\Scripts\python -m bot
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo The bot stopped. If that wasn't you, the reason is above.
pause
exit /b 1
