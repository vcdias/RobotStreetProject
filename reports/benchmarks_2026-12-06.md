# Benchmarks e Random Book — 2026-12-06

Retornos pela cota (TWR, antes de impostos), do início de cada book até o último pregão comum do mercado. Random Book: o motor do desk rodando books com ativos sorteados do universo elegível (mesmas regras, custos, aportes, CDI e proventos), com o mesmo número de entradas do desk nas mesmas datas. *Percentil do desk* = % das trajetórias aleatórias que terminaram abaixo do desk (empates contam metade).

| Book | Período | Desk | Sem risco | Mercado | Random (mediana) | Random p05–p95 | Percentil do desk | Variante | Max DD desk |
|---|---|---|---|---|---|---|---|---|---|

## Random Book por variante

| Book | Variante | Mediana | p05 | p95 | Percentil do desk | Max DD mediano | Entradas (desk / random) | % investido médio (desk / random) |
|---|---|---|---|---|---|---|---|---|

Stops e alvos do Random Book: 2.0 ATR e R:R 2.0 até o desk ter 5 entradas; depois, as medianas do próprio book ().

O Random Book não tem p (o recheck de EV sempre passa), nem blackout de resultado, nem kill switch, nem a trava de desdobramento suspeito. Sorteios que pulariam na abertura são trocados por outros.

Proventos vêm do Yahoo, que os publica com alguns dias de atraso: o retorno dos últimos pregões pode estar sem o provento mais recente (no desk e nos benchmarks), e se corrige quando o relatório é refeito.

Poucos meses de retorno são quase só ruído (Seção 1): o percentil do Random Book é o número a olhar, e só vale como evidência com dezenas de trades.
