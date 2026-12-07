@echo off
setlocal
cd /d "%~dp0backend"
if exist "%~dp0venv\Scripts\activate.bat" (
    call "%~dp0venv\Scripts\activate.bat"
) else if exist "%~dp0backend\venv\Scripts\activate.bat" (
    call "%~dp0backend\venv\Scripts\activate.bat"
)
echo.
echo ========================================================
echo  SmartAssist Backend API Server
echo ========================================================
python -c "import socket; ip = socket.gethostbyname(socket.gethostname()); print('  Localhost: http://127.0.0.1:8000\n  Android Emulator: http://10.0.2.2:8000\n  Physical Phone (Same Wi-Fi): http://' + ip + ':8000')"
echo ========================================================
echo.
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --env-file .env
endlocal
