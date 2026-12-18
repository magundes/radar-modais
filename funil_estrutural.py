#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Funil Estrutural — vocabulário editorial compartilhado pelos três portais:

- Radar Modais         (infra/logística: Portos-Aeroportos-Hidrovias-Rodovias/Ferrovias-Regulação)
- Radar do Eixo        (clipping Brasília: Poderes, Ministérios, Congresso, Judiciário, DOU)
- Pregão Matinal       (investimentos/macro/mercados)

Sequência rígida do funil (obrigatória, nesta ordem):

  Filtro 1 — Importância (fato estrutural concreto): só passa com fato novo —
    decisão formal, projeto de lei, resolução, edital, concessão, leilão, obra,
    marco regulatório, operação ou dado econômico relevante. Palavra genérica
    ("porto", "aeroporto", "rodovia") SEM fato estrutural junto NÃO aprova.

  Filtro 2 — Relevância (corte de ruído/linguiça): corta opinião/coluna sem fato
    novo, nota protocolar, homenagem, agenda social, trânsito comum, "saiba como",
    "veja fotos", "ao vivo", matéria requentada/duplicada (1 card por fato).

  Filtro 3 — Utilidade Pública / Etiquetagem e Ranking: classifica e ordena do
    maior para o menor score; quem combina marco legal/inovação/decisão formal
    (PL 743/2025 — eVTOL/carros voadores) sobe para a abertura (Hero).

Sem dependências externas. Normalização NFD + lowercase para casar acentos.
"""

import re
import unicodedata


def _norm(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


# Acrônimos/termos curtos que exigem fronteira de palavra (não casam dentro
# de outras palavras: "pac" não casa "impacto", "ci" não casa "ciência").
TERMOS_CURTOS = {
    "pac", "ccj", "ci", "mpor", "antaq", "anac", "antt", "dnit", "tcu",
    "ibama", "infraero", "saf", "pl", "fust",
}


# ---------------------------------------------------------------------------
# 1) INOVAÇÃO & MOBILIDADE AÉREA (regra de ouro PL 743/2025)
# ---------------------------------------------------------------------------
TERMOS_MOBILIDADE_AEREA = [
    "evtol",
    "carro voador",
    "carros voadores",
    "mobilidade aerea avancada",
    "aeronave eletrica",
    "vertiporto",
    "decolagem e pouso vertical",
    "decolagem e aterragem vertical",
    "drone de carga",
    "combustivel sustentavel de aviacao",
    "combustivel sustentavel",
    "pl 743",
    "pl743",
    "projeto de lei 743",
    "veiculo eletrico de decolagem",
]

# ---------------------------------------------------------------------------
# 2) REGULAÇÃO & LEGISLATIVO
# ---------------------------------------------------------------------------
TERMOS_REGULACAO_LEGISLATIVO = [
    "comissao de infraestrutura",
    "viação e transportes",
    "viacao e transportes",
    "carater terminativo",
    "caráter terminativo",
    "substitutivo",
    "marco regulatorio",
    "resolucao",
    "consulta publica",
    "audiencia publica",
    "edital",
    "acordao",
    "acórdão",
    "agencia senado",
    "agencia camara",
    "senado",
    "camara dos deputados",
    "plenario",
    "plenário",
    "ccj",
    "ci",
]

# ---------------------------------------------------------------------------
# 3) INFRAESTRUTURA & OPERAÇÃO — FATOS ESTRUTURAIS (concretos, qualificam)
# ---------------------------------------------------------------------------
TERMOS_INFRA_FATO = [
    "concessao",
    "leilao",
    "arrendamento",
    "dragagem",
    "calado",
    "eclusa",
    "derrocamento",
    "duplicacao",
    "ferrovia",
    "pedágio",
    "pedagio",
    "frete",
    "pac",
    "licenca ambiental",
    "licitacao",
    "obra",
    "terminal",
    "navegabilidade",
    "pavimentacao",
    "contorno",
    "viaduto",
    "travessia",
    "movimentacao de carga",
    "record de movimentacao",
]

# ---------------------------------------------------------------------------
# 3b) ENTIDADES / ÓRGÃOS DO SETOR (qualificam junto com fato, não isoladas)
# ---------------------------------------------------------------------------
TERMOS_ORGAOS = [
    "mpor",
    "ministério de portos e aeroportos",
    "ministerio de portos e aeroportos",
    "ministerio dos transportes",
    "ministério dos transportes",
    "antaq",
    "anac",
    "antt",
    "dnit",
    "infraero",
    "ibama",
    "tcu",
]

# ---------------------------------------------------------------------------
# 3c) PALAVRAS DE CONTEXTO GENÉRICO — NUNCA aprovam sozinhas (anti-linguiça)
# ---------------------------------------------------------------------------
TERMOS_CONTEXTO_GENERICO = [
    "porto",
    "aeroporto",
    "hidrovia",
    "rodovia",
    "estrada",
    "malha viaria",
    "aeroportuario",
    "portuario",
    "logistica",
    "carga",
    "transporte",
]

# ---------------------------------------------------------------------------
# 4) MERCADO & ECONOMIA (foco "mercado" — Pregão Matinal)
#    Fato econômico concreto qualifica: dado de mercado, decisão de banco
#    central, resultado, meta fiscal, índice, ação, cripto, commodity.
# ---------------------------------------------------------------------------
TERMOS_MERCADO_FATO = [
    "selic", "copom", "juros", "inflacao", "ipca", "pib", "dolar", "cambio",
    "bolsa", "b3", "ibovespa", "acao", "acoes", "dividendo", "fii", "fundo imobiliario",
    "bitcoin", "btc", "eth", "ethereum", "cripto", "criptomoeda", "stablecoin",
    "nvidia", "ia", "inteligencia artificial", "semicondutor", "chip",
    "commodity", "soja", "milho", "petroleo", "minerio", "safra",
    "balanca comercial", "exportacao", "importacao", "deficit", "superavit",
    "orcamento", "meta fiscal", "arcabouco", "leilao de titulos", "tesouro",
    "fusoes", "aquisicao", "ipo", "oferta publica", "recompra",
    "receita federal", "imposto", "taxacao", "tarifa", "subsidio",
    "lucro", "receita", "prejuizo", "balanco", "guidance", "projecao",
    "divida publica", "rating", "agencia de risco", "mercado de capitais",
]

# ---------------------------------------------------------------------------
# TERMOS DE DECISÃO FORMAL (bônus de abertura / Hero)
# ---------------------------------------------------------------------------
TERMOS_DECISAO_FORMAL = [
    "votação", "votacao", "aprovou", "aprova", "aprovação", "aprovacao",
    "assinou", "assina", "assinatura", "publicou", "publica",
    "comissao", "comissão", "resolucao", "resolução", "edital",
    "acordao", "acórdão", "deliberou", "deliberacao", "sancionou",
    "sancion", "vetou", "veto", "relator", "parecer",
    "projeto de lei", "medida provisoria",
]

# ---------------------------------------------------------------------------
# CORTE RÍGIDO DE RUÍDO (descarta eventuais protocolares/sociais)
# ---------------------------------------------------------------------------
TERMOS_RUIDO = [
    "homenagem", "homenageou", "posse", "cerimonia", "cerimônia",
    "coquetel", "aniversario", "aniversário", "falecimento", "obituario",
    "nota de pesar", "evento social", "solenidade", "congratula",
    "moção", "mocao", "diploma de honra", "titulo de cidadao",
    "acidente de transito", "engavetamento", "congestionamento da manha",
    "trajeto alternativo", "rodovia liberada apos acidente",
]

# ---------------------------------------------------------------------------
# TERMOS DE LINGUIÇA (corte editorial — matéria sem fato novo)
# ---------------------------------------------------------------------------
TERMOS_LINGUICA = [
    "opinião", "opiniao", "coluna", "analise do editor", "editorial",
    "saiba como", "saiba o que", "veja fotos", "veja o", "veja a",
    "veja como", "ao vivo", "confira", "lista de", "top 5", "top 10",
    "dicas para", "guia de", "pesquisa mostra o que", "o que esperar de",
    "bilhete", "leitor pergunta", "perguntas e respostas", "glossario",
    "curiosidades", "voce sabia", "mitos e verdades", "tudo o que voce precisa saber",
]


def _tem_qualquer(texto_norm, lista):
    for t in lista:
        tn = _norm(t).strip()
        if not tn:
            continue
        if tn in TERMOS_CURTOS or len(tn) <= 3:
            # Fronteira de palavra para acrônimos/termos curtos.
            if re.search(r"(?<![a-z0-9])" + re.escape(tn) + r"(?![a-z0-9])", texto_norm):
                return True
        elif tn in texto_norm:
            return True
    return False


def categorizar(titulo, resumo="", fonte=""):
    """Classifica o item nas famílias e separa fato estrutural de contexto genérico."""
    texto = _norm(" ".join([titulo or "", resumo or "", fonte or ""]))
    return {
        "mobilidade_aerea": _tem_qualquer(texto, TERMOS_MOBILIDADE_AEREA),
        "regulacao_legislativo": _tem_qualquer(texto, TERMOS_REGULACAO_LEGISLATIVO),
        "infra_fato": _tem_qualquer(texto, TERMOS_INFRA_FATO),
        "orgao": _tem_qualquer(texto, TERMOS_ORGAOS),
        "contexto_generico": _tem_qualquer(texto, TERMOS_CONTEXTO_GENERICO),
        "mercado_fato": _tem_qualquer(texto, TERMOS_MERCADO_FATO),
    }


def _categorias_flag(cats):
    """Compat: mantém chave 'infraestrutura' para quem ainda lê categorizar()."""
    infra = cats["infra_fato"] or cats["orgao"] or cats["contexto_generico"]
    return {"mobilidade_aerea": cats["mobilidade_aerea"],
            "regulacao_legislativo": cats["regulacao_legislativo"],
            "infraestrutura": infra}


def pontuar(titulo, resumo="", fonte="", foco="infra"):
    """Aplica o funil estrutural em sequência rígida.

    Retorna dict com score, aprovado, tag, categorias, eh_pl743, decisao,
    motivo (por que descartou, se descartou).
    """
    titulo = titulo or ""
    resumo = resumo or ""
    fonte = fonte or ""

    texto = " ".join([titulo, resumo, fonte])
    texto_norm = _norm(texto)
    titulo_norm = _norm(titulo)

    # --- FILTRO 2 (corte de ruído/linguiça) antes de pontuar ---
    if _tem_qualquer(texto_norm, TERMOS_RUIDO):
        return {"score": 0, "aprovado": False, "tag": None,
                "categorias": {}, "eh_pl743": False, "decisao": False,
                "motivo": "ruido"}
    if _tem_qualquer(texto_norm, TERMOS_LINGUICA):
        return {"score": 0, "aprovado": False, "tag": None,
                "categorias": {}, "eh_pl743": False, "decisao": False,
                "motivo": "linguica"}

    cats = categorizar(titulo, resumo, fonte)

    # --- FILTRO 1 (fato estrutural concreto obrigatório) ---
    # Palavra genérica (porto/aeroporto/rodovia) sozinha NÃO aprova.
    tem_fato = (cats["mobilidade_aerea"] or cats["infra_fato"]
                or cats["regulacao_legislativo"])
    # Órgão sozinho também não é fato — precisa de decisão/infra fato junto.
    tem_fato = tem_fato or (cats["orgao"] and cats["contexto_generico"])
    # Foco mercado: fato econômico concreto também qualifica.
    if foco == "mercado":
        tem_fato = tem_fato or cats["mercado_fato"]

    # Ajuste por foco: Radar Modais (infra) exige enraizamento em logística/
    # infraestrutura/aviação — fato legislativo puro (Senado+PL sem termo do
    # setor) não entra. Radar do Eixo (brasilia) aceita legislativo puro.
    if foco == "infra":
        eh_setor = (cats["infra_fato"] or cats["mobilidade_aerea"]
                    or cats["orgao"] or cats["contexto_generico"])
        if not eh_setor:
            return {"score": 0, "aprovado": False, "tag": None,
                    "categorias": _categorias_flag(cats), "eh_pl743": False,
                    "decisao": False, "motivo": "fora_do_setor"}

    if not tem_fato:
        return {"score": 0, "aprovado": False, "tag": None,
                "categorias": _categorias_flag(cats), "eh_pl743": False,
                "decisao": False, "motivo": "sem_fato_estrutural"}

    decisao = _tem_qualquer(texto_norm, TERMOS_DECISAO_FORMAL)
    eh_pl743 = cats["mobilidade_aerea"]

    # --- FILTRO 3 (score + ranking) ---
    w_mob, w_reg, w_inf = peso_por_foco(foco)

    score = 0
    if cats["mobilidade_aerea"]:
        score += w_mob
    if cats["regulacao_legislativo"]:
        score += w_reg
    if cats["infra_fato"]:
        score += w_inf
    elif cats["orgao"] or cats["contexto_generico"]:
        score += 2  # contexto/órgão pesa menos que fato concreto
    if cats["mercado_fato"]:
        score += 4  # fato econômico concreto (foco mercado)

    if decisao:
        score += 3
    if eh_pl743:
        score += 6  # regra de ouro: abertura / Hero

    # Tag editorial.
    if eh_pl743 or cats["mobilidade_aerea"]:
        tag = "INOVAÇÃO"
    elif any(k in texto_norm for k in ["concessao", "leilao", "arrendamento"]):
        tag = "CONCESSÃO"
    elif decisao and cats["regulacao_legislativo"] and not (cats["infra_fato"] or cats["orgao"]):
        tag = "REGULAÇÃO"
    elif cats["mercado_fato"] and not (cats["infra_fato"] or cats["orgao"]):
        tag = "MERCADO"
    elif decisao or cats["infra_fato"] or "obra" in texto_norm:
        tag = "IMPACTO OPERACIONAL"
    else:
        tag = "UTILIDADE PÚBLICA"

    return {"score": score, "aprovado": True, "tag": tag,
            "categorias": _categorias_flag(cats), "eh_pl743": eh_pl743,
            "decisao": decisao, "motivo": None}


def peso_por_foco(foco):
    """Pesos (mobilidade, regulação, infra) por foco editorial."""
    if foco == "mercado":
        # Pregão: infraestrutura com efeito econômico pesa; inovação/aérea pesa menos
        # mas PL 743 (novo marco) ainda é relevante como tese de investimento.
        return (4, 3, 5)
    if foco == "brasilia":
        # Radar do Eixo: regulação & legislativo dominam; infra entra com peso médio.
        return (3, 5, 3)
    # infra (Radar Modais): infraestrutura domina.
    return (4, 3, 5)
