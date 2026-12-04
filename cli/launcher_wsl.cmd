@echo off
setlocal
set "DEV=%~dp0..\..\Audion Dev Manager\Start.exe"
if not exist "%DEV%" (
  echo Open WSL in Audion Dev Manager.
  exit /b 1
)
start "" "%DEV%"
