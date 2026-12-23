@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -B -c "import main_app,studio_tools,gl_renderer_3d"
if errorlevel 1 goto fail
echo ok > ".venv\skybloom-ready"
echo Cai dat thanh cong. Mo Chay_App_UAV.bat de bat dau.
pause
exit /b 0
:fail
echo Khong the cai dat. Kiem tra Python, ket noi mang va thong bao phia tren.
pause
exit /b 1
