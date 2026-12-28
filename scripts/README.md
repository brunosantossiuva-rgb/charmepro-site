# Utilitários Locais — CharmePro Blog & Catálogo

Scripts auxiliares locais para validar `produtos.json`, auditar automaticamente cada ciclo do Blog SEO e gerar ranking de conversão a partir de CSVs do GA4 (`G-5V9TD7VLM9`), sem alterar o deploy do Firebase Hosting.

## 1. Auditoria pós-ciclo automática (`logs/auditoria_ultimo_ciclo.md`)

```powershell
python scripts/auditar_ciclo_blog.py
```

- Salva automaticamente o relatório Markdown em `logs/auditoria_ultimo_ciclo.md` (criando `logs/` se necessário).
- Compara os 3 artigos `fixed: true` (`MLB25929487`, `MLB24028629`, `MLB55762063`) contra `blog/fixed_baseline.json`, exige links `https://meli.la/...`, valida `sitemap.xml` (sem duplicatas nem quebras), confirma os 6 hubs + 3 comparativos, `produtos.json` e GA4 único (`G-5V9TD7VLM9`).
- Retorna **PASS** (`exit 0`) ou **FAIL** (`exit 1`, salvando o relatório do erro em `logs/auditoria_ultimo_ciclo.md`).

### Agendar no Windows (todos os dias às 09:20 BRT)

```powershell
# Registrar / atualizar a tarefa agendada diária às 09:20
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1

# Consultar status da tarefa agendada
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1 -Status

# Executar imediatamente para testar
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agendar_auditoria_windows.ps1 -RunNow
```

## 2. Ranking de conversão GA4 (`logs/ranking_ga4_ultimo.md`)

1. Exporte o relatório de páginas/eventos (`Caminho da página`, `Sessões`, `affiliate_click`) do GA4 (`G-5V9TD7VLM9`) em CSV e salve na pasta local `exports_ga4/` (ou passe o caminho do arquivo diretamente).
2. Execute:

```powershell
# Usa automaticamente o CSV mais recente de exports_ga4/ e grava logs/ranking_ga4_ultimo.md
python scripts/rankear_ga4_blog.py

# Ou informando um caminho explícito
python scripts/rankear_ga4_blog.py caminho\para\export_ga4.csv
```

- Agrupa `affiliate_click / sessão` por **Hubs**, **Comparativos** e **Guias individuais** (marcando os 3 `[FIXED]`) e gera os 2 quadrantes de oportunidade (alto clique/sessão + baixo tráfego vs. alto tráfego + baixo clique/sessão).

## 3. Validação e gravação segura de `produtos.json`

```powershell
python scripts/validar_produtos.py --path produtos.json
python scripts/validar_produtos.py --write-from novo_produtos.json --path produtos.json --preserve-existing-links
```
