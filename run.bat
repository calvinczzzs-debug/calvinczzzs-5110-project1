@echo off
setlocal enableextensions
REM One-click runner for Windows
REM Usage: run.bat [PORT]

set "SCRIPT_DIR=%~dp0"
set "VENV_DIR=%SCRIPT_DIR%.venv"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8501"

echo [info] Working dir: %SCRIPT_DIR%
echo [info] Using port: %PORT%

REM Prefer py launcher if available
where py >nul 2>&1
if %ERRORLEVEL%==0 (
  set PY=py -3
) else (
  set PY=python
)

if not exist "%VENV_DIR%" (
  echo [info] Creating virtual environment at %VENV_DIR%
  %PY% -m venv "%VENV_DIR%"
)

echo [info] Activating virtual environment
call "%VENV_DIR%\Scripts\activate"

echo [info] Installing requirements
pip install -r "%SCRIPT_DIR%dashboard\requirements.txt"

echo [info] Starting Streamlit app
streamlit run "%SCRIPT_DIR%dashboard\app.py" --server.port %PORT%

endlocal