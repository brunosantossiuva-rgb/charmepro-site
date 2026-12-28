#!/usr/bin/env python3
"""
CharmePro — Ranking de conversão do Blog SEO a partir de CSV exportado do GA4.

Recursos:
- Tolera comentários `#` do GA4 no topo, BOM UTF-8, separador `,` ou `;`, números no formato
  PT-BR (`1.234`, `12,5%`) ou EN (`1,234`, `12.5%`) e variações de nomes de colunas em PT/EN.
- Suporta tanto CSV em formato largo (colunas: página, sessões, affiliate_click/eventos)
  quanto formato longo com coluna `Nome do evento` / `Event name`.
- Agrupa e calcula `affiliate_click / sessão` separando:
  * Hubs (`/blog/melhores-*.html`)
  * Comparativos (`/blog/comparativo-*.html`)
  * Guias individuais (`/blog/*-guia-de-compra.html`, sinalizando os artigos `fixed: true`)
- Identifica o Top de Oportunidades:
  1) Alto clique/sessão + baixo tráfego -> escalar SEO / distribuição;
  2) Alto tráfego + baixo clique/sessão -> otimizar CTA / oferta / introdução.

Uso:
  python3 scripts/rankear_ga4_blog.py caminho/para/export_ga4.csv
  python3 scripts/rankear_ga4_blog.py caminho/para/export_ga4.csv --min-sessions 10 --out ranking_ga4.md
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import statistics
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
BLOG_DIR = ROOT_DIR / "blog"
BASELINE_PATH = BLOG_DIR / "fixed_baseline.json"
ARTICLES_DB_PATH = BLOG_DIR / "artigos.json"
DEFAULT_EXPORTS_DIR = ROOT_DIR / "exports_ga4"
DEFAULT_REPORT_PATH = ROOT_DIR / "logs" / "ranking_ga4_ultimo.md"
BRASILIA_TZ = timezone(timedelta(hours=-3))

PAGE_COL_CANDIDATES = (
    "caminho da pagina e classe da tela",
    "caminho da pagina",
    "page path and screen class",
    "page path",
    "pagina de destino",
    "landing page",
    "page location",
    "pagina",
    "url",
    "path",
)

SESSIONS_COL_CANDIDATES = (
    "sessoes",
    "sessions",
    "sessoes engajadas",
    "engaged sessions",
)

DIRECT_AFFILIATE_CLICK_CANDIDATES = (
    "affiliate_click",
    "affiliate clicks",
    "cliques de afiliado",
)

EVENT_COUNT_COL_CANDIDATES = (
    "contagem de eventos",
    "event count",
    "eventos",
    "events",
)

EVENT_NAME_COL_CANDIDATES = (
    "nome do evento",
    "event name",
)


def norm_header(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9_]+", " ", s.lower()).strip()
    return re.sub(r"\s+", " ", s)


def parse_number(raw: Any) -> float:
    s = str(raw or "").strip().replace("%", "").replace("\u00a0", "").replace(" ", "")
    if not s or s in ("-", "—", "N/A", "(not set)"):
        return 0.0
    # Detecta formato PT-BR (1.234,56) vs EN (1,234.56) vs inteiro com separador de milhar (1.234)
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) == 3 and parts[0].isdigit():
            s = "".join(parts)
        else:
            s = s.replace(",", ".")
    elif "." in s:
        parts = s.split(".")
        if len(parts) == 2 and len(parts[1]) == 3 and parts[0].isdigit():
            s = "".join(parts)
    try:
        return float(s)
    except ValueError:
        return 0.0


def normalize_page_path(raw: str) -> str:
    val = str(raw or "").strip()
    if not val:
        return ""
    if val.startswith(("http://", "https://")):
        val = urlparse(val).path
    val = val.split("?", 1)[0].split("#", 1)[0].strip()
    if not val.startswith("/"):
        val = "/" + val
    return val


def load_fixed_slugs(root_dir: Path = ROOT_DIR) -> set[str]:
    baseline = root_dir / "blog" / "fixed_baseline.json"
    if baseline.exists():
        try:
            data = json.loads(baseline.read_text(encoding="utf-8"))
            return {str(a["slug"]) for a in (data.get("articles") or []) if a.get("slug")}
        except Exception:
            pass
    art_db = root_dir / "blog" / "artigos.json"
    if art_db.exists():
        try:
            data = json.loads(art_db.read_text(encoding="utf-8"))
            return {str(a["slug"]) for a in (data.get("articles") or []) if a.get("fixed") is True and a.get("slug")}
        except Exception:
            pass
    return set()


def classify_blog_path(path: str) -> str | None:
    if not path.startswith("/blog/"):
        return None
    name = path.removeprefix("/blog/").strip("/")
    if not name or name == "index.html":
        return None
    if name.startswith("melhores-") and name.endswith(".html"):
        return "hub"
    if name.startswith("comparativo-") and name.endswith(".html"):
        return "comparativo"
    if name.endswith("-guia-de-compra.html") or name.endswith(".html"):
        return "guia"
    return None


def find_column(
    headers: list[str],
    candidates: tuple[str, ...],
    exclude: set[str] | None = None,
    exact_only: bool = False,
) -> str | None:
    excl = exclude or set()
    norm_map = {h: norm_header(h) for h in headers if h not in excl}
    for cand in candidates:
        for orig, nh in norm_map.items():
            if nh == cand:
                return orig
    if exact_only:
        return None
    for cand in candidates:
        for orig, nh in norm_map.items():
            if cand in nh:
                return orig
    return None


def load_ga4_csv(csv_path: Path) -> list[dict[str, Any]]:
    raw_text = csv_path.read_text(encoding="utf-8-sig")
    # Remove linhas de comentário/metadados do GA4 (# ...) e linhas vazias iniciais
    content_lines: list[str] = []
    started = False
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not started:
            if not stripped or stripped.startswith("#"):
                continue
            started = True
        if stripped:
            content_lines.append(line)

    if len(content_lines) < 2:
        raise ValueError(f"CSV sem dados suficientes: {csv_path}")

    sample = "\n".join(content_lines[:10])
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ";" if content_lines[0].count(";") > content_lines[0].count(",") else ","

    reader = csv.DictReader(io.StringIO("\n".join(content_lines)), delimiter=delimiter)
    headers = [h for h in (reader.fieldnames or []) if h]
    if not headers:
        raise ValueError("Cabeçalho CSV não encontrado.")

    page_col = find_column(headers, PAGE_COL_CANDIDATES)
    sessions_col = find_column(headers, SESSIONS_COL_CANDIDATES, exclude={page_col} if page_col else set(), exact_only=True)
    event_col = find_column(
        headers,
        EVENT_NAME_COL_CANDIDATES,
        exclude={c for c in (page_col, sessions_col) if c},
        exact_only=True,
    )
    direct_clicks_col = find_column(
        headers,
        DIRECT_AFFILIATE_CLICK_CANDIDATES,
        exclude={c for c in (page_col, sessions_col, event_col) if c},
    )
    event_count_col = (
        find_column(
            headers,
            EVENT_COUNT_COL_CANDIDATES,
            exclude={c for c in (page_col, sessions_col, event_col) if c},
            exact_only=True,
        )
        if event_col
        else None
    )
    clicks_col = direct_clicks_col or event_count_col

    missing: list[str] = []
    if not page_col:
        missing.append("Caminho da página (Page path)")
    if not sessions_col:
        missing.append("Sessões (Sessions)")
    if not direct_clicks_col and not (event_col and event_count_col):
        missing.append("affiliate_click (ou Nome do evento + Contagem de eventos)")

    if missing:
        raise ValueError(
            "CSV incompatível — colunas obrigatórias ausentes: "
            + ", ".join(missing)
            + f". Cabeçalhos encontrados: {headers}. "
            + "Exporte via GA4 Explorar com: [Caminho da página, Sessões, affiliate_click] "
            + "ou [Caminho da página, Nome do evento, Sessões, Contagem de eventos]."
        )

    agg: dict[str, dict[str, Any]] = {}

    for row in reader:
        path = normalize_page_path(row.get(page_col, ""))
        group = classify_blog_path(path)
        if not group:
            continue

        entry = agg.setdefault(
            path,
            {
                "path": path,
                "slug": path.removeprefix("/blog/").removesuffix(".html"),
                "group": group,
                "sessions": 0.0,
                "clicks": 0.0,
            },
        )

        if event_col:
            ev_name = str(row.get(event_col) or "").strip().lower()
            if ev_name == "affiliate_click":
                if clicks_col:
                    entry["clicks"] += parse_number(row.get(clicks_col))
                if sessions_col and entry["sessions"] == 0:
                    entry["sessions"] = max(entry["sessions"], parse_number(row.get(sessions_col)))
            elif ev_name in ("session_start", "page_view", ""):
                if sessions_col:
                    entry["sessions"] = max(entry["sessions"], parse_number(row.get(sessions_col)))
            else:
                if sessions_col:
                    entry["sessions"] = max(entry["sessions"], parse_number(row.get(sessions_col)))
        else:
            if sessions_col:
                entry["sessions"] += parse_number(row.get(sessions_col))
            if clicks_col:
                entry["clicks"] += parse_number(row.get(clicks_col))

    rows = list(agg.values())
    for item in rows:
        sess = item["sessions"]
        item["rate"] = (item["clicks"] / sess) if sess > 0 else 0.0
    return rows


def find_latest_csv(exports_dir: Path) -> Path | None:
    """Retorna o arquivo .csv mais recente dentro da pasta padrão de exportações GA4."""
    exports_dir.mkdir(parents=True, exist_ok=True)
    csv_files = [p for p in exports_dir.glob("*.csv") if p.is_file()]
    if not csv_files:
        return None
    return max(csv_files, key=lambda p: (p.stat().st_mtime, p.name))


def render_ranking_report(
    rows: list[dict[str, Any]],
    fixed_slugs: set[str],
    min_sessions: int = 5,
    top_n: int = 10,
    source_label: str = "",
) -> str:
    now_str = datetime.now(BRASILIA_TZ).isoformat(timespec="seconds")
    if not rows:
        return (
            "# Ranking de Conversão GA4 — Blog CharmePro\n\n"
            f"- **Gerado em (BRT):** {now_str}\n"
            + (f"- **Arquivo CSV:** `{source_label}`\n" if source_label else "")
            + "\nNenhuma página `/blog/*.html` encontrada no CSV informado.\n"
        )

    for r in rows:
        r["is_fixed"] = r["slug"] in fixed_slugs

    group_meta = [
        ("hub", "Hubs de Categoria (`/blog/melhores-*.html`)"),
        ("comparativo", "Comparativos (`/blog/comparativo-*.html`)"),
        ("guia", "Guias Individuais (`/blog/*-guia-de-compra.html`)"),
    ]

    lines = [
        "# Ranking de Conversão GA4 — Blog CharmePro",
        "",
        f"- **Gerado em (BRT):** {now_str}",
    ]
    if source_label:
        lines.append(f"- **Arquivo CSV:** `{source_label}`")
    lines.extend(
        [
            "",
            "## Resumo por Tipo de Página",
            "",
            "| Grupo | Páginas | Sessões | `affiliate_click` | Cliques / Sessão |",
            "|---|---:|---:|---:|---:|",
        ]
    )

    for gkey, glabel in group_meta:
        gitems = [r for r in rows if r["group"] == gkey]
        tsess = sum(r["sessions"] for r in gitems)
        tclicks = sum(r["clicks"] for r in gitems)
        grate = (tclicks / tsess) if tsess > 0 else 0.0
        lines.append(f"| {glabel} | {len(gitems)} | {tsess:.0f} | {tclicks:.0f} | {grate * 100:.2f}% ({grate:.3f}) |")

    for gkey, glabel in group_meta:
        gitems = sorted(
            [r for r in rows if r["group"] == gkey],
            key=lambda x: (x["rate"], x["clicks"], x["sessions"]),
            reverse=True,
        )
        lines.append("")
        lines.append(f"## {glabel}")
        if not gitems:
            lines.append("\n_Sem dados neste grupo no CSV exportado._")
            continue
        lines.extend(
            [
                "",
                "| # | Página | Sessões | `affiliate_click` | Cliques / Sessão |",
                "|---:|---|---:|---:|---:|",
            ]
        )
        for idx, item in enumerate(gitems[:top_n], start=1):
            tag = " `[FIXED]`" if item["is_fixed"] else ""
            lines.append(
                f"| {idx} | `{item['path']}`{tag} | {item['sessions']:.0f} | {item['clicks']:.0f} | "
                f"{item['rate'] * 100:.2f}% ({item['rate']:.3f}) |"
            )

    # Top de Oportunidades
    eligible = [r for r in rows if r["sessions"] >= min_sessions]
    if len(eligible) < 2:
        eligible = [r for r in rows if r["sessions"] > 0]

    lines.append("")
    lines.append("## Top de Oportunidades")

    if len(eligible) >= 2:
        med_sessions = statistics.median(r["sessions"] for r in eligible)
        med_rate = statistics.median(r["rate"] for r in eligible)

        scale_seo = sorted(
            [r for r in eligible if r["rate"] >= med_rate and r["sessions"] < med_sessions and r["clicks"] > 0],
            key=lambda x: (x["rate"], -x["sessions"]),
            reverse=True,
        )[:top_n]

        optimize_cta = sorted(
            [r for r in eligible if r["sessions"] >= med_sessions and r["rate"] < med_rate],
            key=lambda x: (x["sessions"], -x["rate"]),
            reverse=True,
        )[:top_n]

        lines.append(
            f"\n_Critério automático (mediana das {len(eligible)} páginas analisadas): "
            f"mediana de sessões = **{med_sessions:.0f}** | mediana de conversão = **{med_rate * 100:.2f}%**._"
        )

        lines.append("\n### 1. Alto clique/sessão + baixo tráfego (Prioridade: Escalar SEO / links internos / WhatsApp)")
        if scale_seo:
            lines.extend(["", "| Página | Tipo | Sessões | `affiliate_click` | Cliques / Sessão |", "|---|---|---:|---:|---:|"])
            for item in scale_seo:
                tag = " `[FIXED]`" if item["is_fixed"] else ""
                lines.append(
                    f"| `{item['path']}`{tag} | {item['group']} | {item['sessions']:.0f} | {item['clicks']:.0f} | "
                    f"{item['rate'] * 100:.2f}% |"
                )
        else:
            lines.append("\n_Nenhuma página isolada neste quadrante com o filtro atual._")

        lines.append("\n### 2. Alto tráfego + baixo clique/sessão (Prioridade: Melhorar CTA / oferta / introdução)")
        if optimize_cta:
            lines.extend(["", "| Página | Tipo | Sessões | `affiliate_click` | Cliques / Sessão |", "|---|---|---:|---:|---:|"])
            for item in optimize_cta:
                tag = " `[FIXED]`" if item["is_fixed"] else ""
                lines.append(
                    f"| `{item['path']}`{tag} | {item['group']} | {item['sessions']:.0f} | {item['clicks']:.0f} | "
                    f"{item['rate'] * 100:.2f}% |"
                )
        else:
            lines.append("\n_Nenhuma página isolada neste quadrante com o filtro atual._")
    else:
        lines.append("\n_Volume insuficiente de páginas com sessões para calcular medianas de oportunidade._")

    return "\n".join(lines) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="Gera ranking de conversão (affiliate_click / sessão) do Blog CharmePro a partir de CSV do GA4."
    )
    parser.add_argument(
        "csv_file",
        nargs="?",
        default=None,
        help="Caminho para o CSV exportado do GA4. Se omitido, usa o CSV mais recente em exports_ga4/.",
    )
    parser.add_argument(
        "--exports-dir",
        default=str(DEFAULT_EXPORTS_DIR),
        help="Pasta padrão onde procurar o CSV mais recente quando csv_file for omitido (padrão: exports_ga4/).",
    )
    parser.add_argument("--min-sessions", type=int, default=5, help="Mínimo de sessões para entrar no quadrante de oportunidades (padrão: 5).")
    parser.add_argument("--top", type=int, default=10, help="Máximo de páginas exibidas por tabela (padrão: 10).")
    parser.add_argument(
        "--out",
        default=str(DEFAULT_REPORT_PATH),
        help="Arquivo Markdown onde salvar o ranking (padrão: logs/ranking_ga4_ultimo.md).",
    )
    parser.add_argument("--no-file", action="store_true", help="Apenas imprime no console sem gravar arquivo em logs/.")
    args = parser.parse_args()

    if args.csv_file:
        csv_path = Path(args.csv_file)
        if not csv_path.exists():
            print(f"ERRO: Arquivo CSV não encontrado: {csv_path}", file=sys.stderr)
            return 1
    else:
        exports_dir = Path(args.exports_dir)
        csv_path = find_latest_csv(exports_dir)
        if csv_path is None:
            print(
                f"Nenhum arquivo .csv encontrado em '{exports_dir}'. "
                "Exporte o relatório do GA4 em CSV dentro dessa pasta ou passe o caminho do arquivo como argumento.",
                file=sys.stderr,
            )
            return 1

    try:
        rows = load_ga4_csv(csv_path)
    except ValueError as exc:
        print(f"ERRO ao processar CSV do GA4 (ranking anterior preservado): {exc}", file=sys.stderr)
        return 1

    total_sessions = sum(r["sessions"] for r in rows)
    total_clicks = sum(r["clicks"] for r in rows)
    if not rows or total_sessions <= 0 or total_clicks <= 0:
        print(
            f"AVISO: CSV '{csv_path.name}' não possui dados válidos de conversão para /blog/ "
            f"(páginas={len(rows)}, sessões={total_sessions:.0f}, affiliate_click={total_clicks:.0f}). "
            "Arquivo logs/ranking_ga4_ultimo.md NÃO foi sobrescrito com zeros.",
            file=sys.stderr,
        )
        return 1

    fixed_slugs = load_fixed_slugs(ROOT_DIR)
    report = render_ranking_report(
        rows,
        fixed_slugs,
        min_sessions=max(1, args.min_sessions),
        top_n=max(1, args.top),
        source_label=csv_path.name,
    )
    print(report)
    if not args.no_file and args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"Ranking salvo em: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
