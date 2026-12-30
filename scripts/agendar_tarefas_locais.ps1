<#
.SYNOPSIS
  Registra ou consulta as tarefas locais complementares do CharmePro no Agendador de Tarefas do Windows:
  - CharmePro_Check_Manha (diario as 08:15 BRT -> logs/status_manha.md)
  - CharmePro_Ranking_GA4_Semanal (segundas as 10:00 BRT -> condicional a CSV mais novo em exports_ga4/)
  Tambem exibe o status da tarefa ja existente CharmePro_Auditoria_Pos_Ciclo_Blog (09:20 BRT).

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_tarefas_locais.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_tarefas_locais.ps1 -Status
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_tarefas_locais.ps1 -Unregister
#>

param(
  [string]$MorningTime = '08:15',
  [string]$WeeklyTime = '10:00',
  [switch]$Status,
  [switch]$Unregister
)

$ErrorActionPreference = 'Stop'
$repoDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$morningScript = Join-Path $repoDir 'scripts\check_manha.ps1'
$weeklyScript = Join-Path $repoDir 'scripts\ranking_ga4_semanal.ps1'

$taskMorning = 'CharmePro_Check_Manha'
$taskWeekly = 'CharmePro_Ranking_GA4_Semanal'
$taskAudit = 'CharmePro_Auditoria_Pos_Ciclo_Blog'

function Show-TaskStatus([string]$name) {
  $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
  if (-not $t) {
    Write-Output "$name : NAO REGISTRADA"
    return
  }
  $info = Get-ScheduledTaskInfo -TaskName $name
  Write-Output "$name | Estado=$($t.State) | Proxima=$($info.NextRunTime) | Ultima=$($info.LastRunTime) | Result=$($info.LastTaskResult)"
}

if ($Status) {
  Show-TaskStatus $taskMorning
  Show-TaskStatus $taskAudit
  Show-TaskStatus $taskWeekly
  exit 0
}

if ($Unregister) {
  Unregister-ScheduledTask -TaskName $taskMorning -Confirm:$false -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $taskWeekly -Confirm:$false -ErrorAction SilentlyContinue
  Write-Output "Tarefas '$taskMorning' e '$taskWeekly' removidas (se existiam). '$taskAudit' preservada."
  exit 0
}

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

# 1. CharmePro_Check_Manha (08:15 BRT diario)
$actMorning = New-ScheduledTaskAction `
  -Execute 'powershell.exe' `
  -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$morningScript`"" `
  -WorkingDirectory $repoDir
$trigMorning = New-ScheduledTaskTrigger -Daily -At $MorningTime

Register-ScheduledTask `
  -TaskName $taskMorning `
  -Action $actMorning `
  -Trigger $trigMorning `
  -Settings $settings `
  -Description 'Check matinal somente leitura do CharmePro (produtos.json + fila unica CI -> logs/status_manha.md).' `
  -Force | Out-Null

# 2. CharmePro_Ranking_GA4_Semanal (segundas 10:00 BRT, condicional a CSV mais novo)
$actWeekly = New-ScheduledTaskAction `
  -Execute 'powershell.exe' `
  -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$weeklyScript`"" `
  -WorkingDirectory $repoDir
$trigWeekly = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At $WeeklyTime

Register-ScheduledTask `
  -TaskName $taskWeekly `
  -Action $actWeekly `
  -Trigger $trigWeekly `
  -Settings $settings `
  -Description 'Ranking GA4 semanal condicional do Blog CharmePro (so roda se houver CSV mais novo em exports_ga4/).' `
  -Force | Out-Null

Write-Output 'AGENDAMENTO LOCAL OK:'
Show-TaskStatus $taskMorning
Show-TaskStatus $taskAudit
Show-TaskStatus $taskWeekly
