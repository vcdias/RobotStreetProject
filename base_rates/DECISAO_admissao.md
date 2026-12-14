# Decisão do Vitor: regra de admissão e time stop

> **Decidido em 2026-12-02: "25 pregões + EV empírico"** (a recomendação conjunta abaixo). Aplicado no Rulebook v1.2 (Seções 6 e 8), em `base_rates_*.md` (recalculados com 25 pregões) e no comando `desk.py admission`. Os números de 15 pregões abaixo ficam como registro.

2026-12-02 · Wharlie (Claude) + Carren (Gemini) · base: tabelas com 15 pregões (versão anterior) e 25 pregões (hoje oficiais em `base_rates_*.md`)

## O problema
A regra atual admite um ticket se EV = p × R:R − (1 − p) ≥ +0,2R, tratando todo resultado que não é o alvo como −1R. Mas, na história, quase metade dos trades sai pelo **time stop com ganho médio de +0,3 a +0,4R**, não −1R. Resultado: para operar, o trader precisa declarar um p muito acima da taxa histórica. Ou o desk quase não opera, ou incentiva inflar p (o Brier pune, mas só meses depois).

## Quanto acima da história o trader precisa declarar (m = 2 ATR, R:R 2, todos os regimes e tiers)

| Book | Time stop | p histórico | Gap: regra atual | Gap: EV empírico |
|---|---|---|---|---|
| Wharlie B3 | 15 pregões | 15% | +25 pp | +10 pp |
| Carren B3 | 15 pregões | 10% | +30 pp | +15 pp |
| Wharlie EUA | 15 pregões | 13% | +27 pp | +11 pp |
| Carren EUA | 15 pregões | 13% | +27 pp | +11 pp |
| Wharlie B3 | 25 pregões | 23% | +17 pp | +8 pp |
| Carren B3 | 25 pregões | 18% | +22 pp | +14 pp |
| Wharlie EUA | 25 pregões | 22% | +18 pp | +10 pp |
| Carren EUA | 25 pregões | 22% | +18 pp | +9 pp |

EV empírico = p × R:R + (1 − p) × L̄, onde L̄ é o R médio observado dos trades que não bateram o alvo na célula de base rate.

A expectancy das versões mecânicas é parecida nas duas janelas (−0,02R a −0,16R líquido). Ou seja: nenhum setup mecânico tem edge de graça, e o desk existe para medir se o julgamento dos traders adiciona esses ~8–15 pp.

## Recomendação conjunta (Wharlie + Carren)
1. **Time stop de 25 pregões.** Com 15, um alvo de 4 ATR mal cabe na janela e ~45% dos trades viram "aposta de tempo" em vez de alvo × stop. Com 25, isso cai para ~25%.
2. **EV empírico, com travas contra manipulação** (ponto da Carren):
   - L̄ vem da célula agregada do setup e do mercado (todos os regimes e tiers), não de células pequenas;
   - L̄ nunca é melhor que −0,5R (teto conservador);
   - o limiar continua EV ≥ +0,2R.
3. O Brier e o BSS não mudam: o outcome continua sendo "alvo antes do stop e do time stop".

Custo: trades mais longos fazem o desk chegar mais devagar aos 50 trades da graduação.

## Alternativa
Manter a regra atual (15 pregões, não-alvo = −1R). É a mais simples e conservadora, mas, pelos números acima, deve gerar pouquíssimos tickets admitidos ou p inflados.

## Adendo (aprovado pelo Vitor em 2026-12-02): célula conservadora no eixo do stop
O red team da Carren sobre o fluxo do domingo mostrou que escolher o m "mais próximo" da grade permitia inflar o EV:
um stop em 2,51 ATR herdava o L̄ de m = 3 (que bate no teto de −0,5R), enquanto um em 2,49 ATR usava o de m = 2.
Regra aprovada:
- m da célula = maior ponto da grade ≤ m do ticket (o mesmo critério que já valia para k ≤ R:R);
- stop mais curto que o menor m da grade (1,5 ATR): L̄ = −1R, sem célula comparável;
- ticket fora do sinal da semana ou em FII: EV pela regra conservadora (não-alvo = −1R);
- na abertura, o motor refaz o m com o ATR do ticket, porque o gap muda a distância até o stop.

## Adendo 2 (aprovado pelo Vitor em 2026-12-04): L̄ interpolado na grade
O red team da Carren sobre o Baseline Mecânico (`brainstorm/02k_gemini_redteam_baseline.md`, achado 1) mostrou que o
degrau do adendo anterior tinha um penhasco onde mais importa: os níveis padrão ficam exatamente em m = 2, k = 2, e o
motor recalcula m e R:R com o preço de abertura. Um gap de 1 centavo jogava a célula para m = 1,5 ou k = 1,5 e derrubava
o L̄ em 0,14 a 0,30R, vetando o ticket do trader (o Baseline não tem filtro de EV, então só os traders sofriam).
Regra aprovada:
- L̄ = interpolação bilinear da célula agregada entre os quatro pontos (m, k) da grade em volta do ticket;
- o teto de −0,5R vale em cada ponto antes de interpolar (nunca fica mais generoso que os pontos);
- acima do último ponto da grade vale o último ponto; R:R abaixo de 1 usa k = 1;
- stop mais curto que 1,5 ATR continua com L̄ = −1R;
- a base rate exibida no ticket (p, IC, N) continua sendo a da célula "maior ponto ≤".
Custo: entre os pontos a regra fica um pouco menos conservadora que o degrau (um stop de 2,5 ATR leva metade da
diferença entre m = 2 e m = 3). Em troca, some o incentivo a mirar a quina e some o veto por ruído de abertura.
