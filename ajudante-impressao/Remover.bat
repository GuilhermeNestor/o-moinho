@echo off
rem Pede permissao de administrador e roda o remover.ps1 desta pasta.
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0remover.ps1\"'"
if errorlevel 1 pause
