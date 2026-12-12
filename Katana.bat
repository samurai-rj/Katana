@echo off
rem Abre o Katana (icone perto do relogio, sem janela preta).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Rode o instalar.bat primeiro.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m katana
