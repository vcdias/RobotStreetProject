@echo off
rem Rotina diaria do MEC-FUND (Fundamental v2, sem IA): sincroniza o Yahoo, processa os pregoes fechados dos dois
rem books, roda a vigilancia de balancos dos books FUND (desk.fundamental.watch), roda o screen do proximo ciclo
rem mensal quando o pregao dele ja fechou (desk.fundamental.agenda) e confere a cadeia de hash do
rem ledger/fundamental.jsonl.
rem Agendada no Agendador de Tarefas do Windows ("RobotStreet - MEC-FUND diaria"): seg-sex 22h30 e sabado 9h30,
rem meia hora depois da rotina do v1.2. Desde 2026-12-08 o "mecfund daily BR" baixa ele mesmo os pregoes da B3
rem (COTAHIST) e o CDI que faltam no cache (mecfund.sync_b3_cdi), entao nao depende mais de o v1.2 ter rodado antes.
rem Se o computador estiver desligado, roda quando ligar. Pregao ja processado nao e processado de novo; pregao sem
rem dado fica esperando a proxima rodada.
setlocal
set "PY=%LOCALAPPDATA%\robotstreet\venv\Scripts\python.exe"
set "LOGDIR=%LOCALAPPDATA%\robotstreet\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmm"') do set "STAMP=%%d"
set "LOG=%LOGDIR%\mecfund_%STAMP%.log"
cd /d "%~dp0.."
set "RC=0"
echo === %DATE% %TIME% mecfund daily BR >> "%LOG%"
"%PY%" -m desk.fundamental.mecfund daily BR >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=%ERRORLEVEL%"
echo === watch BR >> "%LOG%"
"%PY%" -m desk.fundamental.watch BR >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=%ERRORLEVEL%"
echo === mecfund daily US >> "%LOG%"
"%PY%" -m desk.fundamental.mecfund daily US >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=%ERRORLEVEL%"
echo === watch US >> "%LOG%"
"%PY%" -m desk.fundamental.watch US >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=%ERRORLEVEL%"
echo === screen do proximo ciclo mensal, se devido >> "%LOG%"
"%PY%" -m desk.fundamental.agenda screen >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=%ERRORLEVEL%"
echo === ledger-verify fundamental >> "%LOG%"
"%PY%" -c "from desk.ledger import Ledger; e = Ledger('ledger/fundamental.jsonl').read(verify=True); print('cadeia ok,', len(e), 'eventos')" >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=%ERRORLEVEL%"
echo === RC=%RC% >> "%LOG%"
rem Painel de uma pagina (PAINEL.md, desde 2026-12-08): le os logs das duas rotinas e os ledgers e, se nao estiver
rem verde, dispara uma notificacao do Windows. Se o proprio painel falhar, o alerta sai direto.
"%PY%" -m desk.painel --alerta >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0alerta.ps1" -Titulo "RobotStreet" -Mensagem "O painel falhou. Log: %LOG%"
exit /b %RC%
