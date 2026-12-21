@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: start_server.bat path-to-model.gguf [backup-folder]
  exit /b 1
)
if not exist "%~f1" exit /b 1
set "SERVER=%~dp0llama.cpp\build\bin\Release\llama-server.exe"
if not exist "%SERVER%" set "SERVER=%~dp0llama.cpp\build\bin\llama-server.exe"
if not exist "%SERVER%" set "SERVER=%~dp0runtime\llama-server.exe"
if not exist "%SERVER%" (
  echo llama-server.exe not found. Build it or unpack official Windows binaries to runtime.
  exit /b 1
)
set "BACKUP=%~dp0backup"
if not "%~2"=="" set "BACKUP=%~f2"
if not exist "%BACKUP%\cache" mkdir "%BACKUP%\cache"
if not exist "%BACKUP%\cache" exit /b 1
"%SERVER%" -m "%~f1" --host 127.0.0.1 --port 8080 --parallel 1 --cache-ram 0 -c 8192 --jinja --slot-save-path "%BACKUP%\cache" --alias cachebackup
exit /b %errorlevel%
