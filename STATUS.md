# STATUS.md — Radar Modais

Radar editorial focado em infraestrutura e logística — Portos, Aeroportos,
Hidrovias (MPor) + Rodovias e Ferrovias (Ministério dos Transportes) — parte
do ecossistema Radar do Eixo / Pregão Matinal.

## Arquitetura

`coletor.py` (coleta real RSS/Atom/HTTP) → funil de 3 filtros (zero token) →
`validacao_links.py` (validação HTTP + paywall) → `template_base.html` →
`index.html` (GitHub Pages).

Coleta **real**, sem mock hardcoded: cada fonte é consultada via RSS/Atom ou
HTTP com timeout=8 s e tratamento de erro por fonte. Fonte que falha retorna
lista vazia — nunca injeta conteúdo de exemplo.

## Abas (5, navegação sticky)

1. **Portos**
2. **Aeroportos**
3. **Hidrovias**
4. **Rodovias & Ferrovias**
5. **Regulação & DOU**

Cada aba corresponde a um `<section class="tab-content">`; a busca é
client-side (filtra por título, resumo e fonte) e há toggle claro/escuro.

## Fontes ativas (coleta real, HTTP 200 em 18/12/2026)

| Fonte | Categoria | Feed |
|---|---|---|
| Portos e Navios | portos | https://www.portosenavios.com.br/rss |
| Aeroflap | aeroportos | https://www.aeroflap.com.br/feed/ |
| Aero Magazine | aeroportos | https://aeromagazine.uol.com.br/feed/ |
| G1 Economia | rodovias-ferrovias | https://g1.globo.com/rss/g1/economia/ |
| InfoMoney | rodovias-ferrovias | https://www.infomoney.com.br/feed/ |
| Agência Brasil (EBC) | regulacao-dou | https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml |
| Agência Senado | regulacao-dou | https://www12.senado.leg.br/noticias/feed/todasnoticias/RSS |
| Agência Câmara | regulacao-dou | https://www.camara.leg.br/noticias/rss/dinamico/ultimas-noticias |

Fontes testadas e **removidas** (não são RSS utilizável via HTTP simples):
- Guia Marítimo (`/feed/` retorna HTML, não XML).
- ANTT (`/rss` retorna corpo vazio).
- DOU / in.gov.br (HTTP 403 — exige captcha/JS).
- Porto Gente (`/rss` 404).

## Funil de 3 filtros

Expandido com o vocabulário estrutural compartilhado em `funil_estrutural.py`
(importado pelos 3 coletores: Radar Modais, Radar do Eixo e Pregão Matinal):

- **Filtro 1 — Importância**: pontua fatos estruturais em três famílias
  (infraestrutura/operação, regulação/legislativo, inovação & mobilidade aérea).
- **Filtro 2 — Relevância**: exige termo-chave do setor no título ou resumo;
  bônus alto quando combina *fato estrutural* + *decisão formal* (comissão,
  votação, resolução, edital, acórdão ou assinatura).
- **Filtro 3 — Utilidade Pública**: etiqueta com `CONCESSÃO`, `REGULAÇÃO`,
  `IMPACTO OPERACIONAL`, `INOVAÇÃO` ou `UTILIDADE PÚBLICA`.

**Regra de ouro (PL 743/2025):** eVTOL / carro voador / mobilidade aérea
avançada / vertiporto / SAF recebem bônus de abertura (score alto, tag
INOVAÇÃO) nos três focos — validado contra o título
"Uso de carros voadores no transporte urbano avança no Senado" (PL 743/2025).

**Corte rígido de ruído:** descarta evento protocolar, homenagem, nota social,
posse, cerimônia e trânsito comum; duplicatas agrupadas em 1 card.

## Confiabilidade

- **Validação HTTP**: `link_esta_no_ar()` (HEAD com fallback GET em 403/405,
  timeout=5 s) — descarta link com status >= 400 ou erro de rede.
- **Paywall**: `tem_paywall()` marca domínio fechado com selo discreto
  `Assinante` (contraste AA nos dois temas).

## Pipeline (pipeline_utils.py)

- **Idempotência**: `data/state.json` guarda até 3.000 hashes (SHA-256 curto de
  URL + título normalizado); segunda execução marca itens como repetidos.
- **Staging**: `data/staging/radar-modais_YYYY-MM-DD.json` (coleta em disco).
- **Classificação por conteúdo**: `classificar_modal(titulo, resumo)` com
  prioridade fixa Regulação & DOU → Aeroportos → Portos → Hidrovias → Rodovias &
  Ferrovias (impede vazamento entre abas; ex.: "Aeroporto de Brasília" cai em
  Aeroportos, não em Rodovias).
- **Teto/retry**: `executar_com_teto(itens, fn_llm, teto)` com 1 retry por item.
- **Saúde**: append em `Hermes Vault/saude_pipelines.md` (pipeline, horário,
  duração, coletados, novos, enviados LLM, erros, tokens est.).
- `data/` está no `.gitignore` (estado local, não versionado).

## Regras que não podem quebrar

1. `validacao_links.py` deve permanecer **idêntico** (hash) ao de `Scripts/`.
2. Zero mock, zero placeholder `INJECTED_`, zero "Exemplo" no `index.html`.
3. `py_compile` sem erro em `coletor.py` e `validacao_links.py`.
4. 5 `tab-content` + 5 `switchTab` no `index.html`.
5. 100% dos links aprovados validados com HTTP < 400.
6. `--no-email` (argparse) desativa envio de newsletter.
7. `funil_estrutural.py` e `validacao_links.py` não são editados por ajustes de UI/pipeline.
