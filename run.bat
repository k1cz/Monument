@echo off
title Monument Studio
where python >nul 2>nul
if %errorlevel%==0 ( python monument_studio.py ) else ( py monument_studio.py )
pause
