# Base rates — EUA

Gerado por `desk.py base-rates --market US` em 2026-12-02. Setups: `base_rates/SETUPS.md` v1. Sinais de 2021-01-01 a 2026-12-02.

**Como ler:** p = frequência com que o alvo veio antes do stop e do time stop; entre colchetes, intervalo de 90% (bootstrap em blocos de 3 semanas); N = trades simulados. ⚠ = N < 30, não usar sem justificativa. Use a célula do seu regime e tier no ticket e declare o ajuste.

**Viés de sobrevivência:** os EUA só têm ativos listados hoje. A coluna *p ajustado* aplica o haircut medido na B3 (todos os ativos × só sobreviventes), apenas quando ele reduz a taxa.

## Setup W — Wharlie — rompimento (m = 2.0 ATR)

| Regime | Tier | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 |
|---|---|---|---|---|---|
| Índice > MM200 | ≥ US$100 mi | 47% [43–50] (N=2080) | 33% [30–36] (N=2073) | 23% [20–25] (N=2071) | 9% [8–11] (N=2063) |
| Índice > MM200 | US$15–100 mi | 46% [43–49] (N=3161) | 33% [30–36] (N=3152) | 23% [20–26] (N=3150) | 10% [8–11] (N=3147) |
| Índice > MM200 | Todos | 46% [43–49] (N=5241) | 33% [30–36] (N=5225) | 23% [20–25] (N=5221) | 10% [8–11] (N=5210) |
| Índice < MM200 | ≥ US$100 mi | 41% [35–49] (N=356) | 24% [19–33] (N=356) | 16% [11–26] (N=356) | 6% [3–13] (N=356) |
| Índice < MM200 | US$15–100 mi | 47% [43–52] (N=619) | 29% [24–35] (N=619) | 18% [15–23] (N=619) | 5% [3–7] (N=619) |
| Índice < MM200 | Todos | 45% [41–51] (N=975) | 27% [22–34] (N=975) | 18% [13–24] (N=975) | 5% [3–9] (N=975) |
| Todos | ≥ US$100 mi | 46% [42–49] (N=2436) | 32% [29–35] (N=2429) | 22% [19–25] (N=2427) | 9% [7–10] (N=2419) |
| Todos | US$15–100 mi | 46% [43–49] (N=3780) | 32% [29–35] (N=3771) | 22% [19–25] (N=3769) | 9% [7–10] (N=3766) |
| Todos | Todos | 46% [43–49] (N=6216) | 32% [29–35] (N=6200) | 22% [20–24] (N=6196) | 9% [8–10] (N=6185) |

p ajustado por sobrevivência (todos os regimes):

| Tier | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 |
|---|---|---|---|---|
| ≥ US$100 mi | 45% (haircut -0.6 pp) | 32% (haircut -0.5 pp) | 21% (haircut -0.9 pp) | 9% (haircut -0.3 pp) |
| US$15–100 mi | 43% (haircut -3.0 pp) | 30% (haircut -2.0 pp) | 21% (haircut -1.2 pp) | 8% (haircut -1.4 pp) |

Expectancy líquida de custos (R médio por trade), todos os regimes e tiers:

| m | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 | time stops (R:R 2) |
|---|---|---|---|---|---|
| 1.5 | -0.09R | -0.11R | -0.11R | -0.10R | 8% saem no tempo, média +0.46R |
| 2 | -0.07R | -0.06R | -0.05R | -0.06R | 23% saem no tempo, média +0.44R |
| 3 | -0.02R | -0.01R | -0.02R | -0.01R | 53% saem no tempo, média +0.34R |

Admissão (EV ≥ +0,2R), m = 2, todos os regimes e tiers. *Conservadora* = regra atual (todo não-alvo = −1R); *empírica* = não-alvo vale o R médio observado (L̄).

| R:R | p histórico | L̄ (R médio do não-alvo) | p mínimo conservadora | p mínimo empírica |
|---|---|---|---|---|
| 1 | 46% | -0.97R | 60% (+14 pp) | 59% (+14 pp) |
| 1.5 | 32% | -0.81R | 48% (+16 pp) | 44% (+12 pp) |
| 2 | 22% | -0.64R | 40% (+18 pp) | 32% (+10 pp) |
| 3 | 9% | -0.36R | 30% (+21 pp) | 17% (+8 pp) |

## Setup C — Carren — recuo em tendência (m = 2.0 ATR)

| Regime | Tier | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 |
|---|---|---|---|---|---|
| Índice > MM200 | ≥ US$100 mi | 45% [42–49] (N=8179) | 32% [29–35] (N=8168) | 22% [19–24] (N=8165) | 9% [8–11] (N=8161) |
| Índice > MM200 | US$15–100 mi | 46% [42–49] (N=11734) | 33% [29–36] (N=11724) | 23% [20–26] (N=11721) | 10% [8–12] (N=11715) |
| Índice > MM200 | Todos | 46% [42–49] (N=19913) | 33% [29–36] (N=19892) | 22% [20–25] (N=19886) | 10% [8–12] (N=19876) |
| Índice < MM200 | ≥ US$100 mi | 50% [43–56] (N=1049) | 30% [24–36] (N=1034) | 18% [14–23] (N=1031) | 6% [4–8] (N=1030) |
| Índice < MM200 | US$15–100 mi | 49% [44–54] (N=1370) | 32% [27–36] (N=1356) | 20% [16–25] (N=1353) | 7% [5–9] (N=1352) |
| Índice < MM200 | Todos | 49% [44–55] (N=2419) | 31% [26–36] (N=2390) | 19% [15–24] (N=2384) | 7% [5–8] (N=2382) |
| Todos | ≥ US$100 mi | 46% [43–49] (N=9228) | 32% [29–35] (N=9202) | 21% [19–24] (N=9196) | 9% [7–10] (N=9191) |
| Todos | US$15–100 mi | 46% [42–50] (N=13104) | 33% [29–36] (N=13080) | 23% [20–26] (N=13074) | 10% [8–12] (N=13067) |
| Todos | Todos | 46% [43–49] (N=22332) | 32% [29–36] (N=22282) | 22% [19–25] (N=22270) | 9% [8–11] (N=22258) |

p ajustado por sobrevivência (todos os regimes):

| Tier | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 |
|---|---|---|---|---|
| ≥ US$100 mi | 46% (haircut +0.0 pp) | 32% (haircut +0.0 pp) | 21% (haircut +0.0 pp) | 9% (haircut +0.0 pp) |
| US$15–100 mi | 46% (haircut +0.0 pp) | 33% (haircut +0.0 pp) | 23% (haircut +0.0 pp) | 10% (haircut -0.2 pp) |

Expectancy líquida de custos (R médio por trade), todos os regimes e tiers:

| m | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 | time stops (R:R 2) |
|---|---|---|---|---|---|
| 1.5 | -0.08R | -0.07R | -0.07R | -0.06R | 10% saem no tempo, média +0.47R |
| 2 | -0.05R | -0.04R | -0.04R | -0.03R | 24% saem no tempo, média +0.44R |
| 3 | -0.01R | -0.01R | -0.00R | +0.00R | 53% saem no tempo, média +0.35R |

Admissão (EV ≥ +0,2R), m = 2, todos os regimes e tiers. *Conservadora* = regra atual (todo não-alvo = −1R); *empírica* = não-alvo vale o R médio observado (L̄).

| R:R | p histórico | L̄ (R médio do não-alvo) | p mínimo conservadora | p mínimo empírica |
|---|---|---|---|---|
| 1 | 46% | -0.96R | 60% (+14 pp) | 59% (+13 pp) |
| 1.5 | 32% | -0.79R | 48% (+16 pp) | 43% (+11 pp) |
| 2 | 22% | -0.62R | 40% (+18 pp) | 31% (+9 pp) |
| 3 | 9% | -0.35R | 30% (+21 pp) | 16% (+7 pp) |

## Notas

- 4142 ativos listados hoje (com viés de sobrevivência; ver p ajustado).
- Preço mínimo checado com preço ajustado por desdobramento.

Tabela completa (todas as combinações de m, k, regime e tier): `base_rates/base_rates_US.csv`.
