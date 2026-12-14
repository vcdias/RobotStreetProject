# Definição mecânica dos setups — v1 (validada por Wharlie e Carren, 2026-12-02)

Esta é a versão *mecânica* de cada estratégia, usada para calcular as taxas históricas (`base_rates`) e, depois, o Baseline Mecânico. No live, cada trader pode filtrar e julgar, mas o ticket tem que citar a célula de base rate da versão mecânica.

Histórico: v0 escrito pelo Wharlie; v1 incorpora a revisão da Carren (`brainstorm/02f_gemini_setups.md`). Única divergência: a Carren propôs teto de exaustão de 2,5 ATR no Setup W; ficou 3 ATR.

## Convenções comuns
- **Sinal:** no fechamento do último pregão da semana. Entrada na abertura do pregão seguinte.
- **Universo point-in-time:** elegível *na data do sinal*: preço, ADTV20, negociado em 20/20 pregões, histórico ≥ 1 ano, classe permitida (Rulebook, Seção 4).
- **Fora dos base rates por enquanto:** FIIs (o COTAHIST não ajusta rendimentos mensais e a queda na data-ex geraria stops falsos). Ficam pendentes até haver série ajustada.
- **ATR:** média de 14 pregões do true range, na data do sinal.
- **Níveis fixos a partir do fechamento do sinal (P0)**, como no ticket:
  - stop = P0 − m × ATR
  - alvo = P0 + k × m × ATR (k = R:R nominal)
- **Entrada pulada (fora da amostra):** abertura fora da banda do setup, abertura ≤ stop ou abertura ≥ alvo.
- **Saída:** mínima toca o stop → stop (abertura abaixo do stop → sai na abertura); máxima toca o alvo → alvo (abertura acima do alvo → sai na abertura); stop e alvo no mesmo dia → stop; time stop no fechamento do 25º pregão do ativo. Ativo deslistado durante o trade → sai no último fechamento, outcome 0.
- **Outcome:** 1 se o alvo veio primeiro; 0 se stop, time stop ou deslistagem.
- **R realizado** = (saída − entrada) / (entrada − stop), líquido dos custos por lado da Seção 8 (escalonados por ADTV).
- **Grade:** m ∈ {1,5; 2; 3}, k ∈ {1; 1,5; 2; 3}.
- **Células:** setup × mercado × regime (índice acima/abaixo da MM200: BOVA11 / SPY) × tier de liquidez (ADTV20 na data do sinal; B3: R$15–50 mi e ≥ R$50 mi; EUA: US$15–100 mi e ≥ US$100 mi).
- **Um sinal por ativo por vez:** enquanto o trade padrão do setup (m padrão, k = 2) estiver aberto, sinais novos daquele ativo são ignorados.

## Setup W — Wharlie Bunger: rompimento (momentum)
Sinal no fechamento da semana (dia t) quando:
1. **Rompimento recente:** em algum dos 3 últimos pregões (j ∈ {t−2, t−1, t}), fechamento_j > máxima dos 20 pregões anteriores a j.
2. **Volume no rompimento:** volume financeiro do dia j ≥ 1,5 × média dos 20 pregões anteriores a j.
3. **Segurou o rompimento:** fechamento_t > o nível rompido (máxima dos 20 pregões anteriores a j).
4. **Tendência:** fechamento_t > MM50.
5. **Força no fechamento:** máxima_t > mínima_t e (C − L) / (H − L) ≥ 0,67 no dia t.
6. **Sem exaustão:** fechamento_t − MM20 ≤ 3 × ATR.

Banda de entrada: [P0 − 0,5 × ATR, P0 + 0,5 × ATR]. m padrão: 2.

## Setup C — Carren Muffet: recuo dentro de tendência (reversão à média)
Sinal no fechamento da semana (dia t) quando:
1. **Tendência de alta:** fechamento > MM200 e MM50 > MM200.
2. **Recuo medido em ATR:** fechamento < MM20 e (máxima dos últimos 20 pregões − fechamento) ≥ 1,5 × ATR.
3. **Zona de suporte:** MM50 − 1,0 × ATR ≤ fechamento ≤ MM50 + 1,5 × ATR.
4. **Semana negativa sem clímax:** fechamento_t < fechamento_{t−5} e volume financeiro_t ≤ 2,0 × média de 20 pregões.

Banda de entrada: [P0 − 0,5 × ATR, P0 + 0,3 × ATR]. m padrão: 2.

## Tratamento de dados
- **B3:** COTAHIST oficial 2020–2026, *incluindo deslistados* (sem viés de sobrevivência). Preços brutos. Desdobramentos, grupamentos e bonificações:
  - ativos que ainda existem: eventos de desdobramento/bonificação do Yahoo;
  - deslistados (sem Yahoo): detector por salto de abertura ≥ 40% com razão próxima de uma fração simples. Bonificações pequenas de deslistados podem escapar (limitação conhecida).
  - Proventos em dinheiro **não** são ajustados → viés conservador (a queda na data-ex torna o stop um pouco mais provável).
- **EUA:** Yahoo, só ativos listados hoje (com viés de sobrevivência). Preços ajustados por desdobramento. O filtro de preço mínimo usa o preço ajustado (pode deixar entrar ativos que, na época, valiam mais; efeito pequeno em ativos líquidos).
- **Haircut de sobrevivência:** a B3 é calculada com todos os ativos e só com os que existem hoje. A diferença em pp, por setup e tier, é aplicada às taxas dos EUA **somente quando reduz a taxa** (nunca infla). Os EUA são reportados bruto e ajustado.

## Estatística
- Intervalo de 90% por **bootstrap em blocos de 3 semanas** (os trades duram até 25 pregões e se sobrepõem).
- Toda célula mostra N e o número de semanas distintas. N < 30: alerta, não usar sem justificativa.
- Também: R médio realizado nos time stops, expectancy em R (líquida de custos) e % de entradas puladas.
