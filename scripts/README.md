# Utilitários Locais — CharmePro Blog & Catálogo

Scripts auxiliares locais para validar `produtos.json`, auditar automaticamente cada ciclo do Blog SEO, checar a fila do CI e gerar ranking de conversão a partir de CSVs do GA4 (`G-5V9TD7VLM9`), sem alterar `firebase.json`, `blog/fixed_baseline.json` ou os 3 artigos fixos.

## 1. Validação atômica de `produtos.json` (com checagem matemática de desconto)

```powershell
# Apenas validar (60 itens únicos, 6 categorias x 10, links https://meli.la/... e consistência de discountPercent ±1 p.p.)
python scripts/validar_produtos.py --path produtos.json

# Validar um candidato ANTES de sobrescrever produtos.json atomicamente
python scripts/validar_produtos.py --write-from novo_produtos.json --path produtos.json --preserve-existing-links
```

## 2. Contingência / Fallback de Deploy Local (quando o GitHub Actions ficar em `queued`)

Os workflows em `.github/workflows/` já usam `concurrency` (`cancel-in-progress: true` no deploy), `timeout-minutes` e `paths-ignore`. Se os runners do GitHub ficarem congestionados em `queued`:

```powershell
# 1. Conferir runs (chamada única — nunca usar gh run watch em loop)
& "$env:LOCALAPPDATA\Programs\gh\bin\gh.exe" run list --limit 5

# 2. Cancelar run preso (se houver)
& "$env:LOCALAPPDATA\Programs\gh\bin\gh.exe" run cancel <RUN_ID>

# 3. Publicar direto pelo Firebase CLI local (sem alterar arquivos do repositório)
& "$env:LOCALAPPDATA\Programs\firebase\firebase.exe" deploy --only hosting --project charmepro-site
```

*(O script `publish_produtos.ps1` também aceita `-FallbackFirebaseDeploy` para executar esse deploy local imediatamente após o push.)*

## 3. Tarefas agendadas locais no Windows (somente leitura/log)

Todas são estritamente locais (sem automação de login/CAPTCHA no Mercado Livre):
- **08:15 BRT (`CharmePro_Check_Manha`):** roda `scripts/check_manha.ps1` e grava `logs/status_manha.md`.
- **09:20 BRT (`CharmePro_Auditoria_Pos_Ciclo_Blog`):** roda `scripts/auditar_ciclo_blog.py` e grava `logs/auditoria_ultimo_ciclo.md` (`PASS`/`FAIL`).
- **Segundas 10:00 BRT (`CharmePro_Ranking_GA4_Semanal`):** roda `scripts/ranking_ga4_semanal.ps1`, executando `rankear_ga4_blog.py` **somente** se houver um `.csv` em `exports_ga4/` mais novo que `logs/ranking_ga4_ultimo.md`.

```powershell
# Registrar / atualizar Check Manhã (08:15) e Ranking GA4 Semanal (seg 10:00)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_tarefas_locais.ps1

# Consultar status das 3 tarefas locais
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_tarefas_locais.ps1 -Status

# Conferência manual rápida em 5 linhas (use -Pull se quiser sincronizar origin/main antes)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/resumo_diario.ps1
```

## 4. Ranking de conversão GA4 (`logs/ranking_ga4_ultimo.md`)

Exporte via **GA4 Explorar** com as colunas obrigatórias `[Caminho da página, Sessões, affiliate_click]` ou `[Caminho da página, Nome do evento, Sessões, Contagem de eventos]` dentro de `exports_ga4/` e execute:

```powershell
python scripts/rankear_ga4_blog.py
```

O script rejeita CSVs sem `Sessões`/`affiliate_click` e nunca sobrescreve `logs/ranking_ga4_ultimo.md` com zeros.
