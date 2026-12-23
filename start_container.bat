@echo off
setlocal
rem Builds the Interview AI image and runs it as a container on http://localhost:8010
rem Usage: start_container.bat [port]

set "NAME=interview-ai"
set "IMAGE=interview-ai:latest"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8010"

cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
  echo Docker is not running. Start Docker Desktop and run this again.
  exit /b 1
)

if not exist ".env" (
  echo No .env file found in %CD%. It holds the OCI credentials the app needs.
  exit /b 1
)

if not exist "data" mkdir "data"

echo Building %IMAGE% ...
docker build -t %IMAGE% .
if errorlevel 1 (
  echo The image failed to build. See the output above.
  exit /b 1
)

rem Replace any earlier container with the same name. Data lives in .\data, so it is kept.
docker rm -f %NAME% >nul 2>&1

echo Starting %NAME% on port %PORT% ...
docker run -d --name %NAME% ^
  -p %PORT%:8000 ^
  --env-file ".env" ^
  -v "%CD%\data:/app/data" ^
  --restart unless-stopped ^
  %IMAGE% >nul
if errorlevel 1 (
  echo The container failed to start. Is port %PORT% already in use?
  exit /b 1
)

echo Waiting for the app to respond ...
for /l %%i in (1,1,30) do (
  curl -s -o nul -f http://localhost:%PORT%/api/config && goto ready
  ping -n 2 127.0.0.1 >nul
)
echo The app did not respond within 30 seconds. Logs:
docker logs --tail 40 %NAME%
exit /b 1

:ready
echo.
echo Interview AI is running:  http://localhost:%PORT%
echo Attempts dashboard:       http://localhost:%PORT%/#dashboard
echo Logs:  docker logs -f %NAME%
echo Stop:  docker stop %NAME%
start "" http://localhost:%PORT%
exit /b 0
