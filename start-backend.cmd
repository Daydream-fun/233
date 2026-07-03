@echo off
chcp 65001 >nul 2>&1
echo ============================================
echo   AVV 2.0 - Full Backend Launcher
echo ============================================
echo.

echo [0/4] Cleaning up stale processes...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000.*LISTENING"') do (
    echo   Killing stale process on port 8000: PID %%a
    taskkill /PID %%a /F >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":6379.*LISTENING"') do (
    echo   Killing stale process on port 6379: PID %%a
    taskkill /PID %%a /F >nul 2>&1
)
timeout /t 2 /nobreak >nul

echo.
echo [1/4] Starting Redis on port 6379...
start "AVV Redis" cmd /k "cd /d %~dp0redis && redis-server.exe --maxmemory 256mb --maxmemory-policy allkeys-lru"
echo   Waiting for Redis to start...
timeout /t 3 /nobreak >nul

echo.
echo [2/4] Starting Trading Engine (L1-L5)...
start "AVV Trading Engine" cmd /k "cd /d %~dp0 && python -m src.main"
echo   Waiting for Trading Engine to initialize...
timeout /t 5 /nobreak >nul

echo.
echo [3/4] Starting API Gateway on port 8000...
start "AVV API Gateway" cmd /k "cd /d %~dp0 && python -m uvicorn src.infrastructure.api_gateway:app --host 127.0.0.1 --port 8000"
echo   Waiting for API Gateway to start...
timeout /t 5 /nobreak >nul

echo.
echo [4/4] Verifying services...
netstat -ano | findstr ":6379.*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo   [OK] Redis is running on port 6379
) else (
    echo   [WARN] Redis is NOT running on port 6379
)

netstat -ano | findstr ":8000.*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo   [OK] API Gateway is running on port 8000
) else (
    echo   [FAIL] API Gateway is NOT running on port 8000
    echo   Check the "AVV API Gateway" window for errors
)

echo.
echo ============================================
echo   Backend Services Started!
echo ============================================
echo.
echo   Redis:        127.0.0.1:6379
echo   API Gateway:  http://127.0.0.1:8000
echo   API Docs:     http://127.0.0.1:8000/docs
echo.
echo   Login: admin / admin
echo.
echo   Close the CMD windows or press any key to stop all services...
echo ============================================
pause

echo Stopping services...
taskkill /fi "WINDOWTITLE eq AVV Redis*" /f >nul 2>&1
taskkill /fi "WINDOWTITLE eq AVV Trading Engine*" /f >nul 2>&1
taskkill /fi "WINDOWTITLE eq AVV API Gateway*" /f >nul 2>&1
echo Done.