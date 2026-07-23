@echo off
rem Campaign Kit — double-click launcher for the review UI.
rem Starts the Streamlit app on http://localhost:8501 and opens the browser.
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\streamlit.exe" (
    echo [Campaign Kit] .venv not found. Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
if not exist ".env" (
    echo [Campaign Kit] .env not found. Copy .env.example to .env and add your API keys.
    pause
    exit /b 1
)
start "" http://localhost:8501
.venv\Scripts\streamlit.exe run app.py --server.headless true --server.port 8501 --browser.gatherUsageStats false
