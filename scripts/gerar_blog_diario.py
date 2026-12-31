#!/usr/bin/env python3
"""
CharmePro — Gerador e auditor incremental diário do Blog SEO (/blog/).

Funcionalidades:
1. Validação de catálogo e auditoria (`--audit`):
   - Verifica se cada produto publicado existe em `produtos.json`, possui URL
     válida (`affiliateUrl` https://...) e está ativo/disponível;
   - Remove o HTML de `/blog/`, remove de `blog/artigos.json` e regenera
     `/blog/index.html` e `/sitemap.xml` caso o produto esteja fora de linha,
     sem URL ou marcado como indisponível;
   - Se o produto exato não estiver disponível, permite buscar um produto
     similar ativo na mesma categoria e sinalizar no artigo que se trata de
     uma alternativa equivalente (`--replace-unavailable` ou `--product-id`).
2. Bloco "Onde comprar" dentro do corpo e no final de cada artigo com nome,
   preço atual formatado de `produtos.json`, aviso de variação de preço/estoque
   e link com UTM (`utm_source=blog&utm_medium=seo&utm_campaign=<slug>`).
3. Tabela comparativa em 4 colunas:
   Critério | Seu produto (CharmePro + preço) | Top de linha de referência | O que muda na prática
   com linha de preço/custo-benefício destacando a economia estimada e uso de
   "A confirmar no anúncio" sempre que um dado não constar no catálogo.
4. Geração incremental (`--count N`) preservando artigos válidos já publicados,
   com GA4 (`G-5V9TD7VLM9`), canonical, Open Graph e JSON-LD.

Uso:
  python3 scripts/gerar_blog_diario.py --audit --refresh-existing --count 3
  python3 scripts/gerar_blog_diario.py --audit --refresh-existing --count 0
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

SITE_URL = "https://charmepro.com.br"
OG_COVER_URL = f"{SITE_URL}/assets/og-cover.png"
GA4_ID = "G-5V9TD7VLM9"
BRASILIA_TZ = timezone(timedelta(hours=-3))
MIN_SAFE_CATALOG_PRODUCTS = 30
MIN_SAFE_CATEGORIES = 6
MELI_AFFILIATE_RE = re.compile(r"^https://meli\.la/[A-Za-z0-9]+$")

ROOT_DIR = Path(__file__).resolve().parent.parent
PRODUCTS_PATH = ROOT_DIR / "produtos.json"
BLOG_DIR = ROOT_DIR / "blog"
ARTICLES_DB_PATH = BLOG_DIR / "artigos.json"
BLOG_INDEX_PATH = BLOG_DIR / "index.html"
SITEMAP_PATH = ROOT_DIR / "sitemap.xml"
ROBOTS_PATH = ROOT_DIR / "robots.txt"

UNAVAILABLE_STATUSES = {
    "indisponivel",
    "indisponível",
    "inativo",
    "inactive",
    "unavailable",
    "out_of_stock",
    "fora_de_linha",
    "discontinued",
    "pausado",
    "paused",
    "esgotado",
}

GA4_HEAD_SNIPPET = f"""  <!-- Google tag (gtag.js) -->
  <script async src="https://www.googletagmanager.com/gtag/js?id={GA4_ID}"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){{dataLayer.push(arguments);}}
    gtag('js', new Date());

    gtag('config', '{GA4_ID}');
  </script>"""

FAVICON_LINK = (
    """<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%2308090C'/%3E%3Crect x='4' y='4' width='56' height='56' rx='11' fill='none' stroke='%23F5C518' stroke-width='3'/%3E%3Ctext x='50%25' y='55%25' dominant-baseline='middle' text-anchor='middle' font-family='Arial,sans-serif' font-weight='800' font-size='32' fill='%23F5C518'%3EC%3C/text%3E%3C/svg%3E" />"""
)

# Referências de faixa "Top de linha" por categoria (para cálculo transparente de economia estimada)
CATEGORY_TOP_REF: dict[str, dict[str, Any]] = {
    "celulares-e-telefones": {
        "smartphone": {"label": "Smartphone topo de linha (faixa premium)", "ref_price": 4500.0},
        "accessory": {"label": "Acessório / áudio premium de referência", "ref_price": 690.0},
    },
    "eletronicos-audio-e-video": {
        "audio": {"label": "Fone / caixa de som topo de linha (ANC / Hi-Fi)", "ref_price": 890.0},
        "video": {"label": "Equipamento de vídeo / conectividade premium", "ref_price": 1800.0},
    },
    "informatica": {
        "default": {"label": "Periférico / equipamento profissional topo de linha", "ref_price": 750.0},
    },
    "acessorios-para-veiculos": {
        "default": {"label": "Equipamento automotivo profissional / oficina", "ref_price": 650.0},
    },
    "eletrodomesticos": {
        "default": {"label": "Eletrodoméstico linha inox / digital premium", "ref_price": 890.0},
    },
    "esportes-e-fitness": {
        "default": {"label": "Suplemento importado / linha isolada ou Creapure", "ref_price": 260.0},
    },
}

CATEGORY_EDITORIAL: dict[str, dict[str, Any]] = {
    "celulares-e-telefones": {
        "noun": "smartphone e acessório mobile",
        "audience": (
            "Quem busca praticidade no dia a dia — seja para trabalho, estudos, redes sociais, "
            "fotos nítidas ou autonomia de bateria sem depender da tomada o tempo todo — encontra "
            "nesta categoria soluções muito equilibradas entre desempenho e preço."
        ),
        "criteria": [
            ("Armazenamento e memória RAM", "Prefira espaço interno amplo (128 GB ou 256 GB em aparelhos) e memória suficiente para manter aplicativos abertos sem travamentos ao longo dos anos."),
            ("Autonomia e velocidade de recarga", "Baterias acima de 5.000 mAh ou carregadores com entrega real em watts (25 W a 45 W) reduzem o tempo preso na tomada e aumentam a durabilidade útil."),
            ("Tela e conectividade", "Painéis maiores, boa taxa de atualização e suporte a recursos como NFC, Bluetooth moderno ou 5G fazem diferença prática tanto em pagamentos quanto na fluidez visual."),
            ("Compatibilidade e proteção", "Em acessórios como carregadores, fones, capas e power banks, conferir o padrão do conector (USB-C/Lightning) e certificações de segurança evita aquecimento e desgaste precoce."),
        ],
        "pros_base": [
            "Forte aceitação entre compradores, indicando confiabilidade no uso cotidiano",
            "Excelente equilíbrio entre recursos práticos e valor investido",
            "Fácil de integrar à rotina de trabalho, estudos, viagens e lazer",
        ],
        "cons_base": [
            "Conferir sempre compatibilidade de voltagem, padrão de cabo ou modelo exato antes da compra",
            "Versões de entrada podem não trazer recursos avançados presentes em linhas topo de linha",
        ],
    },
    "eletronicos-audio-e-video": {
        "noun": "equipamento de áudio, vídeo e entretenimento",
        "audience": (
            "Ideal para quem quer transformar a experiência de ouvir música, assistir filmes, "
            "fazer reuniões online ou melhorar a conectividade em casa e no trabalho sem complicação técnica."
        ),
        "criteria": [
            ("Qualidade sonora ou de imagem real", "Em fones e caixas de som, equilíbrio entre graves e clareza vocal vale mais do que potência exagerada no papel; em vídeo, verifique resolução nativa e brilho."),
            ("Conectividade e estabilidade", "Versões recentes de Bluetooth (5.1+), Wi-Fi dual-band e entradas físicas bem posicionadas evitam atrasos (latência) e quedas de sinal."),
            ("Autonomia e ergonomia", "Para uso prolongado em estudos, treinos ou viagens, observe o peso, o conforto das almofadas/ponteiras e as horas reais de reprodução com o estojo."),
            ("Construção e resistência", "Proteção contra respingos (IP54/IP66) e cabos ou suportes bem estruturados prolongam bastante a vida útil do equipamento."),
        ],
        "pros_base": [
            "Ótima experiência prática para lazer, chamadas e consumo de mídia",
            "Instalação e pareamento simples, mesmo para quem não tem familiaridade técnica",
            "Alto índice de satisfação entre pessoas que já utilizam o produto diariamente",
        ],
        "cons_base": [
            "Em ambientes muito iluminados (projetores) ou muito barulhentos (fones), o desempenho varia conforme o cenário",
            "Checar se acessórios extras (como pilhas, cabos específicos ou suportes) acompanham a embalagem",
        ],
    },
    "informatica": {
        "noun": "item de informática, produtividade e games",
        "audience": (
            "Voltado para quem trabalha em home office, estuda, produz projetos criativos (como impressão 3D "
            "ou escritório) ou joga regularmente e precisa de estabilidade, compatibilidade e boa resposta."
        ),
        "criteria": [
            ("Compatibilidade de plataforma", "Confirme sempre se o acessório, controle, cabo ou insumo funciona exatamente com o seu console, sistema operacional, impressora ou rede."),
            ("Padrão técnico e consistência", "Em cabos de rede (Cat6), filamentos 3D (tolerância de 1,75 mm) e periféricos, a uniformidade técnica determina estabilidade e menos retrabalho."),
            ("Durabilidade em uso contínuo", "Componentes submetidos a muitas horas diárias exigem conectores firmes, boa ergonomia e materiais resistentes ao desgaste."),
            ("Custo por uso ou rendimento", "Avaliar o rendimento por quilo, por resma ou por hora jogada ajuda a enxergar quando uma opção sai mais econômica no médio prazo."),
        ],
        "pros_base": [
            "Alta procura entre usuários de escritório, gamers e entusiastas de tecnologia",
            "Fácil reposição e ampla documentação ou compatibilidade no mercado brasileiro",
            "Entrega consistente para produtividade e entretenimento sem exigir configuração complexa",
        ],
        "cons_base": [
            "Itens digitais ou insumos específicos exigem conferir região da conta, bitola ou especificações antes de finalizar",
            "Para uso industrial ou competitivo profissional, pode valer comparar com versões dedicadas",
        ],
    },
    "acessorios-para-veiculos": {
        "noun": "acessório automotivo e de manutenção",
        "audience": (
            "Pensado para motoristas e motociclistas que querem prevenir imprevistos na estrada, "
            "manter o veículo limpo e bem cuidado em casa e economizar com pequenos serviços do dia a dia."
        ),
        "criteria": [
            ("Segurança elétrica e capacidade real", "Em carregadores de bateria, compressores, aspiradores e módulos de som, confira amperagem, potência (W/RMS), bivolt e proteções contra sobrecarga."),
            ("Portabilidade e armazenamento", "Equipamentos compactos para levar no porta-malas ou na mochila facilitam emergências sem ocupar espaço desnecessário."),
            ("Versatilidade de uso", "Muitos itens automotivos também resolvem tarefas domésticas (limpeza de sofás, calibragem de bicicletas e proteção contra chuva)."),
            ("Resistência a água, poeira e calor", "Acessórios expostos ao sol, chuva ou uso em garagem precisam de vedação confiável e acabamento robusto."),
        ],
        "pros_base": [
            "Resolve situações práticas de emergência e manutenção rápida no dia a dia",
            "Ajuda a economizar tempo e idas frequentes a oficinas ou lava-rápidos",
            "Boa avaliação de quem já testou em carros, motos e uso doméstico",
        ],
        "cons_base": [
            "Sempre conferir voltagem (12V, 127V/220V ou bivolt) e medidas compatíveis com seu veículo",
            "Equipamentos compactos são feitos para manutenção periódica e emergências, não para uso contínuo de oficina",
        ],
    },
    "eletrodomesticos": {
        "noun": "eletrodoméstico para casa e cozinha",
        "audience": (
            "Indicado para quem deseja ganhar tempo na rotina doméstica — cozinhando de forma prática, "
            "mantendo a casa limpa ou garantindo conforto térmico nos dias mais quentes — com consumo equilibrado."
        ),
        "criteria": [
            ("Capacidade e potência adequadas", "Compare litros (em air fryers e copos), potência em watts e diâmetro (em ventiladores) com o tamanho da família e do ambiente."),
            ("Voltagem e consumo de energia", "Verifique sempre se o modelo escolhido é 127 V, 220 V ou bivolt antes de finalizar, além da eficiência para uso frequente."),
            ("Facilidade de limpeza", "Peças removíveis, revestimento antiaderente e grades fáceis de desmontar fazem enorme diferença na manutenção semanal."),
            ("Nível de ruído e espaço na bancada", "Meça o espaço disponível na cozinha ou no cômodo e considere o conforto sonoro em aparelhos usados à noite."),
        ],
        "pros_base": [
            "Agiliza tarefas diárias de cozinha, limpeza ou climatização com menos esforço",
            "Marcas e modelos consolidados com facilidade de encontrar peças e refis",
            "Excelente aceitação entre famílias que buscam praticidade no cotidiano",
        ],
        "cons_base": [
            "Atenção redobrada à voltagem correta (127 V ou 220 V) da sua residência",
            "Modelos mais compactos podem exigir dividir preparos grandes em duas etapas",
        ],
    },
    "esportes-e-fitness": {
        "noun": "suplemento e item para treino e bem-estar",
        "audience": (
            "Voltado para praticantes de musculação, corrida, esportes coletivos ou pessoas que buscam "
            "constância na rotina de saúde, recuperação muscular e praticidade na suplementação diária."
        ),
        "criteria": [
            ("Pureza e tabela nutricional", "Observe a concentração por dose, lista curta de ingredientes e transparência da marca quanto a laudos e procedência."),
            ("Custo por dose", "Comparar o valor dividido pelo número de porções (ex.: embalagens de 250 g vs. 1 kg) revela o verdadeiro custo-benefício mensal."),
            ("Solubilidade, sabor e formato", "Pó sem sabor é fácil de misturar em qualquer bebida; versões saborizadas ou em cápsulas trazem praticidade para levar na mochila."),
            ("Constância e orientação individual", "Os melhores resultados vêm do uso regular aliado à alimentação equilibrada, hidratação e, sempre que possível, orientação nutricional."),
        ],
        "pros_base": [
            "Altíssima procura e avaliação consistente entre praticantes de atividade física",
            "Fácil de incorporar na rotina diária de treinos, trabalho ou estudos",
            "Bom rendimento por porção em comparação a alternativas fracionadas",
        ],
        "cons_base": [
            "Conferir restrições alimentares (lactose, saborizantes ou alergênicos) na tabela nutricional",
            "Suplementos complementam — e não substituem — uma alimentação equilibrada e acompanhamento profissional",
        ],
    },
}

MONTHS_PT_FULL = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]

TITLE_TEMPLATES = [
    "{short_name} vale a pena? Guia Atualizado — {month_year}",
    "{short_name}: melhor custo-benefício em {month_year}? Veja o veredito",
    "{short_name}: o que ninguém te conta antes de comprar ({month_year})",
    "{short_name}: pontos fortes e o que ficar de olho — {month_year}",
    "{short_name}: comparativo direto e análise real ({month_year})",
]

CTA_LABELS_TOP = [
    "Ver preço atual no Mercado Livre →",
    "Conferir oferta atual no Mercado Livre →",
    "Checar preço e disponibilidade →",
]

CTA_LABELS_END = [
    "Ver preço atual no Mercado Livre →",
    "Conferir oferta atual no Mercado Livre →",
    "Checar disponibilidade e menor preço →",
]

BLOG_CSS_VERSION = "9"
WHATSAPP_CHANNEL_URL = "https://whatsapp.com/channel/0029Vb9vq6RKgsNr20WH4w0s"
WHATSAPP_BLOG_CTA_URL = f"{WHATSAPP_CHANNEL_URL}?utm_source=blog&utm_medium=cta&utm_campaign=whatsapp_channel"
WHATSAPP_SVG_PATH = (
    "M20.52 3.48A11.86 11.86 0 0 0 12.06 0C5.5 0 .16 5.34.16 11.9c0 2.1.55 4.15 1.6 5.95L0 24"
    "l6.33-1.66a11.87 11.87 0 0 0 5.73 1.46h.01c6.55 0 11.9-5.34 11.9-11.9 0-3.18-1.24-6.17-3.45-8.42Z"
    "M12.07 21.8h-.01a9.87 9.87 0 0 1-5.03-1.38l-.36-.21-3.76.99 1-3.66-.24-.38a9.85 9.85 0 0 1-1.51-5.26"
    "c0-5.45 4.44-9.89 9.9-9.89 2.64 0 5.12 1.03 6.99 2.9a9.83 9.83 0 0 1 2.9 7c0 5.45-4.44 9.89-9.88 9.89Z"
    "m5.43-7.4c-.3-.15-1.76-.87-2.03-.97-.27-.1-.47-.15-.67.15-.2.3-.77.97-.94 1.17-.17.2-.35.22-.65.07"
    "-.3-.15-1.26-.46-2.4-1.48-.89-.79-1.49-1.77-1.66-2.07-.17-.3-.02-.46.13-.61.13-.13.3-.35.45-.52"
    ".15-.17.2-.3.3-.5.1-.2.05-.37-.02-.52-.08-.15-.67-1.62-.92-2.22-.24-.58-.49-.5-.67-.51h-.57"
    "c-.2 0-.52.07-.8.37-.27.3-1.04 1.02-1.04 2.48s1.07 2.88 1.22 3.08c.15.2 2.1 3.21 5.09 4.5"
    ".71.31 1.26.49 1.69.63.71.23 1.36.2 1.87.12.57-.09 1.76-.72 2.01-1.41.25-.7.25-1.29.17-1.41-.07-.13-.27-.2-.57-.35Z"
)

COMPARATIVE_CATEGORY_SHORTCUTS: list[dict[str, str]] = [
    {
        "categorySlug": "informatica",
        "category": "Informática",
        "hubSlug": "melhores-ofertas-informatica-e-games",
        "title": "Informática e Games: DualSense PS5 vs Filamento PLA Voolt3D e PETG Master Print",
        "campaign": "comparativo_informatica",
    },
    {
        "categorySlug": "eletrodomesticos",
        "category": "Eletrodomésticos",
        "hubSlug": "melhores-eletrodomesticos-custo-beneficio",
        "title": "Eletrodomésticos: Liquidificador Mondial 550W vs Ventilador Arno VA46 e Refil Electrolux",
        "campaign": "comparativo_eletrodomesticos",
    },
    {
        "categorySlug": "acessorios-para-veiculos",
        "category": "Acessórios para Veículos",
        "hubSlug": "melhores-acessorios-para-veiculos",
        "title": "Automotivo: Aspirador WAP GTW 10 vs Carregador 12V 6A e Scanner OBD2 Bluetooth",
        "campaign": "comparativo_acessorios_veiculos",
    },
]

PRICE_RANGE_SHORTCUTS: list[tuple[str, str]] = [
    ("0-100", "Ofertas até R$ 100"),
    ("100-300", "R$ 100 a R$ 300"),
    ("300-800", "R$ 300 a R$ 800"),
    ("800+", "Acima de R$ 800"),
]


def resolve_price_range_bucket(price: float) -> tuple[str, str]:
    val = float(price or 0)
    if val <= 100:
        return PRICE_RANGE_SHORTCUTS[0]
    if val <= 300:
        return PRICE_RANGE_SHORTCUTS[1]
    if val <= 800:
        return PRICE_RANGE_SHORTCUTS[2]
    return PRICE_RANGE_SHORTCUTS[3]


def sanitize_utm_token(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "_", str(value or "").replace("+", "_mais").lower()).strip("_")


def build_vitrine_price_url(
    price_range: str,
    campaign: str,
    category_slug: str | None = None,
) -> str:
    params = []
    if category_slug:
        params.append(f"categoria={quote(str(category_slug), safe='-')}")
    params.append(f"faixa={quote(str(price_range), safe='-')}")
    params.append("utm_source=blog")
    params.append("utm_medium=seo")
    params.append(f"utm_campaign={sanitize_utm_token(campaign)}")
    return f"{SITE_URL}/?{'&'.join(params)}"

STOPWORDS_TAIL = {
    "e", "de", "da", "do", "das", "dos", "com", "sem", "para", "por", "em", "a", "o", "no", "na", "um", "uma",
    "cor", "tipo", "modo", "camera", "câmera", "cam", "câm", "impressora", "carro", "pó",
}


def sanitize_title_punctuation(text: str) -> str:
    """Corrige espaçamento após pontuação, ruído de marketplace e capitalização de siglas técnicas."""
    s = re.sub(r"[\[\]【】★☆🔥⚡]+", " ", str(text or ""))
    s = re.sub(r",(?=\S)", ", ", s)
    s = re.sub(r";(?=\S)", "; ", s)
    s = re.sub(r"\s+([,;:])", r"\1", s)
    s = re.sub(r"\s*[|/•]+\s*", " — ", s)
    s = re.sub(r"\bCelular\s+Smartphone\b", "Smartphone", s, flags=re.IGNORECASE)
    s = re.sub(r"\bCelular\s+(Samsung|Motorola|Xiaomi|Apple)\b", r"Smartphone \1", s, flags=re.IGNORECASE)
    tech_fixes = (
        (r"\bIa\b", "IA"),
        (r"\bRam\b", "RAM"),
        (r"\b(\d+)\s*gb\b", r"\1GB"),
        (r"\b(\d+)\s*mp\b", r"\1MP"),
        (r"\bNfc\b", "NFC"),
        (r"\bIp(\d{2})\b", r"IP\1"),
        (r"\b4k\b", "4K"),
        (r"\bHd\b", "HD"),
        (r"\bWifi\b", "Wi-Fi"),
        (r"\bObd2\b", "OBD2"),
        (r"\bObdii\b", "OBDII"),
        (r"\bIos\b", "iOS"),
        (r"\bPlaystation\b", "PlayStation"),
        (r"\bDualsense\b", "DualSense"),
        (r"\bPetg\b", "PETG"),
        (r"\bGtw\b", "GTW"),
        (r"\bVa46\b", "VA46"),
        (r"\bWap\b", "WAP"),
        (r"\bCâm\b", "Câmera"),
        (r"\bMah\b", "mAh"),
    )
    for pat, rep in tech_fixes:
        s = re.sub(pat, rep, s)
    return re.sub(r"\s+", " ", s).strip(" ,;:-—/|+")


def now_brasilia() -> datetime:
    return datetime.now(BRASILIA_TZ)


def format_brl(value: float) -> str:
    formatted = f"{value:,.2f}"
    return "R$ " + formatted.replace(",", "X").replace(".", ",").replace("X", ".")


def slugify(text: str, max_len: int = 48) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    norm = norm.lower()
    norm = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    if len(norm) > max_len:
        cut = norm[:max_len].rsplit("-", 1)[0]
        norm = cut if len(cut) >= 20 else norm[:max_len].rstrip("-")
    parts = norm.split("-")
    while len(parts) > 3 and parts[-1] in STOPWORDS_TAIL:
        parts.pop()
    return "-".join(parts)


def clean_short_name(title: str, max_len: int = 50) -> str:
    text = sanitize_title_punctuation(title)
    if len(text) > max_len:
        cut = text[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-—/|+")
        cand = cut if len(cut) >= 22 else text[:max_len].rstrip(" ,;:-—/|+")
        rem = text[len(cand):].lstrip(" ,;:-—/|+")
        for tail_token in ("RAM", "50MP", "Pura", "Sabor", "250g", "3D", "5", "1kg", "300g"):
            if re.match(rf"^{re.escape(tail_token)}(?:\b|$)", rem, flags=re.IGNORECASE) and len(cand) + 1 + len(tail_token) <= max_len + 6:
                cand = f"{cand} {rem[:len(tail_token)]}"
                rem = rem[len(tail_token):].lstrip(" ,;:-—/|+")
        text = cand
    text = re.sub(r"\s+-\s*$", "", text).strip(" ,;:-—/|+")
    words = text.split(" ")
    while len(words) > 3 and words[-1].lower().strip(" ,;:-—/|+") in STOPWORDS_TAIL:
        words.pop()
    return " ".join(words).rstrip(" ,;:-—/|+")


def format_date_br(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date, "%Y-%m-%d")
        months = [
            "jan", "fev", "mar", "abr", "mai", "jun",
            "jul", "ago", "set", "out", "nov", "dez",
        ]
        return f"{dt.day:02d} de {months[dt.month - 1]} de {dt.year}"
    except ValueError:
        return iso_date


def format_month_year_br(dt_or_iso: datetime | str | None = None) -> str:
    if isinstance(dt_or_iso, datetime):
        dt = dt_or_iso
    elif isinstance(dt_or_iso, str) and len(dt_or_iso) >= 10:
        try:
            dt = datetime.strptime(dt_or_iso[:10], "%Y-%m-%d")
        except ValueError:
            dt = now_brasilia()
    else:
        dt = now_brasilia()
    return f"{MONTHS_PT_FULL[dt.month - 1]}/{dt.year}"


def pick_cta_label(product_id: str, pool: list[str]) -> str:
    idx = sum(ord(ch) for ch in str(product_id or "")) % len(pool)
    return pool[idx]


def is_valid_affiliate_url(url: Any) -> bool:
    """Exige link curto real de afiliado do Mercado Livre (https://meli.la/...)."""
    return bool(MELI_AFFILIATE_RE.match(str(url or "").strip()))


def is_listing_marked_unavailable(product: dict[str, Any] | None) -> tuple[bool, str]:
    """
    Detecta se um produto está explicitamente marcado como indisponível/fora do ar
    ou sem link de afiliado válido (`https://meli.la/...`).
    (Sair da rotação da home NÃO significa indisponível.)
    """
    if not isinstance(product, dict):
        return True, "dados do produto ausentes"

    url = str(product.get("affiliateUrl") or "").strip()
    if not is_valid_affiliate_url(url):
        return True, "sem link de afiliado meli.la válido"

    try:
        price = float(product.get("price") or 0)
    except (TypeError, ValueError):
        price = 0.0
    if price <= 0:
        return True, "preço inválido ou zerado"

    for bool_field in ("available", "ativo", "active", "inStock", "emEstoque", "disponivel"):
        if bool_field in product and product[bool_field] is False:
            return True, f"anúncio marcado como indisponível ({bool_field}=false)"

    status_val = str(product.get("status") or "").strip().lower()
    if status_val and status_val in UNAVAILABLE_STATUSES:
        return True, f"status='{status_val}'"

    return False, "ativo"


def snapshot_product(product: dict[str, Any]) -> dict[str, Any]:
    """Salva snapshot enxuto e fixo do produto dentro de blog/artigos.json."""
    return {
        "productId": str(product["productId"]),
        "title": str(product["title"]),
        "category": str(product["category"]),
        "categorySlug": str(product["categorySlug"]),
        "image": str(product["image"]),
        "originalPrice": product.get("originalPrice"),
        "price": float(product["price"]),
        "discountPercent": int(product.get("discountPercent") or 0),
        "rating": product.get("rating"),
        "reviewsNumber": int(product.get("reviewsNumber") or 0),
        "freeShipping": bool(product.get("freeShipping")),
        "rank": int(product.get("rank") or 1),
        "positionInCat": int(product.get("positionInCat") or 1),
        "affiliateUrl": str(product["affiliateUrl"]).strip(),
        "status": "active",
    }


def is_product_active(product: dict[str, Any] | None) -> tuple[bool, str]:
    """Valida se o produto do catálogo está completo e ativo para novos artigos ou sincronização."""
    unavail, reason = is_listing_marked_unavailable(product)
    if unavail:
        return False, reason
    assert product is not None
    pid = str(product.get("productId") or "").strip()
    if not pid:
        return False, "sem productId"
    img = str(product.get("image") or "").strip()
    if not re.match(r"^https?://[^\s]+$", img):
        return False, "sem imagem válida"
    return True, "ok"


def extract_verified_facts(product: dict[str, Any]) -> dict[str, str]:
    """
    Extrai SOMENTE especificações comprovadamente presentes no título/campos de produtos.json.
    Quando um dado não consta no catálogo, retorna explicitamente 'A confirmar no anúncio'.
    """
    title = str(product.get("title") or "")
    t_low = title.lower()

    def first_match(pattern: str) -> str | None:
        m = re.search(pattern, title, flags=re.IGNORECASE)
        return re.sub(r"\s+", " ", m.group(0)).strip() if m else None

    storage = first_match(r"\b\d+(?:[.,]\d+)?\s*(?:GB|TB)\b(?!\s*RAM)")
    ram = first_match(r"\b\d+\s*GB\s*RAM\b")
    camera = first_match(r"\b\d+(?:[.,]\d+)?\s*MP\b")
    battery_mah = first_match(r"\b\d{4,5}\s*mAh\b")
    battery_hours = first_match(r"\b\d+\s*(?:h|hs|horas)\b")
    screen = first_match(r"(?:tela\s*(?:de\s*)?)?\b\d+[.,]\d+\s*(?:\"|pol|polegadas)?\b")
    connectivity = []
    for pat in (r"\b5G\b", r"\b4G\b", r"\bNFC\b", r"\bWi-?Fi\s*6?\b", r"\bBluetooth\s*\d(?:[.,]\d)?\b", r"\bUSB-?C\b"):
        m = first_match(pat)
        if m:
            connectivity.append(m)
    protection = first_match(r"\bIP\d{2}\b")
    power_w = first_match(r"\b\d+(?:[.,]\d+)?\s*(?:W|RMS)\b")
    capacity = first_match(r"\b\d+(?:[.,]\d+)?\s*(?:L|ml|kg|g|cápsulas|capsulas|unidades|folhas)\b")
    voltage = first_match(r"\b(?:bivolt|127\s*V|220\s*V|12\s*V)\b")

    rating_val = product.get("rating")
    reviews_num = int(product.get("reviewsNumber") or 0)
    if rating_val is not None:
        if reviews_num >= 1000:
            rev_str = f"{reviews_num / 1000:.1f} mil".replace(".", ",")
            reputation = f"Nota {float(rating_val):.1f}★ ({rev_str} avaliações)"
        elif reviews_num > 0:
            reputation = f"Nota {float(rating_val):.1f}★ ({reviews_num} avaliações)"
        else:
            reputation = f"Nota {float(rating_val):.1f}★ no catálogo"
    else:
        reputation = "A confirmar no anúncio"

    shipping = "Frete grátis indicado no catálogo" if product.get("freeShipping") else "A confirmar no anúncio (depende do CEP)"

    return {
        "storage": storage or "A confirmar no anúncio",
        "ram": ram or "A confirmar no anúncio",
        "camera": camera or "A confirmar no anúncio",
        "battery": battery_mah or battery_hours or "A confirmar no anúncio",
        "screen": screen or "A confirmar no anúncio",
        "connectivity": ", ".join(connectivity) if connectivity else "A confirmar no anúncio",
        "protection": protection or ("Resistência à água citada no título" if "água" in t_low or "imperme" in t_low else "A confirmar no anúncio"),
        "power": power_w or "A confirmar no anúncio",
        "capacity": capacity or "A confirmar no anúncio",
        "voltage": voltage or "A confirmar no anúncio",
        "reputation": reputation,
        "shipping": shipping,
    }


def extract_spec_chips(product: dict[str, Any]) -> list[str]:
    """Chips objetivos extraídos apenas de dados reais do catálogo."""
    title = str(product.get("title", ""))
    specs: list[str] = []
    patterns = [
        r"\b\d+(?:[.,]\d+)?\s*(?:GB|TB)\b",
        r"\b\d+\s*GB\s*RAM\b",
        r"\b\d+(?:[.,]\d+)?\s*MP\b",
        r"\b5G\b|\b4G\b|\bNFC\b|\bWi-?Fi\s*6?\b|\bBluetooth\s*\d(?:[.,]\d)?\b",
        r"\b\d{4,5}\s*mAh\b",
        r"\b\d+\s*(?:H|hs)\b",
        r"\b\d+(?:[.,]\d+)?\s*W\b",
        r"\b\d+(?:[.,]\d+)?\s*(?:L|kg|g|ml)\b",
        r"\bIP\d{2}\b|\bBivolt\b|\b4K\b|\bCat6\b",
    ]
    seen_lower: set[str] = set()
    for pat in patterns:
        for match in re.findall(pat, title, flags=re.IGNORECASE):
            val = re.sub(r"\s+", " ", match).strip()
            if val.lower() not in seen_lower:
                seen_lower.add(val.lower())
                specs.append(val)
            if len(specs) >= 4:
                break
        if len(specs) >= 4:
            break

    if product.get("rating") is not None:
        specs.append(f"Nota {float(product['rating']):.1f}★")
    if product.get("rank"):
        specs.append(f"Top #{int(product['rank'])} na categoria")
    if product.get("freeShipping"):
        specs.append("Frete Grátis")
    return specs[:6]


def get_top_line_reference(product: dict[str, Any]) -> tuple[str, float]:
    cat = str(product.get("categorySlug", ""))
    t_low = str(product.get("title", "")).lower()
    price = float(product["price"])

    if cat == "celulares-e-telefones":
        is_phone = any(k in t_low for k in ("smartphone", "celular", "iphone", "galaxy a", "moto g"))
        ref = CATEGORY_TOP_REF[cat]["smartphone" if is_phone else "accessory"]
    elif cat == "eletronicos-audio-e-video":
        is_audio = any(k in t_low for k in ("fone", "buds", "caixa de som", "boombox", "headset"))
        ref = CATEGORY_TOP_REF[cat]["audio" if is_audio else "video"]
    else:
        ref = CATEGORY_TOP_REF.get(cat, {}).get(
            "default",
            {"label": "Modelo topo de linha da categoria", "ref_price": max(price * 2.2, 500.0)},
        )

    ref_price = float(ref["ref_price"])
    # Se o produto já for mais caro que a faixa média de referência, ajusta a faixa para topo premium real
    if price >= ref_price * 0.9:
        ref_price = round(price * 1.35, -1)
    return str(ref["label"]), ref_price


def build_comparison_rows(product: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """
    Gera linhas da tabela comparativa em 4 colunas:
    (Critério, Seu produto CharmePro + preço, Top de linha de referência, O que muda na prática)
    Sem inventar especificações: usa 'A confirmar no anúncio' quando faltar dado no catálogo.
    """
    facts = extract_verified_facts(product)
    price = float(product["price"])
    orig_price = product.get("originalPrice")
    discount = int(product.get("discountPercent") or 0)
    cat = str(product.get("categorySlug", ""))
    t_low = str(product.get("title", "")).lower()

    top_label, top_price = get_top_line_reference(product)
    savings = max(0.0, top_price - price)

    # Linha 1 (obrigatória): Preço e custo-benefício com economia estimada
    price_cell = format_brl(price)
    if discount > 0 and isinstance(orig_price, (int, float)) and float(orig_price) > price:
        price_cell += f" ({discount}% OFF sobre {format_brl(float(orig_price))})"
    top_price_cell = f"Faixa de ~{format_brl(top_price)} (referência de mercado)"
    if savings >= 20:
        practical_price = (
            f"Economia estimada de cerca de {format_brl(savings)} em relação a um {top_label.lower()}, "
            f"mantendo o essencial para o uso diário."
        )
    else:
        practical_price = "Produto já posicionado em faixa avançada da categoria; vale comparar garantia e extras."

    rows: list[tuple[str, str, str, str]] = [
        ("Preço / Custo-benefício", price_cell, top_price_cell, practical_price),
    ]

    if cat == "celulares-e-telefones" and any(k in t_low for k in ("smartphone", "celular", "iphone", "galaxy a", "moto g")):
        mem_text = (
            f"{facts['storage']} / {facts['ram']}"
            if facts["ram"] != "A confirmar no anúncio"
            else facts["storage"]
        )
        rows.extend([
            ("Memória e espaço", mem_text, "256 GB a 1 TB / 8 GB a 16 GB RAM", "Para apps de rotina, espaço amplo evita falta de memória; RAM extra só pesa em jogos pesados e edição."),
            ("Câmera / Bateria", f"Câmera: {facts['camera']} • Bateria: {facts['battery']}", "Conjunto multi-lentes óptico e recarga ultrarrápida", "Entrega registros práticos no dia a dia; o topo de linha ganha principalmente em zoom óptico e vídeo noturno."),
            ("Conectividade", facts["connectivity"], "5G, Wi-Fi 6E/7, NFC e eSIM completo", "Atende bem pagamentos e redes móveis; recursos avançados dependem da cobertura e do perfil de uso."),
            ("Reputação e entrega", f"{facts['reputation']} • {facts['shipping']}", "Alta reputação, porém ticket muito mais alto", "Permite comprar com forte prova social sem imobilizar um orçamento alto."),
        ])
    elif cat == "eletronicos-audio-e-video" or ("fone" in t_low or "buds" in t_low):
        rows.extend([
            ("Conectividade", facts["connectivity"], "Bluetooth de última geração + codecs Hi-Res / multiponto", "Conexão prática no dia a dia; codecs avançados fazem diferença perceptível apenas em áudio lossless."),
            ("Autonomia / Potência", f"Autonomia: {facts['battery']} • Potência: {facts['power']}", "Bateria estendida com recarga sem fio e drivers premium", "Resolve estudos, treinos e chamadas com folga; o topo de linha soma acabamento e isolamento mais refinados."),
            ("Proteção / Resistência", facts["protection"], "Certificação IP avançada e materiais metálicos", "Proteção básica já cobre uso cotidiano e suor; vedação superior interessa em chuva forte ou uso extremo."),
            ("Reputação e entrega", f"{facts['reputation']} • {facts['shipping']}", "Garantia estendida e ecossistema proprietário", "Ótimo ponto de entrada com avaliação comprovada por milhares de compradores."),
        ])
    elif cat == "esportes-e-fitness":
        rows.extend([
            ("Volume / Embalagem", facts["capacity"], "Embalagens importadas ou selo especial (ex.: Creapure)", "Embalagens maiores reduzem o custo por dose e facilitam manter constância mês a mês."),
            ("Formulação / Pureza", "Dados conforme rótulo do produto (a confirmar na tabela nutricional)", "Versões isoladas/hidrolisadas com zero lactose ou laudo internacional", "Para a maioria dos praticantes, regularidade e dieta pesam mais do que frações mínimas de absorção."),
            ("Reputação e entrega", f"{facts['reputation']} • {facts['shipping']}", "Alta reputação com preço por porção bem superior", "Permite manter a suplementação contínua sem pesar no orçamento mensal."),
            ("Garantia / Procedência", "A confirmar no anúncio (conferir loja oficial e lote)", "Distribuidor oficial / selo de autenticidade", "Sempre verificar vendedor autorizado e validade na página da oferta."),
        ])
    elif cat == "eletrodomesticos":
        rows.extend([
            ("Potência e capacidade", f"Potência: {facts['power']} • Capacidade: {facts['capacity']}", "Alta potência, painéis digitais completos e maior litragem", "Resolve com folga a rotina doméstica; modelos premium compensam em famílias grandes ou uso intenso."),
            ("Voltagem / Instalação", facts["voltage"], "Opções bivolt ou linha inox de embutir", "Conferir sempre a voltagem correta (127 V / 220 V) antes de finalizar a compra."),
            ("Reputação e entrega", f"{facts['reputation']} • {facts['shipping']}", "Acabamento premium e recursos extras de programação", "Entrega agilidade imediata na cozinha ou climatização gastando bem menos."),
            ("Garantia / Assistência", "A confirmar no anúncio (consultar prazo do fabricante)", "Garantia estendida e linha premium da marca", "Marcas populares costumam ter reposição mais simples de peças e acessórios."),
        ])
    elif cat == "acessorios-para-veiculos":
        rows.extend([
            ("Potência / Voltagem", f"Potência: {facts['power']} • Voltagem: {facts['voltage']}", "Equipamento de ciclo contínuo para oficina profissional", "Atende muito bem emergências e manutenção particular em casa ou na garagem."),
            ("Proteção / Uso", facts["protection"], "Vedação industrial e carcaça reforçada", "Leve e prático para levar no porta-malas; a linha profissional só compensa em uso comercial diário."),
            ("Reputação e entrega", f"{facts['reputation']} • {facts['shipping']}", "Suporte técnico corporativo com custo bem superior", "Custo acessível que se paga rapidamente evitando serviços avulsos."),
            ("Garantia / Compatibilidade", "A confirmar no anúncio (checar modelo do veículo)", "Especificação sob medida / linha profissional", "Conferir medidas, amperagem e aplicação exata no seu carro ou moto."),
        ])
    else:
        rows.extend([
            ("Especificações do catálogo", f"Capacidade/medida: {facts['capacity']} • Conexão: {facts['connectivity']}", "Linha profissional de alta precisão / baixa latência", "Entrega consistência para home office, estudos e lazer sem superdimensionar o gasto."),
            ("Compatibilidade / Garantia", "A confirmar no anúncio (conferir plataforma e versão)", "Suporte corporativo e recursos extras de software", "Verifique compatibilidade exata com seu equipamento antes de concluir."),
            ("Reputação e entrega", f"{facts['reputation']} • {facts['shipping']}", "Alta durabilidade em uso corporativo extremo", "Boa relação entre estabilidade, preço e facilidade de reposição."),
        ])

    return rows


def product_priority_score(product: dict[str, Any]) -> float:
    rating = float(product.get("rating") or 4.5)
    reviews = max(0, int(product.get("reviewsNumber") or 0))
    discount = max(0, int(product.get("discountPercent") or 0))
    pos = max(1, int(product.get("positionInCat") or 10))
    featured_bonus = 6.0 if product.get("featured") else 0.0
    return (
        (12.0 - pos) * 2.2
        + min(12.0, math.log10(reviews + 10) * 2.4)
        + (rating - 4.0) * 6.0
        + min(18.0, discount * 0.35)
        + featured_bonus
    )


def load_products(products_path: Path = PRODUCTS_PATH) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    if not products_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {products_path}")
    raw_text = products_path.read_text(encoding="utf-8").strip()
    if not raw_text:
        raise ValueError(f"Catálogo vazio em {products_path}; abortando para preservar artigos e links fixos.")
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido em {products_path}: {exc}; abortando para preservar blog.") from exc

    raw_list = data if isinstance(data, list) else data.get("products", [])
    if not isinstance(raw_list, list) or not raw_list:
        raise ValueError(f"Lista 'products' ausente ou vazia em {products_path}; abortando com segurança.")

    by_id: dict[str, dict[str, Any]] = {}
    active_list: list[dict[str, Any]] = []
    for p in raw_list:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("productId") or "").strip()
        if pid:
            by_id[pid] = p
        ok, _ = is_product_active(p)
        if ok:
            active_list.append(p)

    active_cats = {str(p.get("categorySlug") or "").strip() for p in active_list if str(p.get("categorySlug") or "").strip()}
    if len(active_list) < MIN_SAFE_CATALOG_PRODUCTS or len(active_cats) < MIN_SAFE_CATEGORIES:
        raise ValueError(
            f"Catálogo degradado ({len(active_list)} produtos ativos em {len(active_cats)} categorias; "
            f"mínimo seguro: {MIN_SAFE_CATALOG_PRODUCTS} produtos e {MIN_SAFE_CATEGORIES} categorias). "
            "Execução abortada para preservar artigos fixos, hubs e links de afiliado."
        )
    return active_list, by_id


def load_articles_db(db_path: Path = ARTICLES_DB_PATH) -> dict[str, Any]:
    if not db_path.exists():
        return {"site": "CharmePro", "updatedAt": "", "total": 0, "articles": []}
    data = json.loads(db_path.read_text(encoding="utf-8"))
    if not isinstance(data.get("articles"), list):
        data["articles"] = []
    return data


def save_articles_db(db: dict[str, Any], db_path: Path = ARTICLES_DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(db, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".artigos_tmp_", suffix=".json", dir=str(db_path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, db_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def find_similar_product(
    category_slug: str,
    reference_title: str,
    reference_price: float | None,
    active_products: list[dict[str, Any]],
    exclude_ids: set[str],
) -> dict[str, Any] | None:
    """Encontra o produto ativo mais similar na mesma categoria (por palavras-chave + faixa de preço)."""
    same_cat = [
        p for p in active_products
        if str(p.get("categorySlug")) == category_slug and str(p.get("productId")) not in exclude_ids
    ]
    if not same_cat:
        return None

    ref_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", unicodedata.normalize("NFKD", reference_title).encode("ascii", "ignore").decode("ascii").lower())
        if tok not in STOPWORDS_TAIL
    }

    def similarity(p: dict[str, Any]) -> float:
        p_tokens = set(
            re.findall(r"[a-z0-9]{3,}", unicodedata.normalize("NFKD", str(p.get("title", ""))).encode("ascii", "ignore").decode("ascii").lower())
        )
        overlap = len(ref_tokens & p_tokens) * 10.0
        price_sim = 0.0
        if reference_price and reference_price > 0:
            ratio = abs(float(p["price"]) - reference_price) / max(reference_price, 1.0)
            price_sim = max(0.0, 12.0 - ratio * 15.0)
        return overlap + price_sim + product_priority_score(p) * 0.25

    same_cat.sort(key=similarity, reverse=True)
    return same_cat[0]


def pick_next_products(
    active_products: list[dict[str, Any]],
    existing_articles: list[dict[str, Any]],
    count: int,
    new_catalog_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    published_ids = {str(a.get("productId", "")) for a in existing_articles}
    candidates = [p for p in active_products if str(p.get("productId", "")) not in published_ids]
    if not candidates or count <= 0:
        return []

    new_ids = new_catalog_ids or set()
    cat_article_counts: dict[str, int] = {}
    for a in existing_articles:
        cs = str(a.get("categorySlug", ""))
        cat_article_counts[cs] = cat_article_counts.get(cs, 0) + 1

    # Prioriza produtos novos no produtos.json e melhor score por categoria
    candidates.sort(
        key=lambda p: (
            1 if str(p.get("productId", "")) in new_ids else 0,
            product_priority_score(p),
        ),
        reverse=True,
    )

    picked: list[dict[str, Any]] = []
    picked_ids: set[str] = set()

    # Rodadas balanceadas priorizando categorias com menos artigos publicados (1 por categoria por rodada)
    while len(picked) < count:
        round_cats: set[str] = set()
        # Ordena categorias disponíveis priorizando: 1) categorias com produto NOVO no catálogo, 2) menor número de artigos
        cats_with_new = {
            str(p.get("categorySlug", ""))
            for p in candidates
            if str(p.get("productId", "")) in new_ids and str(p.get("productId", "")) not in picked_ids
        }
        available_cats = sorted(
            {str(p.get("categorySlug", "")) for p in candidates if str(p.get("productId", "")) not in picked_ids},
            key=lambda c: (0 if c in cats_with_new else 1, cat_article_counts.get(c, 0), c),
        )
        added_this_round = False
        for cat in available_cats:
            if len(picked) >= count:
                break
            if cat in round_cats:
                continue
            for p in candidates:
                pid = str(p.get("productId", ""))
                if pid in picked_ids or str(p.get("categorySlug", "")) != cat:
                    continue
                picked.append(p)
                picked_ids.add(pid)
                round_cats.add(cat)
                cat_article_counts[cat] = cat_article_counts.get(cat, 0) + 1
                added_this_round = True
                break
        if not added_this_round:
            break

    return picked


def build_unique_slug(product: dict[str, Any], existing_slugs: set[str], blog_dir: Path = BLOG_DIR) -> str:
    reserved = existing_slugs | {s["hubSlug"] for s in CATEGORY_HUB_SPECS} | {c["slug"] for c in COMPARATIVE_GUIDE_SPECS}
    base = slugify(clean_short_name(product["title"], 50))
    candidate = f"{base}-guia-de-compra"
    if candidate not in reserved and not (blog_dir / f"{candidate}.html").exists():
        return candidate
    pid = str(product["productId"]).lower()
    candidate = f"{base}-{pid}"
    idx = 2
    while candidate in reserved or (blog_dir / f"{candidate}.html").exists():
        candidate = f"{base}-{pid}-{idx}"
        idx += 1
    return candidate


VITRINE_CATEGORY_KEYWORDS: dict[str, set[str]] = {
    "celulares-e-telefones": {"celular", "celulares", "smartphone", "smartphones", "telefone", "telefones", "iphone", "galaxy", "moto", "mobile", "carregador"},
    "eletronicos-audio-e-video": {"eletronico", "eletronicos", "audio", "video", "fone", "fones", "som", "caixa", "tv", "projetor", "headset", "bluetooth"},
    "informatica": {"informatica", "computador", "notebook", "pc", "gamer", "games", "mouse", "teclado", "monitor", "impressora", "rede", "cabo"},
    "acessorios-para-veiculos": {"veiculo", "veiculos", "carro", "carros", "moto", "motos", "automotivo", "pneu", "bateria", "compressor", "aspirador"},
    "eletrodomesticos": {"eletrodomestico", "eletrodomesticos", "cozinha", "casa", "air", "fryer", "ventilador", "liquidificador", "cafeteira", "microondas"},
    "esportes-e-fitness": {"esporte", "esportes", "fitness", "suplemento", "suplementos", "creatina", "whey", "treino", "academia", "saude", "corrida"},
}


def resolve_vitrine_category_slug(
    category_slug: str,
    category_name: str = "",
    valid_slugs: set[str] | None = None,
) -> str:
    """Resolve o slug da categoria na vitrine principal (ou a categoria mais similar disponível)."""
    available = valid_slugs if valid_slugs else set(VITRINE_CATEGORY_KEYWORDS.keys())
    norm_slug = slugify(category_slug or "", max_len=64)
    if norm_slug in available:
        return norm_slug

    tokens = set(
        re.findall(
            r"[a-z0-9]{2,}",
            unicodedata.normalize("NFKD", f"{category_slug} {category_name}").encode("ascii", "ignore").decode("ascii").lower(),
        )
    )
    best_slug = "celulares-e-telefones" if "celulares-e-telefones" in available else next(iter(sorted(available)))
    best_score = -1
    for candidate in sorted(available):
        cand_tokens = set(candidate.split("-")) | VITRINE_CATEGORY_KEYWORDS.get(candidate, set())
        score = len(tokens & cand_tokens)
        if score > best_score:
            best_score = score
            best_slug = candidate
    return best_slug


def smart_truncate(text: str, max_len: int = 155) -> str:
    """Trunca texto respeitando fronteira de palavra (sem cortar palavras ao meio)."""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-/|+")
    if len(cut) < 40:
        cut = cleaned[: max_len - 1].rstrip(" ,;:-/|+")
    if not cut.endswith("."):
        cut += "."
    return cut


def build_clean_description(
    short_name: str,
    cat_name: str,
    product: dict[str, Any] | None = None,
    month_year: str | None = None,
) -> str:
    """
    Gera meta description comercial entre 140 e 160 caracteres (sem cortar palavras),
    com benefício real, mês/ano atualizado e chamada sutil para conferir o preço atual.
    """
    my = month_year or format_month_year_br()
    price_val = float(product["price"]) if isinstance(product, dict) and product.get("price") else 0.0
    discount = int(product.get("discountPercent") or 0) if isinstance(product, dict) else 0
    rating = product.get("rating") if isinstance(product, dict) else None

    benefit_parts: list[str] = []
    if discount >= 10:
        benefit_parts.append(f"{discount}% OFF")
    if rating is not None and float(rating) >= 4.5:
        benefit_parts.append(f"nota {float(rating):.1f}★")
    if price_val > 0:
        benefit_parts.append(f"a partir de {format_brl(price_val)}")

    benefit_short = ", ".join(benefit_parts[:2]) if benefit_parts else f"destaque em {cat_name}"

    def make_candidates(name: str) -> list[str]:
        return [
            f"{name} vale a pena em {my}? Veja resumo rápido, prós, contra real e comparativo ({benefit_short}). Confira o preço atualizado.",
            f"Guia atualizado ({my}): {name} compensa? Confira veredito rápido, prós, pontos de atenção e comparativo. Veja o preço atualizado.",
            f"Análise real de {name} ({my}): para quem vale a pena, prós, cuidados e comparativo direto ({benefit_short}). Confira a oferta atual.",
            f"{name} ({my}): pontos fortes, o que ficar de olho e veredito direto em {cat_name}. Confira o preço atualizado no Mercado Livre.",
            f"Guia {my} de {name}: resumo rápido, prós, ponto de atenção e comparativo com top de linha. Confira o preço atualizado agora.",
            f"{name} vale a pena? Guia {my} com resumo rápido, prós, contra real e comparativo de preço. Confira a oferta atualizada agora.",
        ]

    for max_name in (46, 40, 34, 28, 22):
        trimmed_name = clean_short_name(short_name, max_name)
        for cand in make_candidates(trimmed_name):
            cand = re.sub(r"\s+", " ", cand).strip()
            if 140 <= len(cand) <= 160:
                return cand

    # Fallback determinístico garantido em [140, 160] sem cortar palavras
    base_name = clean_short_name(short_name, 34)
    cand = f"{base_name} vale a pena em {my}? Veja veredito rápido, prós, ponto de atenção e comparativo. Confira o preço atualizado."
    if len(cand) < 140:
        extras = [
            f" Guia completo em {cat_name}.",
            " Veja a oferta atual no Mercado Livre.",
            " Compare antes de decidir.",
        ]
        for ex in extras:
            if len(cand) + len(ex) <= 160:
                cand = cand + ex
            if 140 <= len(cand) <= 160:
                return cand
    if len(cand) > 160:
        cand = smart_truncate(cand, 158)
    return cand


def build_verdict_summary(article: dict[str, Any], product: dict[str, Any]) -> dict[str, str]:
    """
    Constrói os 4 pontos escaneáveis do bloco 'Resumo Rápido / Veredito' (TL;DR)
    usando somente dados reais do catálogo.
    """
    short_name = article["shortName"]
    cat_name = article["category"]
    facts = extract_verified_facts(product)
    subtype = detect_product_subtype(product)
    price = float(product["price"])
    orig_price = product.get("originalPrice")
    discount = int(product.get("discountPercent") or 0)
    free_shipping = bool(product.get("freeShipping"))
    rating_val = product.get("rating")
    reviews_num = int(product.get("reviewsNumber") or 0)
    top_label, top_price = get_top_line_reference(product)
    savings = max(0.0, top_price - price)

    audience_map = {
        "smartphone": f"Quem busca um smartphone confiável para rotina diária (mensageiros, bancos, redes e fotos) economizando frente a modelos premium.",
        "carregador_cabo": f"Quem precisa repor ou melhorar a velocidade de recarga diária com um acessório bem avaliado e seguro.",
        "acessorio_mobile": f"Quem quer mais praticidade e proteção no uso diário do celular sem pagar preço de acessório de grife.",
        "fone_bluetooth": f"Quem quer um fone sem fio prático para trabalho, estudos, chamadas e treinos com ótimo retorno pelo valor investido.",
        "caixa_som": f"Quem busca som prático e portátil para casa, reuniões com amigos ou lazer sem gastar em equipamentos profissionais.",
        "video_streaming": f"Quem quer melhorar a experiência de filmes, séries ou conectividade em casa com instalação simples.",
        "creatina": f"Quem treina com regularidade e quer manter a suplementação diária com melhor rendimento e menor custo por dose.",
        "whey_proteina": f"Quem busca praticidade para bater a meta diária de proteínas sem estourar o orçamento mensal.",
        "suplemento_geral": f"Praticantes de atividade física que procuram um suplemento bem aceito para complementar dieta e rotina de treinos.",
        "equipamento_fitness": f"Quem quer equipar treinos em casa ou na academia com bom equilíbrio entre durabilidade e preço.",
        "eletro_cozinha": f"Quem quer ganhar tempo no preparo diário das refeições com um aparelho prático e fácil de limpar.",
        "climatizacao": f"Quem precisa aliviar o calor em quartos ou salas com boa ventilação e baixo investimento.",
        "limpeza_casa": f"Quem busca agilizar a limpeza semanal da casa com menos esforço e bom custo-benefício.",
        "automotivo_eletrico": f"Motoristas e motociclistas que querem prevenir imprevistos na estrada e fazer manutenção rápida em casa.",
        "encaixe_tamanho_veiculo": f"Quem precisa de proteção ou reposição prática para carro ou moto com bom acabamento pelo preço.",
        "insumo_impressao": f"Quem imprime ou produz projetos com frequência e quer consistência técnica com bom rendimento por unidade.",
        "gift_card_digital": f"Quem quer recarregar saldo na loja oficial do console com praticidade, presentear alguém ou aproveitar descontos sem cadastrar cartão.",
        "periferico_gamer": f"Quem joga ou trabalha no PC/console e busca boa resposta, compatibilidade e durabilidade sem pagar preço extremo.",
        "rede_armazenamento": f"Quem quer estabilidade de conexão ou armazenamento confiável para home office, estudos e lazer.",
    }
    who_for = audience_map.get(
        subtype,
        f"Quem procura um item bem avaliado em {cat_name} para uso cotidiano, priorizando equilíbrio entre entrega prática e valor investido.",
    )

    # Principal destaque (pró real)
    pro_parts: list[str] = []
    if rating_val is not None and reviews_num >= 100:
        rev_fmt = f"{reviews_num / 1000:.1f} mil".replace(".", ",") if reviews_num >= 1000 else str(reviews_num)
        pro_parts.append(f"nota {float(rating_val):.1f}★ com {rev_fmt} avaliações")
    elif rating_val is not None:
        pro_parts.append(f"avaliação média de {float(rating_val):.1f}★")
    if discount >= 15:
        pro_parts.append(f"{discount}% de desconto real no catálogo")
    spec_highlights = [
        v for k, v in (
            ("armazenamento", facts["storage"]),
            ("bateria", facts["battery"]),
            ("potência", facts["power"]),
            ("capacidade", facts["capacity"]),
            ("conectividade", facts["connectivity"]),
        )
        if v != "A confirmar no anúncio"
    ]
    if spec_highlights:
        pro_parts.append(f"especificações em destaque ({', '.join(spec_highlights[:2])})")
    if free_shipping:
        pro_parts.append("opção de frete grátis indicada")

    if pro_parts:
        main_pro = f"Combina {', '.join(pro_parts[:3])}, posicionando {short_name} entre os destaques de {cat_name}."
    else:
        main_pro = f"Forte aceitação entre os mais vendidos de {cat_name}, entregando o essencial para o uso diário sem complicação."

    # Ponto de atenção (contra real e honesto)
    con_map = {
        "smartphone": "Não substitui um topo de linha em zoom óptico ou jogos pesados; confirme memória, 4G/5G e carregador na caixa no anúncio.",
        "carregador_cabo": "Confira o padrão exato do conector (USB-C/Lightning) e se o cabo acompanha a fonte antes de fechar o pedido.",
        "fone_bluetooth": "Em ambientes muito barulhentos o isolamento varia conforme o modelo; confira proteção IP e ponteiras inclusas no anúncio.",
        "caixa_som": "A duração real da bateria diminui em volume máximo; valide o nível de proteção contra água (IP) para uso externo.",
        "creatina": "Resultados dependem de uso diário contínuo; sempre verifique o lacre original, a validade e a loja oficial no anúncio.",
        "whey_proteina": "Confira teor de lactose, sabor selecionado e tabela nutricional completa antes de comprar se tiver restrições alimentares.",
        "eletro_cozinha": f"Atenção obrigatória à voltagem ({facts['voltage']}): selecione 127V ou 220V correta para sua tomada antes de concluir.",
        "climatizacao": f"Verifique a voltagem correta ({facts['voltage']}) e o nível de ruído/espaço disponível no cômodo antes da compra.",
        "limpeza_casa": f"Confira a voltagem ({facts['voltage']}) e se o reservatório ou autonomia atendem o tamanho da sua residência.",
        "automotivo_eletrico": f"Equipamento voltado para emergências e manutenção particular (não uso contínuo de oficina); confirme alimentação ({facts['voltage']}).",
        "encaixe_tamanho_veiculo": "Confirme tabela de tamanhos ou compatibilidade exata com o ano/modelo do seu veículo na descrição do vendedor.",
        "insumo_impressao": "Verifique compatibilidade exata (modelo da impressora, bitola/material ou rendimento) antes de finalizar para evitar trocas.",
        "gift_card_digital": "Confirme a região da conta (Brasil), o prazo de envio digital do código e se o vendedor é loja oficial antes de concluir.",
        "periferico_gamer": "Confirme compatibilidade exata com seu console ou sistema operacional e verifique garantia nacional no anúncio.",
    }
    main_con = con_map.get(
        subtype,
        "Itens não listados no resumo (como voltagem, garantia do fabricante ou acessórios extras) devem ser confirmados na página da oferta.",
    )

    # Faixa de preço / oferta atual puxada de produtos.json
    price_line = format_brl(price)
    if discount > 0 and isinstance(orig_price, (int, float)) and float(orig_price) > price:
        price_line += f" ({discount}% OFF sobre {format_brl(float(orig_price))})"
    if free_shipping:
        price_line += " • Frete Grátis"
    if subtype == "gift_card_digital":
        price_line += " — valor de referência sincronizado com o catálogo (confira eventuais descontos ou cashback ativos no Mercado Livre)."
    elif savings >= 25:
        price_line += f" — economia estimada de ~{format_brl(savings)} frente a um {top_label.lower()}."
    else:
        price_line += " — valor de referência sincronizado com o catálogo (sujeito a variação no Mercado Livre)."

    return {
        "whoFor": who_for,
        "mainPro": main_pro,
        "mainCon": main_con,
        "priceSummary": price_line,
    }


def render_top_offer_card(
    article: dict[str, Any],
    product: dict[str, Any],
    vitrine_category_url: str,
) -> str:
    """Mini-card de oferta acima da dobra (compacto no mobile, sincronizado com produtos.json)."""
    price = float(product["price"])
    orig_price = product.get("originalPrice")
    discount = int(product.get("discountPercent") or 0)
    free_shipping = bool(product.get("freeShipping"))
    affiliate_url = str(product["affiliateUrl"]).strip()
    pid = str(product.get("productId") or "")
    cat_slug = str(product.get("categorySlug") or "")
    cat_name = str(article.get("category") or product.get("category") or "Ofertas")
    short_name = str(article.get("shortName") or clean_short_name(product["title"], 50))
    cover_img = str(article.get("image") or product["image"])
    alt_text = f"{short_name} — oferta atualizada na categoria {cat_name}"
    cta_label = pick_cta_label(pid, CTA_LABELS_TOP)

    badges: list[str] = ['<span class="top-offer-kicker">Oferta sincronizada</span>']
    if discount > 0:
        badges.append(f'<span class="wtb-discount-tag">{discount}% OFF</span>')
    if free_shipping:
        badges.append('<span class="wtb-shipping-tag">✓ Frete Grátis</span>')

    old_price_html = (
        f'<span class="wtb-price-old">De {html.escape(format_brl(float(orig_price)))}</span>'
        if isinstance(orig_price, (int, float)) and float(orig_price) > price
        else ""
    )

    return f"""        <aside class="top-offer-card" aria-label="Oferta atual de {html.escape(short_name)}">
          <a
            href="{html.escape(affiliate_url)}"
            target="_blank"
            rel="sponsored noopener noreferrer"
            class="top-offer-thumb"
            title="Ver oferta de {html.escape(short_name)} no Mercado Livre"
            aria-label="Ver oferta de {html.escape(short_name)} no Mercado Livre"
            data-ga-affiliate="1"
            data-ga-placement="hero_image"
            data-product-id="{html.escape(pid)}"
            data-product-name="{html.escape(product['title'][:100])}"
            data-category="{html.escape(cat_slug)}"
            data-price="{price:.2f}"
            data-discount-percent="{discount}"
          >
            <img src="{html.escape(cover_img)}" alt="{html.escape(alt_text)}" loading="eager" fetchpriority="high" decoding="async" />
          </a>
          <div class="top-offer-info">
            <div class="top-offer-badge-row">{"".join(badges)}</div>
            <p class="top-offer-name">{html.escape(product['title'])}</p>
            <div class="top-offer-prices">
              {old_price_html}
              <span class="top-offer-price-now">{html.escape(format_brl(price))}</span>
            </div>
          </div>
          <div class="top-offer-cta-col">
            <a
              href="{html.escape(affiliate_url)}"
              target="_blank"
              rel="sponsored noopener noreferrer"
              class="btn-affiliate-primary"
              data-ga-affiliate="1"
              data-ga-placement="top_offer_card"
              data-product-id="{html.escape(pid)}"
              data-product-name="{html.escape(product['title'][:100])}"
              data-category="{html.escape(cat_slug)}"
              data-price="{price:.2f}"
              data-discount-percent="{discount}"
            >{html.escape(cta_label)}</a>
            <a
              href="{html.escape(vitrine_category_url)}"
              class="wtb-secondary-link"
              data-ga-vitrine-cat="{html.escape(cat_slug)}"
              data-ga-placement="top_offer_vitrine"
            >Ver mais em {html.escape(cat_name)}</a>
          </div>
        </aside>"""


CURATED_CARD_EXCERPTS: dict[str, str] = {
    "MLB54982411": "256GB, 8GB RAM, câmera de 50MP, tela 6.7\", NFC e proteção IP54 com nota 4.9★ (142,1 mil avaliações). Veja quando compensa frente ao A07 e ao Moto G06.",
    "MLB54961556": "256GB e 8GB RAM com 194,1 mil avaliações (4.9★): um dos intermediários mais validados da vitrine. Confira o que entrega e o que conferir antes de comprar.",
    "MLB24028629": "Bluetooth 5.3, até 30H de autonomia, 2 mics com IA e app de equalização com 50% OFF (4.9★). Saiba quando escolher o P20i em vez de pagar mais por ANC.",
    "MLB55762063": "256GB, câmera de 50MP e bateria de 5.200 mAh abaixo de R$ 900 (60% OFF, nota 4.9★). Descubra para quem 4GB RAM resolve bem sem gastar em modelo premium.",
    "MLB38176139": "Cancelamento de ruído adaptativo (ANC), Bluetooth 5.4, 45H de bateria, IP54 e estojo 2-em-1 com 46% OFF. Veja se o salto frente ao P20i compensa no seu uso.",
    "MLB52039200": "Intra-auricular leve da Samsung com 54,3 mil avaliações (4.9★) e integração direta no ecossistema Galaxy. Confira prós, ponto de atenção e preço atual.",
    "MLB25929487": "Embalagem econômica de 1kg com 56% OFF e 554,9 mil avaliações (4.9★): menor custo por dose para quem mantém suplementação diária contínua.",
    "MLB19603205": "Pote compacto de 250g líder em vendas (398,9 mil avaliações, 4.9★) com 41% OFF — porta de entrada prática para começar sem imobilizar alto valor.",
    "MLB19698479": "Creatina sem sabor em pote intermediário de 300g com nota 4.8★ (76,4 mil avaliações). Veja quando a embalagem de 300g vale mais que 250g ou 1kg.",
    "MLB40182325": "Whey concentrado 1kg com 60% OFF e 71,4 mil avaliações (4.9★). Analisamos custo por porção, sabor morango e o que conferir na tabela nutricional.",
    "MLB24117280": "Headphone dobrável com Bluetooth e cabo P2 3,5mm com 52% OFF (72,9 mil avaliações, 4.9★): alternativa versátil para estudar ou trabalhar sem depender só da bateria.",
    "MLBU767944712": "Projetor compacto com Android 11, Wi-Fi 5G e Bluetooth com 48% OFF (43 mil avaliações). Saiba em quais ambientes ele brilha e qual o cuidado com luminosidade.",
    "MLB33997846": "Controle oficial Sony DualSense para PS5 com gatilhos adaptáveis e 24% OFF (40,5 mil avaliações, 4.9★). Confira cuidados de compatibilidade no PC e garantia.",
    "MLB21278806": "Filamento PETG 1,75mm (1kg) com 41% OFF e 42,8 mil avaliações (4.8★): maior resistência mecânica e térmica para peças funcionais em impressoras 3D.",
    "MLB23487120": "Filamento PLA High Speed 1,75mm (1kg) Top #1 na categoria (62,6 mil avaliações, 4.9★): acabamento limpo e fluxo estável para impressões rápidas.",
    "MLB61323368": "Ventilador de mesa Arno 40cm com 6 pás e nota 4.9★ (20% OFF). Veja o que checar sobre voltagem 127V/220V, espaço na bancada e nível de vento.",
    "MLB27080589": "Kit com 2 refis Acqua Pure para purificadores Electrolux (PE12A/PE12B/PE12G/PC01X) com 119,1 mil avaliações (4.9★) e 21% OFF na reposição.",
    "MLB15578948": "Liquidificador Mondial 550W campeão em volume (388,3 mil avaliações, 4.8★) com 41% OFF: potência certa para rotina doméstica gastando perto de R$ 100.",
    "MLBU1458199008": "Leitor OBD2 Bluetooth para Android e iOS com 58% OFF (37,3 mil avaliações) abaixo de R$ 20: ajuda a identificar códigos de falha antes de ir à oficina.",
    "MLB21672188": "Aspirador pó, água e soprador WAP 1400W com 30% OFF (109,6 mil avaliações, 4.8★): limpa carro, garagem e estofados economizando em lava-rápidos.",
    "MLB62564330": "Carregador inteligente 12V 6A bivolt com display digital e função reparo (52% OFF, 4.8★): compacto para emergências de bateria em carro e moto.",
}


def build_card_excerpt(article: dict[str, Any]) -> str:
    """Gera resumo curto e único focado no diferencial real do produto (sem texto-padrão repetitivo)."""
    pid = str(article.get("productId") or "")
    if pid in CURATED_CARD_EXCERPTS:
        return CURATED_CARD_EXCERPTS[pid]

    prod = article.get("product") if isinstance(article.get("product"), dict) else article
    attrs = extract_micro_attrs(article)
    rating = prod.get("rating")
    reviews = int(prod.get("reviewsNumber") or 0)
    discount = int(article.get("discountPercent") or prod.get("discountPercent") or 0)
    price = float(article.get("price") or prod.get("price") or 0)
    subtype = detect_product_subtype(prod)

    rev_str = f"{reviews / 1000:.1f} mil".replace(".", ",") if reviews >= 1000 else (str(reviews) if reviews > 0 else "")
    proof = f"nota {float(rating):.1f}★" + (f" ({rev_str} avaliações)" if rev_str else "") if rating is not None else "forte procura no catálogo"
    spec_lead = ", ".join(attrs[:3]) if attrs else article.get("category", "Oferta selecionada")
    disc_str = f" com {discount}% OFF" if discount >= 10 else (f" na faixa de {format_brl(price)}" if price > 0 else "")

    subtype_angles = {
        "smartphone": f"{spec_lead}{disc_str} e {proof}. Veja onde entrega bom desempenho no dia a dia e o que conferir antes de escolher.",
        "fone_bluetooth": f"{spec_lead}{disc_str} ({proof}). Confira autonomia real, encaixe e se compensa frente a opções com ANC.",
        "creatina": f"{spec_lead}{disc_str} e {proof}: avaliamos rendimento por dose, pureza e quando o formato compensa no mês.",
        "whey_proteina": f"{spec_lead}{disc_str} ({proof}): veja custo por porção, perfil nutricional e pontos de atenção na compra.",
        "eletro_cozinha": f"{spec_lead}{disc_str} e {proof}. Confira potência, capacidade e cuidados com voltagem 127V/220V.",
        "climatizacao": f"{spec_lead}{disc_str} ({proof}): veja desempenho em quartos/salas e o que confirmar sobre voltagem e ruído.",
        "automotivo_eletrico": f"{spec_lead}{disc_str} e {proof}: prático para manutenção e emergências em casa ou na garagem.",
        "gift_card_digital": f"Saldo digital oficial ({proof}) para recarregar ou presentear sem cartão — confira região da conta e envio.",
        "periferico_gamer": f"{spec_lead}{disc_str} ({proof}): confira compatibilidade, resposta em jogos e garantia antes de fechar.",
        "insumo_impressao": f"{spec_lead}{disc_str} e {proof}: avaliamos consistência dimensional e rendimento por quilo na impressão 3D.",
    }
    return subtype_angles.get(
        subtype,
        f"{spec_lead}{disc_str} e {proof}. Confira prós reais, ponto de atenção e se o preço atual compensa.",
    )


def extract_headline_quality(text: str, core: str = "") -> str:
    """Extrai 1 qualidade real de destaque presente no título do produto sem repetir palavras do núcleo."""
    t = str(text or "")
    core_words = set(re.findall(r"[a-z0-9à-ÿ]{3,}", core.lower()))

    def overlaps_core(label: str) -> bool:
        lw = [w for w in re.findall(r"[a-z0-9à-ÿ]{3,}", label.lower()) if w not in ("com", "sem", "para")]
        return bool(lw) and all(w in core_words for w in lw)

    rules = (
        (r"cancelamento de ru[ií]do adaptativo|\banc\b", "ANC Adaptativo + 45h" if re.search(r"45\s*h", t, re.I) else "ANC Adaptativo"),
        (r"graves poderosos|bass", "Graves Potentes + 30h" if re.search(r"30\s*h", t, re.I) else "Graves Potentes"),
        (r"256\s*gb.*8\s*gb\s*ram.*ia|ia.*256\s*gb.*8\s*gb\s*ram", "256GB, 8GB RAM e IA"),
        (r"256\s*gb.*8\s*gb\s*ram", "256GB e 8GB RAM"),
        (r"sony\s*lytia", "128GB e Câm. Sony 50MP"),
        (r"\b(\d{2,3})\s*h(?:oras?)?\b(?:\s*de\s*reprodu|\s*bateria)?", lambda m: f"{m.group(1)}h Bateria"),
        (r"wi-?fi\s*5g", "Android Smart Wi-Fi 5G"),
        (r"\b1400\s*w\b", "1400W Alta Sucção"),
        (r"\b1350\s*w\b", "1350W 3 em 1"),
        (r"\b1250\s*w\b", "1250W Vertical"),
        (r"\b550\s*w\b", "550W Alta Potência"),
        (r"\b150\s*w\b", "7 Pás 150W"),
        (r"bivolt\s*inteligente", "Bivolt Inteligente"),
        (r"display\s*digital|visor\s*grande|tela\s*digital", "Display Digital"),
        (r"android\s*ios|obdii", "Android e iOS"),
        (r"playstation\s*5|dualsense", "Original PS5"),
        (r"1[.,]75\s*mm.*1\s*kg|1\s*kg.*1[.,]75\s*mm", "1,75mm • 1kg"),
        (r"pe12a", "Electrolux Pe12a/Pe12b"),
        (r"modo\s*sem\s*fio\s*e\s*p2", "Sem Fio + Cabo P2"),
        (r"100%\s*pura.*300\s*g|300\s*g.*sem\s*sabor", "300g Sem Sabor"),
        (r"100%\s*pura", "100% Pura"),
        (r"morango.*dark\s*lab|dark\s*lab.*morango", "Sabor Morango"),
        (r"\b(\d)\s*p[áa]s\b", lambda m: f"{m.group(1)} Pás 40cm" if "40cm" in t.lower() else f"{m.group(1)} Pás"),
        (r"\b(256|128|512)\s*gb\b", lambda m: f"{m.group(1)}GB"),
        (r"galaxy\s*buds", "Sem Fio TWS"),
        (r"\b(\d{2,3})\s*mp\b", lambda m: f"Câm. {m.group(1)}MP"),
    )
    for pat, out in rules:
        m = re.search(pat, t, flags=re.IGNORECASE)
        if m:
            cand = out(m) if callable(out) else out
            if not overlaps_core(cand):
                return cand
    return ""


def clean_card_display_title(raw_title: str, short_name: str | None = None, max_len: int = 58, full_product_title: str | None = None) -> str:
    """Gera título limpo e chamativo para cards destacando a qualidade principal buscada pelo comprador."""
    full_src = sanitize_title_punctuation(full_product_title or short_name or raw_title or "")
    # Remove prefixos genéricos redundantes de marketplace para destacar marca + modelo
    base = re.sub(r"^(?:celular\s+smartphone|smartphone\s+celular|celular|smartphone)\s+", "", full_src, flags=re.IGNORECASE)
    base = re.sub(r"^fone\s+de\s+ouvido\s+(?:sem\s+fio\s+)?(?:bluetooth\s*(?:5\.\d)?\s*)?", "Fone ", base, flags=re.IGNORECASE)
    base = re.sub(r"^prote[íi]na\s+", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\s*[-–—]\s*(?:azul|preto|branco|cinza|cor\s+\w+)\s*$", "", base, flags=re.IGNORECASE).strip()

    # Extrai núcleo limpo (marca + modelo)
    core = re.split(
        r"[,–—]|(?:\s+(?:com\s+ia|graves\s+poderosos|cancelamento\s+de\s+ru[ií]do|modo\s+sem\s+fio|dual\s+chip|dual\s+sim|4g\s+tela|android\s+11|para\s+playstation|bivolt\s+inteligente|100%\s+em\s+p[oó]|em\s+p[oó]\s+300g))",
        base,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" ,;:-—/|+")

    if len(core) > 36:
        core = core[:36].rsplit(" ", 1)[0].strip(" ,;:-—/|+") if " " in core[:36] else core[:36].strip(" ,;:-—/|+")

    # Evita cortes secos em termos compostos com fronteira de palavra exata
    rem = base[len(core):].lstrip(" ,;:-—/|+")
    for tail_token in ("RAM", "50MP", "Pura", "Sabor", "250g", "3D", "5", "1kg", "300g"):
        if re.match(rf"^{re.escape(tail_token)}(?:\b|$)", rem) and len(core) + 1 + len(tail_token) <= 40:
            core = f"{core} {tail_token}"
            rem = rem[len(tail_token):].lstrip(" ,;:-—/|+")

    words = core.split(" ")
    while len(words) > 3 and words[-1].lower().strip(" ,;:-—/|+") in STOPWORDS_TAIL:
        words.pop()
    core = " ".join(words).rstrip(" ,;:-—/|+")
    # Preserva marca importante quando o split removeu (ex.: Dark Lab)
    if "dark lab" in full_src.lower() and "dark lab" not in core.lower() and len(core) + 11 <= 40:
        core = f"{core} Dark Lab"

    quality = extract_headline_quality(full_src, core)
    if quality and quality.lower() not in core.lower() and len(core) + 3 + len(quality) <= max_len + 6:
        return f"{core} • {quality}"

    if len(core) >= 12:
        return core
    return full_src[:max_len].rsplit(" ", 1)[0].strip(" ,;:-—/|+") if len(full_src) > max_len else full_src


def extract_micro_attrs(article: dict[str, Any]) -> list[str]:
    """Extrai até 3 micro-atributos objetivos (armazenamento, RAM, voltagem, peso, autonomia) para cards."""
    prod = article.get("product") if isinstance(article.get("product"), dict) else article
    title = str(prod.get("title") or article.get("title") or "")
    attrs: list[str] = []
    seen: set[str] = set()
    patterns = (
        r"\b\d+\s*GB\s*RAM\b",
        r"\b\d+(?:[.,]\d+)?\s*(?:GB|TB)\b(?!\s*RAM)",
        r"\b\d+(?:[.,]\d+)?\s*MP\b",
        r"\b\d{4,5}\s*mAh\b",
        r"\b\d+\s*[hH]\b",
        r"\b(?:Bivolt|127\s*V|220\s*V|12\s*V)\b",
        r"\b\d+(?:[.,]\d+)?\s*(?:W|RMS)\b",
        r"\b\d+(?:[.,]\d+)?\s*(?:kg|g|L|ml)\b",
        r"\b(?:5G|4G|NFC|IP\d{2}|ANC|4K)\b",
    )
    for pat in patterns:
        for m in re.findall(pat, title, flags=re.IGNORECASE):
            token = re.sub(r"\s+", " ", m).strip()
            low = token.lower()
            if low not in seen:
                seen.add(low)
                attrs.append(token)
            if len(attrs) >= 3:
                return attrs
    if prod.get("freeShipping") and len(attrs) < 3:
        attrs.append("Frete Grátis")
    return attrs[:3]


def render_whatsapp_channel_box(placement: str = "blog_wa_strip") -> str:
    """Convite discreto para retenção no Canal Oficial do WhatsApp com identidade visual e UTM padronizada."""
    icon_badge = f'<svg class="wa-icon" width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><path d="{WHATSAPP_SVG_PATH}"/></svg>'
    icon_btn = f'<svg class="wa-icon" width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><path d="{WHATSAPP_SVG_PATH}"/></svg>'
    return f"""          <aside class="blog-wa-strip" aria-label="Canal oficial CharmePro no WhatsApp">
            <div class="blog-wa-copy">
              <span class="blog-wa-kicker">{icon_badge}<span>Canal Oficial no WhatsApp • Sem Spam</span></span>
              <p>
                Quedas reais de preço no Pix e FULL direto em <strong>“CharmePro — Ofertas e Achadinhos”</strong>.
              </p>
            </div>
            <a
              href="{html.escape(WHATSAPP_BLOG_CTA_URL)}"
              target="_blank"
              rel="noopener noreferrer"
              class="btn-blog-wa"
              data-ga-whatsapp="1"
              data-ga-placement="{html.escape(placement)}"
            >{icon_btn}<span>Entrar no Canal do WhatsApp →</span></a>
          </aside>"""


def render_verdict_box(article: dict[str, Any], product: dict[str, Any], month_year: str) -> str:
    """Renderiza o bloco 'Resumo Rápido / Veredito em 10 segundos' (TL;DR para Google, IAs e mobile)."""
    v = build_verdict_summary(article, product)
    return f"""        <section class="verdict-box" aria-label="Resumo rápido e veredito em 10 segundos">
          <div class="verdict-box-head">
            <h2 class="verdict-box-title">Resumo Rápido — Veredito em 10 segundos</h2>
            <span class="verdict-box-tag">Atualizado em {html.escape(month_year)}</span>
          </div>
          <dl class="verdict-grid">
            <div class="verdict-item">
              <dt>Para quem vale a pena</dt>
              <dd>{html.escape(v['whoFor'])}</dd>
            </div>
            <div class="verdict-item verdict-item--pro">
              <dt>Principal destaque (pró)</dt>
              <dd>{html.escape(v['mainPro'])}</dd>
            </div>
            <div class="verdict-item verdict-item--con">
              <dt>Ponto de atenção (contra real)</dt>
              <dd>{html.escape(v['mainCon'])}</dd>
            </div>
            <div class="verdict-item verdict-item--price">
              <dt>Faixa de preço / oferta atual</dt>
              <dd>{html.escape(v['priceSummary'])}</dd>
            </div>
          </dl>
        </section>"""


def is_description_broken(desc: str) -> bool:
    d = str(desc or "").strip()
    if len(d) < 60 or len(d) > 165:
        return True
    if re.search(r"\b(?:cus|compar|e|de|do|da|em|com|para)\.$", d, flags=re.IGNORECASE):
        return True
    return False


CATEGORY_HUB_SPECS: list[dict[str, str]] = [
    {
        "categorySlug": "celulares-e-telefones",
        "category": "Celulares e Telefones",
        "hubSlug": "melhores-celulares-custo-beneficio",
        "title": "Melhores Celulares e Acessórios Custo-Benefício: Guia Completo",
        "h1": "Melhores Celulares e Acessórios Custo-Benefício",
        "description": "Guias de compra e top ofertas em Celulares e Telefones: compare memória, bateria, câmera, descontos verificados e escolha com segurança.",
    },
    {
        "categorySlug": "eletronicos-audio-e-video",
        "category": "Eletrônicos, Áudio e Vídeo",
        "hubSlug": "melhores-fones-e-audio",
        "title": "Melhores Fones Bluetooth, Caixas de Som e Áudio: Guia Completo",
        "h1": "Melhores Fones, Áudio e Vídeo Custo-Benefício",
        "description": "Descubra os melhores fones Bluetooth, caixas de som e equipamentos de vídeo mais vendidos, com guias práticos e ofertas atualizadas.",
    },
    {
        "categorySlug": "informatica",
        "category": "Informática",
        "hubSlug": "melhores-ofertas-informatica-e-games",
        "title": "Melhores Ofertas de Informática, Periféricos e Games: Guia Completo",
        "h1": "Melhores Ofertas de Informática e Games",
        "description": "Seleção curada de periféricos, acessórios gamers, cabos e insumos de informática mais vendidos, com critérios objetivos de compra.",
    },
    {
        "categorySlug": "acessorios-para-veiculos",
        "category": "Acessórios para Veículos",
        "hubSlug": "melhores-acessorios-para-veiculos",
        "title": "Melhores Acessórios para Veículos, Carros e Motos: Guia Completo",
        "h1": "Melhores Acessórios para Veículos e Manutenção",
        "description": "Confira os acessórios automotivos mais bem avaliados para carro e moto: compressores, carregadores, limpeza e itens de emergência.",
    },
    {
        "categorySlug": "eletrodomesticos",
        "category": "Eletrodomésticos",
        "hubSlug": "melhores-eletrodomesticos-custo-beneficio",
        "title": "Melhores Eletrodomésticos Custo-Benefício para Casa e Cozinha",
        "h1": "Melhores Eletrodomésticos Custo-Benefício",
        "description": "Guia completo de eletrodomésticos mais vendidos: compare capacidade, potência, voltagem 127V/220V e encontre ofertas verificadas.",
    },
    {
        "categorySlug": "esportes-e-fitness",
        "category": "Esportes e Fitness",
        "hubSlug": "melhores-suplementos-fitness",
        "title": "Melhores Suplementos, Creatina e Itens Fitness: Guia Completo",
        "h1": "Melhores Suplementos e Itens Fitness",
        "description": "Guias práticos e ofertas em Esportes e Fitness: compare creatina, whey, custo por dose, pureza e os produtos mais bem avaliados.",
    },
]

CATEGORY_HUB_BY_SLUG: dict[str, dict[str, str]] = {
    spec["categorySlug"]: spec for spec in CATEGORY_HUB_SPECS
}

COMPARATIVE_GUIDE_SPECS: list[dict[str, Any]] = [
    {
        "slug": "comparativo-celulares-custo-beneficio",
        "categorySlug": "celulares-e-telefones",
        "category": "Celulares e Telefones",
        "hubSlug": "melhores-celulares-custo-beneficio",
        "articleSlug": "smartphone-motorola-moto-g06-256gb-4gb-ram-guia-de-compra",
        "articleAnchorTitle": "Guia completo do Motorola Moto G06 (256GB / 4GB RAM)",
        "title": "Comparativo de Celulares Custo-Benefício: Moto G06 vs Galaxy A17, Moto G17 e A07",
        "h1": "Comparativo de Celulares Custo-Benefício: qual escolher?",
        "description": "Comparativo de celulares custo-benefício: Moto G06, Galaxy A17, Moto G17 e Galaxy A07 lado a lado com preços, memória, bateria e onde comprar.",
        "intro": (
            "Comparamos quatro smartphones entre os mais vendidos da vitrine CharmePro — usando apenas dados reais "
            "do catálogo atual — para ajudar você a decidir entre economizar com 256 GB no Moto G06, subir para 8 GB "
            "de RAM com NFC no Galaxy A17, priorizar tela FHD+ no Moto G17 ou apostar no volume de avaliações do Galaxy A07."
        ),
        "productRoles": [
            ("MLB55762063", "Melhor preço com 256 GB", "Quem quer máximo espaço interno pagando menos de R$ 1.000"),
            ("MLB54982411", "Mais completo (8 GB + NFC + IP54)", "Quem faz pagamentos por aproximação e abre muitos apps"),
            ("MLB65041642", "Foco em tela FHD+ e câmera Sony", "Quem prioriza nitidez de tela e sensor Sony Lytia 600"),
            ("MLB54961556", "Campeão em avaliações (8 GB RAM)", "Quem valoriza prova social forte com 256 GB e 8 GB RAM"),
        ],
        "tableColumns": ("Modelo", "Memória / RAM", "Câmera / Bateria / Extras", "Preço e Reputação"),
        "faqs": [
            (
                "Qual é a principal diferença entre o Motorola Moto G06 e o Samsung Galaxy A17?",
                "Pelos dados do catálogo, ambos oferecem 256 GB e câmera de 50 MP, mas o Moto G06 sai bem mais em conta "
                "com 4 GB de RAM, enquanto o Galaxy A17 entrega 8 GB de RAM, NFC e proteção IP54 por um valor maior.",
            ),
            (
                "Para quem o Motorola Moto G17 (128 GB) faz mais sentido do que o Moto G06 (256 GB)?",
                "O Moto G17 se destaca por trazer tela FHD+ e câmera de 50 MP Sony Lytia 600 com 4 GB RAM + 8 GB RAM Boost "
                "citados no título; já o Moto G06 ganha em espaço interno (256 GB) e preço mais baixo.",
            ),
            (
                "4 GB de RAM ainda atendem bem ou vale pagar mais por 8 GB de RAM?",
                "Para uso básico (mensageiros, redes sociais, bancos e vídeos), 4 GB com 256 GB de espaço resolvem bem; "
                "se você alterna muitos aplicativos pesados ou quer mais longevidade em multitarefa, 8 GB de RAM trazem folga extra.",
            ),
            (
                "O que confirmar no anúncio do Mercado Livre antes de fechar a compra de um smartphone?",
                "Sempre confirme itens marcados como 'A confirmar no anúncio', como suporte a 4G/5G, presença de NFC, "
                "carregador incluso na caixa, garantia nacional / selo Anatel e prazo de entrega para seu CEP.",
            ),
        ],
    },
    {
        "slug": "comparativo-fones-e-audio-bluetooth",
        "categorySlug": "eletronicos-audio-e-video",
        "category": "Eletrônicos, Áudio e Vídeo",
        "hubSlug": "melhores-fones-e-audio",
        "articleSlug": "fone-de-ouvido-soundcore-by-anker-p20i-graves-guia-de-compra",
        "articleAnchorTitle": "Guia completo do Soundcore by Anker P20i",
        "title": "Comparativo de Fones Bluetooth: Soundcore P20i vs P30i, Redmi Buds 6 Play e Dapon H02D",
        "h1": "Comparativo de Fones Bluetooth: qual combina com sua rotina?",
        "description": "Comparativo de fones Bluetooth: Soundcore P20i, Soundcore P30i com ANC, Redmi Buds 6 Play e Dapon H02D com preços reais, autonomia e onde comprar.",
        "intro": (
            "Colocamos lado a lado quatro fones Bluetooth mais vendidos do catálogo CharmePro — do intra-auricular "
            "equilibrado Soundcore P20i ao P30i com cancelamento de ruído adaptativo (ANC), passando pelo econômico "
            "Redmi Buds 6 Play e pelo headphone dobrável Dapon H02D com opção de cabo P2."
        ),
        "productRoles": [
            ("MLB24028629", "Melhor equilíbrio custo-benefício", "Quem quer graves fortes, app, 30H de bateria e 2 mics IA"),
            ("MLB38176139", "Upgrade com ANC Adaptativo e 45H", "Quem viaja, trabalha em locais barulhentos e quer IP54"),
            ("MLB39962085", "TWS econômico mais avaliado", "Quem quer gastar pouco em um fone compacto sem fio"),
            ("MLB24117280", "Headphone over-ear + cabo P2", "Quem prefere almofadas macias na orelha e uso com ou sem fio"),
        ],
        "tableColumns": ("Modelo", "Conectividade / Formato", "Autonomia / Recursos citados", "Preço e Reputação"),
        "faqs": [
            (
                "Vale pagar a diferença do Soundcore P20i para o Soundcore P30i?",
                "Se você usa fone em transporte público, escritório movimentado ou viagens, o P30i soma Cancelamento de Ruído "
                "Adaptativo, Bluetooth 5.4, 45H de reprodução, proteção IP54 e estojo 2-em-1. Se não precisa de ANC, o P20i economiza bem.",
            ),
            (
                "Qual a diferença prática entre fone intra-auricular (TWS) e headphone dobrável como o Dapon H02D?",
                "Fones TWS (P20i, P30i, Redmi Buds 6 Play) cabem no bolso e são ideais para rua e academia; já o headphone "
                "Dapon H02D cobre a orelha com almofadas macias e aceita cabo P2 3,5mm quando a bateria acabar.",
            ),
            (
                "Esses fones Bluetooth funcionam tanto em Android quanto em iPhone e notebook?",
                "Sim, todos usam conexão Bluetooth compatível com Android, iOS e computadores. Recursos específicos de aplicativo "
                "ou equalização devem ser confirmados na ficha do anúncio de cada modelo.",
            ),
            (
                "O que conferir antes de escolher um fone Bluetooth no Mercado Livre?",
                "Confirme no anúncio a proteção contra suor/água (como IP54), os tamanhos de ponteiras inclusos, "
                "se o cabo USB-C acompanha a caixa e as condições atuais de preço e frete para o seu CEP.",
            ),
        ],
    },
    {
        "slug": "comparativo-suplementos-creatina-e-fitness",
        "categorySlug": "esportes-e-fitness",
        "category": "Esportes e Fitness",
        "hubSlug": "melhores-suplementos-fitness",
        "articleSlug": "creatina-monohidratada-1kg-100-pura-dark-lab-guia-de-compra",
        "articleAnchorTitle": "Guia completo da Creatina 1kg 100% Pura Dark Lab",
        "title": "Comparativo de Suplementos: Creatina Dark Lab 1kg vs Growth 250g, Dux 300g e Whey 1kg",
        "h1": "Comparativo de Creatina e Suplementos Fitness: qual rende mais?",
        "description": "Comparativo de creatina e suplementos: Creatina Dark Lab 1kg, Growth 250g, Dux 300g e Whey Dark Lab 1kg com preço por embalagem e onde comprar.",
        "intro": (
            "Comparamos quatro suplementos líderes de vendas no catálogo CharmePro para mostrar na prática a diferença "
            "entre comprar creatina em embalagem econômica de 1 kg (Dark Lab), opções menores de 250 g (Growth) e 300 g (Dux) "
            "para testar ou levar na mochila, e complementar a rotina proteica com Whey Concentrado 1 kg."
        ),
        "productRoles": [
            ("MLB25929487", "Melhor custo por quilo (Creatina 1 kg)", "Quem já usa creatina diariamente e quer economizar no longo prazo"),
            ("MLB19603205", "Creatina 250 g Top #1 em vendas", "Quem está começando ou prefere embalagem compacta da Growth"),
            ("MLB19698479", "Creatina 300 g sem sabor (Dux)", "Quem busca pote intermediário de 300 g sem sabor"),
            ("MLB40182325", "Whey Concentrado 1 kg em oferta", "Quem quer bater a meta diária de proteínas com bom desconto"),
        ],
        "tableColumns": ("Suplemento", "Tipo / Embalagem", "Perfil de uso / Pureza", "Preço e Reputação"),
        "faqs": [
            (
                "Qual creatina compensa mais financeiramente: 1 kg (Dark Lab), 300 g (Dux) ou 250 g (Growth)?",
                "Dividindo o valor da embalagem pelo peso, a Creatina Dark Lab 1 kg entrega o menor custo por 100 g no catálogo atual. "
                "Já as embalagens de 250 g e 300 g exigem desembolso inicial menor para quem está começando.",
            ),
            (
                "Creatina substitui Whey Protein ou os dois têm funções diferentes?",
                "Têm funções complementares: a creatina auxilia força e desempenho em treinos regulares, enquanto o Whey Protein "
                "ajuda a atingir a ingestão diária de proteínas de forma prática. Sempre avalie sua dieta e orientação profissional.",
            ),
            (
                "Como conferir pureza e procedência ao comprar suplementos online?",
                "Verifique na página do anúncio a tabela nutricional completa, lista de ingredientes (creatina 100% pura sem "
                "carboidratos adicionados), loja oficial ou vendedor autorizado e data de validade.",
            ),
            (
                "Os preços e descontos exibidos neste comparativo são fixos?",
                "Não. Os valores refletem o catálogo CharmePro na data da atualização, mas preço, frete e estoque variam "
                "diretamente no Mercado Livre e devem ser conferidos no link da oferta.",
            ),
        ],
    },
]

COMPARATIVE_BY_CATEGORY: dict[str, dict[str, Any]] = {
    spec["categorySlug"]: spec for spec in COMPARATIVE_GUIDE_SPECS
}


def detect_product_subtype(product: dict[str, Any]) -> str:
    """Identifica o subtipo do produto para gerar FAQs específicas e evitar repetição."""
    cat = str(product.get("categorySlug") or "")
    t = unicodedata.normalize("NFKD", str(product.get("title") or "")).encode("ascii", "ignore").decode("ascii").lower()

    if cat == "esportes-e-fitness":
        if "creatina" in t:
            return "creatina"
        if "whey" in t or "proteina" in t or "protein" in t:
            return "whey_proteina"
        if any(k in t for k in ("pre-treino", "pre treino", "beta", "cafeina", "hipercalorico", "glutamina", "colageno", "vitamina")):
            return "suplemento_geral"
        return "equipamento_fitness"

    if cat == "eletronicos-audio-e-video":
        if any(k in t for k in ("fone", "buds", "earbud", "headphone", "headset", "airpods", "p20i", "qcy")):
            return "fone_bluetooth"
        if any(k in t for k in ("caixa de som", "boombox", "speaker", "soundbar", "jbl")):
            return "caixa_som"
        if any(k in t for k in ("projetor", "tv", "monitor", "hdmi", "fire tv", "roku", "chromecast")):
            return "video_streaming"
        return "eletronico_geral"

    if cat == "celulares-e-telefones":
        if any(k in t for k in ("smartphone", "celular", "iphone", "galaxy", "moto g", "redmi", "poco")):
            return "smartphone"
        if any(k in t for k in ("carregador", "cabo", "fonte", "turbo", "usb-c", "lightning")):
            return "carregador_cabo"
        if any(k in t for k in ("power bank", "powerbank", "bateria portatil", "suporte", "capa", "pelicula")):
            return "acessorio_mobile"
        return "smartphone"

    if cat == "eletrodomesticos":
        if any(k in t for k in ("air fryer", "airfryer", "fritadeira", "forno", "microondas", "panela", "liquidificador", "cafeteira", "batedeira")):
            return "eletro_cozinha"
        if any(k in t for k in ("ventilador", "climatizador", "ar condicionado", "circulador", "umidificador")):
            return "climatizacao"
        if any(k in t for k in ("aspirador", "robo", "lavadora", "ferro", "passadeira")):
            return "limpeza_casa"
        return "eletro_geral"

    if cat == "acessorios-para-veiculos":
        if any(k in t for k in ("compressor", "calibrador", "carregador de bateria", "auxiliar de partida", "modulo", "som automotivo", "aspirador")):
            return "automotivo_eletrico"
        if any(k in t for k in ("capa de chuva", "capacete", "luva", "suporte", "tapete", "palheta", "capa para")):
            return "encaixe_tamanho_veiculo"
        return "automotivo_geral"

    if cat == "informatica":
        if any(k in t for k in ("gift card", "cartao presente", "assinatura", "digital", "psn", "xbox live", "playstation store", "nintendo eshop")):
            return "gift_card_digital"
        if any(k in t for k in ("controle", "joystick", "mouse", "teclado", "headset", "dualsense", "gamepad")):
            return "periferico_gamer"
        if any(re.search(rf"\b{re.escape(k)}\b", t) for k in ("filamento", "pla", "petg", "toner", "cartucho", "papel", "resma", "impressora")):
            return "insumo_impressao"
        if any(k in t for k in ("cabo de rede", "cat6", "roteador", "repetidor", "switch", "ssd", "pendrive", "hd")):
            return "rede_armazenamento"
        return "informatica_geral"

    return "geral"


def build_subtype_faqs(article: dict[str, Any], product: dict[str, Any]) -> list[tuple[str, str]]:
    """
    Gera 3 perguntas frequentes reais de comprador específicas por subtipo:
    1) Voltagem / compatibilidade / uso prático
    2) Garantia, procedência e vendedor confiável
    3) Se o preço atual compensa (puxando preço real e economia frente ao top de linha)
    """
    short_name = article["shortName"]
    cat_name = article["category"]
    price = float(product["price"])
    orig_price = product.get("originalPrice")
    discount = int(product.get("discountPercent") or 0)
    price_str = format_brl(price)
    facts = extract_verified_facts(product)
    subtype = detect_product_subtype(product)
    top_label, top_price = get_top_line_reference(product)
    savings = max(0.0, top_price - price)

    discount_clause = (
        f" (com {discount}% OFF sobre {format_brl(float(orig_price))})"
        if discount > 0 and isinstance(orig_price, (int, float)) and float(orig_price) > price
        else ""
    )
    savings_clause = (
        f" — economia estimada de cerca de {format_brl(savings)} frente a um {top_label.lower()}"
        if savings >= 25
        else ""
    )
    price_worth_answer = (
        f"No valor de referência atual de {price_str}{discount_clause}{savings_clause}, "
        f"{short_name} entrega ótimo equilíbrio entre recursos práticos e gasto real para a maioria dos compradores. "
        "Como preço, frete e estoque oscilam no Mercado Livre, vale conferir a condição ativa diretamente na oferta antes de fechar."
    )

    if subtype == "creatina":
        return [
            (
                f"{short_name} precisa de saturação ou basta tomar todos os dias?",
                "A creatina monohidratada age por acúmulo contínuo: o que traz resultado é o consumo diário regular "
                "(conforme rótulo ou orientação profissional), sem obrigatoriedade de fase de saturação.",
            ),
            (
                "Como confirmar pureza, lote e vendedor confiável ao comprar creatina no Mercado Livre?",
                "Verifique na página da oferta se a loja é oficial ou bem avaliada, confira o selo/lacre original, "
                "a data de validade e a lista de ingredientes (apenas creatina monohidratada, sem carboidratos extras).",
            ),
            (
                f"O preço atual ({price_str}) de {short_name} compensa em relação a opções importadas?",
                price_worth_answer,
            ),
        ]

    if subtype == "whey_proteina":
        return [
            (
                f"{short_name} é indicado para quem tem sensibilidade à lactose?",
                "Confirme na tabela nutricional do anúncio se a fórmula é concentrada, isolada ou blend e o teor de carboidratos/lactose por dose. "
                "Quem busca menor custo por dose costuma escolher o concentrado; quem tem restrição à lactose deve priorizar versões isoladas.",
            ),
            (
                "Como checar procedência, lacre e garantia ao comprar suplementos online?",
                "Dê preferência a loja oficial ou vendedor com reputação verde alta no Mercado Livre, confira o lacre de fábrica na entrega "
                "e valide sabor e peso selecionados antes de finalizar o carrinho.",
            ),
            (
                f"O preço atual ({price_str}) de {short_name} vale a pena pelo rendimento?",
                price_worth_answer,
            ),
        ]

    if subtype == "fone_bluetooth":
        return [
            (
                f"{short_name} é compatível com Android, iPhone e notebook?",
                f"Sim, fones Bluetooth ({facts['connectivity']}) conectam em Android, iOS, computadores e tablets. "
                f"Para treinos ou rua, confira no anúncio o grau de proteção contra suor ({facts['protection']}) e a autonomia ({facts['battery']}).",
            ),
            (
                "Como garantir produto original, nota fiscal e vendedor confiável no Mercado Livre?",
                "Confira se o anúncio pertence à loja oficial da marca ou a um vendedor MercadoLíder com alta reputação, "
                "verifique a emissão de nota fiscal e o prazo de garantia descrito na página do produto.",
            ),
            (
                f"Na faixa de {price_str}, {short_name} compensa frente a um fone topo de linha?",
                price_worth_answer,
            ),
        ]

    if subtype == "caixa_som":
        return [
            (
                f"{short_name} aguenta uso ao ar livre e tem compatibilidade Bluetooth universal?",
                f"Sim para pareamento Bluetooth com celulares e notebooks; para áreas externas, confirme a potência real ({facts['power']}), "
                f"a duração de bateria ({facts['battery']}) e o nível de proteção contra água/poeira ({facts['protection']}) no anúncio.",
            ),
            (
                "Como verificar garantia do fabricante e vendedor confiável antes de fechar?",
                "Prefira loja oficial ou vendedor com reputação alta e entrega FULL, confirmando nota fiscal, garantia nacional "
                "e os cabos/acessórios incluídos na embalagem.",
            ),
            (
                f"O preço atual ({price_str}) desta caixa de som compensa?",
                price_worth_answer,
            ),
        ]

    if subtype == "smartphone":
        return [
            (
                f"Armazenamento ({facts['storage']}), RAM ({facts['ram']}) e rede ({facts['connectivity']}): atende bem o uso diário?",
                "Para bancos, redes sociais, fotos, vídeos e mensageiros, espaço amplo evita falta de memória no dia a dia. "
                "Antes de fechar, confirme na ficha do anúncio se traz 4G ou 5G, NFC e carregador incluso na caixa.",
            ),
            (
                "O aparelho tem selo Anatel, garantia nacional e vendedor confiável?",
                "Sempre confirme na página da oferta no Mercado Livre se o vendedor é loja oficial ou MercadoLíder, "
                "se há emissão de nota fiscal, homologação Anatel e garantia de 12 meses no Brasil.",
            ),
            (
                f"O preço atual ({price_str}) de {short_name} realmente compensa hoje?",
                price_worth_answer,
            ),
        ]

    if subtype == "carregador_cabo":
        return [
            (
                f"{short_name} é compatível com meu celular e seguro para a bateria?",
                f"Confira o tipo de conector (USB-C, Lightning ou Micro-USB) e a potência ({facts['power']}). "
                "Carregadores certificados ajustam a entrega de energia automaticamente ao limite do aparelho.",
            ),
            (
                "Como saber se o carregador/cabo é original e de vendedor confiável?",
                "Dê preferência a loja oficial ou vendedor com alta reputação, confira selo Anatel, nota fiscal "
                "e se o kit inclui fonte e cabo (ou apenas um dos itens).",
            ),
            (
                f"Pelo valor atual ({price_str}), {short_name} compensa?",
                price_worth_answer,
            ),
        ]

    if subtype in ("eletro_cozinha", "climatizacao", "limpeza_casa", "eletro_geral"):
        return [
            (
                f"{short_name} é 127V, 220V ou bivolt? O que conferir antes de comprar?",
                f"Voltagem identificada no catálogo: {facts['voltage']}. Antes de finalizar no Mercado Livre, selecione exatamente a tensão "
                "da tomada da sua casa (127V ou 220V) e confira a potência/capacidade na ficha técnica.",
            ),
            (
                "Como validar garantia do fabricante, selo Inmetro e vendedor confiável?",
                "Verifique na página da oferta se o vendedor emite nota fiscal (essencial para acionar a assistência autorizada da marca), "
                "confira a reputação da loja e o prazo de garantia oficial.",
            ),
            (
                f"O preço atual ({price_str}) de {short_name} compensa frente a modelos premium?",
                price_worth_answer,
            ),
        ]

    if subtype in ("automotivo_eletrico", "encaixe_tamanho_veiculo", "automotivo_geral"):
        return [
            (
                f"Voltagem ({facts['voltage']}) e compatibilidade: como evitar erro no pedido?",
                f"Confira no anúncio a alimentação exata (12V do carro, 127V/220V ou bateria interna), potência ({facts['power']}) "
                "e a tabela de medidas ou aplicação por modelo/ano do veículo antes de finalizar.",
            ),
            (
                "O produto tem garantia e vendedor confiável no Mercado Livre?",
                "Cheque a reputação do vendedor, as avaliações recentes de compradores com o mesmo carro/moto e a cobertura de Compra Garantida "
                "e nota fiscal diretamente na página da oferta.",
            ),
            (
                f"O valor atual ({price_str}) de {short_name} vale a pena?",
                price_worth_answer,
            ),
        ]

    if subtype == "gift_card_digital":
        return [
            (
                f"{short_name} funciona em qualquer conta ou precisa ser conta brasileira?",
                "Cartões-presente digitais exigem que a conta da loja (PSN, Xbox ou Nintendo) seja da mesma região indicada no anúncio (normalmente Brasil). "
                "Confirme a região e as instruções de resgate antes de finalizar.",
            ),
            (
                "Como receber o código digital com segurança e vendedor confiável?",
                "Compre sempre de loja oficial ou vendedor com reputação máxima no Mercado Livre e confira na descrição se o envio do código "
                "é imediato pelo chat/e-mail e não reembolsável após o resgate.",
            ),
            (
                f"Comprar {short_name} ({price_str}) pelo Mercado Livre compensa?",
                f"Pelo valor de referência de {price_str}{discount_clause}, é uma forma prática de adicionar saldo, controlar gastos ou presentear "
                "sem vincular cartão de crédito à conta — sempre conferindo eventuais cupons ou cashback ativos na oferta.",
            ),
        ]

    if subtype in ("insumo_impressao", "periferico_gamer", "rede_armazenamento", "informatica_geral"):
        return [
            (
                f"Como confirmar compatibilidade exata de {short_name} com meu PC, console ou impressora?",
                f"Confira na ficha do anúncio a plataforma suportada, padrão de conexão ({facts['connectivity']}) ou especificação técnica "
                "(como bitola/modelo compatível), evitando incompatibilidades na instalação.",
            ),
            (
                "Como conferir garantia, nota fiscal e reputação do vendedor antes de comprar?",
                "Priorize loja oficial ou vendedor bem avaliado no Mercado Livre, verificando emissão de nota fiscal, "
                "garantia nacional e prazo de entrega para o seu CEP.",
            ),
            (
                f"O preço atual ({price_str}) de {short_name} compensa hoje?",
                price_worth_answer,
            ),
        ]

    return [
        (
            f"O que confirmar sobre compatibilidade e especificações de {short_name} antes de comprar?",
            f"Confira sempre na página da oferta itens como voltagem ({facts['voltage']}), conectividade ({facts['connectivity']}), "
            "medidas e acessórios inclusos na caixa para garantir adequação ao seu uso.",
        ),
        (
            "Como garantir vendedor confiável, nota fiscal e garantia no Mercado Livre?",
            "Verifique se o anúncio é de loja oficial ou vendedor com reputação alta, confira avaliações recentes de compradores "
            "e a política de garantia e devolução exibida na oferta.",
        ),
        (
            f"O preço atual ({price_str}) de {short_name} compensa em {cat_name}?",
            price_worth_answer,
        ),
    ]


def render_ga4_click_tracker(page_type: str) -> str:
    """Rastreador único e idempotente de eventos GA4 (sem duplicação)."""
    return f"""  <script>
    (() => {{
      if (window.__charmeproBlogGaBound) return;
      window.__charmeproBlogGaBound = true;
      const PAGE_TYPE = '{page_type}';

      document.addEventListener('click', (event) => {{
        if (typeof window.gtag !== 'function') return;
        const affLink = event.target.closest('[data-ga-affiliate]');
        if (affLink) {{
          window.gtag('event', 'affiliate_click', {{
            product_id: affLink.dataset.productId || '',
            product_name: affLink.dataset.productName || '',
            category: affLink.dataset.category || '',
            price: Number(affLink.dataset.price || 0),
            discount_percent: Number(affLink.dataset.discountPercent || 0),
            placement: affLink.dataset.gaPlacement || 'blog',
            link_url: affLink.href || '',
            page_type: PAGE_TYPE,
          }});
          return;
        }}
        const vitLink = event.target.closest('[data-ga-vitrine-cat]');
        if (vitLink) {{
          window.gtag('event', 'vitrine_category_click', {{
            category: vitLink.dataset.gaVitrineCat || '',
            placement: vitLink.dataset.gaPlacement || 'blog',
            link_url: vitLink.href || '',
            page_type: PAGE_TYPE,
          }});
          return;
        }}
        const waLink = event.target.closest('[data-ga-whatsapp]');
        if (waLink) {{
          window.gtag('event', 'daily_list_cta_click', {{
            placement: waLink.dataset.gaPlacement || 'blog_wa',
            destination: 'whatsapp_channel',
            link_url: waLink.href || '',
            page_type: PAGE_TYPE,
          }});
        }}
      }});
    }})();
  </script>"""


def build_vitrine_category_url(
    category_slug: str,
    category_name: str,
    article_slug: str,
    valid_slugs: set[str] | None = None,
) -> str:
    resolved_cat = resolve_vitrine_category_slug(category_slug, category_name, valid_slugs)
    return f"{SITE_URL}/?categoria={resolved_cat}&utm_source=blog&utm_medium=seo&utm_campaign={article_slug}"


def render_where_to_buy_block(
    product: dict[str, Any],
    vitrine_category_url: str,
    placement: str = "wtb_mid",
    dark: bool = False,
    heading_label: str = "Onde comprar",
    cta_label: str | None = None,
    secondary_label: str = "Ver também na vitrine CharmePro",
) -> str:
    price = float(product["price"])
    orig_price = product.get("originalPrice")
    discount = int(product.get("discountPercent") or 0)
    free_shipping = bool(product.get("freeShipping"))
    affiliate_url = str(product["affiliateUrl"]).strip()
    pid = str(product.get("productId") or "")
    cat_slug = str(product.get("categorySlug") or "")
    resolved_cta = cta_label or pick_cta_label(pid, CTA_LABELS_END if dark else CTA_LABELS_TOP)

    meta_parts: list[str] = []
    if isinstance(orig_price, (int, float)) and float(orig_price) > price:
        meta_parts.append(f'<span class="wtb-price-old">De {html.escape(format_brl(float(orig_price)))}</span>')
    if discount > 0:
        meta_parts.append(f'<span class="wtb-discount-tag">{discount}% OFF</span>')

    meta_row_html = (
        f'<div class="wtb-price-meta">{" ".join(meta_parts)}</div>'
        if meta_parts
        else ""
    )
    shipping_row_html = (
        '<div class="wtb-shipping-row"><span class="wtb-shipping-tag">✓ Frete Grátis</span></div>'
        if free_shipping
        else ""
    )

    variant_cls = " where-to-buy--dark" if dark else ""

    return f"""          <aside class="where-to-buy{variant_cls}" aria-label="{html.escape(heading_label)}">
            <div class="wtb-info">
              <span class="wtb-kicker">{html.escape(heading_label)}</span>
              <p class="wtb-title">{html.escape(product['title'])}</p>
              <div class="wtb-price-box">
                {meta_row_html}
                <div class="wtb-price-main">
                  <span class="wtb-price-now">{html.escape(format_brl(price))}</span>
                </div>
                {shipping_row_html}
              </div>
              <p class="wtb-disclaimer">
                Preço de referência atualizado. Valor, frete e estoque podem variar conforme disponibilidade no Mercado Livre.
              </p>
            </div>
            <div class="wtb-actions">
              <a
                href="{html.escape(affiliate_url)}"
                target="_blank"
                rel="sponsored noopener noreferrer"
                class="btn-affiliate-primary"
                data-ga-affiliate="1"
                data-ga-placement="{html.escape(placement)}"
                data-product-id="{html.escape(pid)}"
                data-product-name="{html.escape(product['title'][:100])}"
                data-category="{html.escape(cat_slug)}"
                data-price="{price:.2f}"
                data-discount-percent="{discount}"
              >
                {html.escape(resolved_cta)}
              </a>
              <a
                href="{html.escape(vitrine_category_url)}"
                class="wtb-secondary-link"
                data-ga-vitrine-cat="{html.escape(cat_slug)}"
                data-ga-placement="{html.escape(placement)}_vitrine"
              >{html.escape(secondary_label)}</a>
            </div>
          </aside>"""


def render_article_html(
    article: dict[str, Any],
    product: dict[str, Any],
    related_articles: list[dict[str, Any]],
    valid_category_slugs: set[str] | None = None,
) -> str:
    article = {
        **article,
        "title": sanitize_title_punctuation(article.get("title", "")),
        "shortName": sanitize_title_punctuation(article.get("shortName", "")),
        "description": sanitize_title_punctuation(article.get("description", "")),
    }
    product = {
        **product,
        "title": sanitize_title_punctuation(product.get("title", "")),
    }
    slug = article["slug"]
    cat_slug = article["categorySlug"]
    cat_name = article["category"]
    editorial = CATEGORY_EDITORIAL.get(cat_slug, CATEGORY_EDITORIAL["eletronicos-audio-e-video"])

    title = article["title"]
    description = article["description"]
    canonical_url = f"{SITE_URL}/blog/{slug}.html"
    utm_url = build_vitrine_category_url(cat_slug, cat_name, slug, valid_category_slugs)
    affiliate_url = str(product["affiliateUrl"]).strip()
    cover_link_label = f"Ver oferta de {article['shortName']} no Mercado Livre"
    pub_date = article["publishedAt"]
    mod_date = article.get("updatedAt") or pub_date
    pub_date_br = format_date_br(pub_date)
    current_dt = now_brasilia()
    month_year = format_month_year_br(current_dt)
    current_year = current_dt.year
    cover_img = article["image"]
    alt_text = f"{article['shortName']} — guia informativo de compra CharmePro na categoria {cat_name}"

    top_offer_html = render_top_offer_card(article, product, utm_url)
    verdict_html = render_verdict_box(article, product, month_year)

    specs = extract_spec_chips(product)
    specs_html = "".join(f'<span class="spec-chip">{html.escape(sp)}</span>' for sp in specs)

    alt_notice_html = ""
    if article.get("isAlternative"):
        orig_name = article.get("replacedTitle") or "o modelo anteriormente pesquisado"
        alt_notice_html = f"""        <div class="alternative-notice" role="note">
          <strong>Alternativa equivalente disponível:</strong> {html.escape(orig_name)} não está ativo no catálogo no momento.
          Selecionamos <strong>{html.escape(article['shortName'])}</strong> como alternativa equivalente na mesma categoria ({html.escape(cat_name)}).
        </div>"""

    pros = list(editorial["pros_base"])
    if product.get("rating") is not None and float(product["rating"]) >= 4.8:
        pros.insert(0, f"Excelente reputação entre compradores (média de {float(product['rating']):.1f}★)")
    if product.get("freeShipping"):
        pros.append("Indicado com opção de frete grátis no catálogo atual")
    if int(product.get("discountPercent") or 0) >= 25:
        pros.append(f"Condição promocional de destaque ({int(product['discountPercent'])}% OFF no catálogo)")

    cons = list(editorial["cons_base"])
    cons.append("Como preços e estoques variam no marketplace, vale conferir a condição atual antes de fechar")

    criteria_html = "".join(
        f"<li><strong>{html.escape(head)}:</strong> {html.escape(body)}</li>"
        for head, body in editorial["criteria"]
    )
    pros_html = "".join(f"<li>{html.escape(item)}</li>" for item in pros[:4])
    cons_html = "".join(f"<li>{html.escape(item)}</li>" for item in cons[:3])

    comp_rows = build_comparison_rows(product)
    top_label, _ = get_top_line_reference(product)
    col_prod_header = f"{article['shortName']} (CharmePro — {format_brl(float(product['price']))})"

    table_rows_html = "\n".join(
        f"""          <tr{' class="row-highlight"' if idx == 0 else ''}>
            <td>{html.escape(criterio)}</td>
            <td>{html.escape(prod_val)}</td>
            <td>{html.escape(top_val)}</td>
            <td>{html.escape(diff_val)}</td>
          </tr>"""
        for idx, (criterio, prod_val, top_val, diff_val) in enumerate(comp_rows)
    )

    bucket_slug, bucket_label = resolve_price_range_bucket(float(product["price"]))
    price_bucket_url = build_vitrine_price_url(bucket_slug, f"faixa_{slug}", category_slug=cat_slug)
    wtb_mid = render_where_to_buy_block(product, utm_url, placement="wtb_mid", dark=False, heading_label="Onde comprar")
    wtb_end = render_where_to_buy_block(
        product,
        price_bucket_url,
        placement="wtb_end",
        dark=True,
        heading_label="Onde comprar com segurança",
        secondary_label=f"Comparar na categoria ({bucket_label}) →",
    )
    wa_box_html = render_whatsapp_channel_box("article_end_wa")

    faqs = build_subtype_faqs(article, product)
    hub_spec = CATEGORY_HUB_BY_SLUG.get(cat_slug)
    hub_href = f"{hub_spec['hubSlug']}.html" if hub_spec else "/blog/"
    hub_canonical = f"{SITE_URL}/blog/{hub_spec['hubSlug']}.html" if hub_spec else f"{SITE_URL}/blog/"
    comp_spec = COMPARATIVE_BY_CATEGORY.get(cat_slug)
    if comp_spec:
        comp_callout_html = f"""          <div class="comp-callout-box" role="region" aria-label="Comparativo completo e faixa de preço da categoria">
            <p>
              <strong>Comparativo direto (X vs Y) em {html.escape(cat_name)}:</strong>
              {html.escape(comp_spec['title'])}. Ou explore <a href="{html.escape(price_bucket_url)}" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="article_price_bucket">{html.escape(bucket_label)} na vitrine</a>.
            </p>
            <a class="comp-callout-link" href="{html.escape(comp_spec['slug'])}.html">Ver comparativo completo →</a>
          </div>"""
    else:
        comp_callout_html = f"""          <div class="comp-callout-box" role="region" aria-label="Explorar categoria e faixa de preço">
            <p>
              <strong>Quer comparar outras opções de {html.escape(cat_name)} nesta faixa?</strong>
              Veja o <a href="{html.escape(hub_href)}">hub completo de {html.escape(cat_name)}</a> ou filtre diretamente por preço na vitrine.
            </p>
            <a class="comp-callout-link" href="{html.escape(price_bucket_url)}" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="article_price_bucket">Ver {html.escape(bucket_label)} →</a>
          </div>"""
    faqs_html = "\n".join(
        f"""        <div class="faq-item">
          <h3>{html.escape(q)}</h3>
          <p>{html.escape(a)}</p>
        </div>"""
        for q, a in faqs
    )

    related_block = ""
    candidates_related = [r for r in related_articles if r.get("slug") != slug]
    # Prioriza artigos da mesma categoria para fortalecer o cluster semântico interno
    candidates_related.sort(
        key=lambda r: (
            1 if r.get("categorySlug") == cat_slug else 0,
            r.get("publishedAt", ""),
            r.get("createdAt", ""),
        ),
        reverse=True,
    )
    filtered_related = candidates_related[:3]
    if filtered_related:
        card_items: list[str] = []
        for rel in filtered_related:
            same_tag = (
                '<span class="related-cat-tag">Mesma categoria</span>'
                if rel.get("categorySlug") == cat_slug
                else ""
            )
            card_items.append(
                f"""        <a class="related-card" href="{html.escape(rel['slug'])}.html">
          {same_tag}
          <span>{html.escape(rel['category'])} • {html.escape(format_date_br(rel['publishedAt']))}</span>
          <strong>{html.escape(sanitize_title_punctuation(rel['title']))}</strong>
        </a>"""
            )
        cards = "\n".join(card_items)
        related_block = f"""
    <section class="related-section" aria-label="Outros guias do Blog CharmePro">
      <h2>Continue lendo no Blog CharmePro</h2>
      <div class="related-grid">
{cards}
      </div>
    </section>"""

    ld_blog_posting = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title,
        "description": description,
        "image": [cover_img],
        "datePublished": f"{pub_date}T09:00:00-03:00",
        "dateModified": f"{mod_date}T09:00:00-03:00",
        "inLanguage": "pt-BR",
        "articleSection": cat_name,
        "author": {"@type": "Organization", "name": "Equipe Editorial CharmePro", "url": f"{SITE_URL}/"},
        "publisher": {
            "@type": "Organization",
            "name": "CharmePro",
            "url": f"{SITE_URL}/",
            "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/logo.png"},
        },
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical_url},
    }

    ld_breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Início", "item": f"{SITE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": f"{SITE_URL}/blog/"},
            {"@type": "ListItem", "position": 3, "name": cat_name, "item": hub_canonical},
            {"@type": "ListItem", "position": 4, "name": article["shortName"], "item": canonical_url},
        ],
    }

    ld_faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in faqs
        ],
    }

    json_ld_post = json.dumps(ld_blog_posting, ensure_ascii=False, indent=2)
    json_ld_crumb = json.dumps(ld_breadcrumb, ensure_ascii=False, indent=2)
    json_ld_faq = json.dumps(ld_faq, ensure_ascii=False, indent=2)

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
{GA4_HEAD_SNIPPET}
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | Blog CharmePro</title>
  <meta name="description" content="{html.escape(description)}" />
  <meta name="robots" content="index, follow" />
  <meta name="theme-color" content="#000000" />
  <link rel="canonical" href="{html.escape(canonical_url)}" />
  {FAVICON_LINK}

  <!-- Open Graph / Redes Sociais -->
  <meta property="og:type" content="article" />
  <meta property="og:locale" content="pt_BR" />
  <meta property="og:site_name" content="CharmePro" />
  <meta property="og:title" content="{html.escape(title)}" />
  <meta property="og:description" content="{html.escape(description)}" />
  <meta property="og:image" content="{OG_COVER_URL}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:url" content="{html.escape(canonical_url)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{html.escape(title)}" />
  <meta name="twitter:description" content="{html.escape(description)}" />
  <meta name="twitter:image" content="{OG_COVER_URL}" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="blog.css?v={BLOG_CSS_VERSION}" />

  <script type="application/ld+json">
{json_ld_post}
  </script>
  <script type="application/ld+json">
{json_ld_crumb}
  </script>
  <script type="application/ld+json">
{json_ld_faq}
  </script>
</head>
<body>
  <header class="blog-header">
    <div class="container blog-header-inner">
      <a href="/" class="blog-brand" aria-label="CharmePro - Página inicial">
        <img src="../logo.png" alt="CharmePro" width="132" height="34" />
        <span class="blog-brand-pill">Blog &amp; Guias</span>
      </a>
      <nav class="blog-nav" aria-label="Navegação do Blog">
        <a href="/">Vitrine</a>
        <a href="/blog/" class="is-active">Blog</a>
        <a href="{html.escape(utm_url)}" class="blog-nav-cta" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="header_cta">Ver vitrine de ofertas →</a>
      </nav>
    </div>
  </header>

  <main class="article-page-main">
    <div class="container article-shell">
      <nav class="breadcrumb" aria-label="Caminho de navegação">
        <a href="/">Início</a>
        <span aria-hidden="true">›</span>
        <a href="/blog/">Blog</a>
        <span aria-hidden="true">›</span>
        <a href="{html.escape(hub_href)}">{html.escape(cat_name)}</a>
      </nav>

      <article class="article-surface">
        <header>
          <div class="article-meta-row">
            <span class="cat-badge">{html.escape(cat_name)}</span>
            <time datetime="{html.escape(pub_date)}">Guia Atualizado — {html.escape(month_year)}</time>
            <span>• 4 min de leitura</span>
          </div>
          <h1 class="article-title">{html.escape(title)}</h1>
          <p class="article-lead">{html.escape(description)}</p>
        </header>

{alt_notice_html}
{top_offer_html}

        <p class="editorial-trust-line">
          <strong>Curadoria independente (Afiliado ML)</strong> — comparação objetiva; preço e frete variam no Mercado Livre.
        </p>

{verdict_html}

        <div class="specs-strip" aria-label="Destaques técnicos observados">
          {specs_html}
        </div>

        <div class="article-body">
          <h2>Para quem este produto e esta categoria fazem sentido</h2>
          <p>{html.escape(editorial['audience'])}</p>
          <p>
            Em relação a <strong>{html.escape(article['shortName'])}</strong>, o destaque entre os itens mais
            procurados de <strong>{html.escape(cat_name)}</strong> reflete uma escolha muito buscada por quem
            prefere unir praticidade, boa aceitação de mercado e retorno consistente no uso diário — sem precisar
            investir em especificações técnicas que acabam ficando subutilizadas.
          </p>

          <h2>O que realmente importa na hora de escolher</h2>
          <p>
            Antes de decidir entre diferentes opções de {html.escape(editorial['noun'])}, vale avaliar alguns
            critérios objetivos que fazem diferença real após as primeiras semanas de uso:
          </p>
          <ul class="criteria-list">
            {criteria_html}
          </ul>

          <h2>Prós e pontos de atenção</h2>
          <div class="pros-cons-grid">
            <div class="pc-box pc-box--pros">
              <h3>✓ Principais pontos positivos</h3>
              <ul>
                {pros_html}
              </ul>
            </div>
            <div class="pc-box pc-box--cons">
              <h3>! Pontos de atenção antes da compra</h3>
              <ul>
                {cons_html}
              </ul>
            </div>
          </div>

          <h2>Comparativo com Top de Linha e Preço</h2>
          <p>
            Abaixo, comparamos <strong>{html.escape(article['shortName'])}</strong> com um modelo de referência
            da faixa premium (<em>{html.escape(top_label)}</em>), destacando o que muda na prática e a economia estimada.
            Dados não informados diretamente no catálogo aparecem como <em>"A confirmar no anúncio"</em>:
          </p>
          <p class="table-scroll-hint" aria-hidden="true">↔ Deslize a tabela para o lado para ver todas as colunas</p>
          <div class="table-wrap">
            <table class="compare-table">
              <thead>
                <tr>
                  <th>Critério</th>
                  <th>{html.escape(col_prod_header)}</th>
                  <th>Top de linha de referência</th>
                  <th>O que muda na prática</th>
                </tr>
              </thead>
              <tbody>
{table_rows_html}
              </tbody>
            </table>
          </div>
{comp_callout_html}

          <h2>Perguntas frequentes</h2>
          <div class="faq-list">
{faqs_html}
          </div>

{wa_box_html}

{wtb_end}
        </div>
      </article>
{related_block}
    </div>
  </main>

  <footer class="blog-footer">
    <div class="container">
      <div class="blog-footer-inner">
        <div class="blog-footer-brand">
          <img src="../logo.png" alt="CharmePro" width="120" height="32" />
          <p>
            Conteúdo editorial independente de orientação de compra. A CharmePro participa do Programa de
            Afiliados do Mercado Livre e pode receber comissão por compras qualificadas feitas através dos links
            da vitrine, sem custo adicional para você.
          </p>
        </div>
        <div class="blog-footer-links">
          <a href="/">Vitrine Principal</a>
          <a href="/blog/">Todos os Artigos</a>
          <a href="{html.escape(hub_href)}">Guia de {html.escape(cat_name)}</a>
          {f'<a href="{html.escape(comp_spec["slug"])}.html">Comparativo {html.escape(cat_name)}</a>' if comp_spec else ''}
          <a href="{html.escape(utm_url)}" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="footer_cat">Ofertas na Vitrine</a>
          <a href="/sitemap.xml">Sitemap</a>
        </div>
      </div>
      <div class="blog-footer-bottom">
        CharmePro • Blog Editorial e Guias de Compra © {current_year}
      </div>
    </div>
  </footer>

{render_ga4_click_tracker("blog_article")}
</body>
</html>
"""


def render_category_hub_html(
    hub_spec: dict[str, str],
    all_articles: list[dict[str, Any]],
    active_products: list[dict[str, Any]],
    today_iso: str,
) -> str:
    """Renderiza página estática indexável de hub por categoria em /blog/<hubSlug>.html."""
    cat_slug = hub_spec["categorySlug"]
    cat_name = hub_spec["category"]
    hub_slug = hub_spec["hubSlug"]
    current_dt = now_brasilia()
    month_year_hub = format_month_year_br(current_dt)
    current_year = current_dt.year
    title = f"{hub_spec['title']} ({month_year_hub})"
    h1 = hub_spec["h1"]
    description = smart_truncate(f"{hub_spec['description']} Guia atualizado em {month_year_hub}.", 158)
    canonical_url = f"{SITE_URL}/blog/{hub_slug}.html"
    vitrine_url = f"{SITE_URL}/?categoria={cat_slug}&utm_source=blog&utm_medium=seo&utm_campaign=hub_{hub_slug}"
    editorial = CATEGORY_EDITORIAL.get(cat_slug, CATEGORY_EDITORIAL["eletronicos-audio-e-video"])
    hub_price_pills_html = "".join(
        f'<a class="blog-filter-btn" href="{html.escape(build_vitrine_price_url(rng, f"hub_faixa_{cat_slug}", category_slug=cat_slug))}" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="hub_price_shortcut">{html.escape(lbl)}</a>'
        for rng, lbl in PRICE_RANGE_SHORTCUTS
    )

    cat_articles = sorted(
        [a for a in all_articles if a.get("categorySlug") == cat_slug],
        key=lambda a: (a.get("publishedAt", ""), a.get("createdAt", "")),
        reverse=True,
    )
    cat_products = sorted(
        [p for p in active_products if p.get("categorySlug") == cat_slug],
        key=product_priority_score,
        reverse=True,
    )[:6]

    criteria_html = "".join(
        f"<li><strong>{html.escape(head)}:</strong> {html.escape(body)}</li>"
        for head, body in editorial["criteria"]
    )

    if cat_articles:
        art_cards = []
        for a in cat_articles:
            has_price = isinstance(a.get("price"), (int, float)) and float(a["price"]) > 0
            disc_val = int(a.get("discountPercent") or 0)
            offer_strip = ""
            if has_price:
                disc_html = f'<span class="article-card-discount">{disc_val}% OFF</span>' if disc_val >= 10 else ""
                offer_strip = (
                    f'<div class="article-card-offer-strip">'
                    f'<span class="article-card-price">{html.escape(format_brl(float(a["price"])))}</span>'
                    f'{disc_html}'
                    f'</div>'
                )
            prod_full_title = (a.get("product") or {}).get("title") if isinstance(a.get("product"), dict) else None
            full_clean_title = sanitize_title_punctuation(a.get("title", ""))
            clean_title = clean_card_display_title(full_clean_title, a.get("shortName"), max_len=56, full_product_title=prod_full_title)
            card_excerpt = build_card_excerpt(a)
            micro_attrs = extract_micro_attrs(a)
            attrs_html = (
                '<div class="article-card-attrs" aria-label="Especificações principais">'
                + "".join(f'<span class="micro-attr">{html.escape(attr)}</span>' for attr in micro_attrs)
                + "</div>"
                if micro_attrs
                else ""
            )
            art_cards.append(
                f"""        <article class="article-card">
          <a href="{html.escape(a['slug'])}.html" class="article-card-media" title="{html.escape(full_clean_title)}" aria-label="Ler {html.escape(full_clean_title)}">
            <img src="{html.escape(a['image'])}" alt="" loading="lazy" decoding="async" />
          </a>
          <div class="article-card-body">
            <div class="article-card-top">
              <span class="cat-badge">{html.escape(cat_name)}</span>
              <time datetime="{html.escape(a['publishedAt'])}">{html.escape(format_date_br(a['publishedAt']))}</time>
            </div>
            <h3 title="{html.escape(full_clean_title)}"><a href="{html.escape(a['slug'])}.html" aria-label="{html.escape(full_clean_title)}">{html.escape(clean_title)}</a></h3>
            {offer_strip}
            {attrs_html}
            <p class="article-card-excerpt">{html.escape(card_excerpt)}</p>
            <a href="{html.escape(a['slug'])}.html" class="article-card-link">Ler guia →</a>
          </div>
        </article>"""
            )
        guides_section_body = f"""      <div class="articles-grid">
{chr(10).join(art_cards)}
      </div>"""
    else:
        guides_section_body = f"""      <div class="hub-empty-guides">
        Novos guias detalhados de <strong>{html.escape(cat_name)}</strong> entram automaticamente na nossa fila editorial diária.
        Enquanto isso, confira abaixo as ofertas mais bem avaliadas da categoria ou explore a vitrine completa filtrada.
      </div>"""

    offer_cards = []
    for prod in cat_products:
        price = float(prod["price"])
        orig_price = prod.get("originalPrice")
        discount = int(prod.get("discountPercent") or 0)
        aff_url = str(prod["affiliateUrl"]).strip()
        pid = str(prod["productId"])
        rating_str = f"Nota {float(prod['rating']):.1f}★" if prod.get("rating") is not None else "Mais vendido"
        clean_prod_full = sanitize_title_punctuation(prod["title"])
        clean_prod_short = clean_card_display_title(clean_prod_full, max_len=56)

        meta_parts = []
        if isinstance(orig_price, (int, float)) and float(orig_price) > price:
            meta_parts.append(f'<span class="wtb-price-old">De {html.escape(format_brl(float(orig_price)))}</span>')
        if discount > 0:
            meta_parts.append(f'<span class="wtb-discount-tag">{discount}% OFF</span>')
        meta_html = f'<div class="wtb-price-meta">{" ".join(meta_parts)}</div>' if meta_parts else ""
        ship_html = '<div class="wtb-shipping-row"><span class="wtb-shipping-tag">✓ Frete Grátis</span></div>' if prod.get("freeShipping") else ""

        offer_cards.append(
            f"""        <article class="hub-offer-card">
          <div class="hub-offer-meta">
            <span class="cat-badge">Top #{int(prod.get('rank') or 1)}</span>
            <span>{html.escape(rating_str)}</span>
          </div>
          <a
            href="{html.escape(aff_url)}"
            target="_blank"
            rel="sponsored noopener noreferrer"
            class="hub-offer-media"
            title="Ver oferta de {html.escape(clean_prod_full)} no Mercado Livre"
            aria-label="Ver oferta de {html.escape(clean_prod_full)} no Mercado Livre"
            data-ga-affiliate="1"
            data-ga-placement="hub_image"
            data-product-id="{html.escape(pid)}"
            data-product-name="{html.escape(clean_prod_full[:100])}"
            data-category="{html.escape(cat_slug)}"
            data-price="{price:.2f}"
            data-discount-percent="{discount}"
          >
            <img src="{html.escape(prod['image'])}" alt="" loading="lazy" decoding="async" />
          </a>
          <h3 class="hub-offer-title" title="{html.escape(clean_prod_full)}">{html.escape(clean_prod_short)}</h3>
          <div class="wtb-price-box">
            {meta_html}
            <div class="wtb-price-main"><span class="wtb-price-now">{html.escape(format_brl(price))}</span></div>
            {ship_html}
          </div>
          <a
            href="{html.escape(aff_url)}"
            target="_blank"
            rel="sponsored noopener noreferrer"
            class="btn-affiliate-primary"
            data-ga-affiliate="1"
            data-ga-placement="hub_card"
            data-product-id="{html.escape(pid)}"
            data-product-name="{html.escape(clean_prod_full[:100])}"
            data-category="{html.escape(cat_slug)}"
            data-price="{price:.2f}"
            data-discount-percent="{discount}"
          >{html.escape(pick_cta_label(pid, CTA_LABELS_TOP))}</a>
        </article>"""
        )
    offers_grid_html = "\n".join(offer_cards)

    other_hubs_html = "\n".join(
        f"""          <div class="category-hub-card">
            <a class="category-hub-main-link" href="{html.escape(s['hubSlug'])}.html">
              <span>{html.escape(s['category'])}</span>
              <span aria-hidden="true">Abrir hub →</span>
            </a>
            <a
              class="category-hub-vitrine-link"
              href="{SITE_URL}/?categoria={html.escape(s['categorySlug'])}&amp;utm_source=blog&amp;utm_medium=seo&amp;utm_campaign=hub_cross_{html.escape(s['categorySlug'])}"
              data-ga-vitrine-cat="{html.escape(s['categorySlug'])}"
              data-ga-placement="hub_cross_vitrine"
            >Filtrar na vitrine CharmePro</a>
          </div>"""
        for s in CATEGORY_HUB_SPECS
        if s["categorySlug"] != cat_slug
    )

    comp_spec = COMPARATIVE_BY_CATEGORY.get(cat_slug)
    hub_comp_callout = ""
    if comp_spec:
        hub_comp_callout = f"""      <div class="comp-callout-box" role="region" aria-label="Comparativo lado a lado de {html.escape(cat_name)}">
        <p>
          <strong>Comparativo especial da categoria:</strong> {html.escape(comp_spec['title'])}.
          Compare modelos reais lado a lado antes de decidir.
        </p>
        <a class="comp-callout-link" href="{html.escape(comp_spec['slug'])}.html">Abrir comparativo →</a>
      </div>"""

    # JSON-LD: CollectionPage + ItemList + BreadcrumbList
    item_list_entries = []
    pos = 1
    if comp_spec:
        item_list_entries.append({"@type": "ListItem", "position": pos, "name": comp_spec["title"], "url": f"{SITE_URL}/blog/{comp_spec['slug']}.html"})
        pos += 1
    for a in cat_articles:
        item_list_entries.append({"@type": "ListItem", "position": pos, "name": sanitize_title_punctuation(a["title"]), "url": f"{SITE_URL}/blog/{a['slug']}.html"})
        pos += 1
    for p in cat_products:
        item_list_entries.append({"@type": "ListItem", "position": pos, "name": sanitize_title_punctuation(p["title"]), "url": f"{SITE_URL}/?categoria={cat_slug}"})
        pos += 1

    ld_collection = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": canonical_url,
        "inLanguage": "pt-BR",
        "dateModified": f"{today_iso}T09:00:00-03:00",
        "publisher": {
            "@type": "Organization",
            "name": "CharmePro",
            "url": f"{SITE_URL}/",
            "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/logo.png"},
        },
    }
    ld_item_list = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"Guias e destaques de {cat_name}",
        "itemListElement": item_list_entries,
    }
    ld_crumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Início", "item": f"{SITE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": f"{SITE_URL}/blog/"},
            {"@type": "ListItem", "position": 3, "name": cat_name, "item": canonical_url},
        ],
    }

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
{GA4_HEAD_SNIPPET}
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | Blog CharmePro</title>
  <meta name="description" content="{html.escape(description)}" />
  <meta name="robots" content="index, follow" />
  <meta name="theme-color" content="#000000" />
  <link rel="canonical" href="{html.escape(canonical_url)}" />
  {FAVICON_LINK}

  <meta property="og:type" content="website" />
  <meta property="og:locale" content="pt_BR" />
  <meta property="og:site_name" content="CharmePro" />
  <meta property="og:title" content="{html.escape(title)}" />
  <meta property="og:description" content="{html.escape(description)}" />
  <meta property="og:image" content="{OG_COVER_URL}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:url" content="{html.escape(canonical_url)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{html.escape(title)}" />
  <meta name="twitter:description" content="{html.escape(description)}" />
  <meta name="twitter:image" content="{OG_COVER_URL}" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="blog.css?v={BLOG_CSS_VERSION}" />

  <script type="application/ld+json">
{json.dumps(ld_collection, ensure_ascii=False, indent=2)}
  </script>
  <script type="application/ld+json">
{json.dumps(ld_item_list, ensure_ascii=False, indent=2)}
  </script>
  <script type="application/ld+json">
{json.dumps(ld_crumb, ensure_ascii=False, indent=2)}
  </script>
</head>
<body>
  <header class="blog-header">
    <div class="container blog-header-inner">
      <a href="/" class="blog-brand" aria-label="CharmePro - Página inicial">
        <img src="../logo.png" alt="CharmePro" width="132" height="34" />
        <span class="blog-brand-pill">Blog &amp; Guias</span>
      </a>
      <nav class="blog-nav" aria-label="Navegação do Blog">
        <a href="/">Vitrine</a>
        <a href="/blog/" class="is-active">Blog</a>
        <a
          href="{html.escape(vitrine_url)}"
          class="blog-nav-cta"
          data-ga-vitrine-cat="{html.escape(cat_slug)}"
          data-ga-placement="hub_header_cta"
        >Ver {html.escape(cat_name)} na vitrine →</a>
      </nav>
    </div>
  </header>

  <section class="blog-hero">
    <div class="container">
      <span class="blog-hero-kicker">Hub Editorial de Categoria • Atualizado em {html.escape(format_date_br(today_iso))}</span>
      <h1><span>{html.escape(cat_name)}</span> — {html.escape(h1)}</h1>
      <p>{html.escape(editorial['audience'])}</p>
    </div>
  </section>

  <main class="hub-main">
    <div class="container">
      <nav class="breadcrumb" aria-label="Caminho de navegação">
        <a href="/">Início</a>
        <span aria-hidden="true">›</span>
        <a href="/blog/">Blog</a>
        <span aria-hidden="true">›</span>
        <span>{html.escape(cat_name)}</span>
      </nav>

      <section class="hub-section" aria-label="Guias publicados em {html.escape(cat_name)}">
        <div class="hub-section-head">
          <h2>Guias de compra em {html.escape(cat_name)}</h2>
          <span class="hub-section-sub">{len(cat_articles)} {'guia publicado' if len(cat_articles) == 1 else 'guias publicados'}</span>
        </div>
{hub_comp_callout}
{guides_section_body}
      </section>

      <section class="hub-section" aria-label="Top ofertas em {html.escape(cat_name)}">
        <div class="hub-section-head">
          <h2>Destaques mais vendidos em {html.escape(cat_name)}</h2>
          <span class="hub-section-sub">Preços e disponibilidade podem variar no Mercado Livre</span>
        </div>
        <div class="hub-offers-grid">
{offers_grid_html}
        </div>
      </section>

      <section class="hub-section" aria-label="Critérios de escolha em {html.escape(cat_name)}">
        <div class="hub-section-head">
          <h2>O que avaliar antes de comprar em {html.escape(cat_name)}</h2>
        </div>
        <ul class="criteria-list">
          {criteria_html}
        </ul>
      </section>

      <aside class="hub-vitrine-banner" aria-label="Explorar categoria completa na vitrine">
        <div>
          <h2>Ver todas as ofertas de {html.escape(cat_name)}</h2>
          <p>Filtre por menor preço, maior desconto ou faixa de preço diretamente na vitrine completa da CharmePro.</p>
          <div class="blog-filter-pills" style="justify-content: flex-start; margin-top: 12px;">
            {hub_price_pills_html}
          </div>
        </div>
        <a
          href="{html.escape(vitrine_url)}"
          class="btn-showcase-utm"
          data-ga-vitrine-cat="{html.escape(cat_slug)}"
          data-ga-placement="hub_vitrine_cta"
        >Abrir vitrine de {html.escape(cat_name)} →</a>
      </aside>

      <section class="category-hubs-section" aria-label="Outros hubs de categoria">
        <h2>Explorar outras categorias</h2>
        <p>Navegue pelos demais hubs editoriais ou abra diretamente a categoria filtrada na vitrine:</p>
        <div class="category-hubs-grid">
{other_hubs_html}
        </div>
      </section>

{render_whatsapp_channel_box(f"hub_{cat_slug}_wa")}
    </div>
  </main>

  <footer class="blog-footer">
    <div class="container">
      <div class="blog-footer-inner">
        <div class="blog-footer-brand">
          <img src="../logo.png" alt="CharmePro" width="120" height="32" />
          <p>
            Hub editorial da CharmePro. Participamos do Programa de Afiliados do Mercado Livre e podemos receber
            comissão por compras qualificadas através dos links indicados, sem custo adicional para você.
          </p>
        </div>
        <div class="blog-footer-links">
          <a href="/">Vitrine Principal</a>
          <a href="/blog/">Todos os Artigos</a>
          <a href="{html.escape(vitrine_url)}" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="hub_footer_cat">Vitrine de {html.escape(cat_name)}</a>
          <a href="/sitemap.xml">Sitemap</a>
        </div>
      </div>
      <div class="blog-footer-bottom">
        CharmePro • Blog Editorial e Guias de Compra © {current_year}
      </div>
    </div>
  </footer>

{render_ga4_click_tracker("blog_hub")}
</body>
</html>
"""


def render_comparative_html(
    comp_spec: dict[str, Any],
    products_by_id: dict[str, dict[str, Any]],
    active_products: list[dict[str, Any]],
    all_articles: list[dict[str, Any]],
    today_iso: str,
) -> str:
    """Renderiza guia comparativo estático em /blog/<slug>.html usando somente dados reais do catálogo."""
    slug = comp_spec["slug"]
    cat_slug = comp_spec["categorySlug"]
    cat_name = comp_spec["category"]
    hub_slug = comp_spec["hubSlug"]
    article_slug = comp_spec["articleSlug"]
    article_anchor_title = comp_spec["articleAnchorTitle"]
    current_dt = now_brasilia()
    month_year_comp = format_month_year_br(current_dt)
    current_year = current_dt.year
    title = f"{comp_spec['title']} ({month_year_comp})"
    h1 = comp_spec["h1"]
    description = smart_truncate(f"{comp_spec['description']} Atualizado em {month_year_comp}.", 158)
    intro = comp_spec["intro"]
    canonical_url = f"{SITE_URL}/blog/{slug}.html"
    hub_canonical = f"{SITE_URL}/blog/{hub_slug}.html"
    vitrine_url = f"{SITE_URL}/?categoria={cat_slug}&utm_source=blog&utm_medium=seo&utm_campaign={slug}"

    # Resolve produtos reais (primeiro pelo ID curado em produtos.json ou snapshot em artigos.json; fallback categoria)
    articles_by_pid = {
        str(a.get("productId")): a.get("product")
        for a in all_articles
        if isinstance(a.get("product"), dict)
    }
    resolved_items: list[tuple[dict[str, Any], str, str]] = []
    used_pids: set[str] = set()
    for pid, role_badge, best_for in comp_spec["productRoles"]:
        prod = products_by_id.get(pid)
        ok, _ = is_product_active(prod)
        if not ok:
            prod = articles_by_pid.get(pid)
            unavail, _ = is_listing_marked_unavailable(prod)
            if unavail:
                prod = None
        if prod is None:
            same_cat = [p for p in active_products if p.get("categorySlug") == cat_slug and str(p.get("productId")) not in used_pids]
            same_cat.sort(key=product_priority_score, reverse=True)
            prod = same_cat[0] if same_cat else None
        if prod is not None:
            used_pids.add(str(prod["productId"]))
            resolved_items.append((prod, role_badge, best_for))

    c1, c2, c3, c4 = comp_spec["tableColumns"]
    table_rows_list: list[str] = []
    wtb_cards_list: list[str] = []
    comp_verdict_items: list[str] = []

    for idx, (prod, role_badge, best_for) in enumerate(resolved_items):
        facts = extract_verified_facts(prod)
        price = float(prod["price"])
        orig_price = prod.get("originalPrice")
        discount = int(prod.get("discountPercent") or 0)
        free_shipping = bool(prod.get("freeShipping"))
        aff_url = str(prod["affiliateUrl"]).strip()
        pid = str(prod["productId"])
        short_n = clean_card_display_title(prod["title"], max_len=44)
        comp_verdict_items.append(
            f"""            <div class="verdict-item{' verdict-item--pro' if idx == 0 else ''}">
              <dt>{html.escape(role_badge)}</dt>
              <dd><strong>{html.escape(short_n)}</strong> ({html.escape(format_brl(price))}) — {html.escape(best_for)}.</dd>
            </div>"""
        )

        if cat_slug == "celulares-e-telefones":
            col2 = f"{facts['storage']} / {facts['ram']}" if facts["ram"] != "A confirmar no anúncio" else facts["storage"]
            extras = [x for x in (facts["camera"], facts["battery"], facts["screen"], facts["connectivity"], facts["protection"]) if x != "A confirmar no anúncio"]
            col3 = " • ".join(extras) if extras else "A confirmar no anúncio"
        elif cat_slug == "eletronicos-audio-e-video":
            fmt = "Over-ear / P2" if "h02d" in prod["title"].lower() else "Intra-auricular TWS"
            col2 = f"{fmt} • {facts['connectivity']}" if facts["connectivity"] != "A confirmar no anúncio" else f"{fmt} • Bluetooth (versão a confirmar)"
            extras = []
            if "cancelamento de ruído" in prod["title"].lower() or "anc" in prod["title"].lower():
                extras.append("ANC Adaptativo")
            if facts["battery"] != "A confirmar no anúncio":
                extras.append(f"Bateria {facts['battery']}")
            if facts["protection"] != "A confirmar no anúncio":
                extras.append(facts["protection"])
            if "p2" in prod["title"].lower():
                extras.append("Modo sem fio + P2 3,5mm")
            col3 = " • ".join(extras) if extras else "A confirmar no anúncio"
        else:
            kind = "Whey Protein Concentrado" if "whey" in prod["title"].lower() else "Creatina Monohidratada"
            col2 = f"{kind} • {facts['capacity']}"
            col3 = best_for

        price_cell = format_brl(price)
        if discount > 0:
            price_cell += f" ({discount}% OFF)"
        price_cell += f" • {facts['reputation']}"

        table_rows_list.append(
            f"""          <tr{' class="row-highlight"' if idx == 0 else ''}>
            <td><strong>{html.escape(short_n)}</strong><br /><small>{html.escape(role_badge)}</small></td>
            <td>{html.escape(col2)}</td>
            <td>{html.escape(col3)}</td>
            <td>
              {html.escape(price_cell)}<br />
              <a
                href="{html.escape(aff_url)}"
                target="_blank"
                rel="sponsored noopener noreferrer"
                class="comp-table-cta"
                data-ga-affiliate="1"
                data-ga-placement="comp_table"
                data-product-id="{html.escape(pid)}"
                data-product-name="{html.escape(sanitize_title_punctuation(prod['title'])[:100])}"
                data-category="{html.escape(cat_slug)}"
                data-price="{price:.2f}"
                data-discount-percent="{discount}"
              >Ver preço →</a>
            </td>
          </tr>"""
        )

        meta_parts: list[str] = []
        if isinstance(orig_price, (int, float)) and float(orig_price) > price:
            meta_parts.append(f'<span class="wtb-price-old">De {html.escape(format_brl(float(orig_price)))}</span>')
        if discount > 0:
            meta_parts.append(f'<span class="wtb-discount-tag">{discount}% OFF</span>')
        meta_html = f'<div class="wtb-price-meta">{" ".join(meta_parts)}</div>' if meta_parts else ""
        ship_html = '<div class="wtb-shipping-row"><span class="wtb-shipping-tag">✓ Frete Grátis</span></div>' if free_shipping else ""
        clean_prod_full = sanitize_title_punctuation(prod["title"])
        cover_label = f"Ver oferta de {short_n} no Mercado Livre"

        wtb_cards_list.append(
            f"""          <aside class="where-to-buy where-to-buy--with-photo{' where-to-buy--dark' if idx == 0 else ''}" aria-label="Onde comprar {html.escape(short_n)}">
            <a
              href="{html.escape(aff_url)}"
              target="_blank"
              rel="sponsored noopener noreferrer"
              class="wtb-photo-link"
              title="{html.escape(cover_label)}"
              aria-label="{html.escape(cover_label)}"
              data-ga-affiliate="1"
              data-ga-placement="comp_image"
              data-product-id="{html.escape(pid)}"
              data-product-name="{html.escape(clean_prod_full[:100])}"
              data-category="{html.escape(cat_slug)}"
              data-price="{price:.2f}"
              data-discount-percent="{discount}"
            >
              <img src="{html.escape(prod['image'])}" alt="" loading="{'eager' if idx == 0 else 'lazy'}"{' fetchpriority="high"' if idx == 0 else ''} decoding="async" />
            </a>
            <div class="wtb-info">
              <span class="wtb-kicker">{html.escape(role_badge)}</span>
              <p class="wtb-title" title="{html.escape(clean_prod_full)}">{html.escape(clean_prod_full)}</p>
              <div class="wtb-price-box">
                {meta_html}
                <div class="wtb-price-main"><span class="wtb-price-now">{html.escape(format_brl(price))}</span></div>
                {ship_html}
              </div>
              <p class="wtb-disclaimer">
                Indicado para: {html.escape(best_for)}. Preço, frete e estoque podem variar no Mercado Livre.
              </p>
            </div>
            <div class="wtb-actions">
              <a
                href="{html.escape(aff_url)}"
                target="_blank"
                rel="sponsored noopener noreferrer"
                class="btn-affiliate-primary"
                data-ga-affiliate="1"
                data-ga-placement="comp_wtb"
                data-product-id="{html.escape(pid)}"
                data-product-name="{html.escape(clean_prod_full[:100])}"
                data-category="{html.escape(cat_slug)}"
                data-price="{price:.2f}"
                data-discount-percent="{discount}"
              >
                {html.escape(pick_cta_label(pid, CTA_LABELS_TOP))}
              </a>
              <a
                href="{html.escape(vitrine_url)}"
                class="wtb-secondary-link"
                data-ga-vitrine-cat="{html.escape(cat_slug)}"
                data-ga-placement="comp_wtb_vitrine"
              >Ver também na vitrine CharmePro</a>
            </div>
          </aside>"""
        )

    table_rows_html = "\n".join(table_rows_list)
    wtb_cards_html = "\n".join(wtb_cards_list)
    comp_verdict_html = f"""        <section class="verdict-box" aria-label="Resumo rápido em 10 segundos">
          <div class="verdict-box-head">
            <h2 class="verdict-box-title">Resumo Rápido — Veredito em 10 segundos</h2>
            <span class="verdict-box-tag">Atualizado em {html.escape(month_year_comp)}</span>
          </div>
          <dl class="verdict-grid">
{chr(10).join(comp_verdict_items)}
          </dl>
        </section>"""
    comp_wa_html = render_whatsapp_channel_box("comparative_wa")

    faqs = comp_spec["faqs"]
    faqs_html = "\n".join(
        f"""        <div class="faq-item">
          <h3>{html.escape(q)}</h3>
          <p>{html.escape(a)}</p>
        </div>"""
        for q, a in faqs
    )

    related_cards_html = "\n".join(
        [
            f"""        <a class="related-card" href="{html.escape(article_slug)}.html">
          <span class="related-cat-tag">Análise detalhada</span>
          <span>{html.escape(cat_name)}</span>
          <strong>{html.escape(article_anchor_title)}</strong>
        </a>""",
            f"""        <a class="related-card" href="{html.escape(hub_slug)}.html">
          <span class="related-cat-tag">Hub da categoria</span>
          <span>{html.escape(cat_name)}</span>
          <strong>{html.escape(CATEGORY_HUB_BY_SLUG[cat_slug]['h1'])}</strong>
        </a>""",
        ]
        + [
            f"""        <a class="related-card" href="{html.escape(other['slug'])}.html">
          <span>Comparativo • {html.escape(other['category'])}</span>
          <strong>{html.escape(other['title'])}</strong>
        </a>"""
            for other in COMPARATIVE_GUIDE_SPECS
            if other["slug"] != slug
        ]
    )

    ld_article = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title,
        "description": description,
        "image": [OG_COVER_URL],
        "datePublished": f"{today_iso}T09:00:00-03:00",
        "dateModified": f"{today_iso}T09:00:00-03:00",
        "inLanguage": "pt-BR",
        "articleSection": cat_name,
        "author": {"@type": "Organization", "name": "Equipe Editorial CharmePro", "url": f"{SITE_URL}/"},
        "publisher": {
            "@type": "Organization",
            "name": "CharmePro",
            "url": f"{SITE_URL}/",
            "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/logo.png"},
        },
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical_url},
    }
    ld_crumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Início", "item": f"{SITE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": f"{SITE_URL}/blog/"},
            {"@type": "ListItem", "position": 3, "name": cat_name, "item": hub_canonical},
            {"@type": "ListItem", "position": 4, "name": h1, "item": canonical_url},
        ],
    }
    ld_faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in faqs
        ],
    }

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
{GA4_HEAD_SNIPPET}
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | Blog CharmePro</title>
  <meta name="description" content="{html.escape(description)}" />
  <meta name="robots" content="index, follow" />
  <meta name="theme-color" content="#000000" />
  <link rel="canonical" href="{html.escape(canonical_url)}" />
  {FAVICON_LINK}

  <meta property="og:type" content="article" />
  <meta property="og:locale" content="pt_BR" />
  <meta property="og:site_name" content="CharmePro" />
  <meta property="og:title" content="{html.escape(title)}" />
  <meta property="og:description" content="{html.escape(description)}" />
  <meta property="og:image" content="{OG_COVER_URL}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:url" content="{html.escape(canonical_url)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{html.escape(title)}" />
  <meta name="twitter:description" content="{html.escape(description)}" />
  <meta name="twitter:image" content="{OG_COVER_URL}" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="blog.css?v={BLOG_CSS_VERSION}" />

  <script type="application/ld+json">
{json.dumps(ld_article, ensure_ascii=False, indent=2)}
  </script>
  <script type="application/ld+json">
{json.dumps(ld_crumb, ensure_ascii=False, indent=2)}
  </script>
  <script type="application/ld+json">
{json.dumps(ld_faq, ensure_ascii=False, indent=2)}
  </script>
</head>
<body>
  <header class="blog-header">
    <div class="container blog-header-inner">
      <a href="/" class="blog-brand" aria-label="CharmePro - Página inicial">
        <img src="../logo.png" alt="CharmePro" width="132" height="34" />
        <span class="blog-brand-pill">Blog &amp; Guias</span>
      </a>
      <nav class="blog-nav" aria-label="Navegação do Blog">
        <a href="/">Vitrine</a>
        <a href="/blog/" class="is-active">Blog</a>
        <a
          href="{html.escape(vitrine_url)}"
          class="blog-nav-cta"
          data-ga-vitrine-cat="{html.escape(cat_slug)}"
          data-ga-placement="comp_header_cta"
        >Ver {html.escape(cat_name)} na vitrine →</a>
      </nav>
    </div>
  </header>

  <main class="article-page-main">
    <div class="container article-shell">
      <nav class="breadcrumb" aria-label="Caminho de navegação">
        <a href="/">Início</a>
        <span aria-hidden="true">›</span>
        <a href="/blog/">Blog</a>
        <span aria-hidden="true">›</span>
        <a href="{html.escape(hub_slug)}.html">{html.escape(cat_name)}</a>
        <span aria-hidden="true">›</span>
        <span>Comparativo</span>
      </nav>

      <article class="article-surface">
        <header>
          <div class="article-meta-row">
            <span class="cat-badge">Comparativo • {html.escape(cat_name)}</span>
            <time datetime="{html.escape(today_iso)}">Atualizado em {html.escape(format_date_br(today_iso))}</time>
            <span>• 4 modelos reais do catálogo</span>
          </div>
          <h1 class="article-title">{html.escape(h1)}</h1>
          <p class="article-lead">{html.escape(intro)}</p>
          <p class="editorial-trust-line">
            <strong>Curadoria independente (Afiliado ML)</strong> — modelos reais do catálogo; preço e frete variam no Mercado Livre.
          </p>
        </header>

{comp_verdict_html}

        <div class="comp-callout-box" role="region" aria-label="Links do segmento">
          <p>
            Quer aprofundar no destaque deste comparativo? Leia o <strong>{html.escape(article_anchor_title)}</strong>
            ou explore o hub completo de <strong>{html.escape(cat_name)}</strong>.
          </p>
          <a class="comp-callout-link" href="{html.escape(article_slug)}.html">Ler guia do destaque →</a>
        </div>

        <div class="article-body">
          <h2>Tabela comparativa lado a lado</h2>
          <p>
            Todos os valores e especificações abaixo vêm diretamente do catálogo real CharmePro. Quando algum detalhe
            não é informado no título do catálogo, recomendamos confirmar na página do anúncio:
          </p>
          <p class="table-scroll-hint" aria-hidden="true">↔ Deslize a tabela para o lado para ver todas as colunas</p>
          <div class="table-wrap">
            <table class="compare-table">
              <thead>
                <tr>
                  <th>{html.escape(c1)}</th>
                  <th>{html.escape(c2)}</th>
                  <th>{html.escape(c3)}</th>
                  <th>{html.escape(c4)}</th>
                </tr>
              </thead>
              <tbody>
{table_rows_html}
              </tbody>
            </table>
          </div>

          <h2>Onde comprar cada modelo do comparativo</h2>
          <p>
            Clique na foto do produto ou no botão amarelo para conferir o preço atualizado diretamente no Mercado Livre,
            ou abra a categoria completa na vitrine CharmePro:
          </p>
          <div class="comp-wtb-list">
{wtb_cards_html}
          </div>

          <h2>Perguntas frequentes sobre {html.escape(cat_name)}</h2>
          <div class="faq-list">
{faqs_html}
          </div>

{comp_wa_html}
        </div>
      </article>

      <section class="related-section" aria-label="Continue navegando no Blog CharmePro">
        <h2>Guias relacionados e outros comparativos</h2>
        <div class="related-grid">
{related_cards_html}
        </div>
      </section>
    </div>
  </main>

  <footer class="blog-footer">
    <div class="container">
      <div class="blog-footer-inner">
        <div class="blog-footer-brand">
          <img src="../logo.png" alt="CharmePro" width="120" height="32" />
          <p>
            Comparativo editorial independente da CharmePro. Participamos do Programa de Afiliados do Mercado Livre
            e podemos receber comissão por compras qualificadas através dos links indicados, sem custo adicional.
          </p>
        </div>
        <div class="blog-footer-links">
          <a href="/">Vitrine Principal</a>
          <a href="/blog/">Todos os Artigos</a>
          <a href="{html.escape(hub_slug)}.html">Hub {html.escape(cat_name)}</a>
          <a href="{html.escape(article_slug)}.html">Guia do Destaque</a>
          <a href="{html.escape(vitrine_url)}" data-ga-vitrine-cat="{html.escape(cat_slug)}" data-ga-placement="comp_footer_cat">Vitrine Filtrada</a>
          <a href="/sitemap.xml">Sitemap</a>
        </div>
      </div>
      <div class="blog-footer-bottom">
        CharmePro • Blog Editorial e Guias de Compra © {current_year}
      </div>
    </div>
  </footer>

{render_ga4_click_tracker("blog_comparative")}
</body>
</html>
"""


def render_blog_index(articles: list[dict[str, Any]]) -> str:
    ordered = sorted(
        articles,
        key=lambda a: (a.get("publishedAt", ""), a.get("createdAt", ""), a.get("slug", "")),
        reverse=True,
    )

    cats_seen: list[tuple[str, str]] = []
    seen_slugs: set[str] = set()
    for a in ordered:
        cs = a.get("categorySlug", "")
        cn = a.get("category", "")
        if cs and cs not in seen_slugs:
            seen_slugs.add(cs)
            cats_seen.append((cs, cn))

    filter_buttons = [
        f'<button type="button" class="blog-filter-btn is-active" data-cat="all">Todos ({len(ordered)})</button>'
    ]
    for cs, cn in cats_seen:
        cnt = sum(1 for a in ordered if a.get("categorySlug") == cs)
        filter_buttons.append(
            f'<button type="button" class="blog-filter-btn" data-cat="{html.escape(cs)}">{html.escape(cn)} ({cnt})</button>'
        )

    cards_html_list: list[str] = []
    for a in ordered:
        has_price = isinstance(a.get("price"), (int, float)) and float(a["price"]) > 0
        disc_val = int(a.get("discountPercent") or 0)
        offer_strip = ""
        if has_price:
            disc_html = f'<span class="article-card-discount">{disc_val}% OFF</span>' if disc_val >= 10 else ""
            offer_strip = (
                f'<div class="article-card-offer-strip">'
                f'<span class="article-card-price">{html.escape(format_brl(float(a["price"])))}</span>'
                f'{disc_html}'
                f'</div>'
            )
        prod_full_title = (a.get("product") or {}).get("title") if isinstance(a.get("product"), dict) else None
        full_clean_title = sanitize_title_punctuation(a.get("title", ""))
        clean_title = clean_card_display_title(full_clean_title, a.get("shortName"), max_len=56, full_product_title=prod_full_title)
        card_excerpt = build_card_excerpt(a)
        micro_attrs = extract_micro_attrs(a)
        attrs_html = (
            '<div class="article-card-attrs" aria-label="Especificações principais">'
            + "".join(f'<span class="micro-attr">{html.escape(attr)}</span>' for attr in micro_attrs)
            + "</div>"
            if micro_attrs
            else ""
        )
        cards_html_list.append(
            f"""        <article class="article-card" data-category="{html.escape(a['categorySlug'])}">
          <a href="{html.escape(a['slug'])}.html" class="article-card-media" title="{html.escape(full_clean_title)}" aria-label="Ler {html.escape(full_clean_title)}">
            <img src="{html.escape(a['image'])}" alt="" loading="lazy" decoding="async" />
          </a>
          <div class="article-card-body">
            <div class="article-card-top">
              <span class="cat-badge">{html.escape(a['category'])}</span>
              <time datetime="{html.escape(a['publishedAt'])}">{html.escape(format_date_br(a['publishedAt']))}</time>
            </div>
            <h3 title="{html.escape(full_clean_title)}"><a href="{html.escape(a['slug'])}.html" aria-label="{html.escape(full_clean_title)}">{html.escape(clean_title)}</a></h3>
            {offer_strip}
            {attrs_html}
            <p class="article-card-excerpt">{html.escape(card_excerpt)}</p>
            <a href="{html.escape(a['slug'])}.html" class="article-card-link">Ler guia →</a>
          </div>
        </article>"""
        )

    cards_html = "\n".join(cards_html_list)
    canonical_url = f"{SITE_URL}/blog/"
    current_dt = now_brasilia()
    month_year_idx = format_month_year_br(current_dt)
    current_year = current_dt.year

    ld_blog = {
        "@context": "https://schema.org",
        "@type": "Blog",
        "name": "Blog CharmePro — Guias de Compra e Comparativos",
        "description": "Guias práticos de compra, análises editoriais e comparativos para escolher celulares, eletrônicos, informática, eletrodomésticos, itens automotivos e esportes.",
        "url": canonical_url,
        "inLanguage": "pt-BR",
        "publisher": {
            "@type": "Organization",
            "name": "CharmePro",
            "url": f"{SITE_URL}/",
            "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/logo.png"},
        },
    }
    ld_item_list = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Artigos do Blog CharmePro",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": idx + 1,
                "name": sanitize_title_punctuation(a["title"]),
                "url": f"{SITE_URL}/blog/{a['slug']}.html",
            }
            for idx, a in enumerate(ordered)
        ],
    }
    ld_blog_crumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Início", "item": f"{SITE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": canonical_url},
        ],
    }
    json_ld = json.dumps(ld_blog, ensure_ascii=False, indent=2)
    json_ld_list = json.dumps(ld_item_list, ensure_ascii=False, indent=2)
    json_ld_crumb = json.dumps(ld_blog_crumb, ensure_ascii=False, indent=2)
    count_label = f"{len(ordered)} artigo publicado" if len(ordered) == 1 else f"{len(ordered)} artigos publicados"

    comparatives_cards: list[str] = [
        f"""          <div class="category-hub-card">
            <span class="comp-type-badge">Comparativo X vs Y</span>
            <a class="category-hub-main-link" href="{html.escape(c['slug'])}.html">
              <span>{html.escape(c['title'])}</span>
              <span aria-hidden="true">Comparar →</span>
            </a>
            <a
              class="category-hub-vitrine-link"
              href="{html.escape(c['hubSlug'])}.html"
            >Hub: {html.escape(c['category'])}</a>
          </div>"""
        for c in COMPARATIVE_GUIDE_SPECS
    ]
    for sc in COMPARATIVE_CATEGORY_SHORTCUTS:
        comparatives_cards.append(
            f"""          <div class="category-hub-card">
            <span class="comp-type-badge comp-type-badge--shortcut">Atalho Comparativo</span>
            <a class="category-hub-main-link" href="{html.escape(sc['hubSlug'])}.html">
              <span>{html.escape(sc['title'])}</span>
              <span aria-hidden="true">Explorar →</span>
            </a>
            <a
              class="category-hub-vitrine-link"
              href="{SITE_URL}/?categoria={html.escape(sc['categorySlug'])}&amp;utm_source=blog&amp;utm_medium=seo&amp;utm_campaign={html.escape(sc['campaign'])}"
              data-ga-vitrine-cat="{html.escape(sc['categorySlug'])}"
              data-ga-placement="blog_index_comp_shortcut"
            >Comparar ofertas na vitrine</a>
          </div>"""
        )
    comparatives_html = "\n".join(comparatives_cards)

    price_shortcuts_html = "\n".join(
        f"""          <a
            class="blog-filter-btn"
            href="{html.escape(build_vitrine_price_url(rng, f'blog_faixa_{rng}'))}"
            data-ga-vitrine-cat="faixa_{html.escape(sanitize_utm_token(rng))}"
            data-ga-placement="blog_index_price_shortcut"
          >{html.escape(lbl)} →</a>"""
        for rng, lbl in PRICE_RANGE_SHORTCUTS
    )

    hubs_html = "\n".join(
        f"""          <div class="category-hub-card">
            <a class="category-hub-main-link" href="{html.escape(spec['hubSlug'])}.html">
              <span>{html.escape(spec['category'])}</span>
              <span aria-hidden="true">Abrir hub →</span>
            </a>
            <a
              class="category-hub-vitrine-link"
              href="{SITE_URL}/?categoria={html.escape(spec['categorySlug'])}&amp;utm_source=blog&amp;utm_medium=seo&amp;utm_campaign=blog_hub_{html.escape(spec['categorySlug'])}"
              data-ga-vitrine-cat="{html.escape(spec['categorySlug'])}"
              data-ga-placement="blog_index_hub_vitrine"
            >Filtrar na vitrine CharmePro</a>
          </div>"""
        for spec in CATEGORY_HUB_SPECS
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
{GA4_HEAD_SNIPPET}
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Blog CharmePro • Guias de Compra, Comparativos e Ofertas ({html.escape(month_year_idx)})</title>
  <meta name="description" content="Guias de compra, comparativos e promoções ({html.escape(month_year_idx)}) no Mercado Livre: celulares, fones, informática, eletrodomésticos, veículos e suplementos." />
  <meta name="robots" content="index, follow" />
  <meta name="theme-color" content="#000000" />
  <link rel="canonical" href="{canonical_url}" />
  {FAVICON_LINK}

  <meta property="og:type" content="website" />
  <meta property="og:locale" content="pt_BR" />
  <meta property="og:site_name" content="CharmePro" />
  <meta property="og:title" content="Blog CharmePro • Guias de Compra, Comparativos e Ofertas ({html.escape(month_year_idx)})" />
  <meta property="og:description" content="Veredito em 10 segundos, comparativos diretos e descontos reais no Mercado Livre em {html.escape(month_year_idx)}." />
  <meta property="og:image" content="{OG_COVER_URL}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:url" content="{canonical_url}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="Blog CharmePro • Guias de Compra e Comparativos ({html.escape(month_year_idx)})" />
  <meta name="twitter:description" content="Vereditos diretos, prós, pontos de atenção e ofertas atualizadas para ajudar você a escolher melhor em {html.escape(month_year_idx)}." />
  <meta name="twitter:image" content="{OG_COVER_URL}" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="blog.css?v={BLOG_CSS_VERSION}" />

  <script type="application/ld+json">
{json_ld}
  </script>
  <script type="application/ld+json">
{json_ld_list}
  </script>
  <script type="application/ld+json">
{json_ld_crumb}
  </script>
</head>
<body>
  <header class="blog-header">
    <div class="container blog-header-inner">
      <a href="/" class="blog-brand" aria-label="CharmePro - Página inicial">
        <img src="../logo.png" alt="CharmePro" width="132" height="34" />
        <span class="blog-brand-pill">Blog &amp; Guias</span>
      </a>
      <nav class="blog-nav" aria-label="Navegação do Blog">
        <a href="/">Vitrine</a>
        <a href="/blog/" class="is-active">Blog</a>
        <a
          href="{SITE_URL}/?utm_source=blog&amp;utm_medium=seo&amp;utm_campaign=blog_index"
          class="blog-nav-cta"
          data-ga-vitrine-cat="all"
          data-ga-placement="blog_index_header_cta"
        >Ver vitrine de ofertas →</a>
      </nav>
    </div>
  </header>

  <section class="blog-hero">
    <div class="container">
      <span class="blog-hero-kicker">Curadoria Independente • Afiliado ML • {html.escape(month_year_idx)}</span>
      <h1><span>Guias e Comparativos</span> para Comprar Melhor</h1>
      <p>
        Veredito em 10 segundos, prós reais e ofertas conferidas no Mercado Livre.
      </p>
    </div>
  </section>

  <nav class="blog-filter-bar" aria-label="Filtrar artigos por categoria">
    <div class="container">
      <div class="blog-filter-pills" id="blogFilterPills">
        {"".join(filter_buttons)}
      </div>
    </div>
  </nav>

  <main class="blog-index-main">
    <div class="container">
      <div class="blog-index-meta">
        <h2>Guias mais recentes</h2>
        <span class="blog-index-count" id="blogCount">{count_label}</span>
      </div>

      <section class="articles-grid" id="articlesGrid" aria-label="Lista de artigos do blog">
{cards_html}
      </section>

      <section class="comparatives-strip-section" aria-label="Comparativos diretos lado a lado">
        <h2>Comparativos diretos (X vs Y)</h2>
        <p>Compare lado a lado os modelos mais buscados de cada categoria com preços reais, prós e link direto para a oferta:</p>
        <div class="category-hubs-grid">
{comparatives_html}
        </div>
      </section>

      <section class="category-hubs-section" aria-label="Hubs editoriais por categoria e faixas de preço">
        <h2>Guias por categoria e faixas de preço</h2>
        <p>Acesse páginas completas por segmento ou abra diretamente a vitrine filtrada pela faixa de preço desejada:</p>
        <div class="category-hubs-grid">
{hubs_html}
        </div>
        <div class="blog-filter-pills" style="margin-top: 18px;" aria-label="Atalhos por faixa de preço na vitrine">
{price_shortcuts_html}
        </div>
      </section>

{render_whatsapp_channel_box("blog_index_wa")}
    </div>
  </main>

  <footer class="blog-footer">
    <div class="container">
      <div class="blog-footer-inner">
        <div class="blog-footer-brand">
          <img src="../logo.png" alt="CharmePro" width="120" height="32" />
          <p>
            Guias editoriais de compra da CharmePro. Participamos do Programa de Afiliados do Mercado Livre e
            podemos receber comissão por compras qualificadas feitas através dos links da vitrine, sem custo adicional.
          </p>
        </div>
        <div class="blog-footer-links">
          <a href="/">Vitrine Principal</a>
          <a
            href="{SITE_URL}/?utm_source=blog&amp;utm_medium=seo&amp;utm_campaign=blog_footer"
            data-ga-vitrine-cat="all"
            data-ga-placement="blog_index_footer_cta"
          >Ofertas do Dia</a>
          <a href="/sitemap.xml">Sitemap</a>
        </div>
      </div>
      <div class="blog-footer-bottom">
        CharmePro • Blog Editorial e Guias de Compra © {current_year}
      </div>
    </div>
  </footer>

  <script>
    (() => {{
      const pills = document.getElementById('blogFilterPills');
      const grid = document.getElementById('articlesGrid');
      const countEl = document.getElementById('blogCount');
      if (!pills || !grid) return;

      pills.addEventListener('click', (event) => {{
        const btn = event.target.closest('[data-cat]');
        if (!btn) return;
        const selected = (btn.dataset.cat || 'all').trim().toLowerCase();

        pills.querySelectorAll('[data-cat]').forEach((b) => {{
          const active = b === btn;
          b.classList.toggle('is-active', active);
          b.setAttribute('aria-pressed', active ? 'true' : 'false');
        }});

        let visible = 0;
        grid.querySelectorAll('.article-card').forEach((card) => {{
          const cardCat = (card.dataset.category || '').trim().toLowerCase();
          const match = selected === 'all' || cardCat === selected;
          card.hidden = !match;
          card.classList.toggle('is-hidden', !match);
          card.style.display = match ? '' : 'none';
          if (match) visible++;
        }});
        if (countEl) {{
          countEl.textContent = visible === 1 ? '1 artigo publicado' : `${{visible}} artigos publicados`;
        }}
      }});
    }})();
  </script>
{render_ga4_click_tracker("blog_index")}
</body>
</html>
"""


def render_sitemap_xml(articles: list[dict[str, Any]], today_iso: str) -> str:
    ordered = sorted(
        articles,
        key=lambda a: (a.get("publishedAt", ""), a.get("createdAt", ""), a.get("slug", "")),
        reverse=True,
    )
    urls: list[str] = []
    seen_locs: set[str] = set()

    def add_url(loc: str, lastmod: str, changefreq: str, priority: str) -> None:
        if loc in seen_locs:
            return
        seen_locs.add(loc)
        urls.append(
            f"""  <url>
    <loc>{html.escape(loc)}</loc>
    <lastmod>{html.escape(lastmod)}</lastmod>
    <changefreq>{changefreq}</changefreq>
    <priority>{priority}</priority>
  </url>"""
        )

    add_url(f"{SITE_URL}/", today_iso, "daily", "1.0")
    add_url(f"{SITE_URL}/blog/", today_iso, "daily", "0.9")

    for spec in CATEGORY_HUB_SPECS:
        add_url(f"{SITE_URL}/blog/{spec['hubSlug']}.html", today_iso, "weekly", "0.85")

    for comp in COMPARATIVE_GUIDE_SPECS:
        add_url(f"{SITE_URL}/blog/{comp['slug']}.html", today_iso, "weekly", "0.88")

    for a in ordered:
        lastmod = a.get("updatedAt") or a.get("publishedAt") or today_iso
        add_url(f"{SITE_URL}/blog/{a['slug']}.html", lastmod, "monthly", "0.8")

    body = "\n".join(urls)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{body}
</urlset>
"""


def ensure_robots_txt(robots_path: Path = ROBOTS_PATH) -> None:
    content = f"""User-agent: *
Allow: /

Sitemap: {SITE_URL}/sitemap.xml
"""
    robots_path.write_text(content, encoding="utf-8")


def build_article_record(
    product: dict[str, Any],
    slug: str,
    title_index: int,
    today_dt: datetime,
    is_alternative: bool = False,
    replaced_title: str = "",
    fixed: bool = False,
) -> dict[str, Any]:
    cat_slug = str(product.get("categorySlug", ""))
    cat_name = str(product.get("category", "Ofertas"))
    editorial = CATEGORY_EDITORIAL.get(cat_slug, CATEGORY_EDITORIAL["eletronicos-audio-e-video"])
    short_name = clean_short_name(product["title"], 48)
    month_year = format_month_year_br(today_dt)

    tmpl = TITLE_TEMPLATES[title_index % len(TITLE_TEMPLATES)]
    article_title = tmpl.format(short_name=short_name, cat_noun=editorial["noun"], month_year=month_year)
    if len(article_title) > 108:
        shorter = clean_short_name(product["title"], 38)
        article_title = tmpl.format(short_name=shorter, cat_noun=editorial["noun"], month_year=month_year)
    if len(article_title) > 112:
        article_title = f"{clean_short_name(product['title'], 42)} vale a pena? Guia Atualizado — {month_year}"

    description = build_clean_description(short_name, cat_name, product=product, month_year=month_year)

    summary = build_card_excerpt({"productId": str(product["productId"]), "category": cat_name, "price": float(product["price"]), "discountPercent": int(product.get("discountPercent") or 0), "product": product})

    today_iso = today_dt.strftime("%Y-%m-%d")
    record: dict[str, Any] = {
        "slug": slug,
        "productId": str(product["productId"]),
        "shortName": short_name,
        "title": article_title,
        "description": description,
        "summary": summary,
        "category": cat_name,
        "categorySlug": cat_slug,
        "price": float(product["price"]),
        "originalPrice": product.get("originalPrice"),
        "discountPercent": int(product.get("discountPercent") or 0),
        "affiliateUrl": str(product["affiliateUrl"]).strip(),
        "image": str(product["image"]),
        "inHomeCatalog": True,
        "fixed": fixed,
        "product": snapshot_product(product),
        "publishedAt": today_iso,
        "updatedAt": today_iso,
        "createdAt": today_dt.isoformat(timespec="seconds"),
        "url": f"{SITE_URL}/blog/{slug}.html",
        "utmUrl": build_vitrine_category_url(cat_slug, cat_name, slug),
    }
    if is_alternative:
        record["isAlternative"] = True
        if replaced_title:
            record["replacedTitle"] = replaced_title
    return record


def sync_fixed_article_prices_in_html(
    html_path: Path,
    new_price: float,
    new_orig: float | None,
    new_disc: int,
) -> bool:
    """Atualiza cirurgicamente apenas preço e desconto no HTML de um artigo fixed: true, preservando título, texto editorial, GA4 e link meli.la."""
    if not html_path.exists():
        return False
    original_html = html_path.read_text(encoding="utf-8")
    updated = original_html

    price_brl = format_brl(new_price)
    has_orig = isinstance(new_orig, (int, float)) and float(new_orig) > float(new_price)
    orig_brl = format_brl(float(new_orig)) if has_orig else None

    updated = re.sub(
        r'(<span class="wtb-price-now">)R\$\s*[\d.,]+(</span>)',
        rf"\g<1>{price_brl}\g<2>",
        updated,
    )
    if orig_brl:
        updated = re.sub(
            r'(<span class="wtb-price-old">De\s+)R\$\s*[\d.,]+(</span>)',
            rf"\g<1>{orig_brl}\g<2>",
            updated,
        )
    if new_disc > 0:
        updated = re.sub(
            r'(<span class="wtb-discount-tag">)\d+% OFF(</span>)',
            rf"\g<1>{new_disc}% OFF\g<2>",
            updated,
        )
    updated = re.sub(
        r'(\(CharmePro — )R\$\s*[\d.,]+(\))',
        rf"\g<1>{price_brl}\g<2>",
        updated,
    )
    if orig_brl and new_disc > 0:
        updated = re.sub(
            r'(<td>)R\$\s*[\d.,]+\s*\(\d+% OFF sobre R\$\s*[\d.,]+\)(</td>)',
            rf"\g<1>{price_brl} ({new_disc}% OFF sobre {orig_brl})\g<2>",
            updated,
        )
    updated = re.sub(r'data-price="[\d.]+"', f'data-price="{new_price:.2f}"', updated)
    updated = re.sub(r'data-discount="\d+"', f'data-discount="{new_disc}"', updated)

    if updated != original_html:
        html_path.write_text(updated, encoding="utf-8")
        return True
    return False


def run_blog_maintenance(
    count: int = 6,
    audit: bool = True,
    refresh_existing: bool = False,
    replace_unavailable: bool = True,
    requested_product_id: str | None = None,
    max_per_day: int = 6,
    respect_daily_cap: bool = False,
    sync_fixed_prices: bool = False,
    products_path: Path = PRODUCTS_PATH,
    blog_dir: Path = BLOG_DIR,
    sitemap_path: Path = SITEMAP_PATH,
    robots_path: Path = ROBOTS_PATH,
) -> dict[str, Any]:
    blog_dir.mkdir(parents=True, exist_ok=True)
    db_path = blog_dir / "artigos.json"
    index_path = blog_dir / "index.html"

    active_products, products_by_id = load_products(products_path)
    valid_category_slugs = {
        str(p.get("categorySlug") or "").strip()
        for p in active_products
        if str(p.get("categorySlug") or "").strip()
    }
    db = load_articles_db(db_path)
    existing_articles: list[dict[str, Any]] = list(db["articles"])
    prev_known_ids = set(db.get("knownCatalogIds") or [])
    current_catalog_ids = set(products_by_id.keys())
    new_catalog_ids = (current_catalog_ids - prev_known_ids) if prev_known_ids else set()
    if new_catalog_ids:
        print(f"[CATÁLOGO] Detectados {len(new_catalog_ids)} produtos novos em produtos.json.")

    today_dt = now_brasilia()
    today_iso = today_dt.strftime("%Y-%m-%d")

    substituted_articles: list[dict[str, Any]] = []
    refreshed_articles: list[str] = []
    kept_articles: list[dict[str, Any]] = []

    # 1. Manutenção e sincronização dos artigos publicados:
    #    - Artigos FIXOS (`fixed: true`): nunca são apagados nem trocados por rotação da home;
    #      atualizam preço/desconto/link se ativos em produtos.json, ou preservam snapshot fixo.
    #    - Artigos DINÂMICOS (`fixed: false`): sincronizam preço/desconto/link/frete; se o produto
    #      for removido ou desativado em produtos.json, substituem no mesmo slug pelo melhor equivalente.
    if audit:
        used_ids = {str(a.get("productId", "")) for a in existing_articles}

        for art in existing_articles:
            # Preserva explicitamente os artigos já publicados anteriormente como fixos
            if "fixed" not in art:
                art["fixed"] = True
            is_fixed = bool(art.get("fixed"))
            pid = str(art.get("productId", ""))
            slug = str(art.get("slug", ""))
            home_prod = products_by_id.get(pid)
            stored_prod = art.get("product") if isinstance(art.get("product"), dict) else None

            if home_prod is not None:
                home_unavail, reason = is_listing_marked_unavailable(home_prod)
                if not home_unavail:
                    if is_fixed and (blog_dir / f"{slug}.html").exists():
                        if sync_fixed_prices:
                            new_p = float(home_prod["price"])
                            new_o = home_prod.get("originalPrice")
                            new_d = int(home_prod.get("discountPercent") or 0)
                            art["price"] = new_p
                            art["originalPrice"] = new_o
                            art["discountPercent"] = new_d
                            if isinstance(art.get("product"), dict):
                                art["product"]["price"] = new_p
                                art["product"]["originalPrice"] = new_o
                                art["product"]["discountPercent"] = new_d
                            changed_html = sync_fixed_article_prices_in_html(
                                blog_dir / f"{slug}.html", new_p, new_o, new_d
                            )
                            if changed_html:
                                art["updatedAt"] = today_iso
                                print(f"[PREÇO FIXO SINCRONIZADO] /blog/{slug}.html ({pid}) -> {format_brl(new_p)} ({new_d}% OFF) — título/texto/meli.la preservados.")
                        # Artigos fixed: true mantêm título, texto editorial e affiliateUrl baseline 100% intactos
                        kept_articles.append(art)
                        continue
                    old_price = art.get("price")
                    old_orig = art.get("originalPrice")
                    old_disc = art.get("discountPercent")
                    old_aff = art.get("affiliateUrl")
                    old_img = art.get("image")
                    old_ship = stored_prod.get("freeShipping") if isinstance(stored_prod, dict) else None
                    was_in_home = art.get("inHomeCatalog")

                    art["price"] = float(home_prod["price"])
                    art["originalPrice"] = home_prod.get("originalPrice")
                    art["discountPercent"] = int(home_prod.get("discountPercent") or 0)
                    art["affiliateUrl"] = str(home_prod["affiliateUrl"]).strip()
                    art["image"] = str(home_prod["image"])
                    art["inHomeCatalog"] = True
                    art["product"] = snapshot_product(home_prod)

                    changed = (
                        old_price != art["price"]
                        or old_orig != art["originalPrice"]
                        or old_disc != art["discountPercent"]
                        or old_aff != art["affiliateUrl"]
                        or old_img != art["image"]
                        or old_ship != bool(home_prod.get("freeShipping"))
                        or was_in_home is not True
                        or stored_prod is None
                    )
                    if refresh_existing or changed or not (blog_dir / f"{slug}.html").exists():
                        art["updatedAt"] = today_iso
                        refreshed_articles.append(slug)
                    kept_articles.append(art)
                else:
                    if is_fixed:
                        # Produto fixo nunca é removido nem sobrescrito por falha temporária de campo; mantém snapshot se válido
                        stored_unavail, _ = is_listing_marked_unavailable(stored_prod)
                        if not stored_unavail and stored_prod is not None:
                            art["inHomeCatalog"] = False
                            if refresh_existing or not (blog_dir / f"{slug}.html").exists():
                                art["updatedAt"] = today_iso
                                refreshed_articles.append(slug)
                            kept_articles.append(art)
                            print(f"[MANTIDO FIXO NO BLOG] /blog/{slug}.html ({pid}) — protegido contra alteração ({reason}).")
                            continue

                    sim = find_similar_product(
                        category_slug=str(art.get("categorySlug", "")),
                        reference_title=str(art.get("shortName") or art.get("title") or ""),
                        reference_price=art.get("price"),
                        active_products=active_products,
                        exclude_ids=used_ids,
                    )
                    if sim is not None:
                        old_title = str(art.get("shortName") or art.get("title") or "")
                        used_ids.add(str(sim["productId"]))
                        art["productId"] = str(sim["productId"])
                        art["shortName"] = clean_short_name(sim["title"], 50)
                        art["price"] = float(sim["price"])
                        art["originalPrice"] = sim.get("originalPrice")
                        art["discountPercent"] = int(sim.get("discountPercent") or 0)
                        art["affiliateUrl"] = str(sim["affiliateUrl"]).strip()
                        art["image"] = str(sim["image"])
                        art["inHomeCatalog"] = True
                        art["isAlternative"] = True
                        art["replacedTitle"] = old_title
                        art["product"] = snapshot_product(sim)
                        art["updatedAt"] = today_iso
                        refreshed_articles.append(slug)
                        substituted_articles.append({"slug": slug, "oldId": pid, "newId": sim["productId"], "reason": reason})
                        print(
                            f"[SUBSTITUÍDO NO MESMO SLUG] /blog/{slug}.html: {pid} ({reason}) -> "
                            f"{sim['productId']} ({sim['title'][:50]})"
                        )
                    else:
                        print(f"[AVISO] /blog/{slug}.html ({pid}) indisponível ({reason}) e sem substituto disponível na categoria.")
                    kept_articles.append(art)
            else:
                stored_unavail, reason = is_listing_marked_unavailable(stored_prod)
                if is_fixed and not stored_unavail and stored_prod is not None:
                    if not (blog_dir / f"{slug}.html").exists():
                        art["updatedAt"] = today_iso
                        refreshed_articles.append(slug)
                    kept_articles.append(art)
                    print(f"[MANTIDO FIXO NO BLOG] /blog/{slug}.html ({pid}) — protegido e intacto.")
                else:
                    # Produto dinâmico removido de produtos.json (ou snapshot inválido): atualiza para melhor equivalente ativo
                    sim = find_similar_product(
                        category_slug=str(art.get("categorySlug", "")),
                        reference_title=str(art.get("shortName") or art.get("title") or ""),
                        reference_price=art.get("price"),
                        active_products=active_products,
                        exclude_ids=used_ids,
                    )
                    if sim is not None:
                        old_title = str(art.get("shortName") or art.get("title") or "")
                        used_ids.add(str(sim["productId"]))
                        art["productId"] = str(sim["productId"])
                        art["shortName"] = clean_short_name(sim["title"], 50)
                        art["price"] = float(sim["price"])
                        art["originalPrice"] = sim.get("originalPrice")
                        art["discountPercent"] = int(sim.get("discountPercent") or 0)
                        art["affiliateUrl"] = str(sim["affiliateUrl"]).strip()
                        art["image"] = str(sim["image"])
                        art["inHomeCatalog"] = True
                        art["isAlternative"] = True
                        art["replacedTitle"] = old_title
                        art["product"] = snapshot_product(sim)
                        art["updatedAt"] = today_iso
                        refreshed_articles.append(slug)
                        substituted_articles.append({"slug": slug, "oldId": pid, "newId": sim["productId"], "reason": "removido de produtos.json"})
                        print(
                            f"[SINCRONIZADO DINÂMICO] /blog/{slug}.html: {pid} saiu do catálogo -> "
                            f"{sim['productId']} ({sim['title'][:50]})"
                        )
                    elif not stored_unavail and stored_prod is not None:
                        art["inHomeCatalog"] = False
                        if refresh_existing:
                            art["updatedAt"] = today_iso
                            refreshed_articles.append(slug)
                    kept_articles.append(art)
    else:
        kept_articles = existing_articles

    existing_slugs = {str(a.get("slug", "")) for a in kept_articles}
    newly_created: list[dict[str, Any]] = []

    # 1b. Se um --product-id específico foi solicitado e não está ativo, busca alternativa equivalente na mesma categoria
    if requested_product_id:
        req_prod = products_by_id.get(requested_product_id)
        ok, reason = is_product_active(req_prod)
        used_ids = {str(a.get("productId", "")) for a in kept_articles + newly_created}
        if ok and req_prod is not None and requested_product_id not in used_ids:
            new_slug = build_unique_slug(req_prod, existing_slugs, blog_dir)
            rec = build_article_record(req_prod, new_slug, len(kept_articles) + len(newly_created), today_dt)
            existing_slugs.add(new_slug)
            newly_created.append(rec)
        elif not ok:
            fallback_cat = str(req_prod.get("categorySlug", "celulares-e-telefones")) if isinstance(req_prod, dict) else "celulares-e-telefones"
            fallback_title = str(req_prod.get("title", requested_product_id)) if isinstance(req_prod, dict) else requested_product_id
            sim = find_similar_product(fallback_cat, fallback_title, None, active_products, used_ids)
            if sim is not None:
                new_slug = build_unique_slug(sim, existing_slugs, blog_dir)
                rec = build_article_record(
                    sim,
                    new_slug,
                    len(kept_articles) + len(newly_created),
                    today_dt,
                    is_alternative=True,
                    replaced_title=fallback_title,
                )
                existing_slugs.add(new_slug)
                newly_created.append(rec)
                print(
                    f"[ALTERNATIVA EQUIVALENTE] {requested_product_id} indisponível ({reason}); "
                    f"gerado /blog/{new_slug}.html com {sim['productId']}"
                )

    # 2. Geração incremental de até 6 novos artigos/dia (priorizando produtos novos em produtos.json e equilibrando categorias)
    effective_count = max(0, count)
    if respect_daily_cap and max_per_day > 0:
        created_today_dynamic = sum(
            1 for a in kept_articles if a.get("publishedAt") == today_iso and not a.get("fixed")
        )
        remaining_today = max(0, max_per_day - created_today_dynamic)
        effective_count = min(effective_count, remaining_today)
        print(f"[COTA DIÁRIA] publicados_hoje_dinamicos={created_today_dynamic}/{max_per_day} | lote_agora={effective_count}")

    all_so_far = newly_created + kept_articles
    if effective_count > 0:
        selected = pick_next_products(active_products, all_so_far, effective_count, new_catalog_ids=new_catalog_ids)
        for offset, prod in enumerate(selected):
            new_slug = build_unique_slug(prod, existing_slugs, blog_dir)
            if (blog_dir / f"{new_slug}.html").exists():
                continue
            rec = build_article_record(
                product=prod,
                slug=new_slug,
                title_index=len(all_so_far) + offset,
                today_dt=today_dt + timedelta(seconds=offset + 10),
                fixed=False,
            )
            existing_slugs.add(new_slug)
            newly_created.append(rec)
            print(f"[NOVO ARTIGO] /blog/{new_slug}.html ({prod['category']}) — {rec['title']}")

    all_articles = list(reversed(newly_created)) + kept_articles

    # 3. Renderiza HTML dos novos artigos e dos existentes marcados para refresh (nunca sobrescreve fixed: true existente!)
    to_render_slugs = {a["slug"] for a in newly_created} | set(refreshed_articles)
    for art in all_articles:
        if art.get("fixed") is True and (blog_dir / f"{art['slug']}.html").exists():
            continue
        if is_description_broken(str(art.get("description") or "")):
            prod_for_desc = art.get("product") if isinstance(art.get("product"), dict) else products_by_id.get(str(art["productId"]))
            art["description"] = build_clean_description(
                str(art.get("shortName") or art.get("title") or ""),
                str(art.get("category") or "Ofertas"),
                product=prod_for_desc,
                month_year=format_month_year_br(art.get("updatedAt") or art.get("publishedAt") or today_iso),
            )
        art["utmUrl"] = build_vitrine_category_url(
            str(art.get("categorySlug", "")),
            str(art.get("category", "")),
            str(art.get("slug", "")),
            valid_category_slugs,
        )
        if art["slug"] not in to_render_slugs:
            continue
        prod = art.get("product") if isinstance(art.get("product"), dict) else products_by_id.get(str(art["productId"]))
        if prod is None:
            continue
        html_out = render_article_html(art, prod, all_articles, valid_category_slugs)
        (blog_dir / f"{art['slug']}.html").write_text(html_out, encoding="utf-8")
        if art["slug"] in refreshed_articles:
            print(f"[ATUALIZADO] /blog/{art['slug']}.html — preço {format_brl(float(prod['price']))} | fixed={art.get('fixed')} | home={art.get('inHomeCatalog')}")

    # 4. Salva blog/artigos.json, gera os 6 hubs estáticos de categoria, os 3 comparativos e regenera blog/index.html, sitemap.xml e robots.txt
    db["site"] = "CharmePro"
    db["updatedAt"] = today_iso
    db["total"] = len(all_articles)
    db["dailyTarget"] = max_per_day
    db["knownCatalogIds"] = sorted(current_catalog_ids)
    db["articles"] = all_articles
    save_articles_db(db, db_path)

    for spec in CATEGORY_HUB_SPECS:
        hub_html = render_category_hub_html(spec, all_articles, active_products, today_iso)
        (blog_dir / f"{spec['hubSlug']}.html").write_text(hub_html, encoding="utf-8")
        print(f"[HUB CATEGORIA] /blog/{spec['hubSlug']}.html ({spec['category']})")

    for comp in COMPARATIVE_GUIDE_SPECS:
        comp_html = render_comparative_html(comp, products_by_id, active_products, all_articles, today_iso)
        (blog_dir / f"{comp['slug']}.html").write_text(comp_html, encoding="utf-8")
        print(f"[COMPARATIVO] /blog/{comp['slug']}.html ({comp['category']})")

    index_path.write_text(render_blog_index(all_articles), encoding="utf-8")
    sitemap_path.write_text(render_sitemap_xml(all_articles, today_iso), encoding="utf-8")
    ensure_robots_txt(robots_path)

    summary = {
        "substituted": len(substituted_articles),
        "refreshed": len(refreshed_articles),
        "created": len(newly_created),
        "total": len(all_articles),
        "newCatalogDetected": len(new_catalog_ids),
    }
    print(
        f"RESUMO MANUTENÇÃO/GERAÇÃO: novos_catalogo={summary['newCatalogDetected']} | "
        f"substituidos={summary['substituted']} | atualizados={summary['refreshed']} | "
        f"novos_artigos={summary['created']} | total_artigos={summary['total']}"
    )
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera e audita artigos SEO incrementais (até 6/dia) em /blog/ a partir de produtos.json."
    )
    parser.add_argument(
        "--count",
        type=int,
        default=6,
        help="Quantidade de novos artigos incrementais a gerar (padrão: 6; use 0 para apenas auditar/atualizar).",
    )
    parser.add_argument(
        "--max-per-day",
        type=int,
        default=6,
        help="Teto diário de novos artigos dinâmicos quando --respect-daily-cap estiver ativo (padrão: 6).",
    )
    parser.add_argument(
        "--respect-daily-cap",
        action="store_true",
        help="Respeita o teto --max-per-day de novos artigos dinâmicos no dia atual.",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        default=True,
        help="Sincroniza artigos existentes com produtos.json protegendo artigos fixos (ativo por padrão).",
    )
    parser.add_argument(
        "--no-audit",
        action="store_false",
        dest="audit",
        help="Desativa auditoria dos artigos existentes.",
    )
    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Regenera o HTML dos artigos ativos existentes com o template e preços mais recentes.",
    )
    parser.add_argument(
        "--no-replace-unavailable",
        action="store_false",
        dest="replace_unavailable",
        default=True,
        help="Desativa substituição automática de itens dinâmicos indisponíveis.",
    )
    parser.add_argument(
        "--sync-fixed-prices",
        action="store_true",
        help="Sincroniza cirurgicamente apenas preço e desconto nos artigos fixed: true quando presentes em produtos.json (preservando título, texto editorial e link meli.la).",
    )
    parser.add_argument(
        "--product-id",
        default=None,
        help="Gera artigo para um productId específico (com fallback automático para alternativa equivalente).",
    )
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = parse_args()
    run_blog_maintenance(
        count=max(0, args.count),
        audit=args.audit,
        refresh_existing=args.refresh_existing,
        replace_unavailable=args.replace_unavailable,
        requested_product_id=args.product_id,
        max_per_day=max(1, args.max_per_day),
        respect_daily_cap=args.respect_daily_cap,
        sync_fixed_prices=args.sync_fixed_prices,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
