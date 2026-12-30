<#
.SYNOPSIS
  Checagem matinal somente leitura do CharmePro (08:15 BRT).
  Verifica se produtos.json já está com a data de hoje (BRT) e faz uma consulta única
  (sem loops de gh run watch) nos workflows do GitHub Actions, gravando logs/status_manha.md.
  Nunca executa login, scraping nem tenta contornar CAPTCHA.
#>

$ErrorActionPreference = 'Stop'
$repoDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$logsDir = Join-Path $repoDir 'logs'
$outPath = Join-Path $logsDir 'status_manha.md'
$prodPath = Join-Path $repoDir 'produtos.json'

if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory -Path $logsDir -Force | Out-Null }

$brtZone = [System.TimeZoneInfo]::FindSystemTimeZoneById('E. South America Standard Time')
$nowBrt = [System.TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $brtZone)
$todayIso = $nowBrt.ToString('yyyy-MM-dd')
$nowIso = $nowBrt.ToString('yyyy-MM-ddTHH:mm:ss-03:00')

# 1. Checagem de produtos.json (somente leitura)
$prodStatus = 'ERRO'
$prodDetail = 'produtos.json nao encontrado'
$needsUpdate = $true
if (Test-Path $prodPath) {
  try {
    $raw = [System.IO.File]::ReadAllText($prodPath, [System.Text.UTF8Encoding]::new($false))
    $data = $raw | ConvertFrom-Json
    $up = [string]$data.updatedAt
    $cnt = @($data.products).Count
    if ($up -eq $todayIso -and $cnt -eq 60) {
      $prodStatus = 'ATUALIZADO'
      $prodDetail = "updatedAt=$up | total=$cnt produtos (em dia para hoje)"
      $needsUpdate = $false
    } else {
      $prodStatus = 'PENDENTE'
      $prodDetail = "updatedAt=$up (hoje=$todayIso) | total=$cnt produtos — conferir sessao Mercado Livre e rodar coleta assistida"
    }
  } catch {
    $prodStatus = 'ERRO'
    $prodDetail = "Falha ao ler produtos.json: $($_.Exception.Message)"
  }
}

# 2. Checagem unica do GitHub Actions (sem loop de gh run watch)
$ghExe = Join-Path $env:LOCALAPPDATA 'Programs\gh\bin\gh.exe'
$ciStatus = 'INDISPONIVEL'
$ciLines = @()
$fallbackHint = $false

if (Test-Path $ghExe) {
  try {
    Push-Location $repoDir
    try {
      $json = & $ghExe run list --limit 8 --json databaseId,workflowName,status,conclusion,createdAt 2>$null
      if ($LASTEXITCODE -eq 0 -and $json) {
        $runs = $json | ConvertFrom-Json
        $stuck = @($runs | Where-Object { $_.status -in @('queued', 'in_progress', 'waiting', 'pending', 'requested') })
        if ($stuck.Count -eq 0) {
          $ciStatus = 'FILA LIMPA'
          $last = $runs | Select-Object -First 1
          if ($last) {
            $ciLines += "- Ultimo run: ``#$($last.databaseId)`` ($($last.workflowName)) — ``$($last.status) / $($last.conclusion)``"
          }
        } else {
          $ciStatus = "PENDENTE ($($stuck.Count) na fila)"
          foreach ($s in $stuck) {
            $ageMin = [math]::Round(([DateTime]::UtcNow - [DateTime]::Parse($s.createdAt).ToUniversalTime()).TotalMinutes, 1)
            $ciLines += "- ``#$($s.databaseId)`` ($($s.workflowName)): ``$($s.status)`` ha ${ageMin} min"
            if ($ageMin -ge 15) { $fallbackHint = $true }
          }
        }
      } else {
        $ciLines += '- Nao foi possivel consultar gh run list (verifique autenticacao/rede).'
      }
    } finally {
      Pop-Location
    }
  } catch {
    $ciLines += "- Erro ao consultar GitHub CLI: $($_.Exception.Message)"
  }
} else {
  $ciLines += '- GitHub CLI (gh.exe) nao encontrado no caminho padrao.'
}

$md = New-Object System.Collections.Generic.List[string]
$md.Add("# Check Matinal CharmePro — $todayIso")
$md.Add('')
$md.Add("- **Executado em (BRT):** $nowIso")
$md.Add("- **Catalogo (`produtos.json`):** **$prodStatus** — $prodDetail")
$md.Add("- **GitHub Actions (checagem unica):** **$ciStatus**")
foreach ($l in $ciLines) { $md.Add("  $l") }

if ($needsUpdate) {
  $md.Add('')
  $md.Add('## Acao sugerida (semi-automatica)')
  $md.Add('- Confirme se a sessao de afiliado do Mercado Livre esta logada e execute a coleta assistida de `produtos.json` para hoje.')
}

if ($fallbackHint) {
  $md.Add('')
  $md.Add('## Contingencia (fila presa > 15 min no GitHub Actions)')
  $md.Add('- Cancele o run preso com `gh run cancel <ID>` e publique direto pelo Firebase CLI local:')
  $md.Add('```powershell')
  $md.Add('& "$env:LOCALAPPDATA\Programs\firebase\firebase.exe" deploy --only hosting --project charmepro-site')
  $md.Add('```')
}

[System.IO.File]::WriteAllText($outPath, ($md -join "`n") + "`n", [System.Text.UTF8Encoding]::new($false))
Write-Output ($md -join "`n")
Write-Output "Log salvo em: $outPath"
