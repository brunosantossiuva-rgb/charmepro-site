#!/usr/bin/env python3
"""
CharmePro — Coletor local de ofertas via Google Chrome Desktop (perfil persistente).

Usa o Google Chrome desktop real (1366x900) para evitar o redirecionamento `meli://`
do navegador webview integrado, mantendo sua sessão de afiliado do Mercado Livre
salva fora do repositório em `%LOCALAPPDATA%\\CharmePro\\ml-affiliate-profile`.

Segurança e transparência:
- Nunca tenta burlar login, CAPTCHA ou verificação de segurança: se o Mercado Livre
  exibir verificação ou pedir login, o script pausa imediatamente sem sobrescrever
  `produtos.json` nem publicar nada.
- Só grava `produtos.json` após validação atômica por `scripts/validar_produtos.py`
  (60 itens únicos, 6 categorias × 10, descontos consistentes, links `https://meli.la/...`).

Uso:
  # 1. Autenticar 1 vez na conta de afiliado do Mercado Livre (abre Chrome desktop):
  python scripts/atualizar_ofertas_chrome.py --login

  # 2. Coletar as 60 ofertas reais (preço da oferta aberta + até 5 fotos -O.webp + link meli.la)
  #    e atualizar produtos.json localmente (sem push):
  python scripts/atualizar_ofertas_chrome.py

  # 3. Coletar, validar, sincronizar todo o blog (inclusive preços dos fixos), auditar e publicar:
  python scripts/atualizar_ofertas_chrome.py --publish
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BRASILIA_TZ = timezone(timedelta(hours=-3))
ROOT_DIR = Path(__file__).resolve().parent.parent
PRODUCTS_PATH = ROOT_DIR / "produtos.json"
LOG_DIR = ROOT_DIR / "logs"
CANDIDATE_PATH = LOG_DIR / "produtos_candidato.json"
DEFAULT_PROFILE_DIR = Path(
    os.environ.get(
        "CHARMEPRO_ML_PROFILE",
        str(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "CharmePro" / "ml-affiliate-profile"),
    )
)
VALIDATE_PS1 = Path(r"C:\Users\Usuario\.gemini\config\sidecars\charmepro-atualizacao-diaria\validate_produtos.ps1")
PUBLISH_PS1 = Path(r"C:\Users\Usuario\.gemini\config\sidecars\charmepro-atualizacao-diaria\publish_produtos.ps1")

CATEGORIES: list[dict[str, Any]] = [
    {
        "slug": "celulares-e-telefones",
        "name": "Celulares e Telefones",
        "shortLabel": "CELULARES",
        "badgeTheme": "blue",
        "featured": True,
        "order": 1,
        "url": "https://www.mercadolivre.com.br/mais-vendidos/MLB1051",
    },
    {
        "slug": "eletronicos-audio-e-video",
        "name": "Eletrônicos, Áudio e Vídeo",
        "shortLabel": "ELETRÔNICOS",
        "badgeTheme": "indigo",
        "featured": False,
        "order": 2,
        "url": "https://www.mercadolivre.com.br/mais-vendidos/MLB1000",
    },
    {
        "slug": "informatica",
        "name": "Informática",
        "shortLabel": "INFORMÁTICA",
        "badgeTheme": "cyan",
        "featured": False,
        "order": 3,
        "url": "https://www.mercadolivre.com.br/mais-vendidos/MLB1648",
    },
    {
        "slug": "acessorios-para-veiculos",
        "name": "Acessórios para Veículos",
        "shortLabel": "VEÍCULOS",
        "badgeTheme": "amber",
        "featured": False,
        "order": 4,
        "url": "https://www.mercadolivre.com.br/mais-vendidos/MLB5672",
    },
    {
        "slug": "eletrodomesticos",
        "name": "Eletrodomésticos",
        "shortLabel": "ELETRODOMÉSTICOS",
        "badgeTheme": "slate",
        "featured": False,
        "order": 5,
        "url": "https://www.mercadolivre.com.br/mais-vendidos/MLB5726",
    },
    {
        "slug": "esportes-e-fitness",
        "name": "Esportes e Fitness",
        "shortLabel": "ESPORTES",
        "badgeTheme": "green",
        "featured": False,
        "order": 6,
        "url": "https://www.mercadolivre.com.br/mais-vendidos/MLB1276",
    },
]

MELI_RE = re.compile(r"https://meli\.la/[A-Za-z0-9]+")
PID_RE = re.compile(r"/(?:p|up)/(MLBU?\d+)|\b(MLBU?\d{6,})\b")


def today_brt() -> str:
    return datetime.now(BRASILIA_TZ).strftime("%Y-%m-%d")


def is_security_or_login_wall(page: Any) -> tuple[bool, str]:
    url = (page.url or "").lower()
    if any(k in url for k in ("captcha", "web-risk", "/gz/account-verification", "mercadolivre.com/jms")):
        return True, f"Verificação/login detectada na URL: {page.url}"
    try:
        title = (page.title() or "").lower()
        if any(k in title for k in ("segurança", "verificação", "identifique-se", "olá! digite")):
            return True, f"Página de verificação/login detectada: {page.title()}"
    except Exception:
        pass
    return False, ""


def open_chrome_context(playwright: Any, profile_dir: Path):
    profile_dir.mkdir(parents=True, exist_ok=True)
    return playwright.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        channel="chrome",
        headless=False,
        viewport={"width": 1366, "height": 900},
        permissions=["clipboard-read", "clipboard-write"],
        args=[
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1366,900",
        ],
    )


def run_login_mode(profile_dir: Path, timeout_sec: int = 300) -> int:
    from playwright.sync_api import sync_playwright

    print(f"[LOGIN] Abrindo Google Chrome desktop com perfil persistente: {profile_dir}")
    print("[LOGIN] Faça login na sua conta de afiliado do Mercado Livre e confirme a barra de afiliados.")
    with sync_playwright() as p:
        ctx = open_chrome_context(p, profile_dir)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(CATEGORIES[0]["url"], wait_until="domcontentloaded", timeout=45000)
            deadline = time.time() + timeout_sec
            while time.time() < deadline:
                blocked, _ = is_security_or_login_wall(page)
                if not blocked:
                    try:
                        has_aff = page.evaluate(
                            """() => {
                              const txt = (document.body.innerText || '');
                              return /Compartilhar|Afiliados|Ganhos|Resumo/i.test(txt) &&
                                     document.querySelectorAll('a[href*="/p/MLB"], a[href*="/up/MLBU"]').length >= 5;
                            }"""
                        )
                        if has_aff:
                            print("[LOGIN] Sessão autenticada do Mercado Livre confirmada e salva!")
                            time.sleep(2.5)
                            return 0
                    except Exception:
                        pass
                time.sleep(2.0)
            print("[LOGIN] Tempo esgotado aguardando autenticação.")
            return 1
        finally:
            ctx.close()


def extract_ranking_items(page: Any, cat_url: str, max_items: int = 25) -> list[dict[str, Any]]:
    page.goto(cat_url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(2.0)
    blocked, reason = is_security_or_login_wall(page)
    if blocked:
        raise RuntimeError(f"BLOQUEADO: {reason}")

    items = page.evaluate(
        """(limit) => {
          const cards = Array.from(document.querySelectorAll('li.ui-search-layout__item, div.poly-card, ol.ui-search-layout > li'));
          const out = [];
          const seen = new Set();
          for (let i = 0; i < cards.length && out.length < limit; i++) {
            const c = cards[i];
            const link = c.querySelector('a[href*="/p/MLB"], a[href*="/up/MLBU"], a.poly-component__title');
            if (!link) continue;
            const rawHref = (link.getAttribute('href') || '').split('#')[0].split('?')[0];
            const m = rawHref.match(/\\/(?:p|up)\\/(MLBU?\\d+)/i) || rawHref.match(/(MLBU?\\d{6,})/i);
            if (!m) continue;
            const pid = m[1].toUpperCase();
            if (seen.has(pid)) continue;
            seen.add(pid);
            const rankTxt = (c.innerText || '').match(/(\\d+)º\\s*MAIS\\s*VENDIDO/i);
            out.push({
              productId: pid,
              href: rawHref.startsWith('http') ? rawHref : ('https://www.mercadolivre.com.br' + rawHref),
              rank: rankTxt ? parseInt(rankTxt[1], 10) : (out.length + 1),
            });
          }
          return out;
        }""",
        max_items,
    )
    return items or []


def copy_affiliate_link_on_page(page: Any) -> str:
    """Clica no botão 'Compartilhar' da barra superior de afiliados e lê o link https://meli.la/..."""
    share_selectors = [
        'button:has-text("Compartilhar")',
        '[data-testid*="share" i]',
        'a:has-text("Compartilhar")',
    ]
    clicked = False
    for sel in share_selectors:
        loc = page.locator(sel).first
        try:
            if loc.is_visible(timeout=2500):
                loc.click()
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        raise RuntimeError("Botão 'Compartilhar' da barra de afiliados não localizado (verifique o login de afiliado).")

    time.sleep(1.6)
    # Tenta ler link direto no modal/input de compartilhamento ou copiar para clipboard
    for copy_sel in ('button:has-text("Copiar link")', 'button:has-text("Copiar")'):
        loc = page.locator(copy_sel).first
        try:
            if loc.is_visible(timeout=1800):
                loc.click()
                time.sleep(0.6)
                break
        except Exception:
            continue

    found_url = page.evaluate(
        """async () => {
          const re = /https:\\/\\/meli\\.la\\/[A-Za-z0-9]+/;
          for (const el of document.querySelectorAll('input, textarea')) {
            const m = (el.value || '').match(re);
            if (m) return m[0];
          }
          const bodyMatch = (document.body.innerText || '').match(re);
          if (bodyMatch) return bodyMatch[0];
          try {
            const clip = await navigator.clipboard.readText();
            const cm = (clip || '').match(re);
            if (cm) return cm[0];
          } catch (_) {}
          return '';
        }"""
    )
    if not found_url or not MELI_RE.fullmatch(str(found_url).strip()):
        raise RuntimeError("Não foi possível obter um link https://meli.la/... válido ao clicar em Compartilhar.")

    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    return str(found_url).strip()


def extract_product_details(page: Any, prod_url: str, expected_pid: str) -> dict[str, Any]:
    clean_url = prod_url.split("#")[0]
    page.goto(clean_url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(1.8)
    blocked, reason = is_security_or_login_wall(page)
    if blocked:
        raise RuntimeError(f"BLOQUEADO: {reason}")

    # Se houver link explícito de oferta mais barata no Pix/Melhor preço visível, extrai dados da página ativa
    data = page.evaluate(
        """() => {
          const parseMoney = (container) => {
            if (!container) return null;
            const frac = container.querySelector('.andes-money-amount__fraction');
            if (!frac) return null;
            const cents = container.querySelector('.andes-money-amount__cents');
            const numStr = (frac.innerText || '').replace(/\\./g, '').trim() + '.' + ((cents ? cents.innerText : '00') || '00').trim();
            const val = parseFloat(numStr);
            return Number.isFinite(val) && val > 0 ? val : null;
          };

          const titleEl = document.querySelector('h1.ui-pdp-title, h1');
          const title = titleEl ? titleEl.innerText.replace(/\\s+/g, ' ').trim() : '';

          const priceBox = document.querySelector('.ui-pdp-price__second-line .andes-money-amount, .ui-pdp-price__main-container .andes-money-amount:not(.andes-money-amount--previous)');
          const prevBox = document.querySelector('s.andes-money-amount, .andes-money-amount--previous');
          const price = parseMoney(priceBox);
          const originalPrice = parseMoney(prevBox);

          // Galeria oficial (-O.webp, sem -F.jpg de vídeos/clips)
          const gallery = [];
          const seen = new Set();
          const pushImg = (u) => {
            const clean = String(u || '').trim();
            if (!clean.startsWith('https://http2.mlstatic.com/')) return;
            if (clean.endsWith('-F.jpg')) return;
            const norm = clean.replace(/D_Q_NP_2X_/, 'D_NQ_NP_').replace(/-[A-Z]{1,2}\\.webp$/i, '-O.webp');
            const idm = norm.match(/\\d+-ML[A-Z]\\d+_\\d+/i);
            const key = idm ? idm[0].toLowerCase() : norm;
            if (seen.has(key)) return;
            seen.add(key);
            gallery.push(norm);
          };
          document.querySelectorAll('.ui-pdp-gallery__figure img, .ui-pdp-thumbnail img').forEach(img => {
            pushImg(img.getAttribute('data-zoom') || img.getAttribute('src') || img.getAttribute('data-src'));
          });

          const ratingEl = document.querySelector('.ui-pdp-review__rating');
          const reviewsEl = document.querySelector('.ui-pdp-review__amount');
          const rating = ratingEl ? parseFloat(ratingEl.innerText.replace(',', '.')) : null;
          const reviewsMatch = reviewsEl ? reviewsEl.innerText.replace(/\\./g, '').match(/\\d+/) : null;
          const reviewsNumber = reviewsMatch ? parseInt(reviewsMatch[0], 10) : null;
          const freeShipping = /Frete\\s+gr[áa]tis|Chegar[áa]\\s+gr[áa]tis/i.test(document.body.innerText || '');

          return {
            title,
            price,
            originalPrice,
            images: gallery.slice(0, 5),
            rating: Number.isFinite(rating) ? rating : null,
            reviewsNumber,
            freeShipping,
          };
        }"""
    )

    if not data.get("title") or not data.get("price") or not data.get("images"):
        raise RuntimeError(f"Dados incompletos ao ler página de {expected_pid}: {data}")

    price = float(data["price"])
    orig = float(data["originalPrice"]) if data.get("originalPrice") and float(data["originalPrice"]) > price else None
    discount = math.floor(((orig - price) / orig) * 100) if orig else 0
    aff_url = copy_affiliate_link_on_page(page)

    return {
        "productId": expected_pid,
        "title": data["title"],
        "image": data["images"][0],
        "images": data["images"],
        "originalPrice": orig,
        "price": price,
        "discountPercent": discount,
        "rating": data["rating"],
        "reviewsNumber": data["reviewsNumber"],
        "freeShipping": bool(data["freeShipping"]),
        "affiliateUrl": aff_url,
    }


def run_collection(profile_dir: Path, publish: bool, fallback_firebase: bool) -> int:
    from playwright.sync_api import sync_playwright

    products_out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    global_id = 1

    with sync_playwright() as p:
        ctx = open_chrome_context(p, profile_dir)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            for cat in CATEGORIES:
                print(f"\n[CATEGORIA {cat['order']}/6] {cat['name']} ({cat['url']})")
                ranked = extract_ranking_items(page, cat["url"], max_items=28)
                cat_collected = 0
                for item in ranked:
                    if cat_collected >= 10:
                        break
                    pid = item["productId"]
                    if pid in seen_ids:
                        continue
                    details = extract_product_details(page, item["href"], pid)
                    if details["affiliateUrl"] in seen_urls:
                        print(f"  [SKIP] Link duplicado ignorado para {pid}")
                        continue
                    cat_collected += 1
                    seen_ids.add(pid)
                    seen_urls.add(details["affiliateUrl"])
                    products_out.append(
                        {
                            "id": global_id,
                            "productId": pid,
                            "category": cat["name"],
                            "categorySlug": cat["slug"],
                            "categoryOrder": cat["order"],
                            "rank": item["rank"],
                            "positionInCat": cat_collected,
                            "featured": cat["featured"],
                            **details,
                        }
                    )
                    global_id += 1
                    print(
                        f"  [{cat_collected:02d}/10] {pid} | R$ {details['price']:.2f} ({details['discountPercent']}% OFF) | "
                        f"{len(details['images'])} fotos | {details['affiliateUrl']}"
                    )
                    time.sleep(1.3)

                if cat_collected < 10:
                    raise RuntimeError(f"Categoria {cat['name']} coletou apenas {cat_collected}/10 itens. Abortado sem sobrescrever produtos.json.")
        finally:
            ctx.close()

    catalog = {
        "site": "CharmePro",
        "updatedAt": today_brt(),
        "total": len(products_out),
        "categories": [
            {
                "slug": c["slug"],
                "name": c["name"],
                "shortLabel": c["shortLabel"],
                "badgeTheme": c["badgeTheme"],
                "featured": c["featured"],
            }
            for c in CATEGORIES
        ],
        "products": products_out,
    }

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    CANDIDATE_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Validação e gravação atômica de produtos.json
    subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "validar_produtos.py"), "--write-from", str(CANDIDATE_PATH), "--path", str(PRODUCTS_PATH)],
        check=True,
    )
    if VALIDATE_PS1.exists():
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(VALIDATE_PS1)],
            check=True,
        )

    if publish:
        if not PUBLISH_PS1.exists():
            raise FileNotFoundError(f"Script de publicação não encontrado: {PUBLISH_PS1}")
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PUBLISH_PS1), "-SyncBlog"]
        if fallback_firebase:
            cmd.append("-FallbackFirebaseDeploy")
        subprocess.run(cmd, check=True)

    print(f"\nCONCLUÍDO: produtos.json atualizado para {catalog['updatedAt']} com 60 produtos únicos.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Coletor local de ofertas CharmePro via Chrome desktop.")
    parser.add_argument("--login", action="store_true", help="Abre Chrome desktop para autenticar na conta de afiliado.")
    parser.add_argument("--publish", action="store_true", help="Sincroniza blog, audita e faz commit/push após coletar.")
    parser.add_argument("--fallback-firebase", action="store_true", help="Aciona deploy local Firebase CLI após o push.")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR, help="Diretório do perfil persistente do Chrome.")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = parse_args()
    if args.login:
        return run_login_mode(args.profile_dir)
    return run_collection(args.profile_dir, publish=args.publish, fallback_firebase=args.fallback_firebase)


if __name__ == "__main__":
    sys.exit(main())
