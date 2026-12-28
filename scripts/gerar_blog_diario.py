#!/usr/bin/env python3
"""
CharmePro — Gerador incremental diário de artigos SEO para /blog/.

Regras garantidas:
- Lê produtos de `produtos.json` sem alterar o arquivo original;
- Controla histórico em `blog/artigos.json` para NUNCA apagar, sobrescrever
  ou quebrar páginas já publicadas em `/blog/<slug>.html`;
- Gera N novas páginas por execução (padrão: 3 por dia), priorizando
  diversidade de categorias e produtos de alta procura/avaliação;
- Produz guias editoriais informativos (para quem serve, o que importa na
  escolha, prós, pontos de atenção, tabela comparativa custo-benefício vs.
  modelo premium/top de linha e FAQ);
- Inclui GA4 (G-5V9TD7VLM9), canonical, Open Graph, JSON-LD (BlogPosting +
  BreadcrumbList) e link natural com UTM para a vitrine principal;
- Atualiza automaticamente `/blog/index.html`, `/sitemap.xml` e `/robots.txt`.

Uso:
  python3 scripts/gerar_blog_diario.py --count 3
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SITE_URL = "https://charmepro.com.br"
GA4_ID = "G-5V9TD7VLM9"
BRASILIA_TZ = timezone(timedelta(hours=-3))

ROOT_DIR = Path(__file__).resolve().parent.parent
PRODUCTS_PATH = ROOT_DIR / "produtos.json"
BLOG_DIR = ROOT_DIR / "blog"
ARTICLES_DB_PATH = BLOG_DIR / "artigos.json"
BLOG_INDEX_PATH = BLOG_DIR / "index.html"
SITEMAP_PATH = ROOT_DIR / "sitemap.xml"
ROBOTS_PATH = ROOT_DIR / "robots.txt"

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

# Guias editoriais aprofundados por categoria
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
        "table_rows": [
            ("Perfil de uso", "Rotina diária intensa: mensagens, vídeos, apps de banco, fotos casuais e mobilidade", "Uso profissional pesado: edição de vídeo 4K, jogos no máximo e fotografia avançada"),
            ("Desempenho e recursos", "Entrega o essencial com fluidez e foco no que mais se usa no dia a dia", "Processadores de ponta, materiais nobres e extras como zoom óptico avançado"),
            ("Autonomia / praticidade", "Foco em bateria duradoura e compatibilidade ampla no uso cotidiano", "Carregamento ultrarrápido, recarga sem fio e ecossistema integrado"),
            ("Investimento típico", "Faixa acessível com alto retorno prático por real investido", "Investimento elevado, compensando apenas se você usar os recursos extras"),
            ("Quando escolher", "Quando a prioridade é resolver bem o dia a dia sem pagar por recursos ociosos", "Quando o aparelho é ferramenta principal de produção de conteúdo ou trabalho técnico"),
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
        "table_rows": [
            ("Qualidade audiovisual", "Som limpo e imagem satisfatória para sala, quarto, estudos e deslocamentos", "Fidelidade de estúdio, cancelamento ativo de ponta e contraste superior"),
            ("Conectividade", "Bluetooth atual, Wi-Fi estável e comandos práticos no próprio dispositivo", "Codecs sem perdas (LDAC/aptX), multiponto avançado e calibração via app completo"),
            ("Construção", "Leve, funcional e pensado para uso frequente sem exigir cuidados extremos", "Acabamento metálico, vedação reforçada e drivers/lentes de categoria superior"),
            ("Investimento típico", "Valor competitivo que entrega a maior parte dos benefícios práticos", "Preço 2x a 4x maior, focado em audiófilos ou setups de cinema em casa"),
            ("Quando escolher", "Para melhorar rapidamente sua rotina de música, TV ou home office gastando com inteligência", "Quando fidelidade máxima de áudio/vídeo é prioridade absoluta no seu espaço"),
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
        "table_rows": [
            ("Aplicação principal", "Home office, estudos, projetos maker e lazer diário com ótimo rendimento", "Estações de trabalho pesadas, e-sports competitivo ou produção industrial contínua"),
            ("Precisão e desempenho", "Atende com folga tarefas cotidianas e entrega resultados previsíveis", "Tolerâncias mínimas, latência ultrabaixa e ajustes avançados de hardware/software"),
            ("Durabilidade", "Boa vida útil para rotina doméstica e escritórios de pequeno/médio porte", "Componentes reforçados preparados para ciclos extremos de operação"),
            ("Investimento típico", "Equilibrado e fácil de encaixar no orçamento de upgrades graduais", "Custo elevado, justificado quando cada milissegundo ou detalhe técnico gera receita"),
            ("Quando escolher", "Quando você busca confiabilidade imediata sem superdimensionar o investimento", "Quando a atividade exige performance de nicho em nível profissional"),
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
        "table_rows": [
            ("Cenário ideal", "Uso particular em casa, viagens, garagem e emergências urbanas", "Oficinas mecânicas, estética automotiva profissional e uso contínuo diário"),
            ("Potência e autonomia", "Dimensionado para calibrar, limpar ou recarregar com agilidade pontual", "Motores industriais de alto ciclo contínuo e pressão/corrente superiores"),
            ("Portabilidade", "Leve e fácil de guardar no porta-malas ou baú da moto", "Equipamento maior, mais pesado e geralmente estacionário"),
            ("Investimento típico", "Custo acessível que se paga rapidamente evitando guincho ou serviços avulsos", "Alto investimento inicial voltado para operação comercial"),
            ("Quando escolher", "Para ter autonomia, cuidado preventivo e tranquilidade no uso pessoal do veículo", "Quando o equipamento será usado comercialmente várias horas por dia"),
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
        "table_rows": [
            ("Tamanho e capacidade", "Ideal para uso individual, casais e famílias de pequeno a médio porte", "Alta capacidade para grandes receitas, ambientes amplos ou uso intenso"),
            ("Recursos e controles", "Controles diretos, práticos e fáceis de operar no dia a dia", "Painéis digitais completos, programas automáticos, timer avançado e sensores"),
            ("Manutenção e peças", "Limpeza simples e reposição acessível de filtros, copos ou acessórios", "Materiais inox reforçados e garantia/acabamento diferenciados"),
            ("Investimento típico", "Faixa equilibrada com ótimo retorno em economia de tempo", "Faixa premium voltada a quem busca acabamento sofisticado e funções extras"),
            ("Quando escolher", "Quando o objetivo é eficiência diária e bom aproveitamento de espaço e orçamento", "Quando você cozinha ou utiliza o aparelho em alto volume todos os dias"),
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
        "table_rows": [
            ("Formulação e foco", "Fórmula direta ao ponto para constância diária e rendimento mensal", "Fórmulas isoladas/hidrolisadas ou selos internacionais (ex.: Creapure) específicos"),
            ("Custo por porção", "Muito competitivo, facilitando manter o uso contínuo mês a mês", "Custo por dose mais alto, focado em necessidades dietéticas restritas"),
            ("Praticidade", "Embalagens versáteis com boa diluição e preparo rápido", "Perfis de absorção ou sabores gourmet diferenciados"),
            ("Investimento típico", "Ideal para quem prioriza constância sem pesar no orçamento mensal", "Indicado para atletas ou dietas com restrição estrita de carboidratos/lactose"),
            ("Quando escolher", "Quando o foco é manter regularidade nos treinos com excelente custo por dose", "Quando há necessidade específica de proteína isolada ou certificação especial"),
        ],
    },
}

TITLE_TEMPLATES = [
    "{short_name}: guia completo de compra e o que avaliar antes de escolher",
    "{short_name} vale a pena? Pontos fortes, cuidados e comparativo",
    "Como escolher {cat_noun}: análise prática do {short_name}",
]


def now_brasilia() -> datetime:
    return datetime.now(BRASILIA_TZ)


STOPWORDS_TAIL = {"e", "de", "da", "do", "das", "dos", "com", "para", "por", "em", "a", "o", "no", "na", "um", "uma"}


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
    text = re.sub(r"\s+", " ", str(title or "")).strip()
    if len(text) > max_len:
        cut = text[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-/|+")
        text = cut if len(cut) >= 22 else text[:max_len].rstrip(" ,;:-/|+")
    words = text.split(" ")
    while len(words) > 3 and words[-1].lower().strip(" ,;:-/|+") in STOPWORDS_TAIL:
        words.pop()
    return " ".join(words).rstrip(" ,;:-/|+")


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


def extract_specs(product: dict[str, Any]) -> list[str]:
    """Extrai especificações objetivas do título e metadados para enriquecer o guia."""
    title = str(product.get("title", ""))
    specs: list[str] = []

    patterns = [
        r"\b\d+(?:[.,]\d+)?\s*(?:GB|TB)\b",
        r"\b\d+\s*GB\s*RAM\b",
        r"\b\d+(?:[.,]\d+)?\s*MP\b",
        r"\b5G\b|\b4G\b|\bNFC\b|\bWi-?Fi\s*6?\b|\bBluetooth\s*\d(?:[.,]\d)?\b",
        r"\b\d{4,5}\s*mAh\b",
        r"\b\d+(?:[.,]\d+)?\s*W\b",
        r"\b\d+(?:[.,]\d+)?\s*L\b",
        r"\b\d+\s*(?:cm|mm|m|kg|g|ml)\b",
        r"\bIP\d{2}\b|\bBivolt\b|\b4K\b|\bCat6\b",
    ]
    seen_lower: set[str] = set()
    for pat in patterns:
        for match in re.findall(pat, title, flags=re.IGNORECASE):
            val = re.sub(r"\s+", " ", match).strip()
            key = val.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                specs.append(val)
            if len(specs) >= 5:
                break
        if len(specs) >= 5:
            break

    rating = product.get("rating")
    if rating is not None:
        specs.append(f"Avaliação {float(rating):.1f}★")
    rank = product.get("rank")
    if rank:
        specs.append(f"Top #{int(rank)} na categoria")
    if product.get("freeShipping"):
        specs.append("Opção com Frete Grátis")

    return specs[:6]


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


def load_products() -> list[dict[str, Any]]:
    if not PRODUCTS_PATH.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {PRODUCTS_PATH}")
    data = json.loads(PRODUCTS_PATH.read_text(encoding="utf-8"))
    products = data if isinstance(data, list) else data.get("products", [])
    return [p for p in products if p.get("productId") and p.get("title") and p.get("image")]


def load_articles_db() -> dict[str, Any]:
    if not ARTICLES_DB_PATH.exists():
        return {"site": "CharmePro", "updatedAt": "", "articles": []}
    data = json.loads(ARTICLES_DB_PATH.read_text(encoding="utf-8"))
    if not isinstance(data.get("articles"), list):
        data["articles"] = []
    return data


def save_articles_db(db: dict[str, Any]) -> None:
    BLOG_DIR.mkdir(parents=True, exist_ok=True)
    ARTICLES_DB_PATH.write_text(
        json.dumps(db, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def pick_next_products(
    products: list[dict[str, Any]],
    existing_articles: list[dict[str, Any]],
    count: int,
) -> list[dict[str, Any]]:
    """Seleciona próximos produtos sem artigo, priorizando diversidade de categorias."""
    published_ids = {str(a.get("productId", "")) for a in existing_articles}
    candidates = [p for p in products if str(p.get("productId", "")) not in published_ids]
    if not candidates:
        return []

    # Ordena por relevância editorial/procura
    candidates.sort(key=product_priority_score, reverse=True)

    # Conta categorias recentes nos últimos artigos para alternar bem
    recent_cats = [str(a.get("categorySlug", "")) for a in existing_articles[:3]]
    picked: list[dict[str, Any]] = []
    picked_cats: set[str] = set()

    # Passada 1: evita repetir categoria no mesmo lote e nos 3 artigos mais recentes
    for p in candidates:
        if len(picked) >= count:
            break
        cat = str(p.get("categorySlug", ""))
        if cat not in picked_cats and cat not in recent_cats:
            picked.append(p)
            picked_cats.add(cat)

    # Passada 2: evita repetir categoria no mesmo lote
    for p in candidates:
        if len(picked) >= count:
            break
        if p in picked:
            continue
        cat = str(p.get("categorySlug", ""))
        if cat not in picked_cats:
            picked.append(p)
            picked_cats.add(cat)

    # Passada 3: completa se restarem poucas categorias
    for p in candidates:
        if len(picked) >= count:
            break
        if p not in picked:
            picked.append(p)

    return picked


def build_unique_slug(product: dict[str, Any], existing_slugs: set[str]) -> str:
    base = slugify(clean_short_name(product["title"], 52))
    candidate = f"{base}-guia-de-compra"
    if candidate not in existing_slugs and not (BLOG_DIR / f"{candidate}.html").exists():
        return candidate
    pid = str(product["productId"]).lower()
    candidate = f"{base}-{pid}"
    idx = 2
    while candidate in existing_slugs or (BLOG_DIR / f"{candidate}.html").exists():
        candidate = f"{base}-{pid}-{idx}"
        idx += 1
    return candidate


def render_article_html(
    article: dict[str, Any],
    product: dict[str, Any],
    related_articles: list[dict[str, Any]],
) -> str:
    slug = article["slug"]
    cat_slug = article["categorySlug"]
    cat_name = article["category"]
    editorial = CATEGORY_EDITORIAL.get(cat_slug, CATEGORY_EDITORIAL["eletronicos-audio-e-video"])

    title = article["title"]
    description = article["description"]
    canonical_url = f"{SITE_URL}/blog/{slug}.html"
    utm_url = f"{SITE_URL}/?utm_source=blog&utm_medium=seo&utm_campaign={slug}"
    pub_date = article["publishedAt"]
    pub_date_br = format_date_br(pub_date)
    cover_img = article["image"]
    alt_text = f"{article['shortName']} — guia informativo de compra CharmePro na categoria {cat_name}"

    specs = extract_specs(product)
    specs_html = "".join(
        f'<span class="spec-chip">{html.escape(sp)}</span>' for sp in specs
    )

    # Prós e pontos de atenção personalizados com sinais reais do produto
    pros = list(editorial["pros_base"])
    if product.get("rating") and float(product["rating"]) >= 4.8:
        pros.insert(0, f"Excelente reputação entre compradores (média de {float(product['rating']):.1f}★)")
    if product.get("freeShipping"):
        pros.append("Costuma aparecer com opção de frete grátis, reduzindo o custo total da compra")
    if int(product.get("discountPercent") or 0) >= 25:
        pros.append("Frequentemente encontrado em condições promocionais relevantes em relação ao preço de tabela")

    cons = list(editorial["cons_base"])
    cons.append("Como preços e estoques variam no marketplace, vale conferir a condição atual antes de fechar")

    criteria_html = "".join(
        f"<li><strong>{html.escape(head)}:</strong> {html.escape(body)}</li>"
        for head, body in editorial["criteria"]
    )
    pros_html = "".join(f"<li>{html.escape(item)}</li>" for item in pros[:4])
    cons_html = "".join(f"<li>{html.escape(item)}</li>" for item in cons[:3])

    table_rows_html = "".join(
        f"""          <tr>
            <td>{html.escape(criterio)}</td>
            <td>{html.escape(cb)}</td>
            <td>{html.escape(prem)}</td>
          </tr>"""
        for criterio, cb, prem in editorial["table_rows"]
    )

    faqs = [
        (
            f"O {article['shortName']} atende bem quem busca custo-benefício?",
            f"Sim, para o público geral que procura um {editorial['noun']} confiável no dia a dia, ele se destaca "
            f"por combinar boa reputação entre compradores com recursos práticos sem exigir o investimento de modelos topo de linha.",
        ),
        (
            f"O que conferir antes de comprar na categoria {cat_name}?",
            "Verifique sempre as especificações exatas do anúncio (capacidade, compatibilidade, voltagem ou versão), "
            "avalie a reputação do vendedor e compare o valor final considerando o frete e a garantia oferecida.",
        ),
        (
            "Onde acompanhar as condições atualizadas da vitrine CharmePro?",
            "A vitrine da CharmePro reúne diariamente os itens mais procurados por categoria, facilitando conferir "
            "a disponibilidade atual diretamente na página oficial.",
        ),
    ]
    faqs_html = "".join(
        f"""        <div class="faq-item">
          <h3>{html.escape(q)}</h3>
          <p>{html.escape(a)}</p>
        </div>"""
        for q, a in faqs
    )

    related_block = ""
    if related_articles:
        cards = "".join(
            f"""        <a class="related-card" href="{html.escape(rel['slug'])}.html">
          <span>{html.escape(rel['category'])} • {html.escape(format_date_br(rel['publishedAt']))}</span>
          <strong>{html.escape(rel['title'])}</strong>
        </a>"""
            for rel in related_articles[:3]
        )
        related_block = f"""
    <section class="related-section" aria-label="Outros guias do Blog CharmePro">
      <h2>Continue lendo no Blog CharmePro</h2>
      <div class="related-grid">
{cards}
      </div>
    </section>"""

    # JSON-LD estruturado (BlogPosting + BreadcrumbList)
    ld_blog_posting = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title,
        "description": description,
        "image": [cover_img],
        "datePublished": f"{pub_date}T09:00:00-03:00",
        "dateModified": f"{pub_date}T09:00:00-03:00",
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
            {"@type": "ListItem", "position": 3, "name": article["shortName"], "item": canonical_url},
        ],
    }

    json_ld_post = json.dumps(ld_blog_posting, ensure_ascii=False, indent=2)
    json_ld_crumb = json.dumps(ld_breadcrumb, ensure_ascii=False, indent=2)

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
  <meta property="og:image" content="{html.escape(cover_img)}" />
  <meta property="og:url" content="{html.escape(canonical_url)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{html.escape(title)}" />
  <meta name="twitter:description" content="{html.escape(description)}" />
  <meta name="twitter:image" content="{html.escape(cover_img)}" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="blog.css" />

  <script type="application/ld+json">
{json_ld_post}
  </script>
  <script type="application/ld+json">
{json_ld_crumb}
  </script>
</head>
<body>
  <header class="blog-header">
    <div class="container blog-header-inner">
      <a href="../index.html" class="blog-brand" aria-label="CharmePro - Página inicial">
        <img src="../logo.png" alt="CharmePro" width="132" height="34" />
        <span class="blog-brand-pill">Blog &amp; Guias</span>
      </a>
      <nav class="blog-nav" aria-label="Navegação do Blog">
        <a href="../index.html">Vitrine</a>
        <a href="index.html" class="is-active">Blog</a>
        <a href="{html.escape(utm_url)}" class="blog-nav-cta">Ver vitrine de ofertas →</a>
      </nav>
    </div>
  </header>

  <main class="article-page-main">
    <div class="container article-shell">
      <nav class="breadcrumb" aria-label="Caminho de navegação">
        <a href="../index.html">Início</a>
        <span aria-hidden="true">›</span>
        <a href="index.html">Blog</a>
        <span aria-hidden="true">›</span>
        <span>{html.escape(cat_name)}</span>
      </nav>

      <article class="article-surface">
        <header>
          <div class="article-meta-row">
            <span class="cat-badge">{html.escape(cat_name)}</span>
            <time datetime="{html.escape(pub_date)}">Publicado em {html.escape(pub_date_br)}</time>
            <span>• 4 min de leitura</span>
          </div>
          <h1 class="article-title">{html.escape(title)}</h1>
          <p class="article-lead">{html.escape(description)}</p>
        </header>

        <figure class="article-cover">
          <img src="{html.escape(cover_img)}" alt="{html.escape(alt_text)}" loading="eager" decoding="async" />
          <figcaption>{html.escape(product['title'])} — referência da categoria {html.escape(cat_name)}</figcaption>
        </figure>

        <div class="specs-strip" aria-label="Destaques técnicos observados">
          {specs_html}
        </div>

        <div class="article-body">
          <h2>Para quem este produto e esta categoria fazem sentido</h2>
          <p>{html.escape(editorial['audience'])}</p>
          <p>
            No caso do <strong>{html.escape(article['shortName'])}</strong>, o destaque entre os itens mais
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

          <h2>Comparativo por critérios: custo-benefício vs. modelo premium</h2>
          <p>
            Entender a diferença entre uma escolha equilibrada de custo-benefício e um modelo premium/top de linha
            ajuda a investir apenas naquilo que realmente agrega valor à sua rotina:
          </p>
          <div class="table-wrap">
            <table class="compare-table">
              <thead>
                <tr>
                  <th>Critério</th>
                  <th>Faixa Custo-Benefício (ex.: este perfil)</th>
                  <th>Modelo Premium / Top de Linha</th>
                </tr>
              </thead>
              <tbody>
{table_rows_html}
              </tbody>
            </table>
          </div>

          <h2>Perguntas frequentes</h2>
          <div class="faq-list">
{faqs_html}
          </div>

          <aside class="showcase-cta" aria-label="Explorar vitrine CharmePro">
            <div class="showcase-cta-copy">
              <h2>Quer comparar condições atualizadas na vitrine?</h2>
              <p>
                A vitrine principal da CharmePro reúne as seleções mais procuradas de {html.escape(cat_name)}
                e outras cinco categorias com filtros por preço e desconto.
              </p>
            </div>
            <a href="{html.escape(utm_url)}" class="btn-showcase-utm">
              Explorar vitrine CharmePro →
            </a>
          </aside>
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
          <a href="../index.html">Vitrine Principal</a>
          <a href="index.html">Todos os Artigos</a>
          <a href="../sitemap.xml">Sitemap</a>
        </div>
      </div>
      <div class="blog-footer-bottom">
        CharmePro • Blog Editorial e Guias de Compra © 2026
      </div>
    </div>
  </footer>
</body>
</html>
"""


def render_blog_index(articles: list[dict[str, Any]]) -> str:
    # Mais recentes primeiro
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
        cards_html_list.append(
            f"""        <article class="article-card" data-category="{html.escape(a['categorySlug'])}">
          <a href="{html.escape(a['slug'])}.html" class="article-card-media" aria-label="Ler {html.escape(a['title'])}">
            <img src="{html.escape(a['image'])}" alt="{html.escape(a['shortName'])} — guia CharmePro" loading="lazy" decoding="async" />
          </a>
          <div class="article-card-body">
            <div class="article-card-top">
              <span class="cat-badge">{html.escape(a['category'])}</span>
              <time datetime="{html.escape(a['publishedAt'])}">{html.escape(format_date_br(a['publishedAt']))}</time>
            </div>
            <h3><a href="{html.escape(a['slug'])}.html">{html.escape(a['title'])}</a></h3>
            <p class="article-card-excerpt">{html.escape(a['summary'])}</p>
            <a href="{html.escape(a['slug'])}.html" class="article-card-link">Ler guia completo →</a>
          </div>
        </article>"""
        )

    cards_html = "\n".join(cards_html_list)
    canonical_url = f"{SITE_URL}/blog/"
    first_img = ordered[0]["image"] if ordered else f"{SITE_URL}/logo.png"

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
    json_ld = json.dumps(ld_blog, ensure_ascii=False, indent=2)
    count_label = f"{len(ordered)} artigo publicado" if len(ordered) == 1 else f"{len(ordered)} artigos publicados"

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
{GA4_HEAD_SNIPPET}
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Blog CharmePro • Guias de Compra, Comparativos e Análises</title>
  <meta name="description" content="Guias práticos de compra, critérios técnicos e comparativos custo-benefício vs. premium para escolher melhor em celulares, eletrônicos, informática, eletrodomésticos, automotivo e esportes." />
  <meta name="robots" content="index, follow" />
  <meta name="theme-color" content="#000000" />
  <link rel="canonical" href="{canonical_url}" />
  {FAVICON_LINK}

  <meta property="og:type" content="website" />
  <meta property="og:locale" content="pt_BR" />
  <meta property="og:site_name" content="CharmePro" />
  <meta property="og:title" content="Blog CharmePro • Guias de Compra e Comparativos" />
  <meta property="og:description" content="Descubra o que realmente importa antes de comprar com nossos guias práticos e comparativos por categoria." />
  <meta property="og:image" content="{html.escape(first_img)}" />
  <meta property="og:url" content="{canonical_url}" />
  <meta name="twitter:card" content="summary_large_image" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="blog.css" />

  <script type="application/ld+json">
{json_ld}
  </script>
</head>
<body>
  <header class="blog-header">
    <div class="container blog-header-inner">
      <a href="../index.html" class="blog-brand" aria-label="CharmePro - Página inicial">
        <img src="../logo.png" alt="CharmePro" width="132" height="34" />
        <span class="blog-brand-pill">Blog &amp; Guias</span>
      </a>
      <nav class="blog-nav" aria-label="Navegação do Blog">
        <a href="../index.html">Vitrine</a>
        <a href="index.html" class="is-active">Blog</a>
        <a href="{SITE_URL}/?utm_source=blog&amp;utm_medium=seo&amp;utm_campaign=blog_index" class="blog-nav-cta">Ver vitrine de ofertas →</a>
      </nav>
    </div>
  </header>

  <section class="blog-hero">
    <div class="container">
      <span class="blog-hero-kicker">Guias Editoriais • Atualização Contínua</span>
      <h1><span>Blog CharmePro</span> — Guias de Compra e Comparativos</h1>
      <p>
        Análises diretas ao ponto, critérios que realmente importam e comparativos entre custo-benefício e
        modelos topo de linha para ajudar você a escolher melhor.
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
          <a href="../index.html">Vitrine Principal</a>
          <a href="{SITE_URL}/?utm_source=blog&amp;utm_medium=seo&amp;utm_campaign=blog_footer">Ofertas do Dia</a>
          <a href="../sitemap.xml">Sitemap</a>
        </div>
      </div>
      <div class="blog-footer-bottom">
        CharmePro • Blog Editorial e Guias de Compra © 2026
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
        const selected = btn.dataset.cat;

        pills.querySelectorAll('[data-cat]').forEach((b) => b.classList.toggle('is-active', b === btn));

        let visible = 0;
        grid.querySelectorAll('.article-card').forEach((card) => {{
          const match = selected === 'all' || card.dataset.category === selected;
          card.hidden = !match;
          if (match) visible++;
        }});
        if (countEl) {{
          countEl.textContent = visible === 1 ? '1 artigo publicado' : `${{visible}} artigos publicados`;
        }}
      }});
    }})();
  </script>
</body>
</html>
"""


def render_sitemap_xml(articles: list[dict[str, Any]], today_iso: str) -> str:
    ordered = sorted(
        articles,
        key=lambda a: (a.get("publishedAt", ""), a.get("createdAt", ""), a.get("slug", "")),
        reverse=True,
    )
    urls = [
        f"""  <url>
    <loc>{SITE_URL}/</loc>
    <lastmod>{today_iso}</lastmod>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>""",
        f"""  <url>
    <loc>{SITE_URL}/blog/</loc>
    <lastmod>{today_iso}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.9</priority>
  </url>""",
    ]

    for a in ordered:
        lastmod = a.get("publishedAt") or today_iso
        urls.append(
            f"""  <url>
    <loc>{SITE_URL}/blog/{html.escape(a['slug'])}.html</loc>
    <lastmod>{html.escape(lastmod)}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.8</priority>
  </url>"""
        )

    body = "\n".join(urls)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{body}
</urlset>
"""


def ensure_robots_txt() -> None:
    content = f"""User-agent: *
Allow: /

Sitemap: {SITE_URL}/sitemap.xml
"""
    ROBOTS_PATH.write_text(content, encoding="utf-8")


def generate_batch(count: int) -> list[dict[str, Any]]:
    BLOG_DIR.mkdir(parents=True, exist_ok=True)
    products = load_products()
    db = load_articles_db()
    existing_articles: list[dict[str, Any]] = db["articles"]
    existing_slugs = {str(a.get("slug", "")) for a in existing_articles}

    today_dt = now_brasilia()
    today_iso = today_dt.strftime("%Y-%m-%d")

    selected = pick_next_products(products, existing_articles, count)
    if not selected:
        print("Nenhum produto novo pendente para gerar artigo no /blog/. Histórico mantido intacto.")
        # Garante que índice e sitemap estejam sempre consistentes
        BLOG_INDEX_PATH.write_text(render_blog_index(existing_articles), encoding="utf-8")
        SITEMAP_PATH.write_text(render_sitemap_xml(existing_articles, today_iso), encoding="utf-8")
        ensure_robots_txt()
        return []

    created: list[dict[str, Any]] = []
    base_idx = len(existing_articles)

    for offset, product in enumerate(selected):
        slug = build_unique_slug(product, existing_slugs)
        target_file = BLOG_DIR / f"{slug}.html"
        if target_file.exists():
            # Proteção dupla: nunca sobrescrever arquivo já existente
            continue

        cat_slug = str(product.get("categorySlug", ""))
        cat_name = str(product.get("category", "Ofertas"))
        editorial = CATEGORY_EDITORIAL.get(cat_slug, CATEGORY_EDITORIAL["eletronicos-audio-e-video"])
        short_name = clean_short_name(product["title"], 56)

        tmpl = TITLE_TEMPLATES[(base_idx + offset) % len(TITLE_TEMPLATES)]
        article_title = tmpl.format(short_name=short_name, cat_noun=editorial["noun"])
        if len(article_title) > 108:
            article_title = f"{short_name}: guia de compra e comparativo"

        description = (
            f"Veja para quem o {short_name} faz sentido, o que observar na categoria {cat_name}, "
            f"prós, pontos de atenção e comparativo custo-benefício vs. modelo premium."
        )
        if len(description) > 160:
            description = (
                f"Guia prático do {short_name}: para quem serve, critérios de escolha em {cat_name}, "
                f"prós, cuidados e comparativo custo-benefício vs. premium."
            )[:158].rstrip() + "."

        summary = (
            f"Análise prática de {cat_name}: saiba para quem o {short_name} é indicado, "
            f"quais critérios técnicos avaliar e como ele se compara aos modelos topo de linha."
        )

        article_record = {
            "slug": slug,
            "productId": str(product["productId"]),
            "shortName": short_name,
            "title": article_title,
            "description": description,
            "summary": summary,
            "category": cat_name,
            "categorySlug": cat_slug,
            "image": str(product["image"]),
            "publishedAt": today_iso,
            "createdAt": (today_dt + timedelta(seconds=offset)).isoformat(timespec="seconds"),
            "url": f"{SITE_URL}/blog/{slug}.html",
            "utmUrl": f"{SITE_URL}/?utm_source=blog&utm_medium=seo&utm_campaign={slug}",
        }

        related_pool = list(reversed(created)) + existing_articles
        html_content = render_article_html(article_record, product, related_pool[:3])
        target_file.write_text(html_content, encoding="utf-8")

        existing_slugs.add(slug)
        created.append(article_record)
        print(f"[NOVO ARTIGO] /blog/{slug}.html ({cat_name}) — {article_title}")

    # Insere os novos no topo preservando 100% dos anteriores
    all_articles = list(reversed(created)) + existing_articles
    db["site"] = "CharmePro"
    db["updatedAt"] = today_iso
    db["total"] = len(all_articles)
    db["articles"] = all_articles
    save_articles_db(db)

    BLOG_INDEX_PATH.write_text(render_blog_index(all_articles), encoding="utf-8")
    SITEMAP_PATH.write_text(render_sitemap_xml(all_articles, today_iso), encoding="utf-8")
    ensure_robots_txt()

    print(
        f"CONCLUÍDO: {len(created)} novo(s) artigo(s) gerado(s). "
        f"Total acumulado no blog: {len(all_articles)}."
    )
    return created


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera artigos SEO incrementais em /blog/ a partir de produtos.json."
    )
    parser.add_argument(
        "--count",
        type=int,
        default=3,
        help="Quantidade de novos artigos a gerar nesta execução (padrão: 3).",
    )
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = parse_args()
    generate_batch(max(1, args.count))
    return 0


if __name__ == "__main__":
    sys.exit(main())
