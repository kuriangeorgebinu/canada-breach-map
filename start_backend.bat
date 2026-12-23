@echo off
rem Canada Breach Map backend - one-click local start (no Docker). Double-click this file.
rem Needs: PostgreSQL 16 + PostGIS running locally with the cbm database (see README). Local only: 127.0.0.1.
cd /d "%~dp0"
title Canada Breach Map backend (http://127.0.0.1:8000)
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating the Python environment...
  python -m venv .venv || goto :error
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :error
)
if "%DATABASE_URL%"=="" set DATABASE_URL=postgresql://cbm:cbm@127.0.0.1:5432/cbm
echo.
echo  Canada Breach Map backend
echo  API:  http://127.0.0.1:8000      Docs: http://127.0.0.1:8000/docs
echo  Settings (API key, admin token) come from .env in this folder. Leave this window open; Ctrl+C stops it.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
goto :end
:error
echo Setup failed. Check that Python 3.12 is installed.
:end
pause
