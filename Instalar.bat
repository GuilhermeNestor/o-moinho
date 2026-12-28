@echo off
rem Prepara este computador do caixa (o principal ou um dos outros). Precisa de permissao de administrador.
title O Moinho - instalar
set "PS1=%~dp0ajudante-impressao\instalar.ps1"
if not exist "%PS1%" (
  echo Nao achei a pasta ajudante-impressao. Extraia o .zip inteiro antes de abrir este arquivo.
  pause
  exit /b 1
)
fltmc >nul 2>nul
if errorlevel 1 goto pedir

rem ja e administrador: roda aqui mesmo, sem abrir outra janela
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%"
if errorlevel 1 (
  echo.
  echo O Windows nao deixou o PowerShell rodar. Codigo %errorlevel%. Mande uma foto desta tela.
  pause
)
exit /b

:pedir
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%PS1%\"'"
if errorlevel 1 (
  echo.
  echo Sem permissao. Clique com o botao direito no Instalar.bat e escolha Executar como administrador.
  pause
)
