#!/usr/bin/env python3
"""
CharmePro — Auditoria pós-ciclo do Blog SEO (Actions 09:00 BRT / push em produtos.json).

Verificações executadas:
1. Baseline dos artigos fixos (`blog/fixed_baseline.json`):
   - Na primeira execução (se o arquivo não existir), cria o snapshot com os artigos `fixed: true`
     atuais em `blog/artigos.json`.
   - Nas execuções seguintes, compara `affiliateUrl` (`https://meli.la/...`), `title`, `productId`,
     flag `fixed: true` e presença do link no HTML publicado contra o baseline.
2. Sitemap, hubs, comparativos e links internos:
   - Valida `sitemap.xml` sem URLs duplicadas e sem arquivos inexistentes.
   - Confirma presença dos 6 hubs estáticos (`/blog/melhores-*.html`) e 3 comparativos
     (`/blog/comparativo-*.html`) no disco e no `sitemap.xml`.
   - Valida links internos locais em todos os HTMLs de `/blog/` (0 links quebrados).
3. Integridade do catálogo e rastreamento:
   - Valida `produtos.json` via `validar_produtos.py` (60 itens, 6 categorias × 10, links `meli.la`).
   - Confirma tag GA4 única (`G-5V9TD7VLM9`) em `index.html` e em todas as páginas de `/blog/`.

Uso:
  python3 scripts/auditar_ciclo_blog.py
  python3 scripts/auditar_ciclo_blog.py --out relatorio_auditoria.md
  python3 scripts/auditar_ciclo_blog.py --update-baseline
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
BLOG_DIR = ROOT_DIR / "blog"
ARTICLES_DB_PATH = BLOG_DIR / "artigos.json"
BASELINE_PATH = BLOG_DIR / "fixed_baseline.json"
SITEMAP_PATH = ROOT_DIR / "sitemap.xml"
PRODUCTS_PATH = ROOT_DIR / "produtos.json"
LOG_DIR = ROOT_DIR / "logs"
DEFAULT_REPORT_PATH = LOG_DIR / "auditoria_ultimo_ciclo.md"
HOME_PATH = ROOT_DIR / "index.html"

SITE_URL = "https://charmepro.com.br"
GA4_ID = "G-5V9TD7VLM9"
BRASILIA_TZ = timezone(timedelta(hours=-3))
MELI_RE = re.compile(r"^https://meli\.la/[A-Za-z0-9]+$")

REQUIRED_HUBS = (
    "melhores-celulares-custo-beneficio.html",
    "melhores-fones-e-audio.html",
    "melhores-ofertas-informatica-e-games.html",
    "melhores-acessorios-para-veiculos.html",
    "melhores-eletrodomesticos-custo-beneficio.html",
    "melhores-suplementos-fitness.html",
)

REQUIRED_COMPARATIVES = (
    "comparativo-celulares-custo-beneficio.html",
    "comparativo-fones-e-audio-bluetooth.html",
    "comparativo-suplementos-creatina-e-fitness.html",
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validar_produtos as vp  # noqa: E402


def now_brt_iso() -> str:
    return datetime.now(BRASILIA_TZ).isoformat(timespec="seconds")


def build_fixed_snapshot(articles: list[dict[str, Any]]) -> dict[str, Any]:
    fixed_items = []
    for art in articles:
        if art.get("fixed") is True:
            fixed_items.append(
                {
                    "slug": str(art["slug"]),
                    "productId": str(art["productId"]),
                    "title": str(art["title"]),
                    "shortName": str(art.get("shortName") or ""),
                    "categorySlug": str(art.get("categorySlug") or ""),
                    "affiliateUrl": str(art["affiliateUrl"]).strip(),
                }
            )
    fixed_items.sort(key=lambda x: x["slug"])
    return {
        "site": "CharmePro",
        "createdAt": now_brt_iso(),
        "totalFixed": len(fixed_items),
        "articles": fixed_items,
    }


def check_fixed_baseline(
    articles_db: dict[str, Any],
    blog_dir: Path,
    baseline_path: Path,
    update_baseline: bool = False,
) -> tuple[bool, str, list[str]]:
    articles = articles_db.get("articles") or []
    by_slug = {str(a.get("slug")): a for a in articles if isinstance(a, dict)}
    details: list[str] = []

    if update_baseline or not baseline_path.exists():
        snap = build_fixed_snapshot(articles)
        if snap["totalFixed"] == 0:
            return False, "Nenhum artigo fixed: true encontrado para criar baseline.", details
        baseline_path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        action = "Baseline atualizado" if update_baseline else "Baseline inicial criado"
        details.append(f"{action} em `{baseline_path.relative_to(ROOT_DIR).as_posix()}` com {snap['totalFixed']} artigos fixos:")
        for item in snap["articles"]:
            details.append(f"- `{item['slug']}` | `{item['productId']}` | `{item['affiliateUrl']}`")
        return True, f"{action} ({snap['totalFixed']} artigos fixos registrados)", details

    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    base_items = baseline.get("articles") or []
    divergences: list[str] = []

    for base in base_items:
        slug = str(base["slug"])
        cur = by_slug.get(slug)
        if cur is None:
            divergences.append(f"Artigo fixo ausente em artigos.json: `{slug}`")
            continue
        if cur.get("fixed") is not True:
            divergences.append(f"`{slug}` perdeu a flag `fixed: true` (valor atual: {cur.get('fixed')!r})")
        if str(cur.get("productId")) != str(base["productId"]):
            divergences.append(f"`{slug}` mudou productId: `{base['productId']}` -> `{cur.get('productId')}`")
        cur_url = str(cur.get("affiliateUrl") or "").strip()
        if not MELI_RE.match(cur_url):
            divergences.append(f"`{slug}` com affiliateUrl inválido (não meli.la): `{cur_url}`")
        elif cur_url != str(base["affiliateUrl"]).strip():
            divergences.append(f"`{slug}` divergiu em affiliateUrl: `{base['affiliateUrl']}` -> `{cur_url}`")
        if str(cur.get("title") or "") != str(base["title"]):
            divergences.append(f"`{slug}` divergiu em título:\n  - baseline: {base['title']}\n  - atual: {cur.get('title')}")

        html_path = blog_dir / f"{slug}.html"
        if not html_path.exists():
            divergences.append(f"HTML do artigo fixo ausente no disco: `blog/{slug}.html`")
        else:
            html_txt = html_path.read_text(encoding="utf-8")
            if f'href="{base["affiliateUrl"]}"' not in html_txt:
                divergences.append(f"HTML `blog/{slug}.html` não contém o link de afiliado baseline `{base['affiliateUrl']}`")

    for p in articles_db.get("articles") or []:
        if not isinstance(p, dict):
            continue
        url = str(p.get("affiliateUrl") or "").strip()
        if not MELI_RE.match(url):
            divergences.append(f"Artigo `{p.get('slug')}` com affiliateUrl fora de meli.la: `{url}`")

    if divergences:
        return False, f"{len(divergences)} divergência(s) nos artigos fixos/links", divergences

    details.append(f"Todos os {len(base_items)} artigos fixos conferem 100% com `{baseline_path.name}` (productId, título, `meli.la` e HTML).")
    details.append(f"Todos os {len(articles)} artigos em `blog/artigos.json` possuem `affiliateUrl` no padrão `https://meli.la/...`.")
    return True, f"{len(base_items)}/{len(base_items)} artigos fixos íntegros", details


def check_sitemap_and_pages(
    root_dir: Path,
    blog_dir: Path,
    sitemap_path: Path,
) -> tuple[bool, str, list[str]]:
    issues: list[str] = []
    if not sitemap_path.exists():
        return False, "sitemap.xml ausente", ["Arquivo `sitemap.xml` não encontrado."]

    try:
        tree = ET.fromstring(sitemap_path.read_text(encoding="utf-8"))
    except ET.ParseError as exc:
        return False, "sitemap.xml malformado", [f"Erro XML: {exc}"]

    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text.strip() for el in tree.findall("sm:url/sm:loc", ns) if el.text]
    seen: set[str] = set()
    dups: list[str] = []
    for u in locs:
        if u in seen:
            dups.append(u)
        seen.add(u)
    if dups:
        issues.append(f"URLs duplicadas no sitemap.xml: {', '.join(dups)}")

    # Verifica se todos os arquivos do sitemap existem no disco
    for u in seen:
        if u in (f"{SITE_URL}/", f"{SITE_URL}/blog/"):
            continue
        if u.startswith(f"{SITE_URL}/blog/"):
            fname = u.removeprefix(f"{SITE_URL}/blog/")
            if not (blog_dir / fname).exists():
                issues.append(f"URL quebrada no sitemap.xml (arquivo ausente): `{u}`")
        else:
            issues.append(f"URL inesperada fora do padrão no sitemap.xml: `{u}`")

    # Confirma presença dos 6 hubs + 3 comparativos no disco e no sitemap
    for hub in REQUIRED_HUBS:
        if not (blog_dir / hub).exists():
            issues.append(f"Hub obrigatório ausente no disco: `blog/{hub}`")
        if f"{SITE_URL}/blog/{hub}" not in seen:
            issues.append(f"Hub obrigatório ausente no sitemap.xml: `{SITE_URL}/blog/{hub}`")

    for comp in REQUIRED_COMPARATIVES:
        if not (blog_dir / comp).exists():
            issues.append(f"Comparativo obrigatório ausente no disco: `blog/{comp}`")
        if f"{SITE_URL}/blog/{comp}" not in seen:
            issues.append(f"Comparativo obrigatório ausente no sitemap.xml: `{SITE_URL}/blog/{comp}`")

    # Verifica órfãos (HTML em blog/ fora do sitemap) e links internos quebrados
    html_files = sorted(blog_dir.glob("*.html"))
    for hf in html_files:
        if hf.name != "index.html" and f"{SITE_URL}/blog/{hf.name}" not in seen:
            issues.append(f"Página órfã (fora do sitemap.xml): `blog/{hf.name}`")
        txt = hf.read_text(encoding="utf-8")
        for href in re.findall(r'href="([^"]+)"', txt):
            if href.startswith(("http://", "https://", "#", "data:")):
                continue
            clean = href.split("?")[0].split("#")[0]
            if clean in ("/", "/blog/", "/sitemap.xml"):
                continue
            target = (root_dir / clean.lstrip("/")) if clean.startswith("/") else (hf.parent / clean)
            if not target.exists():
                issues.append(f"Link interno quebrado `{href}` em `blog/{hf.name}`")

    if issues:
        return False, f"{len(issues)} problema(s) em sitemap/hubs/links", issues

    details = [
        f"`sitemap.xml`: {len(locs)} URLs únicas, 0 duplicatas, 0 órfãs.",
        f"6/6 hubs estáticos e 3/3 comparativos presentes no disco e no sitemap.",
        f"0 links internos quebrados nos {len(html_files)} arquivos HTML de `/blog/`.",
    ]
    return True, f"{len(locs)} URLs válidas, 6 hubs + 3 comparativos OK, 0 links quebrados", details


def check_catalog_and_ga4(
    products_path: Path,
    home_path: Path,
    blog_dir: Path,
) -> tuple[bool, str, list[str]]:
    issues: list[str] = []
    details: list[str] = []

    try:
        data = vp.load_json_strict(products_path)
        summary = vp.validate_catalog_data(data)
        details.append(f"`produtos.json` íntegro: {summary['total']} produtos únicos em 6 categorias (`updatedAt={summary['updatedAt']}`).")
    except vp.CatalogValidationError as exc:
        issues.append(str(exc))

    pages_to_check = [home_path] + sorted(blog_dir.glob("*.html"))
    ga4_errors: list[str] = []
    for p in pages_to_check:
        if not p.exists():
            ga4_errors.append(f"Arquivo ausente: {p.name}")
            continue
        cnt = p.read_text(encoding="utf-8").count(GA4_ID)
        if cnt != 2:  # 1 no script src + 1 no gtag('config', ...)
            ga4_errors.append(f"`{p.relative_to(ROOT_DIR).as_posix()}` tem {cnt} ocorrências de {GA4_ID} (esperado: 2)")

    if ga4_errors:
        issues.extend(ga4_errors)
    else:
        details.append(f"GA4 `{GA4_ID}` único e intacto em todas as {len(pages_to_check)} páginas HTML (home + blog).")

    if issues:
        return False, f"{len(issues)} erro(s) em catálogo/GA4", issues
    return True, f"produtos.json OK e GA4 único em {len(pages_to_check)} páginas", details


def check_editorial_hygiene(
    articles_db: dict[str, Any],
    home_path: Path,
    blog_dir: Path,
) -> tuple[bool, str, list[str]]:
    """Blindagem contra regressões de marca, resumos genéricos, concordância e vírgulas coladas."""
    fixed_slugs = {
        str(a.get("slug"))
        for a in (articles_db.get("articles") or [])
        if isinstance(a, dict) and a.get("fixed") is True
    }
    forbidden_terms = (
        "Curadoria Oficial",
        "Afiliado Autorizado",
        "Análise prática de ",
        "— guia CharmePro",
        "para quem o Creatina",
        "H02D,Modo",
        "Macias,Microfone",
    )
    glued_comma_re = re.compile(r"[A-Za-z0-9À-ÿ],[A-ZÀ-Ý][a-zà-ÿ]{2,}")

    pages = [home_path] + [
        p for p in sorted(blog_dir.glob("*.html")) if p.stem not in fixed_slugs
    ]
    issues: list[str] = []
    for p in pages:
        if not p.exists():
            continue
        raw = p.read_text(encoding="utf-8")
        low = raw.lower()
        rel = p.relative_to(ROOT_DIR).as_posix()
        for term in forbidden_terms:
            if term.lower() in low:
                issues.append(f"`{rel}` contém termo bloqueado: `{term}`")
        # Remove scripts/styles antes de checar vírgulas coladas no texto editorial
        no_code = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
        no_tags = re.sub(r"<[^>]+>", " ", no_code)
        glued = sorted(set(glued_comma_re.findall(no_tags)))
        if glued:
            issues.append(f"`{rel}` contém vírgula sem espaço: {', '.join(glued[:5])}")

    if issues:
        return False, f"{len(issues)} regressão(ões) editorial(is) detectada(s)", issues
    return (
        True,
        f"0 regressões de marca, copy ou pontuação em {len(pages)} páginas",
        [f"Verificadas {len(pages)} páginas (home + blog não fixo): 0 termos bloqueados e 0 vírgulas coladas."],
    )


def run_audit(
    root_dir: Path = ROOT_DIR,
    update_baseline: bool = False,
) -> tuple[bool, str]:
    blog_dir = root_dir / "blog"
    articles_db = json.loads((blog_dir / "artigos.json").read_text(encoding="utf-8"))

    checks = [
        ("Artigos fixos vs. baseline", check_fixed_baseline(articles_db, blog_dir, blog_dir / "fixed_baseline.json", update_baseline)),
        ("Sitemap, 6 hubs, 3 comparativos e links internos", check_sitemap_and_pages(root_dir, blog_dir, root_dir / "sitemap.xml")),
        ("Integridade de produtos.json e GA4", check_catalog_and_ga4(root_dir / "produtos.json", root_dir / "index.html", blog_dir)),
        ("Higiene editorial e blindagem contra regressão", check_editorial_hygiene(articles_db, root_dir / "index.html", blog_dir)),
    ]

    all_ok = all(ok for _, (ok, _, _) in checks)
    overall = "PASS" if all_ok else "FAIL"

    lines = [
        f"# Auditoria Pós-Ciclo CharmePro — **{overall}**",
        "",
        f"- **Data/Hora (BRT):** {now_brt_iso()}",
        f"- **Total de artigos em `blog/artigos.json`:** {articles_db.get('total', len(articles_db.get('articles') or []))}",
        "",
        "| Verificação | Status | Resumo |",
        "|---|---|---|",
    ]
    for name, (ok, summary, _) in checks:
        badge = "PASS" if ok else "FAIL"
        lines.append(f"| {name} | **{badge}** | {summary} |")

    lines.append("")
    lines.append("## Detalhes")
    for name, (ok, _, detail_list) in checks:
        lines.append(f"\n### {name} ({'PASS' if ok else 'FAIL'})")
        for item in detail_list:
            prefix = "" if item.startswith("- ") else "- "
            lines.append(f"{prefix}{item}")

    return all_ok, "\n".join(lines) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Audita artigos fixos, sitemap, hubs, comparativos e GA4 após cada ciclo.")
    parser.add_argument("--update-baseline", action="store_true", help="Recria blog/fixed_baseline.json a partir dos artigos fixed: true atuais.")
    parser.add_argument(
        "--out",
        default=str(DEFAULT_REPORT_PATH),
        help="Caminho do relatório Markdown salvo automaticamente (padrão: logs/auditoria_ultimo_ciclo.md).",
    )
    parser.add_argument("--no-file", action="store_true", help="Apenas imprime no console sem gravar arquivo em logs/.")
    args = parser.parse_args()

    ok, report = run_audit(ROOT_DIR, update_baseline=args.update_baseline)
    print(report)
    if not args.no_file and args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"Relatório salvo em: {out_path}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
