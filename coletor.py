#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Coletor Real — Radar Modais (Ecossistema Radar do Eixo / Pregão Matinal)

Coleta em DUPLA CAMADA:
  Camada 1 — Google News RSS direcionado: buscas por palavra-chave em PT-BR
             cobrindo os modais (portos, aeroportos, ferrovias, rodovias,
             hidrovias, cabotagem, concessões, leilões, ANTAQ/ANAC/ANTT/DNIT/
             MPor/Infraero, mobilidade aérea/eVTOL).
  Camada 2 — Coleta direta proativa: fontes oficiais/especializadas do setor
             (Portos e Navios, Diário do Porto, Aeroflap, Aero Magazine,
             Agência Senado/Câmara/Brasil, InfoMoney, G1).

As duas camadas passam pelo MESMO funil estrutural (funil_estrutural.py,
foco="infra") e pela validação HTTP (validacao_links.py). Deduplicação por URL
normalizada e título normalizado entre as camadas — a Camada 2 (fonte primária)
tem prioridade de card quando o mesmo fato aparece nas duas.

Sem mock. Fonte que falha retorna lista vazia.
"""

import os
import sys
import re
import argparse
import gzip
import time
import unicodedata
import urllib.request
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime

from validacao_links import link_esta_no_ar, tem_paywall
import funil_estrutural
import pipeline_utils

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

ATOM = "{http://www.w3.org/2005/Atom}"
GN = "https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"


def _gn(query):
    """Monta a URL do Google News RSS para uma query PT-BR."""
    return GN.format(q=urllib.parse.quote(query))


# ===========================================================================
# CAMADA 1 — Google News RSS direcionado (busca por palavra-chave, PT-BR)
# ===========================================================================
FEEDS_CAMADA_1 = [
    {"categoria": "portos", "fonte": "GN · Portos/ANTAQ",
     "url_rss": _gn("(porto OR portuário OR portuária OR ANTAQ) when:2d")},
    {"categoria": "aeroportos", "fonte": "GN · Aeroportos/ANAC",
     "url_rss": _gn("(aeroporto OR aeroportuário OR ANAC) when:2d")},
    {"categoria": "rodovias-ferrovias", "fonte": "GN · Ferrovias/Rodovias",
     "url_rss": _gn("(ferrovia OR ferroviária OR rodovia OR duplicação) when:2d")},
    {"categoria": "hidrovias", "fonte": "GN · Hidrovias/Cabotagem",
     "url_rss": _gn("(hidrovia OR hidroviária OR cabotagem OR eclusa OR dragagem) when:2d")},
    {"categoria": "regulacao-dou", "fonte": "GN · Agências reguladoras",
     "url_rss": _gn("(ANTAQ OR ANAC OR ANTT OR DNIT OR MPor OR Infraero) when:2d")},
    {"categoria": "regulacao-dou", "fonte": "GN · Concessões/Leilões",
     "url_rss": _gn("(concessão OR leilão) infraestrutura when:3d")},
    {"categoria": "aeroportos", "fonte": "GN · Mobilidade aérea/eVTOL",
     "url_rss": _gn("(eVTOL OR \"carro voador\" OR \"carros voadores\" OR \"mobilidade aérea\") when:3d")},
    {"categoria": "regulacao-dou", "fonte": "GN · gov.br setor",
     "url_rss": _gn("site:gov.br (porto OR aeroporto OR ferrovia OR rodovia OR hidrovia) when:3d")},
    {"categoria": "regulacao-dou", "fonte": "GN · DOU/TCU infraestrutura",
     "url_rss": _gn("(TCU OR \"Diário Oficial\") (porto OR aeroporto OR ferrovia OR rodovia OR concessão) when:3d")},
]

# ===========================================================================
# CAMADA 2 — Coleta direta proativa (fontes oficiais/especializadas)
# ===========================================================================
FEEDS_CAMADA_2 = [
    {"categoria": "portos", "fonte": "Portos e Navios",
     "url_rss": "https://www.portosenavios.com.br/rss"},
    {"categoria": "portos", "fonte": "Diário do Porto",
     "url_rss": "https://diariodoporto.com.br/feed/"},
    {"categoria": "aeroportos", "fonte": "Aeroflap",
     "url_rss": "https://www.aeroflap.com.br/feed/"},
    {"categoria": "aeroportos", "fonte": "Aero Magazine",
     "url_rss": "https://aeromagazine.uol.com.br/feed/"},
    {"categoria": "regulacao-dou", "fonte": "Agência Senado",
     "url_rss": "https://www12.senado.leg.br/noticias/feed/todasnoticias/RSS"},
    {"categoria": "regulacao-dou", "fonte": "Agência Câmara",
     "url_rss": "https://www.camara.leg.br/noticias/rss/dinamico/ultimas-noticias"},
    {"categoria": "regulacao-dou", "fonte": "Agência Brasil (EBC)",
     "url_rss": "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml"},
    {"categoria": "rodovias-ferrovias", "fonte": "InfoMoney",
     "url_rss": "https://www.infomoney.com.br/feed/"},
    {"categoria": "rodovias-ferrovias", "fonte": "G1 Economia",
     "url_rss": "https://g1.globo.com/rss/g1/economia/"},
]


def _texto(el):
    """Texto de um elemento XML, resistente a elemento vazio/None."""
    if el is not None and el.text:
        return el.text.strip()
    return ""


def _limpar_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return " ".join(s.split())


def _norm_titulo(s):
    """Normaliza título para deduplicação: sem acento, lowercase, sem a
    cauda ' - Fonte' que o Google News anexa ao título."""
    s = (s or "").strip()
    # Remove sufixo ' - Fonte' (padrão Google News).
    s = re.sub(r"\s+[-–—]\s+[^-–—]{2,40}$", "", s)
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


def _norm_url(url):
    """Normaliza URL para deduplicação: remove scheme/query/trailing slash."""
    u = (url or "").strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = u.split("#")[0].split("?")[0]
    u = u.rstrip("/")
    if u.startswith("www."):
        u = u[4:]
    return u


def _fonte_de_titulo_gn(titulo):
    """Google News anexa ' - Fonte' ao título; extrai a fonte se existir."""
    m = re.search(r"\s+[-–—]\s+([^-–—]{2,40})$", (titulo or "").strip())
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------------------
# Guarda de relevância da CAMADA 1 (Google News): exige âncora de logística
# concreta no título/resumo — evita que "obra"/"concessão" genéricos tragam
# "obras de arte", "concessão de Estádio", "Palmeiras" etc.
# ---------------------------------------------------------------------------
ANCORAS_LOGISTICA = [
    "porto", "portuário", "portuario", "portuária", "portuaria",
    "aeroporto", "aeroportuário", "aeroportuario", "aeroportuária",
    "ferrovia", "ferroviária", "ferroviario",
    "rodovia", "rodoviária", "rodoviario", "ferrovia",
    "hidrovia", "hidroviária", "hidroviario", "cabotagem",
    "eclusa", "dragagem", "derrocamento", "calado", "arrendamento",
    "antaq", "anac", "antt", "dnit", "mpor", "infraero",
    "concessão", "concessao", "leilão", "leilao", "duplicação", "duplicacao",
    "pedágio", "pedagio", "contêiner", "conteiner", "carga", "cabotagem",
    "evtol", "carro voador", "carros voadores", "mobilidade aérea",
    "navio", "navios", "terminal", "portuário",
]

# Domínios da Camada 1 aceitos (imprensa séria/setorial). Google News só traz
# fonte se o domínio estiver aqui; o resto é descartado como ruído de origem.
DOMINIOS_CAMADA_1_OK = [
    "portos e navios", "portosenavios", "diário do porto", "diariodoporto",
    "aeroflap", "aero magazine", "aeromagazine", "aeroin", "airway",
    "agência infra", "agencia infra", "agenciainfra",
    "valor econômico", "valor", "folha de s.paulo", "folha de sao paulo",
    "o globo", "oglobo", "estadão", "estadao", "g1", "ge",
    "infomoney", "brazil journal", "poder360", "quinta série", "neofeed",
    "exame", "cnn brasil", "cnnbrasil", "band", "r7", "uol", "terra",
    "agência brasil", "agencia brasil", "agência senado", "agencia senado",
    "agência câmara", "agencia camara", "câmara dos deputados",
    "página 360", "pagina360", "gazeta do povo", "gzh", "nsc total",
    "estado de minas", "correio braziliense", "o popular", "diário do pará",
    "diario do para", "gazeta do acre", "a tarde", "atarde", "a tribuna",
    "jornal do comércio", "jornal do comercio", "correio do povo",
    "jornal portuário", "jornal portuario", "mundo logística", "mundo logistica",
    "datamarn", "datamarinho", "datamarnews", "portfolio",
    "agência transporte moderno", "agencia transporte moderno",
    "agência petrobras", "agencia petrobras", "bnamericas", "bloomberg línea",
    "bloomberg linea", "brasil 247", "bsb", "jota",
    "governo federal", "gov.br", "portal da câmara",
    "prefeitura", "band news", "cbn", "mesorregional",
    "folha de pernambuco", "folha de pernam", "diário de", "diario de",
    "jornal do sul", "o sul", "correio do povo penedo", "novo dia",
    "tribuna online", "novo iguaçu", "novo iguassu", "nova iguassu",
]

# Fontes gerais (Camada 1) que só passam se a âncora for setorial concreta,
# não termos genéricos como "concessão"/"leilão"/"obra"/"duplicação".
ANCORAS_SETORIAIS_ESTRITAS = [
    "porto", "portuário", "portuario", "portuária", "portuaria",
    "aeroporto", "aeroportuário", "aeroportuario", "aeroportuária",
    "ferrovia", "ferroviária", "ferroviario",
    "rodovia", "rodoviária", "rodoviario",
    "hidrovia", "hidroviária", "hidroviario", "cabotagem",
    "eclusa", "dragagem", "derrocamento", "calado", "arrendamento",
    "antaq", "anac", "antt", "dnit", "mpor", "infraero",
    "evtol", "carro voador", "carros voadores", "mobilidade aérea",
]


def _tem_ancora(texto, ancoras):
    t = (texto or "").lower()
    return any(a in t for a in ancoras)


def _dominio_ok_para_camada1(fonte_nome):
    """Heurística de allowlist: casa a fonte reportada pelo Google News."""
    if not fonte_nome:
        return False
    f = fonte_nome.lower().strip()
    for d in DOMINIOS_CAMADA_1_OK:
        if d in f or f in d:
            return True
    return False


def _guarda_camada1(item):
    """Descarta item de Camada 1 fora da allowlist OU sem âncora setorial.

    Retorna True se o item passa (relevante), False se é ruído de origem.
    """
    fonte = item.get("fonte", "")
    titulo = item.get("titulo", "")
    resumo = item.get("resumo", "")
    texto = " ".join([titulo, resumo])

    if not _dominio_ok_para_camada1(fonte):
        return False
    if not _tem_ancora(texto, ANCORAS_SETORIAIS_ESTRITAS):
        return False
    return True


# Fontes estritamente setoriais (já nascem no setor) — dispensadas do guarda
# de âncora; o funil estrutural decide. As demais (gerais) exigem âncora.
FONTES_SETORIAIS = [
    "portos e navios", "diário do porto", "diariodoporto", "aeroflap",
    "aero magazine", "aeromagazine", "agência senado", "agência câmara",
    "agência brasil", "agência infra", "agencia infra", "jornal portuário",
    "mundo logística", "datamarnews", "agência transporte moderno",
]


def _é_setorial(fonte):
    f = (fonte or "").lower().strip()
    return any(s in f for s in FONTES_SETORIAIS)


def _guarda_camada2(item):
    """Para fontes gerais da Camada 2 (G1, InfoMoney, UOL, governos…), exige
    âncora setorial concreta — evita vazar macro/economia geral no portal."""
    if _é_setorial(item.get("fonte", "")):
        return True
    texto = " ".join([item.get("titulo", ""), item.get("resumo", "")])
    return _tem_ancora(texto, ANCORAS_SETORIAIS_ESTRITAS)


# ---------------------------------------------------------------------------
# Portão de ruído residual (aplicado a TODAS as fontes, inclusive setoriais):
# corta esporte, cultura, entretenimento e eventos corporativos que pegam
# carona em "obra"/"aeroporto"/"ferrovia".
# ---------------------------------------------------------------------------
RUIDO_RESIDUAL = [
    "goleiro", "contratação do goleiro", "campeonato", "futebol", "flamengo",
    "palmeiras", "corinthians", "são paulo fc", "saopaulo fc", "brasileirão",
    "exposição", "obras de arte", "instalação artística", "galeria",
    "show", "festival", "lollapalooza", "rock in rio", "espetáculo",
    "fábrica da felicidade", "experiência de natal", "decoração de natal",
    "especial de natal", "árvore de natal", "réveillon", "comemoração",
    "aniversário", "festiva",
    "corrida espacial", "foguetes", "lançamento de foguete", "nasa", "spacex",
    "mineração", "minério de ferro", "vale do rio doce",
    "braskem", "petróleo", "combustível de exportação", "pix", "receita federal",
    "concurso", "vagas de emprego", "salário mínimo", "bolsa família", "renda",
    "celebridades", "influenciador", "instagram", "tiktok",
]


def _tem_ruido_residual(item):
    texto = " ".join([item.get("titulo", ""), item.get("resumo", "")]).lower()
    return any(r in texto for r in RUIDO_RESIDUAL)



def buscar_noticias_rss(fonte_info):
    """Busca notícias reais via RSS/Atom com tratamento de erro por fonte.

    Nunca injeta mock: se a fonte falha, retorna lista vazia.
    """
    noticias = []
    url = fonte_info["url_rss"]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }

    # Throttle leve para o Google News (evita bloqueio em rajada).
    if "news.google.com" in url:
        time.sleep(1.2)

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            xml_data = resp.read()
    except Exception as e:
        print(f"  [falha] {fonte_info['fonte']}: {e}")
        return []

    if xml_data[:2] == b"\x1f\x8b":
        try:
            xml_data = gzip.decompress(xml_data)
        except Exception:
            pass

    try:
        root = ET.fromstring(xml_data)
    except Exception as e:
        print(f"  [falha] {fonte_info['fonte']}: XML inválido ({e})")
        return []

    items = root.findall(".//item")
    atom = False
    if not items:
        items = root.findall(f".//{ATOM}entry")
        atom = True

    eh_gn = "news.google.com" in url

    for item in items:
        if atom:
            titulo = _texto(item.find(f"{ATOM}title"))
            link_el = item.find(f"{ATOM}link")
            link = link_el.attrib.get("href", "") if link_el is not None else ""
            resumo = _texto(item.find(f"{ATOM}summary")) or _texto(item.find(f"{ATOM}content"))
        else:
            titulo = _texto(item.find("title"))
            link = _texto(item.find("link"))
            resumo = _texto(item.find("description")) or _texto(item.find("summary"))

        if not titulo or not link:
            continue

        resumo = _limpar_html(resumo)

        # Para itens Google News, a fonte real vem da tag <source> ou do sufixo.
        fonte_nome = fonte_info["fonte"]
        if eh_gn:
            src_el = item.find("source")
            src_txt = _texto(src_el) or _fonte_de_titulo_gn(titulo)
            if src_txt:
                fonte_nome = src_txt

        noticias.append({
            "categoria": fonte_info["categoria"],
            "fonte": fonte_nome,
            "titulo": titulo,
            "url": link,
            "resumo": resumo[:250] + ("…" if len(resumo) > 250 else ""),
            "paywall": tem_paywall(link),
            "camada": 1 if eh_gn else 2,
        })

    return noticias


def deduplicar(camada1, camada2):
    """Filtra ruído de origem da Camada 1 e deduplica por URL/título.

    Camada 2 (fonte primária) tem prioridade: seus itens entram primeiro e
    bloqueiam duplicatas da Camada 1.
    Retorna (unicos, duplicados, ruido_origem).
    """
    vistos_url = set()
    vistos_titulo = set()
    unicos = []
    duplicados = 0
    ruido_origem = 0

    # Camada 2: fontes setoriais entram; gerais passam pelo guarda de âncora.
    for item in camada2:
        if not _guarda_camada2(item) or _tem_ruido_residual(item):
            ruido_origem += 1
            continue
        nu = _norm_url(item["url"])
        nt = _norm_titulo(item["titulo"])
        if nu in vistos_url or (nt and nt in vistos_titulo):
            duplicados += 1
            continue
        vistos_url.add(nu)
        if nt:
            vistos_titulo.add(nt)
        unicos.append(item)

    # Camada 1 passa pelo guarda de origem antes de entrar.
    for item in camada1:
        if not _guarda_camada1(item) or _tem_ruido_residual(item):
            ruido_origem += 1
            continue
        nu = _norm_url(item["url"])
        nt = _norm_titulo(item["titulo"])
        if nu in vistos_url or (nt and nt in vistos_titulo):
            duplicados += 1
            continue
        vistos_url.add(nu)
        if nt:
            vistos_titulo.add(nt)
        unicos.append(item)

    return unicos, duplicados, ruido_origem


def aplicar_funil_e_validar(todas_noticias):
    """Aplica o funil de 3 filtros (foco infra) + validação HTTP real."""
    filtradas = []
    descartados_filtro = 0
    descartados_link = 0
    marcadas_paywall = 0
    estatisticas_fonte = {}

    for item in todas_noticias:
        fonte = item["fonte"]
        est = estatisticas_fonte.setdefault(
            fonte, {"coletados": 0, "aprovados": 0, "desc_filtro": 0, "desc_link": 0}
        )
        est["coletados"] += 1

        r = funil_estrutural.pontuar(item["titulo"], item["resumo"], item["fonte"], foco="infra")
        if not r["aprovado"]:
            descartados_filtro += 1
            est["desc_filtro"] += 1
            continue

        if not link_esta_no_ar(item["url"]):
            descartados_link += 1
            est["desc_link"] += 1
            continue

        item["tag"] = r["tag"]
        item["score"] = r["score"]

        if item["paywall"]:
            marcadas_paywall += 1

        filtradas.append(item)
        est["aprovados"] += 1

    filtradas.sort(key=lambda x: x.get("score", 0), reverse=True)
    return filtradas, descartados_filtro, descartados_link, marcadas_paywall, estatisticas_fonte


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


SUFIXO_FONTE = re.compile(r"\s+[-–—|]\s+")


def _limpar_titulo(titulo, fonte=""):
    """Remove sufixo duplicado de veículo no fim do título (' - UOL Notícias').

    Procura o ÚLTIMO separador cujo trecho final casa com a fonte reportada,
    para não cortar chamadas legítimas ('BR-262: edital sai terça').
    """
    titulo = (titulo or "").strip()
    fn = _norm_titulo(fonte)
    if not fn:
        return titulo
    # posições de separadores (da direita para a esquerda)
    posicoes = [m.end() for m in SUFIXO_FONTE.finditer(titulo)]
    for pos in reversed(posicoes):
        sufixo = titulo[pos:].strip()
        sf = _norm_titulo(sufixo)
        if not sf:
            continue
        casa = (sf == fn or sf in fn or fn in sf)
        if not casa:
            p1 = sf.split()[0] if sf.split() else ""
            p1f = fn.split()[0] if fn.split() else ""
            casa = bool(p1 and p1f and p1 == p1f and len(p1) >= 4)
        if casa:
            return titulo[:pos].rstrip(" -–—|")
    return titulo


def _tag_classe(tag):
    """Classe CSS da tag editorial (cores com contraste AA)."""
    t = (tag or "").lower()
    if "inov" in t:
        return "tag-inovacao"
    if "concess" in t:
        return "tag-concessao"
    if "regula" in t:
        return "tag-regulacao"
    if "impacto" in t:
        return "tag-impacto"
    return "tag-utilidade"


def _card_html(item, com_hero=False):
    badge = '<span class="badge-paywall">Assinante</span>' if item["paywall"] else ""
    titulo = _esc(_limpar_titulo(item["titulo"], item.get("fonte", "")))
    url = _esc(item["url"])
    if com_hero:
        resumo = item.get("resumo", "")
        resumo_descr = f'<p class="hero-summary">{_esc(resumo)}</p>' if resumo else ""
        return f"""
            <a class="hero" href="{url}" target="_blank" rel="noopener">
                <span class="hero-eyebrow">Destaque • {_esc(item['tag'])}</span>
                <h3 class="hero-title">{titulo}</h3>
                {resumo_descr}
                <div class="hero-foot">
                    <span class="hero-source">{_esc(item['fonte'])}</span>
                    {badge}
                    <span class="hero-cta">Ler matéria
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M7 17L17 7M17 7H9m8 0v8"/></svg>
                    </span>
                </div>
            </a>
        """
    return f"""
            <article class="card">
                <div>
                    <div class="card-meta">
                        <span class="card-source">{_esc(item['fonte'])}</span>
                        {badge}
                    </div>
                    <h3 class="card-title"><a href="{url}" target="_blank" rel="noopener">{titulo}</a></h3>
                    <p class="card-summary">{_esc(item.get('resumo', ''))}</p>
                </div>
                <div class="card-footer">
                    <span class="tag {_tag_classe(item['tag'])}">{_esc(item['tag'])}</span>
                    <time datetime="{datetime.now().strftime('%Y-%m-%d')}">{datetime.now().strftime('%d/%m/%Y')}</time>
                </div>
            </article>
        """


def gerar_html(noticias_filtradas):
    base_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template_base.html")
    if not os.path.exists(base_path):
        print(f"Erro: template_base.html não encontrado em {base_path}")
        sys.exit(1)

    with open(base_path, "r", encoding="utf-8") as f:
        html = f.read()

    # Ordena (score desc), classifica por CONTEÚDO (impede vazamento entre abas)
    # e agrupa por aba.
    ordenadas = sorted(noticias_filtradas, key=lambda x: x.get("score", 0), reverse=True)
    por_cat = {"portos": [], "aeroportos": [], "hidrovias": [],
               "rodovias-ferrovias": [], "regulacao-dou": []}
    for it in ordenadas:
        cat = pipeline_utils.classificar_modal(
            it.get("titulo", ""), it.get("resumo", ""), it.get("categoria")
        )
        it["categoria"] = cat
        por_cat[cat].append(it)

    # Hero = maior score da aba; o resto vira card no grid.
    for cat, itens in por_cat.items():
        hero_html = ""
        restantes = itens
        if itens:
            hero_html = _card_html(itens[0], com_hero=True)
            restantes = itens[1:]
        hero_html = hero_html
        grid_html = "\n".join(_card_html(i) for i in restantes) if restantes else \
            '<p class="empty-state">Nenhum item aprovado nesta editoria nesta coleta.</p>'

        token = cat.upper().replace("-", "_")
        html = html.replace(f"<!-- INJECTED_{token} -->", grid_html)
        html = html.replace(f'<div id="hero-{cat}"></div>', f'<div id="hero-{cat}">{hero_html}</div>')
        html = html.replace(f'id="count-{cat}">0<', f'id="count-{cat}">{len(itens)}<')

    # Faixa de KPIs (valores reais medidos).
    total = len(ordenadas)
    fontes = len({i["fonte"] for i in ordenadas})
    eixo_nome = max(por_cat, key=lambda c: len(por_cat[c])) if total else "—"
    rotulo_eixo = {"portos": "Portos", "aeroportos": "Aeroportos",
                   "hidrovias": "Hidrovias", "rodovias-ferrovias": "Rodovias & Ferrovias",
                   "regulacao-dou": "Regulação & DOU"}.get(eixo_nome, eixo_nome)
    data_br = datetime.now().strftime("%d/%m/%Y")
    html = html.replace('id="kpiTotal">—<', f'id="kpiTotal">{total}<')
    html = html.replace('id="kpiFontes">—<', f'id="kpiFontes">{fontes}<')
    html = html.replace('id="kpiEixo" style="font-size:1.05rem;">—<',
                        f'id="kpiEixo" style="font-size:1.05rem;">{_esc(rotulo_eixo)}<')
    html = html.replace('id="kpiData" style="font-size:1.05rem;">—<',
                        f'id="kpiData" style="font-size:1.05rem;">{data_br}<')

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)

    return out, os.path.getsize(out)


def main():
    parser = argparse.ArgumentParser(description="Coletor Radar Modais (dupla camada)")
    parser.add_argument("--no-email", action="store_true", help="Desativa o envio de newsletter/e-mail.")
    args = parser.parse_args()

    if args.no_email:
        print("Flag --no-email ativada: boletim desativado.")
    elif os.environ.get("RADAR_NO_EMAIL", "").strip() in ("1", "true", "True"):
        print("RADAR_NO_EMAIL=1: boletim desativado via ambiente.")

    print("\n=== CAMADA 1 — Google News RSS direcionado ===")
    c1 = []
    for fonte in FEEDS_CAMADA_1:
        n = buscar_noticias_rss(fonte)
        c1.extend(n)
        print(f"  {fonte['fonte']}: {len(n)} itens")

    print("\n=== CAMADA 2 — Coleta direta proativa ===")
    c2 = []
    for fonte in FEEDS_CAMADA_2:
        n = buscar_noticias_rss(fonte)
        c2.extend(n)
        print(f"  {fonte['fonte']}: {len(n)} itens")

    print(f"\nBrutos: Camada 1 = {len(c1)}, Camada 2 = {len(c2)}")
    unicos, duplicados, ruido_origem = deduplicar(c1, c2)
    print(f"Ruído de origem (Camada 1 fora da allowlist/sem âncora): {ruido_origem}")
    print(f"Após deduplicação: {len(unicos)} únicos ({duplicados} duplicados removidos)")

    filtradas, d_filtro, d_link, paywall, est = aplicar_funil_e_validar(unicos)

    print("\n--- RELATÓRIO POR FONTE ---")
    for fonte, s in sorted(est.items()):
        print(f"• {fonte}: {s['coletados']} coletados | {s['aprovados']} aprovados | "
              f"{s['desc_filtro']} desc. filtro | {s['desc_link']} desc. link")
    print(f"\nAprovados (HTTP < 400): {len(filtradas)}")
    print(f"Descartados por filtro: {d_filtro}")
    print(f"Descartados por link inválido: {d_link}")
    print(f"Duplicados removidos: {duplicados}")
    print(f"Selo Assinante (paywall): {paywall}")

    # --- pipeline_utils: idempotência, staging e saúde ---
    t0 = time.time()
    state = pipeline_utils.carregar_state(DATA_DIR)
    novos, repetidos = pipeline_utils.filtrar_novos(filtradas, state)
    print(f"\n[pipeline] Novos (pós-hash): {len(novos)} | Repetidos: {len(repetidos)}")

    staging_path = pipeline_utils.salvar_staging(DATA_DIR, "radar-modais", filtradas)
    pipeline_utils.registrar_hashes(state, filtradas)
    state_path = pipeline_utils.salvar_state(DATA_DIR, state)

    out, size = gerar_html(filtradas)
    print(f"\nPortal gerado: {out} ({size} bytes)")
    print(f"[pipeline] staging: {staging_path}")
    print(f"[pipeline] state: {state_path}")

    duracao = time.time() - t0
    pipeline_utils.registrar_saude(
        pipeline="radar-modais",
        duracao_s=duracao,
        coletados=len(unicos),
        novos=len(novos),
        enviados_llm=0,  # zero token no dia a dia
        erros=d_link + len([1 for f in est.values() if f.get("desc_link", 0)]),
        tokens_estimados=0,
    )
    print("[pipeline] saúde registrada em saude_pipelines.md")

    # Amostra das manchetes (para aprovação)
    print("\n--- AMOSTRA (top 25 por score) ---")
    for it in filtradas[:25]:
        print(f"  [{it['score']:2d}] {it['tag']:20s} {it['fonte'][:22]:22s} {it['titulo'][:80]}")


if __name__ == "__main__":
    main()
