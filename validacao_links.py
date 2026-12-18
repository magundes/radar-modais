"""Validação de links e detecção de paywall — compartilhado entre os coletores.

- ``link_esta_no_ar(url)`` -> bool: HEAD com fallback GET em 403/405, timeout=5 s.
  Retorna False para status >= 400 ou exceção de rede (link fora do ar é descartado).
- ``tem_paywall(url)`` -> bool: domínio está na lista de veículos com paywall.
- ``DOMINIOS_PAYWALL``: conjunto de domínios conhecidos com paywall.

Usado por coletar_clipping.py (Radar do Eixo) e coletar_investimentos.py (Pregão Matinal).
"""

import urllib.request
from urllib.parse import urlparse

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

# Domínios com paywall (matéria fechada para não assinante).
DOMINIOS_PAYWALL = {
    "folha.uol.com.br",
    "www1.folha.uol.com.br",
    "estadao.com.br",
    "politica.estadao.com.br",
    "economia.estadao.com.br",
    "oglobo.globo.com",
    "blogs.oglobo.globo.com",
    "valor.globo.com",
    "valorinveste.globo.com",
    "valor.com.br",
    "gazetadopovo.com.br",
    "www.gazetadopovo.com.br",
    "neofeed.com.br",
    "braziljournal.com",
    "reset.com.br",
    "theintercept.com.br",
}


def _dominio(url):
    host = (urlparse(url or "").netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def tem_paywall(url):
    """True se a URL pertence a um domínio de paywall conhecido."""
    return _dominio(url) in DOMINIOS_PAYWALL


def link_esta_no_ar(url):
    """Checa se a URL responde sem erro (HEAD, fallback GET em 403/405).

    Status >= 400 ou qualquer exceção de rede => False (descarta o item).
    timeout=5 s.
    """
    if not url or not url.startswith("http"):
        return False
    try:
        # HEAD primeiro (mais barato).
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status < 400
        except urllib.error.HTTPError as e:
            code = getattr(e, "code", 0)
            # 403/405: servidor não aceita HEAD — tenta GET.
            if code in (403, 405):
                req2 = urllib.request.Request(url, method="GET", headers={"User-Agent": UA})
                with urllib.request.urlopen(req2, timeout=5) as resp:
                    return resp.status < 400
            return code < 400
    except Exception:
        return False
