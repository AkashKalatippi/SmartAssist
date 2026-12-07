@echo off
echo Starting SmartAssist Development Servers...
start "SmartAssist Backend" cmd /k "call ""%~dp0run_backend.bat"""
start "SmartAssist Frontend" cmd /k "cd /d ""%~dp0frontend"" && npm run dev"
echo Backend and Frontend launched in separate windows.

