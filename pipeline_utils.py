#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pipeline_utils.py — utilitários reutilizáveis para os coletores dos radares
(Radar Modais, Radar do Eixo / radar-brasilia, Pregão Matinal / radar-investimentos).

Responsabilidades:
  1. Estado e idempotência em data/state.json (hash SHA-256 curto de URL +
     título normalizado, mantendo os últimos 3.000 hashes).
  2. Staging em disco em data/staging/<nome>_YYYY-MM-DD.json.
  3. Classificação determinística classificar_modal(titulo, resumo) com
     prioridade fixa para impedir vazamento entre abas:
       Regulação & DOU -> Aeroportos -> Portos -> Hidrovias -> Rodovias & Ferrovias
  4. Wrapper executar_com_teto(itens, fn_llm) com teto de itens por execução e
     1 retry por item sem quebrar o lote.
  5. Log de saúde em append Markdown em saude_pipelines.md no vault.

Sem dependências externas. Stdlib apenas.
"""

import os
import re
import json
import time
import hashlib
import unicodedata
from datetime import datetime
from pathlib import Path

MAX_HASHES = 3000


# ---------------------------------------------------------------------------
# Normalização
# ---------------------------------------------------------------------------
def _norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


def hash_item(titulo, url=""):
    """SHA-256 curto (12 hex) de URL + título normalizado."""
    base = (_norm(url) + "|" + _norm(titulo)).encode("utf-8")
    return hashlib.sha256(base).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 1) Estado / idempotência
# ---------------------------------------------------------------------------
def _state_path(data_dir):
    return Path(data_dir) / "state.json"


def carregar_state(data_dir):
    """Carrega o estado (conjunto de hashes vistos). Retorna dict."""
    p = _state_path(data_dir)
    try:
        with open(p, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(obj, dict) and isinstance(obj.get("hashes"), list):
            return obj
    except (OSError, ValueError):
        pass
    return {"hashes": [], "atualizado": None}


def salvar_state(data_dir, state):
    """Grava o estado mantendo apenas os últimos MAX_HASHES hashes."""
    p = _state_path(data_dir)
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    hashes = state.get("hashes", [])
    if len(hashes) > MAX_HASHES:
        hashes = hashes[-MAX_HASHES:]
    state["hashes"] = hashes
    state["atualizado"] = datetime.now().isoformat(timespec="seconds")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return p


def filtrar_novos(itens, state):
    """Retorna (novos, repetidos): itens cujo hash ainda não foi visto.

    Não muta o estado; devolve também a lista de hashes a registrar.
    """
    vistos = set(state.get("hashes", []))
    novos, repetidos = [], []
    for it in itens:
        h = it.get("hash") or hash_item(it.get("titulo", ""), it.get("url", ""))
        it["hash"] = h
        if h in vistos:
            repetidos.append(it)
        else:
            novos.append(it)
    return novos, repetidos


def registrar_hashes(state, itens):
    """Atualiza o estado com os hashes dos itens fornecidos (mantendo ordem)."""
    hashes = state.setdefault("hashes", [])
    vistos = set(hashes)
    for it in itens:
        h = it.get("hash") or hash_item(it.get("titulo", ""), it.get("url", ""))
        if h not in vistos:
            hashes.append(h)
            vistos.add(h)
    if len(hashes) > MAX_HASHES:
        hashes = hashes[-MAX_HASHES:]
    state["hashes"] = hashes
    return state


# ---------------------------------------------------------------------------
# 2) Staging em disco
# ---------------------------------------------------------------------------
def salvar_staging(data_dir, nome, itens):
    """Grava data/staging/<nome>_YYYY-MM-DD.json com os itens coletados."""
    pasta = Path(data_dir) / "staging"
    pasta.mkdir(parents=True, exist_ok=True)
    hoje = datetime.now().strftime("%Y-%m-%d")
    p = pasta / f"{nome}_{hoje}.json"
    novo = [{"titulo": it.get("titulo", ""), "url": it.get("url", ""),
             "fonte": it.get("fonte", ""), "resumo": it.get("resumo", ""),
             "categoria": it.get("categoria", ""), "tag": it.get("tag", ""),
             "score": it.get("score", 0), "hash": it.get("hash", "")}
            for it in itens]
    try:
        with open(p, "r", encoding="utf-8") as f:
            anterior = json.load(f)
        if isinstance(anterior, list):
            hashes = {x.get("hash") for x in anterior}
            for x in novo:
                if x.get("hash") not in hashes:
                    anterior.append(x)
            novo = anterior
    except (OSError, ValueError):
        pass
    with open(p, "w", encoding="utf-8") as f:
        json.dump(novo, f, ensure_ascii=False, indent=2)
    return p


# ---------------------------------------------------------------------------
# 3) Classificação determinística por conteúdo (prioridade fixa)
# ---------------------------------------------------------------------------
# Ordem OBRIGATÓRIA: Regulação & DOU -> Aeroportos -> Portos -> Hidrovias ->
# Rodovias & Ferrovias. Os termos são normalizados (sem acento) na checagem.
_RE_REGULACAO = [
    "diario oficial", "dou ", "dou/", "resolucao", "portaria", "acordao",
    "tcu", "edital", "consulta publica", "audiencia publica", "ministerio publico",
    "senado", "camara dos deputados", "congresso", "projeto de lei", "pl 743",
    "medida provisoria", "agencias reguladoras", "regulacao", "regulatorio",
    "marco regulatorio", "normativa", "antt aprova", "antaq aprova", "anac aprova",
    "anac", "antaq", "antt", "mpor", "ministerio dos transportes",
    "ministerio de portos e aeroportos", "licenca ambiental", "ibama",
    "evtol", "carro voador", "carros voadores", "mobilidade aerea", "vertiporto",
    "marco regulatorio", "sanciona", "sancionou", "veto", "vetou",
]
_RE_AEROPORTOS = [
    "aeroporto", "aeroportos", "aeroportuario", "aeroportuaria",
    "aerodromo", "inframerica", "aeroflap", "aero magazine",
    "anac", "aviacao", "aviacao civil", "terminal de passageiros",
    "terminal de cargas", "varandas", "pista de pouso", "patio de aeronaves",
    "mobilidade aerea", "evtol", "carro voador", "carros voadores",
]
_RE_PORTOS = [
    "porto", "portos", "portuario", "portuaria", "portuarios",
    "terminal maritimo", "calado", "dragagem", "arrendamento",
    "navio", "navios", "conteminer", "conteiner", "conteineres",
    "cabotagem", "antaq", "cape", "berco de atracacao", "atracacao",
    "porto de santos", "paranagua", "itajai", "suape", "pecem",
    "pecém", "plínio alarcon", "porto do", "complexo portuario",
]
_RE_HIDROVIAS = [
    "hidrovia", "hidrovias", "hidroviaria", "hidroviario",
    "eclusa", "eclusas", "navegacao interior", "navegabilidade",
    "rio tocantins", "rio madeira", "rio sao francisco", "rio tapajos",
    "rio parana", "bacia hidrografica", "derrocamento",
    "embarcacao estrangeira", "afretamento",
]
_RE_RODOVIAS_FERROVIAS = [
    "rodovia", "rodovias", "rodoviaria", "rodoviario", "ferrovia", "ferrovias",
    "ferroviaria", "ferroviario", "duplicacao", "pedagio", "pedagios",
    "pavimentacao", "viaduto", "trecho", "br 262", "br-262", "br 381", "br-381",
    "br 040", "br-040", "dnit", "antt", "concessao rodoviaria",
    "ferrovia norte sul", "norte-sul", "ferrovia transnordestina", "ftl",
]

# Termos "gatilho" fortes — se o título contém, vencem por prioridade própria
_ORDEM = [
    ("regulacao-dou", _RE_REGULACAO),
    ("aeroportos", _RE_AEROPORTOS),
    ("portos", _RE_PORTOS),
    ("hidrovias", _RE_HIDROVIAS),
    ("rodovias-ferrovias", _RE_RODOVIAS_FERROVIAS),
]

# Palavras-âncora de conteúdo que NÃO devem ser confundidas com outro modal
# (ex.: "Aeroporto de Brasília" não é rodovia por conter "Brasília").
_ANCORAS_CONTEUDO = {
    "aeroportos": ["aeroporto", "aeroportos", "aeroportuario", "aerodromo"],
    "portos": ["porto", "portos", "portuario", "portuaria"],
    "hidrovias": ["hidrovia", "hidrovias", "hidroviaria", "eclusa"],
    "rodovias-ferrovias": ["rodovia", "rodovias", "ferrovia", "ferrovias",
                           "ferroviaria", "ferroviario", "rodoviaria"],
}


def classificar_modal(titulo, resumo="", categoria_fonte=None):
    """Classifica a matéria numa das 5 abas com prioridade fixa.

    Prioridade: Regulação & DOU -> Aeroportos -> Portos -> Hidrovias ->
    Rodovias & Ferrovias. A classificação é pelo CONTEÚDO (título+resumo),
    não pela categoria da fonte, para impedir vazamento entre abas.

    Exceção: se o título tem âncora forte de um modal específico (ex.:
    "Aeroporto", "Inframerica", "ANAC"), esse modal vence os demais fora de
    Regulação & DOU.
    """
    texto = _norm(" ".join([titulo or "", resumo or ""]))
    titulo_norm = _norm(titulo or "")

    # 1) Regulação & DOU (se o conteúdo tem termo de regulação/DOU explícito).
    for termo in _RE_REGULACAO:
        if _norm(termo) in texto:
            return "regulacao-dou"

    # 2) Aeroportos primeiro (prioridade fixa após Regulação).
    for termo in _RE_AEROPORTOS:
        if _norm(termo) in titulo_norm:
            return "aeroportos"

    # 3) Portos.
    for termo in _RE_PORTOS:
        if _norm(termo) in titulo_norm:
            return "portos"

    # 4) Hidrovias.
    for termo in _RE_HIDROVIAS:
        if _norm(termo) in titulo_norm:
            return "hidrovias"

    # 5) Rodovias & Ferrovias (por último, para não roubar os anteriores).
    for termo in _RE_RODOVIAS_FERROVIAS:
        if _norm(termo) in titulo_norm:
            return "rodovias-ferrovias"

    # Fallback: usa a categoria da fonte se válida.
    if categoria_fonte in ("portos", "aeroportos", "hidrovias",
                            "rodovias-ferrovias", "regulacao-dou"):
        return categoria_fonte

    # Último recurso: procura em resumo.
    for cat, termos in _ORDEM:
        for termo in termos:
            if _norm(termo) in texto:
                return cat
    return "rodovias-ferrovias"


# ---------------------------------------------------------------------------
# 4) Wrapper com teto por execução + 1 retry por item
# ---------------------------------------------------------------------------
def executar_com_teto(itens, fn_llm, teto=50):
    """Aplica fn_llm a até `teto` itens, com 1 retry por item.

    Nunca lança por falha de um item: registra 'erro' no resultado e continua.
    Retorna (processados, erros) com listas de resultados.
    """
    processados, erros = [], []
    for it in list(itens)[:teto]:
        resultado, ok = None, False
        for tentativa in range(2):  # 1 tentativa + 1 retry
            try:
                resultado = fn_llm(it)
                ok = True
                break
            except Exception as e:  # noqa: BLE001
                if tentativa == 1:
                    erros.append({"item": it, "erro": str(e)})
        if ok:
            processados.append({"item": it, "resultado": resultado})
    return processados, erros


# ---------------------------------------------------------------------------
# 5) Log de saúde no Obsidian (append Markdown)
# ---------------------------------------------------------------------------
SAUDE_PATH = Path(
    r"C:\Users\mathe\Documents\Obsidian\Magundes Vault\Hermes Vault\saude_pipelines.md"
)


def registrar_saude(pipeline, duracao_s, coletados, novos, enviados_llm,
                    erros, tokens_estimados, caminho=None):
    """Anexa uma linha à tabela Markdown de saúde do pipeline.

    Cria o arquivo com cabeçalho se ainda não existir.
    """
    p = Path(caminho) if caminho else SAUDE_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    criar_cabecalho = not p.exists()
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    dur = f"{duracao_s:.1f}s" if isinstance(duracao_s, (int, float)) else str(duracao_s)
    linha = (f"| {pipeline} | {agora} | {dur} | {coletados} | {novos} | "
             f"{enviados_llm} | {erros} | {tokens_estimados} |\n")
    try:
        with open(p, "a", encoding="utf-8") as f:
            if criar_cabecalho:
                f.write("# Saúde dos Pipelines\n\n")
                f.write("| Pipeline | Horário | Duração | Coletados | Novos | "
                        "Enviados LLM | Erros | Tokens est. |\n")
                f.write("|---|---|---|---|---|---|---|---|\n")
            else:
                # Garante que o conteúdo termina com newline antes de anexar.
                f.write("")
            f.write(linha)
    except OSError as e:
        print(f"[saude_pipelines] falha ao gravar: {e}")
        return None
    return p
