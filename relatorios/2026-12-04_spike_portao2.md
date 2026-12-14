# Portão 2: spike de dados do Fundamental Front v2

2026-12-04 · Wharlie Bunger (Claude) · sem LLM nos dados, só fontes oficiais

## Resumo
- **As duas camadas de dados funcionam.** EUA pela SEC EDGAR e B3 pela CVM Dados Abertos, as duas na mesma representação: cada número tem a data em que ficou público.
- **Point-in-time sem vazamento nas 40 empresas.** Um dia antes da divulgação de um trimestre, ele não aparece.
- **A soma dos 4 trimestres bate com o anual publicado em 99% das conferências** (receita, EBIT, lucro, caixa operacional, últimos 3 anos). As 3 divergências que sobraram são reapresentações antigas (2023/2024) de até 2%.
- **PDF no Windows: 20 de 20 releases da B3 extraídos** com `pypdf` (Python puro, passa pelo Smart App Control). O FUND-BR **não** precisa começar no modo "sem texto".
- **Cobertura completa das métricas dos kill criteria:** 20/20 na B3 e 16/20 nos EUA. As 4 lacunas americanas são estruturais (detalhes abaixo), não bugs.
- **Nada do v1.2 foi alterado.** Tudo novo está em `desk/fundamental/`, `fund.py`, `tests/test_fundamental.py` e `requirements-fundamental.txt`. As 6 suítes do v1.2 continuam passando. O cache de preços do v1.2 é lido só em modo somente leitura (para os desdobramentos).

## O que foi construído
| Arquivo | O que faz |
|---|---|
| `desk/fundamental/facts.py` | Representação comum, trimestres (inclusive o 4º, derivado do anual), TTM contíguo, seleção point-in-time, métricas do vocabulário fechado |
| `desk/fundamental/edgar.py` | SEC `companyfacts` → fatos. Prioridade de tags, dívida composta, D&A em duas linhas, ações por classe |
| `desk/fundamental/cvm.py` | DFP/ITR/FCA → fatos. Data = `DT_RECEB`; consolidado ou individual; capex pela descrição; dívida sem arrendamento; ticker → CNPJ pela API de empresas listadas da B3 |
| `desk/fundamental/valuation.py` | Valor de mercado point-in-time (por classe na B3), earnings yield, FCF yield, P/L, EV/EBITDA |
| `desk/fundamental/releases.py` | IPE da CVM → release de resultado (PDF) → texto |
| `desk/fundamental/spike.py`, `fund.py` | Spike e CLI (`fund.py spike`, `fund.py metrics --history 8`) |
| `tests/test_fundamental.py` | 16 testes sem rede (incluem as regras de revisão, a âncora na B3 e o valor de mercado): acumulado → trimestre, TTM, point-in-time, reapresentação, prioridade de tag, desdobramento, escala de ações, capex, DRE zerada |

Métricas por trimestre, todas TTM: receita a/a, margem bruta, margem operacional, FCF, Dívida Líquida/EBITDA, ROIC, variação de ações a/a e recebíveis a/a menos receita a/a. As versões `_q` (só o trimestre) ficam para exibição. A série dos últimos 8 trimestres já serve para `consecutive_quarters`.

## O que o spike encontrou (e o que foi corrigido)
1. **Ticker → CNPJ pelo FCA é sujo.** A própria companhia preenche o código: a CSN informou "4030" e a Marfrig, "ADR". Troquei pela API de empresas listadas da B3 (raiz de 4 letras → CNPJ), com o FCA como reserva.
2. **A composição do capital da CVM mistura unidades e milhares,** às vezes na mesma empresa (Suzano em 2025-06). A série é harmonizada pela observação mais recente. Mesmo assim, a escala absoluta não é confiável em várias empresas (aviso `acoes_unidade_incerta`). **Para o valor de mercado, a contagem de ações tem que vir de outra fonte** (B3).
3. **Desdobramento parecia emissão.** A Sabesp mostrava +413% de ações (desdobramento de 1:5 em 2026-04-29). Agora `shares_yoy` é ajustado pelos eventos do cache do v1.2, e um salto acima de 50% sem evento recebe o aviso `acoes_salto_sem_evento` (ex.: CYRE3 +17% e AXIA3 +25% ficam abaixo do limite, mas vale conferir).
4. **DRE comparativa zerada.** A Sabesp publicou 2023 com zeros nos ITR de 2024. Um período com receita 0 agora é tratado como lacuna, nunca como zero.
5. **O RAD da CVM às vezes devolve a casca HTML em vez do PDF.** Agora há retry com backoff, e resposta que não é PDF não fica no cache.
6. **EDGAR:** MSFT, GOOGL, INTC e GILD publicam D&A em duas linhas, agora somadas. JNJ e NKE não têm linha de resultado operacional, então o EBIT vira LAIR + juros (aviso `ebit_aprox_*`). NKE e F têm várias classes de ação, então entra a média diluída do trimestre.
7. **Uma conferência independente:** o release da WEG diz receita de R$ 10.860,8 mi no 3T26, exatamente a conta 3.01 da CVM.

## Lacunas que ficam (EUA)
- **XOM:** o CIK atual só tem os 10-Q de 2026 no `companyfacts`, então não há anual e não há TTM. Provavelmente é uma nova entidade registrante, e o histórico precisa ser emendado com o CIK antecessor. Fica como item aberto, a conferir.
- **CAT e F:** dívida dividida entre a operação e o braço financeiro, sem tag padrão consolidada. DL/EBITDA e ROIC ficam vazios. Proposta: tratar como "não aplicável" nos screens e proibir kill criteria de alavancagem nesses nomes.
- **CAR:** capex de frota fora do padrão, sem margem bruta. Mesma proposta.
- **DIS:** não publica margem bruta (só "costs and expenses"). Margem bruta "não aplicável".
- **GILD:** EBITDA TTM negativo por baixa de P&D adquirido, então DL/EBITDA fica vazio. Decidido: com EBITDA ≤ 0, o kill criterion de DL/EBITDA vai para revisão (ver decisões).

## Decisões para você
1. ~~**DL/EBITDA com EBITDA ≤ 0**~~ **Decidido por você em 2026-12-04:** o predicado não vende mecanicamente. O caso vai para revisão obrigatória do autor, com decisão (MANTER / VENDER / TRIM) e `p` atualizado. Está implementado como o aviso `ebitda_nao_positivo` (GILD já dispara hoje) e registrado na Seção 5.3 do plano aprovado.
2. ~~**Métrica marcada com aviso**~~ **Decidido por você em 2026-12-04:** um disparo sobre métrica aproximada ou suspeita (EBIT aproximado em margem operacional, ROIC e DL/EBITDA; salto de ações sem evento) não vende sozinho e vai para a mesma revisão obrigatória do autor. Implementado em `kill_action()` (`desk/fundamental/facts.py`).
3. ~~**Empresas com braço financeiro**~~ **Decidido por você em 2026-12-04:** CAT, F e casos parecidos ficam no universo, sem métricas de alavancagem. Um kill criterion só pode usar métrica disponível na entrada (`predicate_allowed()`): CAT e F não podem usar DL/EBITDA, e CAR não pode usar margem bruta. (Depois da troca do ROIC para capital empregado, nos screens, CAT e F passaram a ter ROIC.)

## Próximos passos do Portão 2
1. ~~Valor de mercado, FCF yield e earnings yield~~ feito (seção abaixo).
2. Texto dos EUA: MD&A do 10-Q/10-K pelo `submissions` da SEC.
3. Universo inteiro (B3 não financeira e EUA sem financeiras/REITs/20-F), screens W e C e base rates mecânicas (12 meses, ≥ +5 p.p. sobre BOVA11/SPY).
4. Avaliador de kill criteria (predicados JSON) e ledger próprio `ledger/fundamental.jsonl`.
5. Red team da Carren sobre esta camada antes de ligar o MEC-FUND.

## Valor de mercado e múltiplos (Pool C)
`desk/fundamental/valuation.py`: preço do último pregão até a data, lido do cache do v1.2 em modo somente leitura, multiplicado pelas ações publicadas até a mesma data.
- **B3:** soma por classe, ON × preço da ON + PN × preço da PN (COTAHIST, preço bruto). As ações vêm da CVM sem tesouraria, e a escala absoluta é ancorada na contagem atual da API da B3 (fator 1 ou 1000).
- **EUA:** ações × preço do Yahoo. Esse preço vem ajustado por desdobramentos posteriores, então ele é devolvido ao preço bruto do dia antes de multiplicar. Sem isso, o valor de mercado histórico (para as base rates) sairia errado em 10× no caso da NVDA em 2024.
- **Métricas:** valor de mercado, earnings yield, FCF yield, P/L, EV e EV/EBITDA. Com `fund.py metrics --market BR --symbol WEGE3` saem todas para um ativo.

O que apareceu ao ligar o preço:
1. **Classe que parou de negociar.** As PN da AXIA têm o último preço em junho, mas a CVM ainda conta 449 mi de PN. Preço de classe com mais de 10 dias não entra: a classe usa o preço da outra, com aviso.
2. **Golden share.** A Sabesp tem 1 ação PN, do estado. Classe residual (menos de 1%) sem preço é ignorada, sem aviso.
3. **FCF que a operação não explica.** O FCF yield da Magalu saía em 244%, porque o caixa operacional era 6,5× o EBITDA (fluxo de recebíveis). Ela iria direto para o topo do Pool C por um artefato contábil. Novo aviso `fcf_descolado_do_lucro` quando caixa operacional / EBITDA fica fora de 0,2–2,0×. Hoje sinaliza MGLU3, RENT3 (frota no operacional), CYRE3 (terrenos e estoque de incorporação), RDOR3 e CSNA3. Baixas contábeis sem efeito caixa (INTC, GILD) não disparam. Pela sua decisão sobre métricas com aviso, um kill criterion de FCF nesses nomes vai para revisão.
4. **Lucro do controlador (conta 3.11.01) é preenchido de forma inconsistente:** a Sabesp põe zero no anual, e AXIA e Magalu têm a conta só em alguns períodos. Fica o lucro consolidado (3.11), que é consistente. Isso superestima um pouco o earnings yield de empresas com minoritários grandes.

**Proposta para os screens** (decidir quando forem construídos): no Pool C, empresa com `fcf_descolado_do_lucro` não pontua no componente de FCF yield, que fica "não aplicável" como as métricas de alavancagem.

## Tabelas do spike
Gerado por `fund.py spike --market all --as-of 2026-12-04`. "Anual = Σ trim." conta as conferências que bateram em 0,5%. "Hist." conta os trimestres com margem bruta TTM (de 8). "Lag" são os dias entre o fim do trimestre e a divulgação. Valor de mercado no último pregão do cache (03/12 na B3, 02/12 nos EUA).

ROIC = NOPAT / capital empregado (ativo − passivo circulante − caixa), definição adotada nos screens; substitui a versão por PL + dívida, que falhava em empresas sem dívida.

### US — 20 empresas, as_of 2026-12-04 (1 s)

| Ativo | Trim. | Lag (d) | Anual = Σ trim. | PIT | Hist. | Receita TTM a/a | Mg bruta | Mg op. | FCF TTM | DL/EBITDA | ROIC | Ações a/a | Valor de mercado | EY | FCF yield | EV/EBITDA | Faltando | Avisos |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AAPL | 2026-09-26 | 38 | 12/12 | ok | 8/8 | 15.1% | 48.8% | 33.0% | US$ 136.1 bi | 0.14 | 82.8% | -1.6% | US$ 5,100.1 bi | 2.6% | 2.7% | 29.88 | — | — |
| MSFT | 2026-09-30 | 28 | 12/12 | ok | 8/8 | 17.9% | 67.7% | 47.1% | US$ 60.0 bi | -0.14 | 27.2% | -0.1% | US$ 3,538.9 bi | 4.0% | 1.7% | 17.06 | — | — |
| NVDA | 2026-07-26 | 31 | 12/12 | ok | 8/8 | 83.4% | 74.7% | 65.2% | US$ 127.0 bi | 0.05 | 105.5% | -1.0% | US$ 3,656.5 bi | 5.3% | 3.5% | 18.22 | — | — |
| AMZN | 2026-09-30 | 30 | 30/30 | ok | 8/8 | 15.4% | 51.4% | 13.1% | US$ -46.9 bi | 0.36 | 12.4% | 1.2% | US$ 2,838.1 bi | 4.7% | -1.7% | 15.81 | — | — |
| GOOGL | 2026-09-30 | 29 | 12/12 | ok | 8/8 | 22.2% | 60.9% | 33.3% | US$ 19.7 bi | -0.75 | 27.3% | 1.8% | US$ 3,585.3 bi | 6.6% | 0.6% | 18.58 | — | — |
| KO | 2026-10-02 | 26 | 12/12 | ok | 8/8 | 7.1% | 62.3% | 30.0% | US$ 14.3 bi | 1.72 | 18.0% | 0.0% | US$ 406.9 bi | 3.6% | 3.5% | 26.59 | — | — |
| PG | 2026-09-30 | 22 | 12/12 | ok | 8/8 | 3.5% | 49.8% | 22.6% | US$ 15.3 bi | 1.02 | 20.7% | -0.8% | US$ 404.0 bi | 4.0% | 3.8% | 18.56 | — | — |
| JNJ | 2026-09-27 | 24 | 9/9 | ok | 8/8 | 7.8% | 67.6% | 18.8% | US$ 20.6 bi | 1.02 | 13.7% | 0.8% | US$ 644.0 bi | 2.5% | 3.2% | 25.04 | — | ebit_aprox_lair_mais_juros |
| XOM | 2026-09-30 | 33 | 0/0 | ok | 0/8 | — | — | — | US$ — | — | — | -3.3% | US$ 665.2 bi | — | — | — | revenue_ttm_yoy, gross_margin, operating_margin, fcf_ttm, net_debt_ebitda, roic, receivables_minus_revenue_yoy, ebitda_ttm, net_income_ttm, earnings_yield, fcf_yield | — |
| CAT | 2026-09-30 | 35 | 12/12 | ok | 8/8 | 20.3% | 34.8% | 18.3% | US$ 11.3 bi | — | 20.3% | -2.2% | US$ 268.2 bi | 4.4% | 4.2% | — | net_debt_ebitda | — |
| HD | 2026-11-01 | 19 | 12/12 | ok | 8/8 | 3.0% | 33.0% | 12.4% | US$ 15.1 bi | 2.05 | 22.4% | 0.3% | US$ 355.6 bi | 4.0% | 4.2% | 16.46 | — | — |
| NKE | 2026-08-31 | 32 | 9/9 | ok | 8/8 | -1.2% | 43.1% | 8.5% | US$ 2.1 bi | 0.21 | 15.9% | 0.4% | US$ 52.6 bi | 5.9% | 4.0% | 11.53 | — | ebit_aprox_lair |
| COST | 2026-08-30 | 38 | 12/12 | ok | 8/8 | 10.1% | 12.8% | 3.9% | US$ 9.4 bi | -1.05 | 38.1% | 0.0% | US$ 483.1 bi | 1.9% | 1.9% | 32.59 | — | — |
| ADBE | 2026-08-28 | 25 | 12/12 | ok | 8/8 | 12.0% | 89.3% | 35.7% | US$ 10.6 bi | -0.09 | 55.9% | -6.9% | US$ 86.7 bi | 8.4% | 12.2% | 8.55 | — | — |
| INTC | 2026-09-26 | 34 | 12/12 | ok | 8/8 | 12.1% | 39.9% | 2.9% | US$ 3.8 bi | -0.27 | 1.0% | 11.4% | US$ 321.6 bi | -3.7% | 1.2% | 22.09 | — | — |
| F | 2026-09-30 | 29 | 12/12 | ok | 8/8 | -1.4% | 8.4% | -3.8% | US$ 5.1 bi | — | -3.9% | 0.7% | US$ 46.8 bi | -16.6% | 11.0% | — | net_debt_ebitda | — |
| DIS | 2026-10-03 | 45 | 12/12 | ok | 0/8 | 8.4% | — | 19.3% | US$ 10.6 bi | 1.49 | 9.2% | 0.0% | US$ 224.3 bi | 4.4% | 4.7% | 10.35 | gross_margin | — |
| GILD | 2026-09-30 | 30 | 12/12 | ok | 8/8 | 6.5% | 79.9% | -7.6% | US$ 13.8 bi | — | -5.2% | -0.1% | US$ 216.1 bi | -1.8% | 6.4% | — | net_debt_ebitda | ebitda_nao_positivo |
| ALKS | 2026-09-30 | 34 | 12/12 | ok | 8/8 | 15.3% | 82.9% | 3.7% | US$ 227.4 mi | 5.22 | 2.7% | 1.8% | US$ 8.7 bi | -0.0% | 2.6% | 65.44 | — | — |
| CAR | 2026-09-30 | 35 | 9/9 | ok | 0/8 | -0.6% | — | -2.3% | US$ — | — | -0.7% | 0.3% | US$ 5.1 bi | -16.0% | — | — | gross_margin, fcf_ttm, net_debt_ebitda, ebitda_ttm, fcf_yield | ebit_aprox_lair_mais_juros |

### BR — 20 empresas, as_of 2026-12-04 (6 s)

| Ativo | Trim. | Lag (d) | Anual = Σ trim. | PIT | Hist. | Receita TTM a/a | Mg bruta | Mg op. | FCF TTM | DL/EBITDA | ROIC | Ações a/a | Valor de mercado | EY | FCF yield | EV/EBITDA | Faltando | Avisos |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PETR4 | 2026-09-30 | 41 | 12/12 | ok | 8/8 | 20.0% | 52.1% | 34.2% | R$ 112.3 bi | 0.24 | 14.5% | 0.0% | R$ 572.1 bi | 24.6% | 19.6% | 2.22 | — | — |
| VALE3 | 2026-09-30 | 29 | 12/12 | ok | 8/8 | 1.2% | 32.1% | 11.7% | R$ 18.1 bi | 1.48 | 4.5% | -4.6% | R$ 235.2 bi | 0.2% | 7.7% | 6.87 | — | — |
| EMBJ3 | 2026-09-30 | 41 | 12/12 | ok | 8/8 | 9.8% | 18.4% | 9.5% | R$ 4.1 bi | -0.25 | 10.9% | 0.6% | R$ 79.4 bi | 2.7% | 5.2% | 13.71 | — | — |
| SBSP3 | 2026-09-30 | 36 | 12/12 | ok | 8/8 | 20.0% | 36.9% | 32.9% | R$ -10.6 bi | 2.27 | 12.9% | -0.5% | R$ 100.7 bi | 7.2% | -10.5% | 8.42 | — | — |
| AXIA3 | 2026-09-30 | 35 | 12/12 | ok | 8/8 | 4.6% | 46.9% | 37.3% | R$ 13.6 bi | 2.18 | 5.1% | 25.5% | R$ 138.3 bi | 13.5% | 9.8% | 8.58 | — | preco_pn_substituido_pela_on |
| PRIO3 | 2026-09-30 | 35 | 10/12 | ok | 8/8 | 82.7% | 39.3% | 36.3% | R$ 8.1 bi | 1.07 | 16.8% | -2.3% | R$ 48.7 bi | 12.6% | 16.6% | 4.00 | — | — |
| MGLU3 | 2026-09-30 | 40 | 12/12 | ok | 8/8 | -0.4% | 29.9% | 4.4% | R$ 18.8 bi | 1.04 | 5.7% | 0.1% | R$ 7.7 bi | -0.1% | 244.0% | 3.61 | — | fcf_descolado_do_lucro |
| ABEV3 | 2026-09-30 | 29 | 12/12 | ok | 8/8 | -1.6% | 51.8% | 26.3% | R$ 24.7 bi | -0.65 | 22.8% | -1.1% | R$ 246.2 bi | 6.6% | 10.0% | 7.67 | — | — |
| WEGE3 | 2026-09-30 | 21 | 12/12 | ok | 8/8 | -1.6% | 33.0% | 19.4% | R$ 3.0 bi | -0.29 | 32.9% | 0.0% | R$ 205.4 bi | 3.3% | 1.5% | 22.65 | — | — |
| SUZB3 | 2026-09-30 | 36 | 12/12 | ok | 8/8 | 2.0% | 26.7% | 18.6% | R$ 12.9 bi | 3.41 | 4.8% | -0.4% | R$ 64.1 bi | 13.0% | 20.1% | 6.27 | — | — |
| RENT3 | 2026-09-30 | 36 | 12/12 | ok | 8/8 | 17.9% | 28.1% | 20.8% | R$ -475.2 mi | 2.17 | 13.6% | 4.8% | R$ 32.4 bi | 13.2% | -1.5% | 4.25 | — | fcf_descolado_do_lucro |
| GGBR4 | 2026-09-30 | 26 | 12/12 | ok | 8/8 | 0.8% | 14.7% | 8.7% | R$ 3.9 bi | 0.79 | 5.4% | -1.2% | R$ 46.6 bi | 5.9% | 8.4% | 5.55 | — | — |
| RDOR3 | 2026-09-30 | 43 | 12/12 | ok | 8/8 | 8.2% | 24.1% | 19.4% | R$ -1.1 bi | 0.53 | 18.2% | -1.5% | R$ 84.2 bi | 5.8% | -1.3% | 6.93 | — | fcf_descolado_do_lucro |
| LREN3 | 2026-09-30 | 36 | 12/12 | ok | 8/8 | 2.1% | 62.0% | 11.0% | R$ 2.2 bi | -0.38 | 14.4% | -4.3% | R$ 8.6 bi | 17.0% | 26.1% | 2.43 | — | — |
| VIVT3 | 2026-09-30 | 41 | 12/12 | ok | 8/8 | 7.3% | 45.7% | 18.0% | R$ 10.7 bi | -0.09 | 10.3% | -0.3% | R$ 111.1 bi | 6.5% | 9.6% | 4.09 | — | — |
| RADL3 | 2026-09-30 | 34 | 12/12 | ok | 8/8 | 18.3% | 30.9% | 6.2% | R$ 964.9 mi | 0.56 | 18.8% | 0.1% | R$ 29.1 bi | 4.4% | 3.3% | 6.27 | — | — |
| TOTS3 | 2026-09-30 | 35 | 11/12 | ok | 8/8 | 32.6% | 71.0% | 19.2% | R$ 828.3 mi | 1.68 | 14.9% | -4.2% | R$ 18.8 bi | 7.6% | 4.4% | 12.06 | — | — |
| CYRE3 | 2026-09-30 | 43 | 12/12 | ok | 8/8 | 16.4% | 33.3% | 21.2% | R$ -408.8 mi | 2.13 | 11.1% | 17.2% | R$ 8.7 bi | 26.0% | -4.7% | 5.86 | — | fcf_descolado_do_lucro |
| CSNA3 | 2026-09-30 | 43 | 12/12 | ok | 8/8 | -3.6% | 26.1% | 2.4% | R$ -7.3 bi | 7.63 | 1.2% | 0.0% | R$ 4.6 bi | -71.6% | -159.1% | 8.47 | — | fcf_descolado_do_lucro |
| MBRF3 | 2026-09-30 | 43 | 12/12 | ok | 8/8 | 2.0% | 12.3% | 3.7% | R$ 6.3 bi | 3.57 | 6.0% | -4.2% | R$ 24.1 bi | 0.8% | 26.3% | 5.46 | — | — |

Divergências soma × anual:

- PRIO3: revenue 2023-12-31: soma 12,166,849,000 × anual 11,905,041,000
- PRIO3: net_income 2024-12-31: soma 10,357,476,000 × anual 10,301,606,000
- TOTS3: revenue 2023-12-31: soma 4,467,744,000 × anual 4,440,443,000

Receita trimestral fora de 0,55–1,8× os vizinhos (conferir na fonte):

- EMBJ3: 2024-03-31 (0.47× vizinhos)
- SBSP3: 2024-09-30 (1.91× vizinhos)
