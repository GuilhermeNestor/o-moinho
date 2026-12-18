@echo off
setlocal
title O Moinho - preparar janela
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys" >nul 2>nul
  if not errorlevel 1 goto com_py
)
python -c "import sys" >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale o Python 3.11 ou mais novo.
  goto falha
)
python iniciar.py
goto resultado

:com_py
py -3 iniciar.py

:resultado
if not errorlevel 1 exit /b 0
:falha
echo Nao foi possivel iniciar O Moinho. Confira as mensagens acima.
pause
exit /b 1
