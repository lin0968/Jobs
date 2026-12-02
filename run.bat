@echo off
rem Run from source (development). End users run LocalChat.exe from the packaged folder instead.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py"
