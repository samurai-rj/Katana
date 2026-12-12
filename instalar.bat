@echo off
title Katana - instalacao
cd /d "%~dp0"
echo.
echo  ==============================
echo    KATANA - instalacao
echo  ==============================
echo.
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY goto sempython

if exist ".venv\Scripts\python.exe" goto temvenv
echo  [1/2] Criando ambiente Python em .venv ...
%PY% -m venv .venv
if errorlevel 1 goto sempython
goto libs
:temvenv
echo  [1/2] Ambiente .venv ja existe.
:libs
echo  [2/2] Instalando bibliotecas ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto erro
echo  Instalando o RNNoise (filtro de ruido) ...
".venv\Scripts\python.exe" -m pip install pyrnnoise==0.4.6 --no-deps --quiet
if errorlevel 1 goto erro
echo.
echo  Lembrete: o Microfone Limpo precisa do VB-Cable (gratis): https://vb-audio.com/Cable/
echo.
echo  Pronto! Abra o Katana.bat
echo.
pause
exit /b 0

:sempython
echo.
echo  [!] Python nao encontrado. Instale o Python 3.12 ou mais novo em
echo      https://www.python.org/downloads/ marcando "Add python.exe to PATH".
echo.
pause
exit /b 1

:erro
echo.
echo  [!] A instalacao das bibliotecas falhou. Veja a mensagem acima.
echo.
pause
exit /b 1
