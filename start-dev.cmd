@echo off
chcp 65001 >nul 2>&1
echo ============================================
echo   AVV 3.0 - Local Development Launcher
echo ============================================
echo.

echo [0/3] Cleaning up stale processes...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000.*LISTENING"') do (
    echo   Killing stale process on port 8000: PID %%a
    taskkill /PID %%a /F >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173.*LISTENING"') do (
    echo   Killing stale process on port 5173: PID %%a
    taskkill /PID %%a /F >nul 2>&1
)
timeout /t 2 /nobreak >nul

echo.
echo [1/3] Starting Backend API Gateway on port 8000...
start "AVV API Gateway" cmd /k "cd /d %~dp0 && python -m uvicorn src.infrastructure.api_gateway:app --host 127.0.0.1 --port 8000 --reload"
echo   Waiting for backend to start...
timeout /t 5 /nobreak >nul

echo.
echo [2/3] Starting Frontend Vite Dev Server on port 5173...
start "AVV Frontend" cmd /k "cd /d %~dp0frontend && npx vite --port 5173 --host 127.0.0.1"
echo   Waiting for frontend to start...
timeout /t 3 /nobreak >nul

echo.
echo [3/3] Verifying services...
netstat -ano | findstr ":8000.*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo   [OK] Backend API Gateway is running on port 8000
) else (
    echo   [FAIL] Backend API Gateway is NOT running on port 8000
    echo   Check the "AVV API Gateway" window for errors
)
netstat -ano | findstr ":5173.*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo   [OK] Frontend Vite Dev Server is running on port 5173
) else (
    echo   [FAIL] Frontend Vite Dev Server is NOT running on port 5173
    echo   Check the "AVV Frontend" window for errors
)

echo.
echo ============================================
echo   Services Started!
echo ============================================
echo.
echo   Backend API:  http://127.0.0.1:8000
echo   API Docs:     http://127.0.0.1:8000/docs
echo   Frontend:     http://127.0.0.1:5173
echo.
echo   Login: admin / admin
echo   Note: Redis is optional (auto-degrades to in-memory mode)
echo.
echo   Close the CMD windows or press any key to stop all services...
echo ============================================
pause

echo Stopping services...
taskkill /fi "WINDOWTITLE eq AVV API Gateway*" /f >nul 2>&1
taskkill /fi "WINDOWTITLE eq AVV Frontend*" /f >nul 2>&1
echo Done.
