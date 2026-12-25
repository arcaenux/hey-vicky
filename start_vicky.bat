@echo off
rem Double-click this file to start Vicky without a terminal window.
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 goto no_uv
echo Getting Vicky ready. The first time takes a few minutes...
uv sync --quiet --no-dev
if errorlevel 1 goto failed
start "" ".venv\Scripts\pythonw.exe" -m vicky.body
exit /b 0

:no_uv
echo I can't find uv, the tool that runs this project.
echo Install it from https://docs.astral.sh/uv/ and try again.
pause
exit /b 1

:failed
echo Something went wrong while getting the packages. The message is above.
pause
exit /b 1
