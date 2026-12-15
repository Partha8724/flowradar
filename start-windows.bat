@echo off
REM FlowRadar one-click start for Windows. Double-click this file.
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
if not exist web\dist\index.html (
  echo Building the web app ^(first time only^)...
  cd web
  call npm install || goto :err
  call npm run build || goto :err
  cd ..
)
cd backend
echo Installing Python packages...
python -m pip install -q -r requirements.txt || goto :err
echo Starting FlowRadar on http://localhost:8080  (close this window to stop)
start "" http://localhost:8080
python -m flowradar
pause
exit /b
:err
echo Something failed. Check that Python and Node.js are installed and try again.
pause
