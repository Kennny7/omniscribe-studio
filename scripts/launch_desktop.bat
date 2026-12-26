@echo off
title OmniScribe Studio - One-Click Desktop Launcher
cd /d "%~dp0\.."
echo [OmniScribe Studio] Starting backend gateway and desktop interface...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launch_desktop.ps1"
