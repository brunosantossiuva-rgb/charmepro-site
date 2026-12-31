(() => {
  'use strict';

  const DATA_URL = 'produtos.json';
  const BLOG_ARTICLES_URL = 'blog/artigos.json';
  const SITE_ORIGIN = 'https://charmepro.com.br';
  const WHATSAPP_CHANNEL_URL = 'https://whatsapp.com/channel/0029Vb9vq6RKgsNr20WH4w0s';
  const ITEMS_PER_PAGE = 12;

  const SOCIAL_UTM_PRESETS = {
    whatsapp: { source: 'whatsapp', medium: 'canal_ofertas', campaign: 'selecao_diaria' },
    instagram_reels: { source: 'instagram', medium: 'reels', campaign: 'achados_diarios' },
    youtube_shorts: { source: 'youtube', medium: 'shorts', campaign: 'achados_diarios' },
    tiktok: { source: 'tiktok', medium: 'video_curto', campaign: 'achados_diarios' },
    home_blog_card: { source: 'home', medium: 'vitrine_card', campaign: 'guia_produto' },
    home_blog_bridge: { source: 'home', medium: 'ponte_categoria', campaign: 'hub_comparativo' },
    home_daily_blog: { source: 'site', medium: 'daily_strip', campaign: 'lista_diaria_blog' },
    home_daily_whatsapp: { source: 'site', medium: 'daily_strip', campaign: 'whatsapp_channel' },
  };

  function buildUtmUrl(baseUrl, { source, medium, campaign, extraParams = {} } = {}) {
    const isAbsolute = /^https?:\/\//i.test(String(baseUrl || ''));
    const urlObj = new URL(baseUrl, SITE_ORIGIN);
    Object.entries(extraParams).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        urlObj.searchParams.set(k, String(v));
      }
    });
    if (source) urlObj.searchParams.set('utm_source', source);
    if (medium) urlObj.searchParams.set('utm_medium', medium);
    if (campaign) urlObj.searchParams.set('utm_campaign', campaign);
    return isAbsolute ? urlObj.toString() : `${urlObj.pathname}${urlObj.search}${urlObj.hash}`;
  }

  window.CharmeProUtm = {
    presets: SOCIAL_UTM_PRESETS,
    buildUrl: buildUtmUrl,
    buildShareLink(channelKey, { category = '', priceRange = '', campaign = '' } = {}) {
      const preset = SOCIAL_UTM_PRESETS[channelKey] || SOCIAL_UTM_PRESETS.whatsapp;
      const extraParams = {};
      if (category && category !== 'all') extraParams.categoria = category;
      if (priceRange && priceRange !== 'all') extraParams.faixa = priceRange;
      return buildUtmUrl(`${SITE_ORIGIN}/`, {
        source: preset.source,
        medium: preset.medium,
        campaign: campaign || preset.campaign,
        extraParams,
      });
    },
  };

  let CATEGORIES = [];
  let PRODUCTS = [];
  let CATEGORY_MAP = new Map();
  let GUIDE_BY_PRODUCT_ID = new Map();

  const PRICE_RANGES = {
    all: { label: 'Todos os preços', min: 0, max: Infinity },
    '0-100': { label: 'Até R$ 100', min: 0, max: 100 },
    '100-300': { label: 'R$ 100 a R$ 300', min: 100.01, max: 300 },
    '300-800': { label: 'R$ 300 a R$ 800', min: 300.01, max: 800 },
    '800+': { label: 'Acima de R$ 800', min: 800.01, max: Infinity },
  };

  const CATEGORY_BLOG_BRIDGE = {
    'celulares-e-telefones': {
      hub: '/blog/melhores-celulares-custo-beneficio.html',
      hubLabel: 'Guia de Celulares',
      comp: '/blog/comparativo-celulares-custo-beneficio.html',
      compLabel: 'Comparativo de Celulares',
    },
    'eletronicos-audio-e-video': {
      hub: '/blog/melhores-fones-e-audio.html',
      hubLabel: 'Guia de Áudio e Fones',
      comp: '/blog/comparativo-fones-e-audio-bluetooth.html',
      compLabel: 'Comparativo de Fones Bluetooth',
    },
    informatica: {
      hub: '/blog/melhores-ofertas-informatica-e-games.html',
      hubLabel: 'Guia de Informática e Games',
    },
    'acessorios-para-veiculos': {
      hub: '/blog/melhores-acessorios-para-veiculos.html',
      hubLabel: 'Guia Automotivo',
    },
    eletrodomesticos: {
      hub: '/blog/melhores-eletrodomesticos-custo-beneficio.html',
      hubLabel: 'Guia de Eletrodomésticos',
    },
    'esportes-e-fitness': {
      hub: '/blog/melhores-suplementos-fitness.html',
      hubLabel: 'Guia de Suplementos e Fitness',
      comp: '/blog/comparativo-suplementos-creatina-e-fitness.html',
      compLabel: 'Comparativo de Creatina e Whey',
    },
  };

  const CATEGORY_ICONS = {
    all: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
    'celulares-e-telefones': `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="2" width="14" height="20" rx="2.5"/><line x1="12" y1="18" x2="12.01" y2="18"/></svg>`,
    'eletronicos-audio-e-video': `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>`,
    informatica: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>`,
    'acessorios-para-veiculos': `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M14 16H9m10 0h3v-3.15a1 1 0 0 0-.84-.99L16 11l-2.7-3.6a1 1 0 0 0-.8-.4H5.24a2 2 0 0 0-1.8 1.1l-.8 1.63A6 6 0 0 0 2 12.42V16h2"/><circle cx="6.5" cy="16.5" r="2.5"/><circle cx="16.5" cy="16.5" r="2.5"/></svg>`,
    eletrodomesticos: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2" width="16" height="20" rx="2"/><line x1="4" y1="9" x2="20" y2="9"/><circle cx="8" cy="5.5" r="1"/><circle cx="12" cy="5.5" r="1"/></svg>`,
    'esportes-e-fitness': `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 6.5l11 11"/><path d="M21 21l-1-1"/><path d="M3 3l1 1"/><path d="M18 22l4-4"/><path d="M2 6l4-4"/><path d="M3 10l7-7"/><path d="M14 21l7-7"/></svg>`,
  };

  const state = {
    category: 'all',
    priceRange: 'all',
    sort: 'popular',
    search: '',
    page: 1,
    showAll: false,
  };

  let noResultTimer = null;
  let lastNoResultKey = '';

  // Referências de DOM
  const els = {
    searchInput: document.getElementById('searchInput'),
    searchClearBtn: document.getElementById('searchClearBtn'),
    categoryPills: document.getElementById('categoryPills'),
    priceFilterBar: document.getElementById('priceFilterBar'),
    categoryBlogBridge: document.getElementById('categoryBlogBridge'),
    productsGrid: document.getElementById('productsGrid'),
    offersCount: document.getElementById('offersCount'),
    sortSelect: document.getElementById('sortSelect'),
    catalogTitle: document.getElementById('catalogTitle'),
    catalogActiveNote: document.getElementById('catalogActiveNote'),
    featuredCallout: document.getElementById('featuredCallout'),
    calloutFilterBtn: document.getElementById('calloutFilterBtn'),
    emptyState: document.getElementById('emptyState'),
    emptyStateText: document.getElementById('emptyStateText'),
    resetFiltersBtn: document.getElementById('resetFiltersBtn'),
    paginationBar: document.getElementById('paginationBar'),
    dailyListStrip: document.getElementById('dailyListStrip'),
    dailyListPrimaryCta: document.getElementById('dailyListPrimaryCta'),
    dailyListDiscountsCta: document.getElementById('dailyListDiscountsCta'),
    footerCategories: document.getElementById('footerCategories'),
    heroOffersBtn: document.getElementById('heroOffersBtn'),
    heroFeaturedCatBtn: document.getElementById('heroFeaturedCatBtn'),
    heroShowcaseLeft: document.getElementById('heroShowcaseLeft'),
    heroShowcaseRight: document.getElementById('heroShowcaseRight'),
    heroCarousel: document.getElementById('heroCarousel'),
    heroCarouselViewport: document.getElementById('heroCarouselViewport'),
    heroCarouselTrack: document.getElementById('heroCarouselTrack'),
    heroCarouselPrev: document.getElementById('heroCarouselPrev'),
    heroCarouselNext: document.getElementById('heroCarouselNext'),
    heroCarouselDots: document.getElementById('heroCarouselDots'),
    logoResetBtn: document.getElementById('logoResetBtn'),
    mobileMenuBtn: document.getElementById('mobileMenuBtn'),
    mobileNavDrawer: document.getElementById('mobileNavDrawer'),
    backToTopBtn: document.getElementById('backToTopBtn'),
  };

  function trackGaEvent(eventName, params) {
    if (typeof window.gtag !== 'function') return;
    window.gtag('event', eventName, params);
  }

  function extractBuyerQualities(rawTitle) {
    const t = String(rawTitle || '');
    const quals = [];
    const seen = new Set();
    const pushQual = (label) => {
      const key = normalizeText(label);
      if (!label || seen.has(key)) return;
      seen.add(key);
      quals.push(label);
    };

    const patterns = [
      [/cancelamento de ru[ií]do adaptativo|\banc\b/i, 'ANC Adaptativo'],
      [/graves poderosos|bass/i, 'Graves Potentes'],
      [/bluetooth\s*5\.\d/i, (m) => m[0].replace(/\s+/g, ' ').replace(/bluetooth/i, 'BT')],
      [/\b(\d{2,3})\s*h(?:oras?)?\b(?:\s*de\s*reprodu|\s*bateria)?/i, (m) => `${m[1]}h Bateria`],
      [/\b(\d{1,2}\.?\d{3})\s*mah\b/i, (m) => `${m[1]}mAh`],
      [/\b(256|128|512)\s*gb\b/i, (m) => `${m[1]}GB`],
      [/\b(\d{1,2})\s*gb\s*(?:de\s*)?ram(?:\s*\+\s*\d+gb\s*ram\s*boost)?/i, (m) => `${m[1]}GB RAM`],
      [/sony\s*lytia/i, 'Câm. Sony 50MP'],
      [/c[âa]m(?:era)?\.?\s*(?:de\s*)?(\d{2,3})\s*mp|\b(\d{2,3})\s*mp\b/i, (m) => `Câm. ${m[1] || m[2]}MP`],
      [/com\s+ia\b|intelig[êe]ncia artificial/i, 'Com IA'],
      [/\bnfc\b/i, 'NFC'],
      [/\bip\s?(68|67|64|54|x5|x4)\b/i, (m) => `IP${m[1].toUpperCase()}`],
      [/gorilla\s*glass/i, 'Gorilla Glass'],
      [/tela\s*(?:de\s*)?(\d[.,]\d)\s*(?:"|''|pol)?/i, (m) => `Tela ${m[1].replace(',', '.')}"`],
      [/\b(4k)\s*(?:hd)?\b/i, '4K Smart'],
      [/wi-?fi\s*6/i, 'Wi-Fi 6'],
      [/wi-?fi\s*5g/i, 'Wi-Fi 5G'],
      [/controle\s*por\s*voz|alexa/i, 'Controle por Voz'],
      [/\b(\d{2,3}(?:[.,]\d)?)\s*w\b/i, (m) => `${m[1]}W Turbo`],
      [/\b(\d{3,4})\s*w\b/i, (m) => `${m[1]}W`],
      [/100%\s*pura/i, '100% Pura'],
      [/\b(1\s*kg|300\s*g|250\s*g|210\s*g|100\s*g)\b/i, (m) => m[1].replace(/\s+/g, '')],
      [/sem\s*sabor/i, 'Sem Sabor'],
      [/bivolt\s*inteligente|bivolt/i, 'Bivolt Inteligente'],
      [/display\s*digital|visor\s*grande|tela\s*digital/i, 'Display Digital'],
      [/soprador/i, 'Pó, Água e Soprador'],
      [/3\s*em\s*1|3em1/i, '3 em 1'],
      [/5\s*em\s*1/i, '5 em 1'],
      [/\b(\d)\s*p[áa]s\b/i, (m) => `${m[1]} Pás`],
      [/40\s*cm|30\s*cm/i, (m) => m[0].replace(/\s+/g, '')],
      [/at[ée]\s*2\s*toneladas/i, 'Até 2 Toneladas'],
      [/imperme[áa]vel|prote[çc][ãa]o\s*solar\s*uv|com\s*uv/i, 'Proteção UV'],
      [/cabo\s*blindado/i, 'Cabo Blindado'],
      [/filamento.*high\s*speed|high\s*speed.*1\s*kg/i, 'High Speed 1kg'],
      [/cat6/i, 'Cat6 Giga 30m'],
      [/modo\s*sem\s*fio\s*e\s*p2/i, 'Sem Fio + Cabo P2'],
      [/estojo\s*2-em-1/i, 'Estojo 2 em 1'],
      [/sem\s*fio/i, 'Sem Fio'],
    ];

    for (const [regex, out] of patterns) {
      const match = t.match(regex);
      if (match) {
        const val = typeof out === 'function' ? out(match) : out;
        pushQual(val);
      }
      if (quals.length >= 4) break;
    }
    return quals;
  }

  function buildBenefitTitleAndQualities(item) {
    const raw = String(item?.title || '')
      .replace(/[\[\]【】★☆🔥⚡]/g, ' ')
      .replace(/\s*[|/•]+\s*/g, ' ')
      .replace(/\s*,\s*/g, ', ')
      .replace(/\s+/g, ' ')
      .trim();

    const quals = extractBuyerQualities(raw);

    // Base limpa removendo prefixos genéricos redundantes de marketplace
    let base = raw
      .replace(/^(?:celular\s+smartphone|smartphone\s+celular|celular|smartphone)\s+/i, '')
      .replace(/^fone\s+de\s+ouvido\s+(?:sem\s+fio\s+)?(?:bluetooth\s*(?:5\.\d)?\s*)?/i, 'Fone ')
      .replace(/^carregador\s+port[áa]til\s+power\s+bank\s+/i, 'Power Bank ')
      .replace(/^power\s+bank\s+[\d.]+\s*mah\s+carregador\s+port[áa]til\s+/i, 'Power Bank ')
      .replace(/^prote[íi]na\s+/i, '')
      .replace(/^mineral\/vitamina\s+/i, '')
      .replace(/\s+(?:fast\s+plug|nixzen|woosh|dr\s+hank|boyu\s+cell|lonas\s+online)\b.*$/i, '')
      .replace(/\s*[-–—]\s*(?:azul|preto|branco|cinza|cor\s+\w+)\s*$/i, '')
      .trim();

    // Extrai o núcleo curto do produto (até 34 chars em fronteira natural)
    let core = base
      .split(/[,–—]|\s+-\s+|(?:\s+(?:com\s+ia|com\s+gelo|com\s+tela|com\s+fun[çc][ãa]o|graves\s+poderosos|para\s+todas|compat[íi]vel\s+com|dual\s+sim|dual\s+chip|4g\s+tela|modo\s+sem\s+fio))/i)[0]
      .replace(/\s+-\s*$/, '')
      .trim();

    if (core.length < 10) {
      core = base;
    }
    if (core.length > 34) {
      core = core.slice(0, 34).replace(/\s+\S*$/, '').replace(/[,;:\-—/|]+$/, '').trim() || core.slice(0, 34).trim();
    }
    const tailStopwords = new Set(['para', 'com', 'de', 'da', 'do', 'dos', 'das', 'e', 'em', 'no', 'na', 'por', 'a', 'o']);
    const coreTokens = core.split(/\s+/);
    while (coreTokens.length > 2 && tailStopwords.has(normalizeText(coreTokens[coreTokens.length - 1]))) {
      coreTokens.pop();
    }
    core = coreTokens.join(' ').replace(/[,;:\-—/|]+$/, '').trim();

    // Escolhe 1 qualidade de impacto que ainda não esteja repetida no núcleo para deixar o título chamativo
    const coreWords = new Set(normalizeText(core).split(/[^a-z0-9]+/).filter((w) => w.length >= 3));
    const isRedundantInCore = (label) => {
      const nq = normalizeText(label);
      if (normalizeText(core).includes(nq)) return true;
      const lw = nq.split(/[^a-z0-9]+/).filter((w) => w.length >= 3 && w !== 'com' && w !== 'sem');
      return lw.length > 0 && lw.every((w) => coreWords.has(w));
    };

    const headlineQuals = [];
    const subQuals = [];
    for (const q of quals) {
      if (headlineQuals.length < 1 && !isRedundantInCore(q)) {
        headlineQuals.push(q);
      } else if (!isRedundantInCore(q)) {
        subQuals.push(q);
      }
    }

    const title = headlineQuals.length > 0 ? `${core} • ${headlineQuals[0]}` : formatDisplayTitle(core || raw, 50);
    const highlights = subQuals.slice(0, 3);
    if (highlights.length === 0 && item?.freeShipping) {
      highlights.push('Frete Grátis');
    } else if (highlights.length < 3 && item?.rating >= 4.7 && item?.reviewsNumber >= 500) {
      highlights.push(`${Number(item.rating).toFixed(1)}★ bem avaliado`);
    }

    return {
      title: formatDisplayTitle(title, 54),
      qualities: highlights.join(' • '),
    };
  }

  function formatDisplayTitle(rawTitle, maxLen = 54) {
    const clean = String(rawTitle || '')
      .replace(/[\[\]【】★☆🔥⚡]/g, ' ')
      .replace(/\s*[|/]+\s*/g, ' — ')
      .replace(/\s*,\s*/g, ', ')
      .replace(/\s+/g, ' ')
      .trim();
    if (clean.length <= maxLen) return clean;
    const cut = clean.slice(0, maxLen).replace(/\s+\S*$/, '').replace(/[,;:\-—/|•]+$/, '').trim();
    return `${cut || clean.slice(0, maxLen).trim()}…`;
  }

  // Utilitários
  function normalizeText(str) {
    return String(str || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim();
  }

  const CATEGORY_KEYWORDS = {
    'celulares-e-telefones': ['celular', 'celulares', 'smartphone', 'smartphones', 'telefone', 'telefones', 'iphone', 'galaxy', 'moto', 'mobile'],
    'eletronicos-audio-e-video': ['eletronico', 'eletronicos', 'audio', 'video', 'fone', 'fones', 'som', 'caixa', 'tv', 'projetor', 'headset'],
    informatica: ['informatica', 'computador', 'notebook', 'pc', 'gamer', 'games', 'mouse', 'teclado', 'monitor', 'impressora', 'rede'],
    'acessorios-para-veiculos': ['veiculo', 'veiculos', 'carro', 'carros', 'moto', 'motos', 'automotivo', 'pneu', 'bateria', 'compressor'],
    eletrodomesticos: ['eletrodomestico', 'eletrodomesticos', 'cozinha', 'casa', 'airfryer', 'fryer', 'ventilador', 'liquidificador', 'cafeteira'],
    'esportes-e-fitness': ['esporte', 'esportes', 'fitness', 'suplemento', 'suplementos', 'creatina', 'whey', 'treino', 'academia', 'saude'],
  };

  function slugifyCategory(str) {
    return normalizeText(str)
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '');
  }

  function resolveCategoryFromParam(rawParam) {
    const cleaned = slugifyCategory(rawParam);
    if (!cleaned || cleaned === 'all' || cleaned === 'todas' || cleaned === 'todos') {
      return null;
    }

    // 1. Match exato por slug
    if (CATEGORY_MAP.has(cleaned)) {
      return cleaned;
    }

    // 2. Match por nome normalizado, shortLabel ou inclusão direta
    const normRaw = normalizeText(rawParam);
    for (const cat of CATEGORIES) {
      const normName = normalizeText(cat.name);
      const normShort = normalizeText(cat.shortLabel);
      if (
        slugifyCategory(cat.name) === cleaned ||
        slugifyCategory(cat.shortLabel) === cleaned ||
        normName.includes(normRaw) ||
        normRaw.includes(normShort)
      ) {
        return cat.slug;
      }
    }

    // 3. Categoria mais similar por palavras-chave e sobreposição de termos
    const tokens = cleaned.split('-').filter((t) => t.length >= 2);
    let bestSlug = null;
    let bestScore = 0;

    for (const cat of CATEGORIES) {
      const catWords = new Set([
        ...slugifyCategory(cat.slug).split('-'),
        ...slugifyCategory(cat.name).split('-'),
        ...(CATEGORY_KEYWORDS[cat.slug] || []),
      ]);
      let score = 0;
      for (const tok of tokens) {
        if (catWords.has(tok)) {
          score += 3;
        } else {
          for (const cw of catWords) {
            if (cw.length >= 4 && (cw.includes(tok) || tok.includes(cw))) {
              score += 1;
              break;
            }
          }
        }
      }
      if (score > bestScore) {
        bestScore = score;
        bestSlug = cat.slug;
      }
    }

    return bestScore > 0 ? bestSlug : null;
  }

  function resolvePriceRangeFromParam(rawParam) {
    const cleaned = normalizeText(rawParam).replace(/\s+/g, '');
    if (!cleaned || cleaned === 'all' || cleaned === 'todos') return null;
    if (PRICE_RANGES[cleaned]) return cleaned;
    if (cleaned === 'ate-100' || cleaned === 'ate100') return '0-100';
    if (cleaned === 'acima-800' || cleaned === 'acima800' || cleaned === '800') return '800+';
    return null;
  }

  function syncCategoryUrlParam(categorySlug, priceRange = state.priceRange) {
    try {
      const url = new URL(window.location.href);
      if (categorySlug && categorySlug !== 'all') {
        url.searchParams.set('categoria', categorySlug);
      } else {
        url.searchParams.delete('categoria');
      }
      if (priceRange && priceRange !== 'all' && PRICE_RANGES[priceRange]) {
        url.searchParams.set('faixa', priceRange);
      } else {
        url.searchParams.delete('faixa');
      }
      window.history.replaceState({}, '', url.pathname + url.search + url.hash);
    } catch (_) {
      // Ignora em contextos onde history.replaceState não é permitido (ex.: file://)
    }
  }

  function applyCategoryFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const rawCat = params.get('categoria') || params.get('category') || params.get('cat');
    const rawPrice = params.get('faixa') || params.get('preco') || params.get('price');
    let applied = false;

    if (rawCat) {
      const matchedSlug = resolveCategoryFromParam(rawCat);
      if (matchedSlug) {
        state.category = matchedSlug;
        state.page = 1;
        state.showAll = false;
        setActiveNav('categorias');
        applied = true;
      }
    }

    if (rawPrice) {
      const matchedRange = resolvePriceRangeFromParam(rawPrice);
      if (matchedRange) {
        state.priceRange = matchedRange;
        state.page = 1;
        state.showAll = false;
        applied = true;
      }
    }

    return applied;
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatBRL(value) {
    return new Intl.NumberFormat('pt-BR', {
      style: 'currency',
      currency: 'BRL',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  }

  function formatReviews(count) {
    if (!count || count <= 0) return '';
    if (count >= 1000) {
      const k = (count / 1000).toFixed(count >= 100000 ? 0 : 1).replace('.', ',');
      return `(${k}k)`;
    }
    return `(${count})`;
  }

  function deriveCategoriesFromProducts(products) {
    const seen = new Map();
    products.forEach((item) => {
      if (!seen.has(item.categorySlug)) {
        seen.set(item.categorySlug, {
          slug: item.categorySlug,
          name: item.category,
          shortLabel: String(item.category || '').toUpperCase(),
          badgeTheme: item.featured ? 'blue' : 'slate',
          featured: Boolean(item.featured),
        });
      }
    });
    return Array.from(seen.values());
  }

  // Filtragem e ordenação
  function getFilteredProducts() {
    const query = normalizeText(state.search);
    const terms = query ? query.split(/\s+/).filter(Boolean) : [];
    const range = PRICE_RANGES[state.priceRange] || PRICE_RANGES.all;

    let list = PRODUCTS.filter((item) => {
      if (state.category !== 'all' && item.categorySlug !== state.category) {
        return false;
      }
      if (state.priceRange !== 'all') {
        const price = Number(item.price || 0);
        if (price < range.min || price > range.max) {
          return false;
        }
      }
      if (terms.length > 0) {
        const haystack = normalizeText(`${item.title} ${item.category} ${item.productId}`);
        return terms.every((term) => haystack.includes(term));
      }
      return true;
    });

    list = [...list];

    if (state.sort === 'price-asc') {
      list.sort((a, b) => a.price - b.price || a.positionInCat - b.positionInCat);
    } else if (state.sort === 'discount-desc') {
      list.sort(
        (a, b) =>
          b.discountPercent - a.discountPercent ||
          (b.featured ? 1 : 0) - (a.featured ? 1 : 0) ||
          a.positionInCat - b.positionInCat
      );
    } else {
      // Mais Populares: mantém Celulares e Telefones em destaque no topo,
      // seguido pela ordem de ranking dos Mais Vendidos de cada categoria
      list.sort((a, b) => {
        if (state.category === 'all') {
          if (a.featured !== b.featured) return a.featured ? -1 : 1;
          if (a.categoryOrder !== b.categoryOrder) return a.categoryOrder - b.categoryOrder;
        }
        return a.positionInCat - b.positionInCat;
      });
    }

    return list;
  }

  // Renderização dos filtros de categoria
  function renderCategoryPills() {
    const counts = new Map();
    PRODUCTS.forEach((p) => {
      counts.set(p.categorySlug, (counts.get(p.categorySlug) || 0) + 1);
    });

    const allButton = `
      <button
        type="button"
        role="tab"
        aria-selected="${state.category === 'all'}"
        class="cat-pill ${state.category === 'all' ? 'is-active' : ''}"
        data-category="all"
      >
        <span class="cat-pill-icon" aria-hidden="true">${CATEGORY_ICONS.all}</span>
        <span>Todas</span>
        <span class="cat-pill-count">(${PRODUCTS.length})</span>
      </button>
    `;

    const categoryButtons = CATEGORIES.map((cat) => {
      const isActive = state.category === cat.slug;
      const count = counts.get(cat.slug) || 0;
      const icon = CATEGORY_ICONS[cat.slug] || '';
      const featuredTag = cat.featured ? `<span class="cat-pill-badge">Destaque</span>` : '';
      return `
        <button
          type="button"
          role="tab"
          aria-selected="${isActive}"
          class="cat-pill ${cat.featured ? 'is-featured' : ''} ${isActive ? 'is-active' : ''}"
          data-category="${escapeHtml(cat.slug)}"
        >
          <span class="cat-pill-icon" aria-hidden="true">${icon}</span>
          <span>${escapeHtml(cat.name)}</span>
          ${featuredTag}
          <span class="cat-pill-count">(${count})</span>
        </button>
      `;
    }).join('');

    els.categoryPills.innerHTML = allButton + categoryButtons;
  }

  // Renderização das categorias no rodapé
  function renderFooterCategories() {
    els.footerCategories.innerHTML = CATEGORIES.map(
      (cat) => `
        <li>
          <button type="button" data-footer-category="${escapeHtml(cat.slug)}">
            ${cat.featured ? '★ ' : ''}${escapeHtml(cat.name)}
          </button>
        </li>
      `
    ).join('');
  }

  function getProductGalleryImages(item) {
    const list = [];
    const seen = new Set();
    const pushImg = (url) => {
      const clean = String(url || '').trim();
      if (!clean || !/^https:\/\/http2\.mlstatic\.com\//.test(clean)) return;
      const mlIdMatch = clean.match(/\d+-ML[A-Z]\d+_\d+/i);
      const dedupKey = mlIdMatch ? mlIdMatch[0].toLowerCase() : clean;
      if (seen.has(dedupKey)) return;
      seen.add(dedupKey);
      list.push(clean);
    };
    if (Array.isArray(item?.images)) {
      item.images.forEach(pushImg);
    }
    pushImg(item?.image);
    return list;
  }

  // Renderização de um card de produto
  function buildProductCard(item) {
    const catMeta = CATEGORY_MAP.get(item.categorySlug) || {
      shortLabel: item.category.toUpperCase(),
      badgeTheme: 'slate',
    };

    const hasOriginalPrice =
      typeof item.originalPrice === 'number' && item.originalPrice > item.price;

    const ratingHtml =
      item.rating != null
        ? `<div class="card-rating" title="Avaliação ${item.rating} de 5">
             <span>${Number(item.rating).toFixed(1)}</span>
             <span class="star" aria-hidden="true">★</span>
             <span class="reviews">${escapeHtml(formatReviews(item.reviewsNumber))}</span>
           </div>`
        : '';

    let badgeHtml = '';
    if (item.discountPercent > 0) {
      const isHotDeal = item.discountPercent >= 45 || item.positionInCat <= 2;
      const suffix = item.freeShipping ? ' • Frete Grátis' : '';
      const toneClass = isHotDeal ? 'discount-badge--warm' : 'discount-badge--green';
      badgeHtml = `<span class="discount-badge ${toneClass}">${item.discountPercent}% OFF${suffix}</span>`;
    } else {
      const label = item.freeShipping ? 'Frete Grátis' : 'Mais Vendido';
      badgeHtml = `<span class="discount-badge discount-badge--gold">${label}</span>`;
    }

    const pricingHtml = hasOriginalPrice
      ? `<span>De</span> <span class="price-original">${formatBRL(item.originalPrice)}</span> <span>por</span> <strong class="price-current">${formatBRL(item.price)}</strong>`
      : `<span>Por</span> <strong class="price-current">${formatBRL(item.price)}</strong>`;

    const benefitCopy = buildBenefitTitleAndQualities(item);
    const displayTitle = benefitCopy.title;
    const qualitiesHtml = benefitCopy.qualities
      ? `<p class="card-qualities">${escapeHtml(benefitCopy.qualities)}</p>`
      : '';
    const matchedGuide = GUIDE_BY_PRODUCT_ID.get(String(item.productId));
    const guideHref = matchedGuide
      ? buildUtmUrl(matchedGuide.url, {
          source: SOCIAL_UTM_PRESETS.home_blog_card.source,
          medium: SOCIAL_UTM_PRESETS.home_blog_card.medium,
          campaign: matchedGuide.slug,
        })
      : '';
    const guideLinkHtml = matchedGuide
      ? `<a
           href="${escapeHtml(guideHref)}"
           class="card-guide-link"
           data-guide-link="1"
           data-bridge-type="product_guide"
           data-product-id="${escapeHtml(item.productId)}"
           data-category="${escapeHtml(item.categorySlug)}"
         >Ver análise no Blog →</a>`
      : '';

    const galleryImages = getProductGalleryImages(item);
    const hasGallery = galleryImages.length > 1;
    const galleryControlsHtml = hasGallery
      ? `
          <button type="button" class="card-img-nav card-img-prev" data-img-step="-1" aria-label="Foto anterior de ${escapeHtml(displayTitle)}">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"></polyline></svg>
          </button>
          <button type="button" class="card-img-nav card-img-next" data-img-step="1" aria-label="Próxima foto de ${escapeHtml(displayTitle)}">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"></polyline></svg>
          </button>
          <span class="card-img-counter" aria-hidden="true">1/${galleryImages.length}</span>
          <div class="card-img-dots" role="tablist" aria-label="Fotos do produto">
            ${galleryImages
              .map(
                (_, idx) => `
              <button
                type="button"
                class="card-img-dot ${idx === 0 ? 'is-active' : ''}"
                role="tab"
                aria-selected="${idx === 0 ? 'true' : 'false'}"
                aria-label="Ver foto ${idx + 1} de ${galleryImages.length}"
                data-img-dot="${idx}"
              ></button>`
              )
              .join('')}
          </div>
        `
      : '';

    return `
      <article class="product-card ${item.featured ? 'is-featured-cat' : ''}" data-product-id="${escapeHtml(item.productId)}">
        <div class="card-top">
          <span class="card-category-pill pill-${escapeHtml(catMeta.badgeTheme)}">
            ${item.featured ? '★ ' : ''}${escapeHtml(catMeta.shortLabel)}
          </span>
          ${ratingHtml}
        </div>

        <div class="card-media ${hasGallery ? 'card-media--gallery' : ''}" data-img-index="0">
          <a
            href="${escapeHtml(item.affiliateUrl)}"
            target="_blank"
            rel="noopener noreferrer sponsored"
            class="card-image-link"
            data-affiliate-link="1"
            title="${escapeHtml(item.title)}"
            aria-label="Ver oferta de ${escapeHtml(item.title)} no Mercado Livre"
          >
            <img
              src="${escapeHtml(galleryImages[0] || item.image)}"
              alt=""
              loading="lazy"
              decoding="async"
              class="card-main-img"
            />
          </a>
          <span class="rank-chip">#${item.rank} Mais Vendido</span>
          ${galleryControlsHtml}
        </div>

        <h3 class="card-title" title="${escapeHtml(item.title)}">
          <a
            href="${escapeHtml(item.affiliateUrl)}"
            target="_blank"
            rel="noopener noreferrer sponsored"
            data-affiliate-link="1"
            aria-label="${escapeHtml(item.title)}"
          >
            ${escapeHtml(displayTitle)}
          </a>
        </h3>
        ${qualitiesHtml}

        <div class="card-pricing">${pricingHtml}</div>

        <div class="card-badges">${badgeHtml}</div>

        <a
          href="${escapeHtml(item.affiliateUrl)}"
          target="_blank"
          rel="noopener noreferrer sponsored"
          class="btn-offer"
          data-affiliate-link="1"
        >
          VER OFERTA
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <line x1="7" y1="17" x2="17" y2="7"></line>
            <polyline points="7 7 17 7 17 17"></polyline>
          </svg>
        </a>
        ${guideLinkHtml}
      </article>
    `;
  }

  // Renderização da paginação
  function renderPagination(totalItems) {
    if (totalItems === 0 || totalItems <= ITEMS_PER_PAGE) {
      els.paginationBar.innerHTML = '';
      return;
    }

    if (state.showAll) {
      els.paginationBar.innerHTML = `
        <span class="page-info">Exibindo todas as ${totalItems} ofertas</span>
        <button type="button" class="page-btn page-toggle-all" data-page-action="paginate">
          Voltar para visualização por páginas
        </button>
      `;
      return;
    }

    const totalPages = Math.ceil(totalItems / ITEMS_PER_PAGE);
    const pagesHtml = [];

    for (let p = 1; p <= totalPages; p++) {
      pagesHtml.push(`
        <button
          type="button"
          class="page-btn ${p === state.page ? 'is-active' : ''}"
          data-page="${p}"
          aria-label="Ir para página ${p}"
          ${p === state.page ? 'aria-current="page"' : ''}
        >
          ${p}
        </button>
      `);
    }

    els.paginationBar.innerHTML = `
      <button
        type="button"
        class="page-btn"
        data-page="${state.page - 1}"
        ${state.page <= 1 ? 'disabled' : ''}
      >
        ← Anterior
      </button>
      ${pagesHtml.join('')}
      <span class="page-info">Página ${state.page} de ${totalPages}</span>
      <button
        type="button"
        class="page-btn"
        data-page="${state.page + 1}"
        ${state.page >= totalPages ? 'disabled' : ''}
      >
        Próxima →
      </button>
      <button type="button" class="page-btn page-toggle-all" data-page-action="show-all">
        Ver todas (${totalItems})
      </button>
    `;
  }

  // Atualiza cabeçalho de seção e estado visual
  function updateToolbarMeta(totalItems) {
    const offerWord = totalItems === 1 ? 'Oferta encontrada' : 'Ofertas encontradas';
    els.offersCount.textContent = `${totalItems} ${offerWord}`;

    const selectedCat = CATEGORY_MAP.get(state.category);
    if (state.search.trim()) {
      els.catalogTitle.innerHTML = `<span class="title-emoji" aria-hidden="true">🔎</span> Resultados para "${escapeHtml(state.search.trim())}"`;
    } else if (selectedCat) {
      const iconEmoji = selectedCat.featured ? '★' : '🔥';
      els.catalogTitle.innerHTML = `<span class="title-emoji" aria-hidden="true">${iconEmoji}</span> ${escapeHtml(selectedCat.name)}`;
    } else if (state.sort === 'discount-desc') {
      els.catalogTitle.innerHTML = `<span class="title-emoji" aria-hidden="true">⚡</span> Ofertas do Dia — Maiores Descontos`;
    } else {
      els.catalogTitle.innerHTML = `<span class="title-emoji" aria-hidden="true">🔥</span> Achados Mais Vendidos da Semana`;
    }

    if (selectedCat || state.search.trim() || state.priceRange !== 'all') {
      const parts = [];
      if (selectedCat) parts.push(`Categoria: ${selectedCat.name}`);
      if (state.priceRange !== 'all') parts.push(`Faixa: ${(PRICE_RANGES[state.priceRange] || PRICE_RANGES.all).label}`);
      if (state.search.trim()) parts.push(`Busca: "${state.search.trim()}"`);
      els.catalogActiveNote.textContent = parts.join(' • ');
      els.catalogActiveNote.hidden = false;
    } else {
      els.catalogActiveNote.hidden = true;
    }

    // Atualiza estado visual dos atalhos de faixa de preço
    if (els.priceFilterBar) {
      els.priceFilterBar.querySelectorAll('[data-price-range]').forEach((btn) => {
        const active = btn.dataset.priceRange === state.priceRange;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }

    // Ponte Home <-> Blog quando há categoria ativa com hub/comparativo
    if (els.categoryBlogBridge) {
      const bridge = selectedCat ? CATEGORY_BLOG_BRIDGE[selectedCat.slug] : null;
      if (bridge) {
        const hubHref = buildUtmUrl(bridge.hub, {
          source: SOCIAL_UTM_PRESETS.home_blog_bridge.source,
          medium: SOCIAL_UTM_PRESETS.home_blog_bridge.medium,
          campaign: selectedCat.slug,
        });
        const links = [
          `<a class="bridge-link" href="${escapeHtml(hubHref)}" data-bridge-type="category_hub" data-category="${escapeHtml(selectedCat.slug)}">${escapeHtml(bridge.hubLabel)} →</a>`,
        ];
        if (bridge.comp) {
          const compHref = buildUtmUrl(bridge.comp, {
            source: SOCIAL_UTM_PRESETS.home_blog_bridge.source,
            medium: SOCIAL_UTM_PRESETS.home_blog_bridge.medium,
            campaign: selectedCat.slug,
          });
          links.push(
            `<a class="bridge-link" href="${escapeHtml(compHref)}" data-bridge-type="category_comparative" data-category="${escapeHtml(selectedCat.slug)}">${escapeHtml(bridge.compLabel)} →</a>`
          );
        }
        els.categoryBlogBridge.innerHTML = `
          <p class="category-blog-bridge-text"><strong>Compare antes de fechar:</strong></p>
          <div class="category-blog-bridge-links">${links.join('')}</div>
        `;
        els.categoryBlogBridge.hidden = false;
        els.categoryBlogBridge.style.display = '';
      } else {
        els.categoryBlogBridge.hidden = true;
        els.categoryBlogBridge.style.display = 'none';
      }
    }

    // Mostra o destaque rápido de Celulares quando está vendo todas as categorias sem busca/faixa
    els.featuredCallout.hidden =
      state.category !== 'all' || state.search.trim().length > 0 || state.priceRange !== 'all';
  }

  function scheduleNoResultEvent(term) {
    if (noResultTimer) clearTimeout(noResultTimer);
    const cleaned = term.trim();
    if (cleaned.length < 2) return;
    const key = `${cleaned.toLowerCase()}|${state.category}|${state.priceRange}`;
    if (key === lastNoResultKey) return;
    noResultTimer = setTimeout(() => {
      lastNoResultKey = key;
      trackGaEvent('search_no_results', {
        search_term: cleaned.slice(0, 80),
        category: state.category,
        price_range: state.priceRange,
        page_type: 'vitrine',
      });
    }, 650);
  }

  // Render principal
  function render() {
    const filtered = getFilteredProducts();
    const totalItems = filtered.length;
    const totalPages = Math.max(1, Math.ceil(totalItems / ITEMS_PER_PAGE));

    if (state.page > totalPages) {
      state.page = 1;
    }

    renderCategoryPills();
    updateToolbarMeta(totalItems);

    if (totalItems === 0) {
      els.productsGrid.innerHTML = '';
      els.emptyState.hidden = false;
      els.emptyState.style.display = '';
      els.emptyStateText.textContent = state.search.trim()
        ? `Não encontramos ofertas para "${state.search.trim()}". Tente outro termo ou limpe os filtros.`
        : 'Nenhuma oferta disponível para o filtro de categoria e faixa de preço selecionado.';
      els.resetFiltersBtn.textContent = `Ver todas as ${PRODUCTS.length} ofertas`;
      els.paginationBar.innerHTML = '';
      if (state.search.trim()) {
        scheduleNoResultEvent(state.search);
      }
      return;
    }

    if (noResultTimer) clearTimeout(noResultTimer);
    els.emptyState.hidden = true;
    els.emptyState.style.display = 'none';

    const visibleItems = state.showAll
      ? filtered
      : filtered.slice((state.page - 1) * ITEMS_PER_PAGE, state.page * ITEMS_PER_PAGE);

    els.productsGrid.innerHTML = visibleItems.map(buildProductCard).join('');
    renderPagination(totalItems);
  }

  function showLoadError(message) {
    els.productsGrid.setAttribute('aria-busy', 'false');
    els.productsGrid.innerHTML = '';
    els.featuredCallout.hidden = true;
    els.offersCount.textContent = '0 Ofertas encontradas';
    els.emptyState.hidden = false;
    els.emptyState.style.display = '';
    els.emptyStateText.textContent = message;
    els.resetFiltersBtn.textContent = 'Tentar novamente';
    els.resetFiltersBtn.onclick = () => {
      els.resetFiltersBtn.onclick = null;
      loadCatalog();
    };
  }

  function scrollToSection(id) {
    const target = document.getElementById(id);
    if (!target) return;
    const y = target.getBoundingClientRect().top + window.scrollY - 78;
    window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  }

  function setActiveNav(navKey) {
    document.querySelectorAll('.nav-link').forEach((link) => {
      link.classList.toggle('is-active', link.dataset.nav === navKey);
    });
  }

  function closeMobileMenu() {
    els.mobileNavDrawer.hidden = true;
    els.mobileMenuBtn.setAttribute('aria-expanded', 'false');
  }

  function resetAllFilters() {
    state.category = 'all';
    state.priceRange = 'all';
    state.sort = 'popular';
    state.search = '';
    state.page = 1;
    state.showAll = false;
    lastNoResultKey = '';
    els.searchInput.value = '';
    els.searchClearBtn.hidden = true;
    els.sortSelect.value = 'popular';
    setActiveNav('inicio');
    syncCategoryUrlParam('all');
    render();
  }

  function setCardGalleryImage(mediaEl, nextIndex) {
    if (!mediaEl) return;
    const card = mediaEl.closest('.product-card');
    if (!card) return;
    const pid = card.dataset.productId || '';
    const item = PRODUCTS.find((p) => String(p.productId) === pid);
    if (!item) return;
    const imgs = getProductGalleryImages(item);
    if (imgs.length <= 1) return;

    const total = imgs.length;
    const targetIdx = ((nextIndex % total) + total) % total;
    mediaEl.dataset.imgIndex = String(targetIdx);

    const imgEl = mediaEl.querySelector('.card-main-img');
    if (imgEl && imgEl.src !== imgs[targetIdx]) {
      imgEl.classList.add('is-fading');
      imgEl.src = imgs[targetIdx];
      window.setTimeout(() => imgEl.classList.remove('is-fading'), 130);
    }

    const counterEl = mediaEl.querySelector('.card-img-counter');
    if (counterEl) {
      counterEl.textContent = `${targetIdx + 1}/${total}`;
    }

    mediaEl.querySelectorAll('.card-img-dot').forEach((dot, idx) => {
      const active = idx === targetIdx;
      dot.classList.toggle('is-active', active);
      dot.setAttribute('aria-selected', active ? 'true' : 'false');
    });

    const preload = new Image();
    preload.src = imgs[(targetIdx + 1) % total];
  }

  // Rastreamento limpo e sem duplicação de eventos GA4 (G-5V9TD7VLM9)
  if (!window.__charmeproVitrineGaBound) {
    window.__charmeproVitrineGaBound = true;

    let cardSwipeStartX = 0;
    let cardSwipeMedia = null;
    els.productsGrid.addEventListener('touchstart', (event) => {
      const media = event.target.closest('.card-media--gallery');
      if (!media || !event.touches || !event.touches[0]) return;
      cardSwipeMedia = media;
      cardSwipeStartX = event.touches[0].clientX;
    }, { passive: true });

    els.productsGrid.addEventListener('touchend', (event) => {
      if (!cardSwipeMedia || !event.changedTouches || !event.changedTouches[0]) return;
      const dx = event.changedTouches[0].clientX - cardSwipeStartX;
      const curIdx = Number(cardSwipeMedia.dataset.imgIndex || 0);
      if (dx < -35) {
        setCardGalleryImage(cardSwipeMedia, curIdx + 1);
      } else if (dx > 35) {
        setCardGalleryImage(cardSwipeMedia, curIdx - 1);
      }
      cardSwipeMedia = null;
    }, { passive: true });

    els.productsGrid.addEventListener('click', (event) => {
      const stepBtn = event.target.closest('[data-img-step]');
      if (stepBtn) {
        event.preventDefault();
        event.stopPropagation();
        const media = stepBtn.closest('.card-media--gallery');
        if (media) {
          const curIdx = Number(media.dataset.imgIndex || 0);
          setCardGalleryImage(media, curIdx + Number(stepBtn.dataset.imgStep || 1));
        }
        return;
      }

      const dotBtn = event.target.closest('[data-img-dot]');
      if (dotBtn) {
        event.preventDefault();
        event.stopPropagation();
        const media = dotBtn.closest('.card-media--gallery');
        if (media) {
          setCardGalleryImage(media, Number(dotBtn.dataset.imgDot || 0));
        }
        return;
      }

      const guideLink = event.target.closest('a[data-guide-link="1"]');
      if (guideLink) {
        trackGaEvent('home_blog_bridge_click', {
          bridge_type: guideLink.dataset.bridgeType || 'product_guide',
          product_id: guideLink.dataset.productId || '',
          category: guideLink.dataset.category || '',
          link_url: guideLink.href || '',
          page_type: 'vitrine',
        });
        return;
      }

      const affLink = event.target.closest('a[data-affiliate-link="1"]');
      if (!affLink) return;
      const card = affLink.closest('.product-card');
      if (!card) return;
      const pid = card.dataset.productId || '';
      const item = PRODUCTS.find((p) => String(p.productId) === pid);
      if (!item) return;

      const placement = affLink.classList.contains('btn-offer')
        ? 'vitrine_cta'
        : affLink.classList.contains('card-image-link')
        ? 'vitrine_image'
        : 'vitrine_title';

      trackGaEvent('affiliate_click', {
        product_id: item.productId,
        product_name: item.title.slice(0, 100),
        category: item.categorySlug,
        price: Number(item.price || 0),
        discount_percent: Number(item.discountPercent || 0),
        placement,
        link_url: item.affiliateUrl,
        page_type: 'vitrine',
      });
    });

    if (els.categoryBlogBridge) {
      els.categoryBlogBridge.addEventListener('click', (event) => {
        const link = event.target.closest('a[data-bridge-type]');
        if (!link) return;
        trackGaEvent('home_blog_bridge_click', {
          bridge_type: link.dataset.bridgeType || 'category_hub',
          category: link.dataset.category || '',
          link_url: link.href || '',
          page_type: 'vitrine',
        });
      });
    }

    if (els.dailyListStrip) {
      els.dailyListStrip.addEventListener('click', (event) => {
        const link = event.target.closest('a[data-daily-cta]');
        if (!link) return;
        const ctaType = link.dataset.dailyCta || 'blog_lista_diaria';
        trackGaEvent('daily_list_cta_click', {
          placement: 'home_capture_strip',
          destination: ctaType,
          link_url: link.href || '',
          page_type: 'vitrine',
        });
        if (ctaType === 'maiores_descontos') {
          event.preventDefault();
          state.category = 'all';
          state.priceRange = 'all';
          state.sort = 'discount-desc';
          state.page = 1;
          state.showAll = false;
          els.sortSelect.value = 'discount-desc';
          setActiveNav('ofertas-dia');
          syncCategoryUrlParam('all');
          render();
          scrollToSection('ofertas');
        }
      });
    }
  }

  // Se houver link configurado do Canal WhatsApp, ativa botão direto com UTM padronizada (preservando ícone SVG)
  if (WHATSAPP_CHANNEL_URL && els.dailyListPrimaryCta) {
    els.dailyListPrimaryCta.href = buildUtmUrl(WHATSAPP_CHANNEL_URL, SOCIAL_UTM_PRESETS.home_daily_whatsapp);
    els.dailyListPrimaryCta.target = '_blank';
    els.dailyListPrimaryCta.rel = 'noopener noreferrer';
    const labelEl = els.dailyListPrimaryCta.querySelector('.wa-btn-label');
    if (labelEl) {
      labelEl.textContent = 'Entrar no Canal do WhatsApp →';
    } else {
      els.dailyListPrimaryCta.textContent = 'Entrar no Canal do WhatsApp →';
    }
    els.dailyListPrimaryCta.dataset.dailyCta = 'whatsapp_channel';
  }

  // Eventos
  els.searchInput.addEventListener('input', (event) => {
    state.search = event.target.value;
    state.page = 1;
    els.searchClearBtn.hidden = state.search.length === 0;
    render();
  });

  els.searchClearBtn.addEventListener('click', () => {
    state.search = '';
    state.page = 1;
    els.searchInput.value = '';
    els.searchClearBtn.hidden = true;
    els.searchInput.focus();
    render();
  });

  els.sortSelect.addEventListener('change', (event) => {
    state.sort = event.target.value;
    state.page = 1;
    render();
  });

  els.categoryPills.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-category]');
    if (!btn) return;
    state.category = btn.dataset.category;
    state.page = 1;
    state.showAll = false;
    setActiveNav('categorias');
    syncCategoryUrlParam(state.category);
    trackGaEvent('category_filter_click', {
      category: state.category,
      source: 'category_bar',
      page_type: 'vitrine',
    });
    render();
  });

  if (els.priceFilterBar) {
    els.priceFilterBar.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-price-range]');
      if (!btn) return;
      state.priceRange = btn.dataset.priceRange || 'all';
      state.page = 1;
      state.showAll = false;
      syncCategoryUrlParam(state.category, state.priceRange);
      trackGaEvent('price_filter_click', {
        price_range: state.priceRange,
        category: state.category,
        page_type: 'vitrine',
      });
      render();
    });
  }

  els.paginationBar.addEventListener('click', (event) => {
    const actionBtn = event.target.closest('[data-page-action]');
    if (actionBtn) {
      state.showAll = actionBtn.dataset.pageAction === 'show-all';
      state.page = 1;
      render();
      scrollToSection('ofertas');
      return;
    }

    const pageBtn = event.target.closest('[data-page]');
    if (!pageBtn || pageBtn.disabled) return;
    const nextPage = Number(pageBtn.dataset.page);
    if (!Number.isNaN(nextPage) && nextPage >= 1) {
      state.page = nextPage;
      render();
      scrollToSection('ofertas');
    }
  });

  els.calloutFilterBtn.addEventListener('click', () => {
    state.category = 'celulares-e-telefones';
    state.page = 1;
    state.showAll = false;
    setActiveNav('categorias');
    syncCategoryUrlParam(state.category);
    trackGaEvent('category_filter_click', {
      category: state.category,
      source: 'featured_callout',
      page_type: 'vitrine',
    });
    render();
    scrollToSection('ofertas');
  });

  els.heroFeaturedCatBtn.addEventListener('click', () => {
    state.category = 'celulares-e-telefones';
    state.search = '';
    state.page = 1;
    state.showAll = false;
    els.searchInput.value = '';
    els.searchClearBtn.hidden = true;
    setActiveNav('categorias');
    syncCategoryUrlParam(state.category);
    trackGaEvent('category_filter_click', {
      category: state.category,
      source: 'hero_featured_btn',
      page_type: 'vitrine',
    });
    render();
    scrollToSection('ofertas');
  });

  els.heroOffersBtn.addEventListener('click', () => {
    state.category = 'all';
    state.sort = 'discount-desc';
    state.page = 1;
    state.showAll = false;
    els.sortSelect.value = 'discount-desc';
    setActiveNav('ofertas-dia');
    syncCategoryUrlParam('all');
    render();
    scrollToSection('ofertas');
  });

  els.resetFiltersBtn.addEventListener('click', () => {
    if (PRODUCTS.length === 0) return;
    resetAllFilters();
    scrollToSection('ofertas');
  });

  els.logoResetBtn.addEventListener('click', (event) => {
    event.preventDefault();
    resetAllFilters();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  // Links de navegação (desktop e mobile)
  document.querySelectorAll('[data-nav]').forEach((link) => {
    link.addEventListener('click', (event) => {
      event.preventDefault();
      const targetNav = link.dataset.nav;
      closeMobileMenu();

      if (targetNav === 'inicio') {
        resetAllFilters();
        window.scrollTo({ top: 0, behavior: 'smooth' });
      } else if (targetNav === 'mais-vendidos') {
        state.category = 'all';
        state.sort = 'popular';
        state.page = 1;
        els.sortSelect.value = 'popular';
        setActiveNav('mais-vendidos');
        render();
        scrollToSection('ofertas');
      } else if (targetNav === 'categorias') {
        setActiveNav('categorias');
        scrollToSection('categorias');
      } else if (targetNav === 'ofertas-dia') {
        state.category = 'all';
        state.sort = 'discount-desc';
        state.page = 1;
        els.sortSelect.value = 'discount-desc';
        setActiveNav('ofertas-dia');
        render();
        scrollToSection('ofertas');
      }
    });
  });

  // Links de categoria no rodapé
  els.footerCategories.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-footer-category]');
    if (!btn) return;
    state.category = btn.dataset.footerCategory;
    state.search = '';
    state.page = 1;
    state.showAll = false;
    els.searchInput.value = '';
    els.searchClearBtn.hidden = true;
    setActiveNav('categorias');
    syncCategoryUrlParam(state.category);
    trackGaEvent('category_filter_click', {
      category: state.category,
      source: 'footer',
      page_type: 'vitrine',
    });
    render();
    scrollToSection('ofertas');
  });

  // Menu mobile
  els.mobileMenuBtn.addEventListener('click', () => {
    const expanded = els.mobileMenuBtn.getAttribute('aria-expanded') === 'true';
    els.mobileMenuBtn.setAttribute('aria-expanded', String(!expanded));
    els.mobileNavDrawer.hidden = expanded;
  });

  // Botão voltar ao topo
  window.addEventListener(
    'scroll',
    () => {
      els.backToTopBtn.hidden = window.scrollY < 420;
    },
    { passive: true }
  );

  els.backToTopBtn.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  // Carregamento auxiliar da ponte Home <-> Blog (não bloqueia a vitrine em caso de falha)
  async function loadBlogGuidesIndex() {
    try {
      const res = await fetch(`${BLOG_ARTICLES_URL}?t=${Date.now()}`, { cache: 'no-store' });
      if (!res.ok) return;
      const blogData = await res.json();
      const list = Array.isArray(blogData?.articles) ? blogData.articles : [];
      const map = new Map();
      list.forEach((art) => {
        if (art && art.productId && art.slug) {
          map.set(String(art.productId), {
            slug: String(art.slug),
            title: String(art.title || ''),
            url: `/blog/${String(art.slug)}.html`,
          });
        }
      });
      GUIDE_BY_PRODUCT_ID = map;
    } catch (_) {
      // Silencioso: a vitrine segue 100% funcional mesmo sem blog/artigos.json
    }
  }

  // Vitrine flutuante clicável nas laterais (Desktop) + Carrossel interativo (Mobile/Tablet)
  const heroFloatState = {
    pool: [],
    batch: 0,
    timer: null,
    bound: false,
  };

  function getHeroTopPool(products, limit = 12) {
    if (!Array.isArray(products) || products.length === 0) return [];
    const picked = [];
    const usedIds = new Set();

    const carouselScore = (p) => {
      const disc = Number(p.discountPercent || 0);
      const price = Number(p.price || 0);
      const rating = Number(p.rating || 0);
      const desiredBonus = price >= 60 ? 25 : price >= 35 ? 10 : 0;
      const rankBonus = Math.max(0, 12 - Number(p.positionInCat || 10));
      return disc * 1.4 + desiredBonus + rankBonus + (rating >= 4.7 ? 8 : 0);
    };

    // 1 melhor oferta de apelo alto por categoria (6 categorias)
    for (const cat of CATEGORIES) {
      const catItems = products
        .filter((p) => p.categorySlug === cat.slug && !usedIds.has(p.productId))
        .sort((a, b) => carouselScore(b) - carouselScore(a));
      if (catItems[0]) {
        picked.push(catItems[0]);
        usedIds.add(catItems[0].productId);
      }
    }

    // Completa até `limit` com os próximos melhores destaques gerais (para rotação tipo carrossel nos flutuantes)
    const extras = products
      .filter((p) => !usedIds.has(p.productId))
      .sort((a, b) => carouselScore(b) - carouselScore(a));
    for (const p of extras) {
      if (picked.length >= limit) break;
      picked.push(p);
      usedIds.add(p.productId);
    }

    return picked;
  }

  function buildHeroFloatCardHtml(item, slotNumber) {
    const copy = buildBenefitTitleAndQualities(item);
    const badgeHtml =
      item.discountPercent > 0
        ? `<span class="hero-float-badge">-${item.discountPercent}% OFF</span>`
        : `<span class="hero-float-badge">TOP</span>`;
    return `
      <a
        href="${escapeHtml(item.affiliateUrl)}"
        target="_blank"
        rel="noopener noreferrer sponsored"
        class="hero-float-card hero-float-card--${slotNumber}"
        data-affiliate-link="1"
        data-placement="hero_float"
        data-product-id="${escapeHtml(item.productId)}"
        title="${escapeHtml(`${copy.title} — ${formatBRL(item.price)} (Ver no Mercado Livre)`)}"
        aria-label="Ver oferta de ${escapeHtml(item.title)} por ${escapeHtml(formatBRL(item.price))} no Mercado Livre"
      >
        <img src="${escapeHtml(item.image)}" alt="" loading="lazy" decoding="async" />
        ${badgeHtml}
        <span class="hero-float-price">${formatBRL(item.price)}</span>
      </a>
    `;
  }

  function paintHeroFloatBatch() {
    if (!els.heroShowcaseLeft || !els.heroShowcaseRight) return;
    const pool = heroFloatState.pool;
    if (pool.length === 0) return;

    const totalSets = Math.max(1, Math.floor(pool.length / 6));
    const offset = (heroFloatState.batch % totalSets) * 6;
    const six = [];
    for (let i = 0; i < 6; i++) {
      six.push(pool[(offset + i) % pool.length]);
    }

    els.heroShowcaseLeft.innerHTML = [
      buildHeroFloatCardHtml(six[0], 1),
      buildHeroFloatCardHtml(six[1], 2),
      buildHeroFloatCardHtml(six[2], 3),
    ].join('');

    els.heroShowcaseRight.innerHTML = [
      buildHeroFloatCardHtml(six[3], 4),
      buildHeroFloatCardHtml(six[4], 5),
      buildHeroFloatCardHtml(six[5], 6),
    ].join('');
  }

  function stopHeroFloatRotation() {
    if (heroFloatState.timer) {
      window.clearInterval(heroFloatState.timer);
      heroFloatState.timer = null;
    }
  }

  function startHeroFloatRotation() {
    stopHeroFloatRotation();
    const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion || heroFloatState.pool.length < 12) return;
    heroFloatState.timer = window.setInterval(() => {
      if (window.innerWidth <= 1180) return;
      const allCards = document.querySelectorAll('.hero-showcase .hero-float-card');
      allCards.forEach((c) => c.classList.add('is-swapping'));
      window.setTimeout(() => {
        heroFloatState.batch = (heroFloatState.batch + 1) % Math.floor(heroFloatState.pool.length / 6);
        paintHeroFloatBatch();
      }, 280);
    }, 6000);
  }

  function renderHeroFloatingShowcase() {
    if (!els.heroShowcaseLeft || !els.heroShowcaseRight) return;
    heroFloatState.pool = getHeroTopPool(PRODUCTS, 12);
    heroFloatState.batch = 0;
    paintHeroFloatBatch();

    if (!heroFloatState.bound) {
      heroFloatState.bound = true;
      const handleFloatClick = (event) => {
        const affLink = event.target.closest('a[data-affiliate-link="1"]');
        if (!affLink) return;
        const pid = affLink.dataset.productId || '';
        const item = PRODUCTS.find((p) => String(p.productId) === pid);
        if (!item) return;
        trackGaEvent('affiliate_click', {
          product_id: item.productId,
          product_name: item.title.slice(0, 100),
          category: item.categorySlug,
          price: Number(item.price || 0),
          discount_percent: Number(item.discountPercent || 0),
          placement: 'hero_float',
          link_url: item.affiliateUrl,
          page_type: 'vitrine',
        });
      };

      [els.heroShowcaseLeft, els.heroShowcaseRight].forEach((box) => {
        box.addEventListener('click', handleFloatClick);
        box.addEventListener('mouseenter', stopHeroFloatRotation);
        box.addEventListener('mouseleave', startHeroFloatRotation);
        box.addEventListener('focusin', stopHeroFloatRotation);
        box.addEventListener('focusout', startHeroFloatRotation);
      });
    }

    startHeroFloatRotation();
  }

  const heroCarouselState = {
    items: [],
    index: 0,
    timer: null,
    bound: false,
  };

  function getHeroCarouselItems(products) {
    return getHeroTopPool(products, 8);
  }

  function getHeroVisibleCount() {
    if (window.innerWidth <= 540) return 1;
    if (window.innerWidth <= 900) return 2;
    return 3;
  }

  function updateHeroCarouselPosition() {
    if (!els.heroCarouselTrack || !els.heroCarouselViewport) return;
    const total = heroCarouselState.items.length;
    if (total === 0) return;

    const visible = getHeroVisibleCount();
    const maxIndex = Math.max(0, total - visible);
    if (heroCarouselState.index > maxIndex) heroCarouselState.index = 0;
    if (heroCarouselState.index < 0) heroCarouselState.index = maxIndex;

    const firstSlide = els.heroCarouselTrack.querySelector('.hero-slide');
    const gap = 12;
    const stepPx = firstSlide ? firstSlide.getBoundingClientRect().width + gap : 0;
    els.heroCarouselTrack.style.transform = `translate3d(-${Math.round(heroCarouselState.index * stepPx)}px, 0, 0)`;

    if (els.heroCarouselDots) {
      const dots = els.heroCarouselDots.querySelectorAll('.hero-carousel-dot');
      dots.forEach((dot, i) => {
        const active = i === heroCarouselState.index;
        dot.classList.toggle('is-active', active);
        dot.setAttribute('aria-selected', active ? 'true' : 'false');
      });
    }
  }

  function renderHeroCarouselDots() {
    if (!els.heroCarouselDots) return;
    const total = heroCarouselState.items.length;
    const visible = getHeroVisibleCount();
    const stops = Math.max(1, total - visible + 1);
    els.heroCarouselDots.innerHTML = Array.from({ length: stops }, (_, idx) => `
      <button
        type="button"
        class="hero-carousel-dot ${idx === heroCarouselState.index ? 'is-active' : ''}"
        role="tab"
        aria-selected="${idx === heroCarouselState.index ? 'true' : 'false'}"
        aria-label="Ir para destaque ${idx + 1}"
        data-slide-idx="${idx}"
      ></button>
    `).join('');
  }

  function stopHeroCarouselAutoplay() {
    if (heroCarouselState.timer) {
      window.clearInterval(heroCarouselState.timer);
      heroCarouselState.timer = null;
    }
  }

  function startHeroCarouselAutoplay() {
    stopHeroCarouselAutoplay();
    const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion || heroCarouselState.items.length <= getHeroVisibleCount()) return;
    heroCarouselState.timer = window.setInterval(() => {
      const maxIndex = Math.max(0, heroCarouselState.items.length - getHeroVisibleCount());
      heroCarouselState.index = heroCarouselState.index >= maxIndex ? 0 : heroCarouselState.index + 1;
      updateHeroCarouselPosition();
    }, 4500);
  }

  function renderHeroCarousel() {
    if (!els.heroCarousel || !els.heroCarouselTrack) return;
    const items = getHeroCarouselItems(PRODUCTS);
    heroCarouselState.items = items;
    heroCarouselState.index = 0;

    if (items.length === 0) {
      els.heroCarousel.hidden = true;
      return;
    }
    els.heroCarousel.hidden = false;

    els.heroCarouselTrack.innerHTML = items.map((item) => {
      const copy = buildBenefitTitleAndQualities(item);
      const badge = item.discountPercent > 0 ? `-${item.discountPercent}%` : 'TOP';
      const hasOld = typeof item.originalPrice === 'number' && item.originalPrice > item.price;
      const oldHtml = hasOld ? `<span class="hero-slide-old">${formatBRL(item.originalPrice)}</span>` : '';
      const highlightText = copy.qualities || (item.freeShipping ? 'Frete Grátis • Entrega ML' : 'Mais vendido do ML');
      return `
        <a
          href="${escapeHtml(item.affiliateUrl)}"
          target="_blank"
          rel="noopener noreferrer sponsored"
          class="hero-slide"
          data-affiliate-link="1"
          data-placement="hero_carousel"
          data-product-id="${escapeHtml(item.productId)}"
          title="${escapeHtml(item.title)}"
          aria-label="Ver oferta de ${escapeHtml(item.title)} no Mercado Livre"
        >
          <span class="hero-slide-thumb">
            <img src="${escapeHtml(item.image)}" alt="" loading="lazy" decoding="async" />
            <span class="hero-slide-badge">${escapeHtml(badge)}</span>
          </span>
          <span class="hero-slide-body">
            <span class="hero-slide-cat">${escapeHtml(item.category)}</span>
            <span class="hero-slide-title">${escapeHtml(copy.title)}</span>
            <span class="hero-slide-highlight">${escapeHtml(highlightText)}</span>
            <span class="hero-slide-price-row">
              <strong class="hero-slide-price">${formatBRL(item.price)}</strong>
              ${oldHtml}
              <span class="hero-slide-cta">Ver →</span>
            </span>
          </span>
        </a>
      `;
    }).join('');

    renderHeroCarouselDots();
    requestAnimationFrame(() => updateHeroCarouselPosition());

    if (!heroCarouselState.bound) {
      heroCarouselState.bound = true;

      if (els.heroCarouselPrev) {
        els.heroCarouselPrev.addEventListener('click', () => {
          const maxIndex = Math.max(0, heroCarouselState.items.length - getHeroVisibleCount());
          heroCarouselState.index = heroCarouselState.index <= 0 ? maxIndex : heroCarouselState.index - 1;
          updateHeroCarouselPosition();
          startHeroCarouselAutoplay();
        });
      }

      if (els.heroCarouselNext) {
        els.heroCarouselNext.addEventListener('click', () => {
          const maxIndex = Math.max(0, heroCarouselState.items.length - getHeroVisibleCount());
          heroCarouselState.index = heroCarouselState.index >= maxIndex ? 0 : heroCarouselState.index + 1;
          updateHeroCarouselPosition();
          startHeroCarouselAutoplay();
        });
      }

      if (els.heroCarouselDots) {
        els.heroCarouselDots.addEventListener('click', (event) => {
          const dot = event.target.closest('[data-slide-idx]');
          if (!dot) return;
          heroCarouselState.index = Number(dot.dataset.slideIdx || 0);
          updateHeroCarouselPosition();
          startHeroCarouselAutoplay();
        });
      }

      els.heroCarousel.addEventListener('mouseenter', stopHeroCarouselAutoplay);
      els.heroCarousel.addEventListener('mouseleave', startHeroCarouselAutoplay);
      els.heroCarousel.addEventListener('focusin', stopHeroCarouselAutoplay);
      els.heroCarousel.addEventListener('focusout', startHeroCarouselAutoplay);

      // Suporte a swipe horizontal no mobile
      let touchStartX = 0;
      els.heroCarouselViewport.addEventListener('touchstart', (e) => {
        if (e.touches && e.touches[0]) {
          touchStartX = e.touches[0].clientX;
          stopHeroCarouselAutoplay();
        }
      }, { passive: true });

      els.heroCarouselViewport.addEventListener('touchend', (e) => {
        if (e.changedTouches && e.changedTouches[0]) {
          const dx = e.changedTouches[0].clientX - touchStartX;
          const maxIndex = Math.max(0, heroCarouselState.items.length - getHeroVisibleCount());
          if (dx < -40) {
            heroCarouselState.index = heroCarouselState.index >= maxIndex ? 0 : heroCarouselState.index + 1;
            updateHeroCarouselPosition();
          } else if (dx > 40) {
            heroCarouselState.index = heroCarouselState.index <= 0 ? maxIndex : heroCarouselState.index - 1;
            updateHeroCarouselPosition();
          }
          startHeroCarouselAutoplay();
        }
      }, { passive: true });

      els.heroCarousel.addEventListener('click', (event) => {
        const affLink = event.target.closest('a[data-affiliate-link="1"]');
        if (!affLink) return;
        const pid = affLink.dataset.productId || '';
        const item = PRODUCTS.find((p) => String(p.productId) === pid);
        if (!item) return;
        trackGaEvent('affiliate_click', {
          product_id: item.productId,
          product_name: item.title.slice(0, 100),
          category: item.categorySlug,
          price: Number(item.price || 0),
          discount_percent: Number(item.discountPercent || 0),
          placement: 'hero_carousel',
          link_url: item.affiliateUrl,
          page_type: 'vitrine',
        });
      });

      window.addEventListener('resize', () => {
        renderHeroCarouselDots();
        updateHeroCarouselPosition();
      }, { passive: true });
    }

    startHeroCarouselAutoplay();
  }

  // Carregamento dinâmico a partir de produtos.json
  async function loadCatalog() {
    try {
      els.productsGrid.setAttribute('aria-busy', 'true');
      const [response] = await Promise.all([
        fetch(`${DATA_URL}?t=${Date.now()}`, { cache: 'no-store' }),
        loadBlogGuidesIndex(),
      ]);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();

      const loadedProducts = Array.isArray(data) ? data : data.products;
      if (!Array.isArray(loadedProducts)) {
        throw new Error('Formato inválido em produtos.json');
      }

      PRODUCTS = loadedProducts;
      CATEGORIES =
        !Array.isArray(data) && Array.isArray(data.categories) && data.categories.length > 0
          ? data.categories
          : deriveCategoriesFromProducts(PRODUCTS);

      CATEGORY_MAP = new Map(CATEGORIES.map((cat) => [cat.slug, cat]));

      els.productsGrid.setAttribute('aria-busy', 'false');
      const openedFilteredCategory = applyCategoryFromUrl();
      renderHeroFloatingShowcase();
      renderHeroCarousel();
      renderFooterCategories();
      render();
      if (openedFilteredCategory) {
        requestAnimationFrame(() => scrollToSection('categorias'));
      }
    } catch (error) {
      console.error('Erro ao carregar produtos.json:', error);
      showLoadError(
        'Não foi possível carregar o arquivo produtos.json. Abra o site por um servidor HTTP (local ou hospedagem) para visualizar as ofertas.'
      );
    }
  }

  loadCatalog();
})();
