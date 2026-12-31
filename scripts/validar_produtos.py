#!/usr/bin/env python3
"""
CharmePro — Validador e gravador seguro de `produtos.json`.

Proteções implementadas:
1. Valida estrutura completa, 6 categorias obrigatórias (10 itens únicos por categoria = 60),
   preços positivos, imagens válidas e links reais de afiliado (`https://meli.la/...`) sem duplicatas.
2. Modo `--write-from <candidato.json>`: valida o candidato ANTES de sobrescrever `produtos.json`,
   com gravação atômica (temp + replace) e preservação opcional de `affiliateUrl` já conhecidos
   (`--preserve-existing-links`) para o mesmo `productId` em caso de coleta parcial/erro temporário.
3. Em qualquer erro (arquivo vazio, JSON inválido, resposta parcial, perda de `meli.la` ou preço <= 0),
   encerra com exit code != 0 SEM tocar em `produtos.json`.

Uso:
  python3 scripts/validar_produtos.py --path produtos.json
  python3 scripts/validar_produtos.py --write-from novo_produtos.json --path produtos.json --preserve-existing-links
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

EXPECTED_CATEGORIES = (
    "celulares-e-telefones",
    "eletronicos-audio-e-video",
    "informatica",
    "acessorios-para-veiculos",
    "eletrodomesticos",
    "esportes-e-fitness",
)

EXPECTED_TOTAL = 60
EXPECTED_PER_CATEGORY = 10
AFFILIATE_URL_RE = re.compile(r"^https://meli\.la/[A-Za-z0-9]+$")
IMAGE_URL_RE = re.compile(r"^https://[^\s]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class CatalogValidationError(ValueError):
    """Erro de validação estrutural ou de integridade em produtos.json."""


def is_valid_meli_affiliate_url(url: Any) -> bool:
    return bool(AFFILIATE_URL_RE.match(str(url or "").strip()))


def validate_catalog_data(data: Any) -> dict[str, Any]:
    """Valida todos os invariantes obrigatórios do catálogo CharmePro."""
    if not isinstance(data, dict):
        raise CatalogValidationError("Raiz do JSON deve ser um objeto com 'site', 'categories' e 'products'.")

    if data.get("site") != "CharmePro":
        raise CatalogValidationError(f"Campo 'site' inválido: {data.get('site')!r}")

    updated_at = str(data.get("updatedAt") or "")
    if not DATE_RE.match(updated_at):
        raise CatalogValidationError(f"Campo 'updatedAt' inválido (esperado YYYY-MM-DD): {updated_at!r}")

    categories = data.get("categories")
    if not isinstance(categories, list) or len(categories) != len(EXPECTED_CATEGORIES):
        raise CatalogValidationError(
            f"Esperadas {len(EXPECTED_CATEGORIES)} categorias em 'categories', encontradas {len(categories) if isinstance(categories, list) else 'inválido'}."
        )

    products = data.get("products")
    if not isinstance(products, list) or len(products) != EXPECTED_TOTAL:
        raise CatalogValidationError(
            f"Esperados {EXPECTED_TOTAL} produtos em 'products', encontrados {len(products) if isinstance(products, list) else 'inválido'}."
        )

    if data.get("total") != EXPECTED_TOTAL:
        raise CatalogValidationError(f"Campo 'total' inválido: {data.get('total')!r} (esperado {EXPECTED_TOTAL}).")

    cat_counts: dict[str, int] = {slug: 0 for slug in EXPECTED_CATEGORIES}
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    errors: list[str] = []

    for idx, p in enumerate(products, start=1):
        if not isinstance(p, dict):
            errors.append(f"Item #{idx} não é um objeto válido.")
            continue

        pid = str(p.get("productId") or "").strip()
        if not pid:
            errors.append(f"Item #{idx} sem 'productId'.")
        elif pid in seen_ids:
            errors.append(f"productId duplicado: {pid}")
        else:
            seen_ids.add(pid)

        title = str(p.get("title") or "").strip()
        if len(title) < 5:
            errors.append(f"Título ausente ou curto demais para {pid or f'#{idx}'}.")

        cslug = str(p.get("categorySlug") or "").strip()
        if cslug not in cat_counts:
            errors.append(f"Categoria inesperada em {pid}: {cslug!r}")
        else:
            cat_counts[cslug] += 1

        aff_url = str(p.get("affiliateUrl") or "").strip()
        if not is_valid_meli_affiliate_url(aff_url):
            errors.append(f"affiliateUrl inválido ou sem comissão meli.la em {pid}: {aff_url!r}")
        elif aff_url in seen_urls:
            errors.append(f"affiliateUrl duplicado em {pid}: {aff_url}")
        else:
            seen_urls.add(aff_url)

        img = str(p.get("image") or "").strip()
        if not IMAGE_URL_RE.match(img):
            errors.append(f"Imagem inválida em {pid}: {img!r}")

        extra_imgs = p.get("images")
        if extra_imgs is not None:
            if not isinstance(extra_imgs, list) or len(extra_imgs) == 0:
                errors.append(f"Campo 'images' deve ser uma lista não vazia em {pid}.")
            else:
                for g_idx, g_url in enumerate(extra_imgs, start=1):
                    if not IMAGE_URL_RE.match(str(g_url or "").strip()):
                        errors.append(f"Imagem de galeria #{g_idx} inválida em {pid}: {g_url!r}")

        try:
            price = float(p.get("price"))
        except (TypeError, ValueError):
            price = 0.0
        if price <= 0:
            errors.append(f"Preço inválido (<= 0) em {pid}: {p.get('price')!r}")

        orig = p.get("originalPrice")
        orig_f: float | None = None
        if orig is not None:
            try:
                orig_f = float(orig)
                if orig_f <= 0:
                    errors.append(f"originalPrice inválido (<= 0) em {pid}: {orig!r}")
                    orig_f = None
            except (TypeError, ValueError):
                errors.append(f"originalPrice não numérico em {pid}: {orig!r}")
                orig_f = None

        raw_disc = p.get("discountPercent")
        try:
            disc = int(raw_disc)
            if isinstance(raw_disc, bool) or float(raw_disc) != disc or disc < 0 or disc >= 100:
                raise ValueError("fora da faixa")
        except (TypeError, ValueError):
            errors.append(f"discountPercent inválido em {pid}: {raw_disc!r}")
            disc = None

        if disc is not None and price > 0:
            if orig_f is not None and orig_f > price:
                expected_disc = int(math.floor(((orig_f - price) / orig_f) * 100))
                if abs(disc - expected_disc) > 1:
                    errors.append(
                        f"discountPercent inconsistente em {pid}: informado {disc}%, "
                        f"esperado {expected_disc}% (±1 p.p.) para De {orig_f:.2f} por {price:.2f}"
                    )
            else:
                if orig_f is not None and orig_f <= price:
                    errors.append(f"originalPrice ({orig_f:.2f}) <= price ({price:.2f}) em {pid}; deve ser null quando não há desconto.")
                if disc != 0:
                    errors.append(
                        f"discountPercent deve ser 0 em {pid} quando originalPrice é null ou <= price (informado: {disc}%)."
                    )

    for slug, count in cat_counts.items():
        if count != EXPECTED_PER_CATEGORY:
            errors.append(f"Categoria '{slug}' tem {count} produtos (esperado: {EXPECTED_PER_CATEGORY}).")

    if errors:
        preview = "\n - ".join(errors[:15])
        extra = f"\n ... (+{len(errors) - 15} erros)" if len(errors) > 15 else ""
        raise CatalogValidationError(f"Falha na validação de produtos.json ({len(errors)} erro(s)):\n - {preview}{extra}")

    return {
        "updatedAt": updated_at,
        "total": len(products),
        "categories": cat_counts,
    }


def load_json_strict(path: Path) -> Any:
    if not path.exists():
        raise CatalogValidationError(f"Arquivo não encontrado: {path}")
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise CatalogValidationError(f"Arquivo vazio: {path}")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogValidationError(f"JSON malformado em {path}: {exc}") from exc


def merge_preserved_links(candidate: dict[str, Any], existing_path: Path) -> int:
    """
    Preserva affiliateUrl válido (`meli.la`) e preço anterior para o mesmo `productId`
    caso o candidato tenha sofrido perda pontual de link/preço durante coleta.
    """
    if not existing_path.exists():
        return 0
    try:
        old_data = load_json_strict(existing_path)
    except CatalogValidationError:
        return 0
    old_by_id = {
        str(p.get("productId") or "").strip(): p
        for p in (old_data.get("products") or [])
        if isinstance(p, dict) and str(p.get("productId") or "").strip()
    }
    recovered = 0
    for p in candidate.get("products") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("productId") or "").strip()
        old = old_by_id.get(pid)
        if not old:
            continue
        if not is_valid_meli_affiliate_url(p.get("affiliateUrl")) and is_valid_meli_affiliate_url(old.get("affiliateUrl")):
            p["affiliateUrl"] = old["affiliateUrl"]
            recovered += 1
        try:
            price_ok = float(p.get("price") or 0) > 0
        except (TypeError, ValueError):
            price_ok = False
        if not price_ok and float(old.get("price") or 0) > 0:
            p["price"] = old["price"]
            recovered += 1
    return recovered


def atomic_write_json(target_path: Path, data: dict[str, Any]) -> None:
    """Gravação atômica via arquivo temporário no mesmo diretório + os.replace."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(data, ensure_ascii=False, indent=4) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".produtos_tmp_", suffix=".json", dir=str(target_path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Valida e grava produtos.json com proteção contra corrupção.")
    parser.add_argument("--path", default="produtos.json", help="Caminho do produtos.json alvo.")
    parser.add_argument(
        "--write-from",
        default=None,
        help="Valida este arquivo candidato ANTES de sobrescrever --path de forma atômica.",
    )
    parser.add_argument(
        "--preserve-existing-links",
        action="store_true",
        help="Com --write-from, preserva affiliateUrl/preço de --path para o mesmo productId se faltar no candidato.",
    )
    args = parser.parse_args()

    target = Path(args.path)
    try:
        if args.write_from:
            candidate_path = Path(args.write_from)
            candidate_data = load_json_strict(candidate_path)
            recovered = 0
            if args.preserve_existing_links and isinstance(candidate_data, dict):
                recovered = merge_preserved_links(candidate_data, target)
            summary = validate_catalog_data(candidate_data)
            atomic_write_json(target, candidate_data)
            print(
                f"GRAVACAO SEGURA OK: {target} atualizado atomicamente | "
                f"total={summary['total']} | updatedAt={summary['updatedAt']} | campos_preservados={recovered}"
            )
        else:
            data = load_json_strict(target)
            summary = validate_catalog_data(data)
            print(
                f"VALIDACAO OK: {summary['total']} produtos unicos em 6 categorias (10 por categoria), "
                f"todos os links meli.la validos. updatedAt={summary['updatedAt']}"
            )
        return 0
    except CatalogValidationError as exc:
        print(f"ERRO DE VALIDACAO (produtos.json preservado intacto): {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
