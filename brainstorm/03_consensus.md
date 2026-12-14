# 03 — Consenso Wharlie Bunger × Carren Muffet (2026-12-02)

Três rodadas entre Claude e Gemini (via `agy`). Nada foi construído. Este documento é a proposta para o Vitor aprovar antes do Rulebook v1.2.

## Nomes (decidido)
| Seat | Nome | Quem | Estratégia | Por quê |
|---|---|---|---|---|
| Trader A | **Wharlie Bunger** | Claude | Trend / momentum | Breakout vive da inversão: pre-mortem, kill criteria, caça a falso rompimento |
| Trader B | **Carren Muffet** | Gemini | Mean reversion em tendência | Comprar a boa ação em alta quando o mercado exagera na queda curta |

## Mudanças do Vitor já incorporadas
1. Capital "pessoa normal", **por trader** (a confirmar): Book BR R$5.000 + R$500/mês; Book US US$500 + US$100/mês. → 4 books.
2. Universo: **todos os ativos da B3** e **todos das bolsas americanas**.
3. Revisão **semanal**, começando com **outlook macro**. Decisões: **fazer nada, comprar, vender, manter**.

## TOP 10 acordado
| # | Pri | Proposta | Origem |
|---|---|---|---|
| 1 | P0 | **Cotas (TWR)** para absorver aportes; kill switch −15% sobre a cota; benchmarks recebem os mesmos aportes. Git local + `desk.py` (CLI, saída JSON) como único escritor do ledger. Zero números da memória. | Claude + Gemini |
| 2 | P0 | **Universo aberto com filtro**: preço mínimo (R$2 / US$5), ADTV 20d mínimo (~R$15–20M / US$15M), ≥1 ano de histórico, presença em todos os pregões. Funil em 2 estágios com cache SQLite incremental para a varredura de domingo. **Slippage escalonado por ADTV** (B3 fracionário 0,15% / 0,35%; US 0,05% / 0,15% por lado). | Gemini |
| 3 | P0 | **Risco de conta pequena**: teto de **25%** por posição, **máx 5 posições**, risco aberto máx 5%, fracionário na B3 e no US. Banda de entrada **[preço_mín, preço_máx]**. Reportar **R efetivo**. | Gemini, Claude ajustou |
| 4 | P0 | **Calendários BVMF/XNYS**; data-ex ajusta stop e alvo; **blackout de resultado de 5 pregões** (BR e US); validação Brapi × yfinance com log > 0,5%. | Gemini + Claude |
| 5 | P0 | **Red Team anti-bajulação**: drafts entregues ao script (`submit_blind_draft`), fora da pasta compartilhada até o lock; o crítico registra o **p_critico às cegas** antes de ver o p do autor (gera um ensemble de graça); Steelman do Stop com ≥1 dado quantitativo e **sem veredito no texto**; **"sem fato novo, sem mudança"** de p. | Gemini |
| 6 | P0 | **Graduação estatística**: troca "Brier < 0,22" (passa sem skill) por **BSS ≥ +0,02 contra o base rate** e **P(BSS>0) ≥ 80%** via bootstrap; decomposição de Murphy; calibração por quantis, ECE, slope/intercept. Contrafactual dos `skipped (gap)` reportado à parte. | Claude achou o furo, Gemini corrigiu o critério |
| 7 | P0 | **Random Book Monte Carlo (1.000×)**, sorteado do universo elegível do dia; versão pareada por tier de market cap. | Claude, Gemini subiu para P0 |
| 8 | P0 | **base_rates BR e US** separados por regime (índice vs MM200) e tier de cap, haircut explícito de sobrevivência (mais duro em small/mid), alerta quando N < 30. | Claude + Gemini |
| 9 | P1 | **Baseline Mecânico** (o sinal puro, sem IA e sem debate) rodando em paralelo: é o que responde se a IA tem edge. Auditoria do EV real (R médio quando o_i = 0, gap slippage). | Gemini, Claude subiu para P1 |
| 10 | P1 | Memory review **balanceado** (3 perdas + 2 ganhos); correlação/beta consolidado BR+US visível no ticket; wrapper MCP sobre o `desk.py`. | Gemini + Claude |

## Ciclo semanal proposto (novo)
1. **Outlook macro, às cegas, por trader.** Previsões verificáveis com horizonte rolante de 4 semanas ou de eventos da semana (Copom/FOMC/dados, faixas de volatilidade), não "IBOV sobe na semana", que é quase cara ou coroa. Pontuado em Brier Skill Score próprio, separado dos tickets.
2. **Posições abertas → MANTER ou VENDER**, sempre com p atualizado. VENDER só é permitido se o EV remanescente < 0 (p atualizado abaixo do p de equilíbrio dado o alvo e o stop atuais, com custos). O Brier continua usando o outcome do **ticket original, simulado como contrafactual**, para vender não virar fuga da nota.
3. **Caixa → COMPRAR ou FAZER NADA.** Comprar exige ticket completo e o protocolo de Red Team. Fazer nada é logado com o motivo e o melhor candidato rejeitado, e medido em janela móvel contra o Random Book e contra esse candidato.
4. **Macro × regime sem dupla contagem:** a MM200 governa exposição/sizing; o macro só mexe no p com informação ortogonal (eventos, sensibilidade a juros/câmbio), com Δp_macro limitado a ±0,05 e auditado (Brier com vs sem o ajuste; se não ajudar, zera).
5. **Métricas da venda discricionária:** ΔR_sell = R realizado − R contrafactual, separado em vendas no lucro vs no prejuízo (efeito disposição); regret rate; comparação com trailing stop mecânico.
6. **Mudança de regra continua mensal.** A revisão semanal só decide trades.

## Ferramentas
- **QuantMCP** é um paper (arXiv 2506.06622), não um pacote instalável. Adotamos o princípio dele: todo número vem de chamada de ferramenta verificável.
- Núcleo de dados: Python próprio (yfinance + Brapi.dev + `python-bcb` para CDI; T-bill/SOFR para o US) com cache SQLite. Lista de tickers: arquivos oficiais da B3 e da Nasdaq.
- Conector FMP já ligado: o plano atual não libera cotação nem histórico (testado com PETR4.SA e VALE3.SA).
- Opcionais a avaliar: Alpha Vantage MCP, wraquant-mcp, TEXT TO QUANT (backtest, foco US).
- Gemini roda via `agy -p ... --mode plan` (só leitura; o Claude grava as respostas). O modo headless bloqueia comandos de terminal do Gemini; para ele escrever arquivos sozinho, o Vitor precisa liberar regras em `permissions.allow` do Antigravity.

## Decisões do Vitor (2026-12-02, noite)
| Pergunta | Decisão |
|---|---|
| Aportes por trader ou pote único? | **Pote único**: R$5.000 + R$500/mês na B3 e US$500 + US$100/mês no US, no total. Forma de dividir entre os traders: pendente. |
| BR + US juntos ou faseado? | **Juntos** desde a Semana 1 |
| Graduação | **Por book** (cada mercado de cada trader gradua sozinho) |
| Caixa US | **Rende 0%**, a menos que exista um ETF de renda fixa que valha a pena (avaliar ETF de T-bill como caixa) |
| Domingo | **Rotina agendada**; o Vitor também pode disparar manualmente |
| Mudança de regra | **No começo pode ser semanal**, se houver aprendizado importante; o padrão volta a ser mensal depois |

Proteção proposta para mudança semanal de regra: só vale para falha de mecânica ou de dados (bug de execução, fonte errada, regra que não dá para cumprir). Ajuste motivado por resultado de uma semana (ex.: "perdemos, vamos apertar o stop") espera a revisão mensal, porque 1 semana de P&L é ruído. Toda mudança é logada com data, e os trades abertos mantêm a regra antiga.

Rodada final de perguntas (mesmo dia):
| Pergunta | Decisão |
|---|---|
| Divisão do pote | **50/50 fixo**. Wharlie e Carren têm cada um R$2.500 + R$250/mês na B3 e US$250 + US$50/mês nos EUA → 4 books |
| Classes de ativos | **Opção A — tudo com filtro**: ações, units, FIIs, ETFs e BDRs entram se passarem no filtro de liquidez/preço. Vetados: ETFs alavancados/inversos, OTC/pink sheets, penny stocks |
| Impostos e IOF | **Mostrar as duas visões**: antes e depois dos impostos. A comparação de skill e a graduação usam a visão antes dos impostos (mesma base dos benchmarks); a visão depois dos impostos mostra o que sobraria para uma pessoa comum |

## Rodada 4 — ajustes por causa das decisões (Wharlie + Carren, acordado)
Books de R$2.500 / US$250 deixam 1R em R$25 / US$2,50.
- **Execução:** fracionário obrigatório na B3 e frações no US; só corretoras com corretagem zero no modelo. **Ordem mínima** R$300 (B3) / US$50 (US). Trade vetado se custo + spread de ida e volta > 20% de 1R.
- **Teto por posição:** 25–30%. **Máx posições:** 4–5 na B3, 3–4 no US. Risco aberto máx 5%.
- **ETFs:** amplo/setorial com teto de 35–40%; ETF de ação única segue o teto de ação.
- **FIIs:** stop, alvo e P&L em retorno total (ajuste pelos rendimentos na data-ex).
- **BDRs:** filtro rígido de liquidez/spread e teto consolidado por emissor entre o book BR e o book US do mesmo trader (impede dobrar a mesma aposta via BDR + ação americana).
- **Caixa US:** 0% enquanto o caixa ocioso for < US$500 ou o prazo < 30 dias; acima disso, ETF de T-bill (SGOV/BIL) só no ciclo mensal. Com US$250 por trader, na prática é 0% no começo.
- **Impostos:** skill e graduação pré-imposto; visão pós-imposto informativa com o *tax drag* no relatório. Modelar: isenção de vendas de ações BR até R$20 mil/mês (não vale para FIIs, ETFs, BDRs), compensação de prejuízo por categoria, IRRF de JCP, tributação de rendimentos de FII, retenção de dividendos nos EUA, regra brasileira de apuração anual para investimentos no exterior, IOF e spread cambial nos aportes. **Todas as alíquotas precisam ser confirmadas na legislação vigente antes de codar.**
- **Mudança semanal de regra:** só hotfix (dados, proventos, custo, mecânica quebrada), com changelog. Ajuste motivado por P&L espera o mensal, idealmente com ≥15–20 trades.

**Decidido pelo Vitor:** risco por trade fica em **1%**, mesmo com os books pequenos (a proposta de 1,5–2% da Carren foi recusada). Quando o teto de posição cortar o risco abaixo de 1R, o ticket registra o R efetivo.

**ETFs inversos (sem alavancagem):** continuam **vetados na v1**. São a única forma de apostar em queda sem short, mas: (1) nenhuma das duas estratégias tem setup de baixa e o base_rates não cobre o lado vendido; (2) o reset diário gera decaimento e a taxa de administração é alta; (3) "fazer nada" e ficar em caixa já é uma forma de expressar visão negativa no ciclo semanal. Candidato a reavaliar na primeira revisão mensal, como hedge do Wharlie em regime de baixa (índice abaixo da MM200), se o outlook macro mostrar calibração.

## Decisões que só o Vitor pode tomar (lista original)
1. **Aportes por trader ou um pote único?** (Assumimos por trader → 4 books.)
2. **Classes de ativos no universo aberto.** Opção A (Claude): tudo liberado com o mesmo filtro de liquidez/preço, vetando só o que quebra a mecânica (ETFs alavancados/inversos, OTC/pink sheets, penny stocks). Opção B (Gemini): vetar também FIIs, BDRs e ETFs no P0 (FIIs exigem retorno total nos stops; BDRs duplicam câmbio e têm livro raso; ETFs diluem a escolha de ações).
3. **Lançamento BR + US juntos ou só B3 no Mês 1?**
4. **Graduação por book ou somada** nos dois mercados de cada trader?
5. **Caixa US** rende T-bill ou 0%? **Impostos retidos** (30% sobre dividendos US; IR sobre JCP) e IOF/spread cambial entram no ledger ou ficam fora na v1?
6. **Domingo orquestrado por script** (você recebe o resumo e as disputas) ou etapa a etapa com você?
7. **Mudança de regra fica mensal** mesmo com revisão semanal? (Recomendação dos dois: sim.)

## Ainda não verificado
- Alíquotas atuais de IOF de câmbio e de IR sobre JCP: confirmar antes de modelar custos.
- Spreads reais do fracionário B3 por faixa de ADTV: os números acima são estimativas a calibrar com dados.
- Como a B3 trata ordens em aberto na data-ex: o motor deve ajustar stop e alvo de qualquer forma.
