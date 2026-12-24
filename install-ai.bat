@echo off
setlocal
title Monument Studio - local AI
cd /d "%~dp0"
echo Installs the optional local AI for content search into the ai-env folder.
echo It needs an NVIDIA card, about 15 GB of disk space and downloads several GB.
echo Your photos stay on this computer.
echo.
where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo No NVIDIA driver was found on this computer.
  goto bad
)
if exist ai-env\ready.txt del ai-env\ready.txt
set PY=py
where python >nul 2>nul
if not errorlevel 1 set PY=python
if not exist ai-env\Scripts\python.exe (
  %PY% -m venv ai-env
  if errorlevel 1 goto bad
)
ai-env\Scripts\python.exe -m pip install --disable-pip-version-check --no-cache-dir -r requirements-ai.txt
if errorlevel 1 goto bad
ai-env\Scripts\python.exe ai_worker.py setup
if errorlevel 1 goto bad
echo ok> ai-env\ready.txt
echo.
echo Done. Go back to Monument Studio, Settings, Content search.
if not "%1"=="auto" pause
exit /b 0
:bad
echo.
echo The installation did not finish. Run install-ai.bat again to continue.
if not "%1"=="auto" pause
exit /b 1
