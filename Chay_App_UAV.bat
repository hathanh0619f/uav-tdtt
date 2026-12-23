@echo off
title PyGCS & UAV Sizing Studio
cd /d "%~dp0"
if exist ".venv\skybloom-ready" (
    ".venv\Scripts\python.exe" main_app.py
) else (
    python main_app.py
)
if errorlevel 1 (
    echo.
    echo Co loi khi chay app. Nhan phim bat ky de dong...
    pause >nul
)
