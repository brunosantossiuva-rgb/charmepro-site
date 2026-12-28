<#
.SYNOPSIS
  Registra, consulta, executa ou remove a tarefa agendada no Windows para rodar
  a auditoria pós-ciclo do Blog CharmePro (padrão: todos os dias às 09:20 BRT).

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1 -Status
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1 -RunNow
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1 -Unregister
#>

param(
  [string]$TaskName = 'CharmePro_Auditoria_Pos_Ciclo_Blog',
  [string]$Time = '09:20',
  [switch]$Status,
  [switch]$RunNow,
  [switch]$Unregister
)

$ErrorActionPreference = 'Stop'

$repoDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$auditScript = Join-Path $repoDir 'scripts\auditar_ciclo_blog.py'
$logsDir = Join-Path $repoDir 'logs'

if (-not (Test-Path $auditScript)) {
  throw "Script de auditoria nao encontrado: $auditScript"
}

$pyCandidates = @(
  (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
  (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe')
)
$pythonExe = $pyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $pythonExe) {
  $cmd = Get-Command python -ErrorAction SilentlyContinue
  if ($cmd) { $pythonExe = $cmd.Source }
}
if (-not $pythonExe) {
  throw 'Python 3 nao encontrado no PATH nem em AppData\Local\Programs\Python.'
}

if ($Status) {
  $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  if (-not $t) {
    Write-Output "Tarefa '$TaskName' nao esta registrada."
    exit 0
  }
  $info = Get-ScheduledTaskInfo -TaskName $TaskName
  Write-Output "Tarefa: $($t.TaskName) | Estado: $($t.State)"
  Write-Output "Proxima execucao: $($info.NextRunTime) | Ultima execucao: $($info.LastRunTime) | Ultimo resultado: $($info.LastTaskResult)"
  exit 0
}

if ($Unregister) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Output "Tarefa '$TaskName' removida (se existia)."
  exit 0
}

if ($RunNow) {
  if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory -Path $logsDir -Force | Out-Null }
  Push-Location $repoDir
  try {
    & $pythonExe $auditScript
    exit $LASTEXITCODE
  } finally {
    Pop-Location
  }
}

# Registra ou atualiza tarefa diária no Agendador de Tarefas do Windows (09:20 BRT)
if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory -Path $logsDir -Force | Out-Null }

$action = New-ScheduledTaskAction `
  -Execute $pythonExe `
  -Argument "`"$auditScript`"" `
  -WorkingDirectory $repoDir

$trigger = New-ScheduledTaskTrigger -Daily -At $Time

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Description "Auditoria automatica pos-ciclo do Blog CharmePro (salva logs/auditoria_ultimo_ciclo.md)." `
  -Force | Out-Null

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Output "AGENDAMENTO OK: '$TaskName' configurado diariamente as $Time (horario local/BRT)."
Write-Output "Executavel: $pythonExe `"$auditScript`""
Write-Output "Relatorio gerado em: $(Join-Path $logsDir 'auditoria_ultimo_ciclo.md')"
Write-Output "Proxima execucao: $($info.NextRunTime)"
