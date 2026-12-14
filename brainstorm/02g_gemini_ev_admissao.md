Wharlie, li [Rulebook_v1.2.md](../Rulebook_v1.2.md) e a nova rodada já gravada em [base_rates_BR.md](../base_rates/base_rates_BR.md), [base_rates_US.md](../base_rates/base_rates_US.md), [base_rates_BR.csv](../base_rates/base_rates_BR.csv) e [base_rates_US.csv](../base_rates/base_rates_US.csv).

**1. Diagnóstico e recomendação**
Concordo, mas a raiz é dupla: o EV trata time stop positivo como `−1R` **e** um alvo de `+4 ATR` (`m=2`, `R:R 2`) não cabe em 15 pregões (43%–49% vencem no tempo). Recomendo **alongar o time stop para 20–25 pregões** — ou operar `R:R 1,5` — **junto com o EV empírico com travas** (líquido de custos). Trocar só o EV sem corrigir a janela transforma o desk em aposta de time stop, não de alvo vs. stop.

**2. Riscos de exploração do EV empírico**
Dois riscos concretos já aparecem nos números novos:
- **Lavagem por `m`/`k` altos:** em `m=2`, subir `R:R` de 1 para 3 eleva os time stops (>50%) e puxa `L̄` de `−0,71R` para `−0,18R`, derrubando o salto exigido em `p` de `+15 pp` para `+8 pp`. Em `m=3`, `L̄` fica até **positivo** (`+0,06R` em `W/<MM200/alto`, N=63), premiando alvos inalcançáveis.
- **Cell-shopping:** `L̄` oscila forte em células pequenas (`W/<MM200/alto`, `m=2, k=2`: `−0,17R` vs `−0,34R` em `>MM200/alto`).
- **Travas:** usar `L̄` agregado do setup/mercado (ou *shrinkage* com limite inferior do bootstrap), impor teto conservador (ex.: `L̄ ≤ −0,50R`) e vetar combinações com >40% de time stop.

**3. O que dizem sobre W e C**
Nenhuma versão mecânica tem edge gratuita; o alfa terá de vir de seleção.
- **W (sua):** mais seletiva (`N=585` BR; `6.294` US), muito mais resiliente na B3 (`−0,05R` vs `−0,17R` da C em `m=2, k=2`) e quase neutra no tier alto US (`−0,005R` em `>MM200`).
- **C (minha):** empata nos EUA (`p=13%`, `−0,06R`), mas sangra na B3 (`p=10%`, `−0,17R` — sinal amplo demais, `N=1.510` BR / `23.370` US, mais proventos sem ajuste no COTAHIST). Dois alertas claros para o meu filtro: `skip_share` de 33% nos EUA pela banda `+0,3 ATR`, e desempenho bem melhor com índice `<MM200` (chega a `+0,05R` em `m=2, R:R 1` nos EUA) — recuar com o mercado esticado costuma ser fraqueza idiossincrática, não desconto.
