# Alerta ativo do RobotStreet: notificacao do Windows e uma linha em %LOCALAPPDATA%\robotstreet\logs\alertas.log.
# Chamado pelo painel (desk/painel.py --alerta) quando o semaforo nao esta verde, e pelas rotinas .cmd se o proprio
# painel falhar. Texto so em ASCII: o PowerShell 5.1 le este arquivo como ANSI.
param([string]$Titulo = "RobotStreet", [string]$Mensagem = "Verifique o PAINEL.md")

$log = Join-Path $env:LOCALAPPDATA "robotstreet\logs\alertas.log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
Add-Content -Path $log -Value "$(Get-Date -Format s) | $Titulo | $Mensagem" -Encoding UTF8

try {
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    $tpl = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
    $txt = $tpl.GetElementsByTagName("text")
    [void]$txt.Item(0).AppendChild($tpl.CreateTextNode($Titulo))
    [void]$txt.Item(1).AppendChild($tpl.CreateTextNode($Mensagem))
    $toast = [Windows.UI.Notifications.ToastNotification]::new($tpl)
    $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($toast)
} catch {
    Add-Content -Path $log -Value "$(Get-Date -Format s) | notificacao falhou: $($_.Exception.Message)" -Encoding UTF8
}
