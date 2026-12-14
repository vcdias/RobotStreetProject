# Base rates — B3

Gerado por `desk.py base-rates --market BR` em 2026-12-02. Setups: `base_rates/SETUPS.md` v1. Sinais de 2021-01-01 a 2026-12-01.

**Como ler:** p = frequência com que o alvo veio antes do stop e do time stop; entre colchetes, intervalo de 90% (bootstrap em blocos de 3 semanas); N = trades simulados. ⚠ = N < 30, não usar sem justificativa. Use a célula do seu regime e tier no ticket e declare o ajuste.

## Setup W — Wharlie — rompimento (m = 2.0 ATR)

| Regime | Tier | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 |
|---|---|---|---|---|---|
| Índice > MM200 | ≥ R$50 mi | 47% [40–54] (N=285) | 32% [27–38] (N=285) | 21% [17–26] (N=285) | 7% [4–10] (N=285) |
| Índice > MM200 | R$15–50 mi | 46% [40–52] (N=190) | 34% [28–40] (N=190) | 26% [21–33] (N=190) | 12% [8–16] (N=190) |
| Índice > MM200 | Todos | 47% [41–52] (N=475) | 33% [28–38] (N=475) | 23% [19–27] (N=475) | 9% [6–12] (N=475) |
| Índice < MM200 | ≥ R$50 mi | 49% [32–61] (N=63) | 37% [21–48] (N=63) | 22% [7–35] (N=63) | 6% [0–12] (N=63) |
| Índice < MM200 | R$15–50 mi | 49% [34–62] (N=41) | 34% [21–49] (N=41) | 27% [12–44] (N=41) | 15% [3–29] (N=41) |
| Índice < MM200 | Todos | 49% [35–59] (N=104) | 36% [22–47] (N=104) | 24% [9–38] (N=104) | 10% [1–18] (N=104) |
| Todos | ≥ R$50 mi | 47% [41–53] (N=348) | 33% [28–38] (N=348) | 21% [17–26] (N=348) | 7% [4–9] (N=348) |
| Todos | R$15–50 mi | 47% [41–53] (N=231) | 34% [28–40] (N=231) | 26% [20–33] (N=231) | 12% [8–17] (N=231) |
| Todos | Todos | 47% [41–52] (N=579) | 34% [29–38] (N=579) | 23% [19–28] (N=579) | 9% [6–12] (N=579) |

Expectancy líquida de custos (R médio por trade), todos os regimes e tiers:

| m | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 | time stops (R:R 2) |
|---|---|---|---|---|---|
| 1.5 | -0.09R | -0.11R | -0.09R | -0.07R | 10% saem no tempo, média +0.51R |
| 2 | -0.08R | -0.04R | -0.03R | -0.02R | 25% saem no tempo, média +0.41R |
| 3 | -0.04R | -0.04R | -0.03R | -0.04R | 55% saem no tempo, média +0.30R |

Admissão (EV ≥ +0,2R), m = 2, todos os regimes e tiers. *Conservadora* = regra atual (todo não-alvo = −1R); *empírica* = não-alvo vale o R médio observado (L̄).

| R:R | p histórico | L̄ (R médio do não-alvo) | p mínimo conservadora | p mínimo empírica |
|---|---|---|---|---|
| 1 | 47% | -0.95R | 60% (+13 pp) | 59% (+12 pp) |
| 1.5 | 34% | -0.77R | 48% (+14 pp) | 43% (+9 pp) |
| 2 | 23% | -0.60R | 40% (+17 pp) | 31% (+8 pp) |
| 3 | 9% | -0.30R | 30% (+21 pp) | 15% (+6 pp) |

## Setup C — Carren — recuo em tendência (m = 2.0 ATR)

| Regime | Tier | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 |
|---|---|---|---|---|---|
| Índice > MM200 | ≥ R$50 mi | 41% [35–46] (N=752) | 27% [22–32] (N=752) | 17% [13–21] (N=752) | 7% [5–9] (N=752) |
| Índice > MM200 | R$15–50 mi | 42% [37–47] (N=411) | 25% [20–29] (N=411) | 18% [14–22] (N=411) | 8% [5–10] (N=411) |
| Índice > MM200 | Todos | 41% [37–46] (N=1163) | 26% [22–30] (N=1163) | 17% [14–21] (N=1163) | 7% [5–9] (N=1163) |
| Índice < MM200 | ≥ R$50 mi | 42% [33–53] (N=173) | 33% [25–42] (N=169) | 23% [17–30] (N=168) | 10% [6–15] (N=167) |
| Índice < MM200 | R$15–50 mi | 41% [33–51] (N=92) | 24% [17–32] (N=92) | 15% [10–22] (N=91) | 7% [3–11] (N=91) |
| Índice < MM200 | Todos | 42% [35–51] (N=265) | 30% [24–36] (N=261) | 20% [16–25] (N=259) | 9% [6–13] (N=258) |
| Todos | ≥ R$50 mi | 41% [36–46] (N=925) | 28% [24–32] (N=921) | 18% [15–22] (N=920) | 7% [6–10] (N=919) |
| Todos | R$15–50 mi | 42% [38–47] (N=503) | 24% [21–29] (N=503) | 17% [14–21] (N=502) | 7% [5–10] (N=502) |
| Todos | Todos | 41% [37–46] (N=1428) | 27% [23–30] (N=1424) | 18% [15–21] (N=1422) | 7% [6–9] (N=1421) |

Expectancy líquida de custos (R médio por trade), todos os regimes e tiers:

| m | R:R 1 | R:R 1.5 | R:R 2 | R:R 3 | time stops (R:R 2) |
|---|---|---|---|---|---|
| 1.5 | -0.13R | -0.19R | -0.22R | -0.20R | 12% saem no tempo, média +0.35R |
| 2 | -0.14R | -0.16R | -0.16R | -0.15R | 27% saem no tempo, média +0.30R |
| 3 | -0.12R | -0.11R | -0.11R | -0.10R | 55% saem no tempo, média +0.23R |

Admissão (EV ≥ +0,2R), m = 2, todos os regimes e tiers. *Conservadora* = regra atual (todo não-alvo = −1R); *empírica* = não-alvo vale o R médio observado (L̄).

| R:R | p histórico | L̄ (R médio do não-alvo) | p mínimo conservadora | p mínimo empírica |
|---|---|---|---|---|
| 1 | 41% | -0.92R | 60% (+19 pp) | 58% (+17 pp) |
| 1.5 | 27% | -0.76R | 48% (+21 pp) | 43% (+16 pp) |
| 2 | 18% | -0.63R | 40% (+22 pp) | 32% (+14 pp) |
| 3 | 7% | -0.40R | 30% (+23 pp) | 18% (+10 pp) |

## Notas

- 824 ativos analisados, dos quais 181 já não negociam hoje (deslistados, incorporados ou trocaram de ticker): é isso que elimina o viés de sobrevivência.
- Proventos em dinheiro não estão ajustados (viés conservador). FIIs fora por enquanto.
- Haircut de sobrevivência medido aqui (p todos − p só sobreviventes, pp, m padrão, R:R 2): W/≥ R$50 mi: -0.9, W/R$15–50 mi: -1.2, C/≥ R$50 mi: +0.7, C/R$15–50 mi: +0.6

Tabela completa (todas as combinações de m, k, regime e tier): `base_rates/base_rates_BR.csv`.
