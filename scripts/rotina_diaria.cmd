@echo off
rem Rotina diaria do desk (sem IA): processa os pregoes fechados e confere a cadeia de hash do ledger.
rem Agendada no Agendador de Tarefas do Windows ("RobotStreet - rotina diaria"): seg-sex 22h e sabado 9h.
rem Se o computador estiver desligado, roda quando ligar. Pregao ja processado nao e processado de novo.
setlocal
set "PY=%LOCALAPPDATA%\robotstreet\venv\Scripts\python.exe"
set "LOGDIR=%LOCALAPPDATA%\robotstreet\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmm"') do set "STAMP=%%d"
set "LOG=%LOGDIR%\diaria_%STAMP%.log"
cd /d "%~dp0.."
echo === %DATE% %TIME% desk.py daily --market all >> "%LOG%"
"%PY%" desk.py daily --market all >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
echo === ledger-verify >> "%LOG%"
"%PY%" desk.py ledger-verify >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" if "%RC%"=="0" set "RC=%ERRORLEVEL%"
rem Pontuacao dos tickets e previsoes (desde 2026-12-08): reports/pontuacao_v12.md. Nao muda o codigo de saida.
echo === desk.py score >> "%LOG%"
"%PY%" desk.py score >> "%LOG%" 2>&1
echo === RC=%RC% >> "%LOG%"
if not "%RC%"=="0" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0alerta.ps1" -Titulo "RobotStreet" -Mensagem "Rotina diaria do v1.2 falhou (codigo %RC%). Log: %LOG%"
exit /b %RC%
