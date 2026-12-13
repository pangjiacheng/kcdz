@echo off
chcp 936 >nul
title Zhangshitong V3.0
cd /d "%~dp0"

echo ================================================
echo   Zhangshitong Inventory Reconciliation V3.0
echo ================================================
echo.

set "PY=python"

rem ---------- 1) locate a Python that already has streamlit ----------
%PY% -c "import streamlit, pandas, openpyxl" >nul 2>nul
if not errorlevel 1 goto :ready

if exist "D:\Anaconda3\python.exe" set "PY=D:\Anaconda3\python.exe"
%PY% -c "import streamlit, pandas, openpyxl" >nul 2>nul
if not errorlevel 1 goto :ready

if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
%PY% -c "import streamlit, pandas, openpyxl" >nul 2>nul
if not errorlevel 1 goto :ready

rem ---------- 2) nothing found: install once ----------
echo [1/2] Dependencies not found. Installing (this may take a few minutes)...
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
    echo [INFO] Retrying with Tsinghua mirror...
    %PY% -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
)
%PY% -c "import streamlit, pandas, openpyxl" >nul 2>nul
if errorlevel 1 (
    echo.
    echo [ERROR] Installation failed. Please run manually:
    echo   python -m pip install streamlit pandas openpyxl xlsxwriter plotly
    echo.
    pause
    exit /b
)
goto :start

:ready
echo [1/2] Dependencies OK  ^(python: %PY%^)
echo       (no installation needed)

:start
echo.
echo [2/2] Starting system...
echo       URL: http://localhost:8501
echo       If 8501 is busy, Streamlit will pick another port - check this window.
echo       Close this window to stop the system.
echo.
echo       The browser will open automatically in a few seconds.
echo.

rem open the default browser after the server is ready
start "" /min cmd /c "timeout /t 6 >nul & start "" http://localhost:8501"

%PY% -m streamlit run app.py

echo.
echo System stopped.
pause
