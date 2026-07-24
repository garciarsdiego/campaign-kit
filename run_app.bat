@echo off
rem Campaign Kit — double-click launcher for the FastAPI backend (+ built frontend).
rem Starts uvicorn on http://localhost:8000 and opens the browser there.
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
    echo [Campaign Kit] .venv not found. Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
if not exist ".env" (
    echo [Campaign Kit] .env not found. Copy .env.example to .env and add your API keys.
    pause
    exit /b 1
)
if not exist "frontend\dist" (
    echo [Campaign Kit] frontend\dist not found — the API will serve JSON at "/" only.
    echo [Campaign Kit] Build it first: cd frontend ^&^& npm install ^&^& npm run build
)
start "" http://localhost:8000
.venv\Scripts\python.exe -m uvicorn src.api:app --host 0.0.0.0 --port 8000
