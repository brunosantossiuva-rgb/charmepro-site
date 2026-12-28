# Utilitários Locais — CharmePro Blog & Catálogo

Scripts auxiliares locais para validar `produtos.json`, auditar cada ciclo do Blog SEO e analisar conversão no GA4 (`G-5V9TD7VLM9`) sem alterar a vitrine ou o deploy do Firebase Hosting.

## 1. Auditoria pós-ciclo (Actions 09:00 BRT ou push em `produtos.json`)

```powershell
python scripts/auditar_ciclo_blog.py
```

O que verifica:
- Cria `blog/fixed_baseline.json` na primeira execução (com os artigos `fixed: true` atuais) e, nas execuções seguintes, compara `affiliateUrl` (`meli.la`), título, `productId` e HTML contra esse baseline.
- Valida `sitemap.xml` (sem duplicatas nem links quebrados), presença dos 6 hubs (`/blog/melhores-*.html`) e 3 comparativos (`/blog/comparativo-*.html`), integridade de `produtos.json` e GA4 único (`G-5V9TD7VLM9`).
- Retorna **PASS** (`exit 0`) ou **FAIL** (`exit 1`). Para salvar em arquivo:

```powershell
python scripts/auditar_ciclo_blog.py --out relatorio_auditoria.md
```

## 2. Ranking de conversão a partir de CSV do GA4

No Google Analytics 4 (`G-5V9TD7VLM9`), abra **Relatórios → Engajamento → Páginas e telas** (ou uma Exploração com **Caminho da página**, **Sessões** e contagem do evento `affiliate_click`) e exporte como **CSV**. Depois execute:

```powershell
python scripts/rankear_ga4_blog.py caminho\para\export_ga4.csv
```

Opções úteis:
- `--min-sessions 10` — filtra páginas com menos de 10 sessões nos quadrantes de oportunidade.
- `--out ranking_ga4.md` — salva o relatório em Markdown.

O script agrupa automaticamente **Hubs**, **Comparativos** e **Guias individuais** (marcando os 3 artigos `[FIXED]`) e destaca:
1. **Alto clique/sessão + baixo tráfego** (prioridade para escalar SEO/distribuição);
2. **Alto tráfego + baixo clique/sessão** (prioridade para otimizar CTA/oferta).

## 3. Validação e gravação segura de `produtos.json`

```powershell
# Apenas validar
python scripts/validar_produtos.py --path produtos.json

# Validar um arquivo candidato ANTES de sobrescrever produtos.json (preservando links meli.la anteriores se necessário)
python scripts/validar_produtos.py --write-from novo_produtos.json --path produtos.json --preserve-existing-links
```
