# Mantém o PC acordado no domingo para as sessões agendadas do app do Claude
# (robotstreet-domingo às 10h e robotstreet-mensal-v2 às 15h), que não acordam o PC sozinhas.
# Disparado pela tarefa "RobotStreet - domingo acordado" (domingo 09:50, acorda o PC, só na tomada).
# Segura a suspensão por inatividade até a hora limite; a tela pode apagar normalmente.
param([string]$Ate = "17:30")

$sig = '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$k = Add-Type -MemberDefinition $sig -Name Power -Namespace RobotStreet -PassThru
$ES_CONTINUOUS = [uint32]2147483648
$ES_SYSTEM_REQUIRED = [uint32]1

$fim = [datetime]::Today.Add([timespan]::Parse($Ate))
$log = Join-Path $env:LOCALAPPDATA "robotstreet\logs\domingo_acordado.log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
Add-Content $log "$(Get-Date -Format s) segurando a suspensao ate $($fim.ToString('s'))"
try {
    [void]$k::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED)
    while ((Get-Date) -lt $fim) { Start-Sleep -Seconds 60 }
} finally {
    [void]$k::SetThreadExecutionState($ES_CONTINUOUS)
    Add-Content $log "$(Get-Date -Format s) liberado"
}
