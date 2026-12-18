#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Coletor Real — Radar Modais (Ecossistema Radar do Eixo / Pregão Matinal)
Coleta real via RSS/Atom/HTTP, Funil de 3 Filtros, Validação HTTP e Geração de index.html

Usa validacao_links.py (idêntico ao de Scripts/) para ``link_esta_no_ar()`` e ``tem_paywall()``.
"""

import os
import sys
import argparse
import gzip
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime

from validacao_links import link_esta_no_ar, tem_paywall
import funil_estrutural

# Fontes reais com feeds RSS/Atom (verificados HTTP 200 em 18/12/2026).
# Cada fonte alimenta uma das 5 abas pela categoria.
FONTES_COLETA = [
    # --- PORTOS ---
    {
        "categoria": "portos",
        "fonte": "Portos e Navios",
        "url_rss": "https://www.portosenavios.com.br/rss",
    },
    # --- AEROPORTOS ---
    {
        "categoria": "aeroportos",
        "fonte": "Aeroflap",
        "url_rss": "https://www.aeroflap.com.br/feed/",
    },
    {
        "categoria": "aeroportos",
        "fonte": "Aero Magazine",
        "url_rss": "https://aeromagazine.uol.com.br/feed/",
    },
    # --- RODOVIAS & FERROVIAS ---
    {
        "categoria": "rodovias-ferrovias",
        "fonte": "G1 Economia",
        "url_rss": "https://g1.globo.com/rss/g1/economia/",
    },
    {
        "categoria": "rodovias-ferrovias",
        "fonte": "InfoMoney",
        "url_rss": "https://www.infomoney.com.br/feed/",
    },
    # --- REGULAÇÃO & DOU ---
    {
        "categoria": "regulacao-dou",
        "fonte": "Agência Brasil (EBC)",
        "url_rss": "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml",
    },
    {
        "categoria": "regulacao-dou",
        "fonte": "Agência Senado",
        "url_rss": "https://www12.senado.leg.br/noticias/feed/todasnoticias/RSS",
    },
    {
        "categoria": "regulacao-dou",
        "fonte": "Agência Câmara",
        "url_rss": "https://www.camara.leg.br/noticias/rss/dinamico/ultimas-noticias",
    },
]

# Nomes de namespaces Atom.
ATOM = "{http://www.w3.org/2005/Atom}"


def _texto(el):
    """Texto de um elemento XML, resistente a elemento vazio/None."""
    if el is not None and el.text:
        return el.text.strip()
    return ""


def buscar_noticias_rss(fonte_info):
    """Busca notícias reais via RSS/Atom com tratamento de erro por fonte.

    Nunca injeta mock: se a fonte falha, retorna lista vazia (a fonte é
    apenas contabilizada como falha, não como conteúdo).
    """
    noticias = []
    url = fonte_info["url_rss"]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            xml_data = resp.read()
    except Exception as e:
        print(f"  [falha] {fonte_info['fonte']}: {e}")
        return []

    # Descompacta gzip se a resposta vier comprimida (magic bytes 0x1f 0x8b).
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

    # Detecta RSS (<item>) ou Atom (<entry>).
    items = root.findall(".//item")
    atom = False
    if not items:
        items = root.findall(f".//{ATOM}entry")
        atom = True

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

        # Limpa tags HTML básicas do resumo.
        resumo = resumo.replace("<p>", " ").replace("</p>", " ").replace("<br>", " ").replace("<br/>", " ")
        resumo = " ".join(resumo.split())

        noticias.append({
            "categoria": fonte_info["categoria"],
            "fonte": fonte_info["fonte"],
            "titulo": titulo,
            "url": link,
            "resumo": resumo[:250] + ("…" if len(resumo) > 250 else ""),
            "paywall": tem_paywall(link),
        })

    return noticias


def aplicar_funil_e_validar(todas_noticias):
    """Aplica o funil de 3 filtros + validação HTTP real (HEAD/GET, timeout=5)."""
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

        # Funil estrutural (Filtro 1+2+3 via módulo compartilhado, foco "infra").
        r = funil_estrutural.pontuar(item["titulo"], item["resumo"], item["fonte"], foco="infra")
        if not r["aprovado"]:
            descartados_filtro += 1
            est["desc_filtro"] += 1
            continue

        # Validação HTTP real.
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

    # Ranking por score estrutural (estável, preserve ordem relativa em empate).
    filtradas.sort(key=lambda x: x.get("score", 0), reverse=True)

    return filtradas, descartados_filtro, descartados_link, marcadas_paywall, estatisticas_fonte


def gerar_html(noticias_filtradas):
    base_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template_base.html")
    if not os.path.exists(base_path):
        print(f"Erro: template_base.html não encontrado em {base_path}")
        sys.exit(1)

    with open(base_path, "r", encoding="utf-8") as f:
        html = f.read()

    grids = {
        "portos": [],
        "aeroportos": [],
        "hidrovias": [],
        "rodovias-ferrovias": [],
        "regulacao-dou": [],
    }

    for item in noticias_filtradas:
        cat = item["categoria"]
        badge = '<span class="badge-paywall">Assinante</span>' if item["paywall"] else ""
        card = f"""
            <article class="card">
                <div>
                    <div class="card-meta">
                        <span class="card-source">{item['fonte']}</span>
                        {badge}
                    </div>
                    <h3 class="card-title"><a href="{item['url']}" target="_blank" rel="noopener">{item['titulo']}</a></h3>
                    <p class="card-summary">{item['resumo']}</p>
                </div>
                <div class="card-footer">
                    <span class="tag">{item['tag']}</span>
                    <time datetime="{datetime.now().strftime('%Y-%m-%d')}">{datetime.now().strftime('%d/%m/%Y')}</time>
                </div>
            </article>
        """
        if cat in grids:
            grids[cat].append(card)
        else:
            grids["regulacao-dou"].append(card)

    html = html.replace("<!-- INJECTED_PORTOS -->", "\n".join(grids["portos"]))
    html = html.replace("<!-- INJECTED_AEROPORTOS -->", "\n".join(grids["aeroportos"]))
    html = html.replace("<!-- INJECTED_HIDROVIAS -->", "\n".join(grids["hidrovias"]))
    html = html.replace("<!-- INJECTED_RODOVIAS_FERROVIAS -->", "\n".join(grids["rodovias-ferrovias"]))
    html = html.replace("<!-- INJECTED_REGULACAO_DOU -->", "\n".join(grids["regulacao-dou"]))

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)

    return out, os.path.getsize(out)


def main():
    parser = argparse.ArgumentParser(description="Coletor Radar Modais")
    parser.add_argument("--no-email", action="store_true", help="Desativa o envio de newsletter/e-mail.")
    args = parser.parse_args()

    if args.no_email:
        print("Flag --no-email ativada: boletim desativado.")
    elif os.environ.get("RADAR_NO_EMAIL", "").strip() in ("1", "true", "True"):
        print("RADAR_NO_EMAIL=1: boletim desativado via ambiente.")

    print("Coletando notícias reais (RSS/Atom/HTTP)...\n")

    brutas = []
    for fonte in FONTES_COLETA:
        n = buscar_noticias_rss(fonte)
        brutas.extend(n)
        if not n:
            print(f"  [vazio] {fonte['fonte']}: 0 itens")

    filtradas, d_filtro, d_link, paywall, est = aplicar_funil_e_validar(brutas)

    print("\n--- RELATÓRIO ---")
    for fonte, s in est.items():
        print(f"• {fonte}: {s['coletados']} coletados | {s['aprovados']} aprovados | "
              f"{s['desc_filtro']} desc. filtro | {s['desc_link']} desc. link")
    print(f"\nAprovados (HTTP < 400): {len(filtradas)}")
    print(f"Descartados por filtro: {d_filtro}")
    print(f"Descartados por link inválido: {d_link}")
    print(f"Selo Assinante (paywall): {paywall}")

    out, size = gerar_html(filtradas)
    print(f"\nPortal gerado: {out} ({size} bytes)")


if __name__ == "__main__":
    main()
