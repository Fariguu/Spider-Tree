@echo off
title Spider Tree
cd /d "%~dp0"
start "" pythonw src\gui.py
if errorlevel 1 (
    python src\gui.py
)
