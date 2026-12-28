@echo off
rem Prepara este computador do caixa (PC 1 ou PC 2). Pede permissao de administrador.
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0ajudante-impressao\instalar.ps1\"'"
if errorlevel 1 pause
