<#
.SYNOPSIS
  Atalho local de conferência diária do CharmePro (resumo em 5 linhas no terminal).
  Por padrão NÃO altera o Git; passe -Pull para autorizar `git pull --ff-only origin main` antes da auditoria.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/resumo_diario.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/resumo_diario.ps1 -Pull
#>

param(
  [switch]$Pull
)

$ErrorActionPreference = 'Stop'
$repoDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

$pyCandidates = @(
  (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
  (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe')
)
$pythonExe = $pyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $pythonExe) { $pythonExe = (Get-Command python).Source }

$gitDir = 'C:\Users\Usuario\AppData\Local\Microsoft\WinGet\Packages\Git.MinGit_Microsoft.Winget.Source_8wekyb3d8bbwe\cmd'
$gitExe = Join-Path $gitDir 'git.exe'
if (-not (Test-Path $gitExe)) {
  $gc = Get-Command git -ErrorAction SilentlyContinue
  if ($gc) { $gitExe = $gc.Source }
}

Push-Location $repoDir
try {
  $pullMsg = 'ignorado (use -Pull para sincronizar origin/main)'
  if ($Pull) {
    if (-not $gitExe -or -not (Test-Path $gitExe)) { throw 'Git nao encontrado.' }
    $pullOut = & $gitExe pull --ff-only origin main 2>&1
    if ($LASTEXITCODE -ne 0) { throw "git pull falhou: $pullOut" }
    $pullMsg = ($pullOut | Select-Object -Last 1).ToString().Trim()
  }

  $auditOut = & $pythonExe (Join-Path $repoDir 'scripts\auditar_ciclo_blog.py') 2>&1
  $auditOk = ($LASTEXITCODE -eq 0)

  $reportPath = Join-Path $repoDir 'logs\auditoria_ultimo_ciclo.md'
  $statusLine = if ($auditOk) { 'PASS' } else { 'FAIL (ver logs/auditoria_ultimo_ciclo.md)' }

  $artDb = Get-Content (Join-Path $repoDir 'blog\artigos.json') -Raw -Encoding UTF8 | ConvertFrom-Json
  $fixedCount = @($artDb.articles | Where-Object { $_.fixed -eq $true }).Count
  $totalCount = $artDb.articles.Count

  $csvDir = Join-Path $repoDir 'exports_ga4'
  $csvFiles = if (Test-Path $csvDir) { @(Get-ChildItem $csvDir -Filter '*.csv') } else { @() }
  $csvMsg = if ($csvFiles.Count -gt 0) {
    $latest = $csvFiles | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    "$($csvFiles.Count) CSV(s) — mais recente: $($latest.Name)"
  } else {
    'nenhum CSV novo em exports_ga4/'
  }

  $taskMsg = 'indisponivel neste contexto'
  try {
    $task = Get-ScheduledTask -TaskName 'CharmePro_Auditoria_Pos_Ciclo_Blog' -ErrorAction SilentlyContinue
    if ($task) {
      $ti = Get-ScheduledTaskInfo -TaskName 'CharmePro_Auditoria_Pos_Ciclo_Blog'
      $taskMsg = "$($task.State) | prox: $($ti.NextRunTime)"
    } else {
      $taskMsg = 'nao registrada'
    }
  } catch {
    $taskMsg = 'indisponivel neste contexto'
  }

  Write-Output "1. Git pull: $pullMsg"
  Write-Output "2. Auditoria pos-ciclo: $statusLine (log: logs/auditoria_ultimo_ciclo.md)"
  Write-Output "3. Blog: $totalCount artigos publicados ($fixedCount fixos protegidos) | 6 hubs + 3 comparativos"
  Write-Output "4. GA4 exports_ga4/: $csvMsg"
  Write-Output "5. Tarefa 09:20 BRT: $taskMsg"

  if (-not $auditOk) { exit 1 }
} finally {
  Pop-Location
}
