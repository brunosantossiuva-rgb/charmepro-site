<#
.SYNOPSIS
  Execucao condicional semanal do ranking GA4 (segundas 10:00 BRT).
  So roda scripts/rankear_ga4_blog.py se houver um arquivo .csv em exports_ga4/
  estritamente mais novo do que logs/ranking_ga4_ultimo.md.
  Nunca acessa conta privada nem sobrescreve logs/ranking_ga4_ultimo.md sem dados validos.
#>

param(
  [switch]$Force
)

$ErrorActionPreference = 'Stop'
$repoDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$exportsDir = Join-Path $repoDir 'exports_ga4'
$logsDir = Join-Path $repoDir 'logs'
$reportPath = Join-Path $logsDir 'ranking_ga4_ultimo.md'
$rankScript = Join-Path $repoDir 'scripts\rankear_ga4_blog.py'

if (-not (Test-Path $exportsDir)) { New-Item -ItemType Directory -Path $exportsDir -Force | Out-Null }
if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory -Path $logsDir -Force | Out-Null }

$latestCsv = Get-ChildItem -Path $exportsDir -Filter '*.csv' -File -ErrorAction SilentlyContinue |
  Sort-Object LastWriteTimeUtc -Descending |
  Select-Object -First 1

if (-not $latestCsv) {
  Write-Output "SKIP: Nenhum arquivo .csv encontrado em '$exportsDir'. Ranking anterior (se existir) preservado."
  exit 0
}

if (-not $Force -and (Test-Path $reportPath)) {
  $reportTime = (Get-Item $reportPath).LastWriteTimeUtc
  if ($latestCsv.LastWriteTimeUtc -le $reportTime) {
    Write-Output "SKIP: CSV mais recente ($($latestCsv.Name)) nao e mais novo que logs/ranking_ga4_ultimo.md. Nada a atualizar."
    exit 0
  }
}

$pyCandidates = @(
  (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
  (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe')
)
$pythonExe = $pyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $pythonExe) { $pythonExe = (Get-Command python).Source }

Push-Location $repoDir
try {
  Write-Output "Novo CSV detectado: $($latestCsv.Name). Executando rankear_ga4_blog.py..."
  & $pythonExe $rankScript $latestCsv.FullName --out $reportPath
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
