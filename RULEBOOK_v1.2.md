# Trading Desk Rulebook v1.2 — Wharlie Bunger × Carren Muffet

2026-12-02 · Desk head: Vitor · Status: **rascunho para aprovação**
Base: Rulebook v1.1 (Google Doc) + brainstorm em `brainstorm/` + decisões do Vitor. Mudanças em relação à v1.1 no fim (Changelog).

Números marcados com † são parâmetros iniciais que podem ser ajustados por hotfix (Seção 10).

---

## 1. Propósito
Este desk é um laboratório de decisão sob incerteza, não uma forma de ganhar dinheiro. Dois traders de IA rodam books fictícios de swing trade, como faria uma pessoa comum com pouco capital e aportes mensais. Cada trade é uma aposta com probabilidade declarada.

Sucesso, nesta ordem:
1. **Calibração:** quando um trader diz 60%, acontece ~60% das vezes? Medido por Brier Skill Score contra a taxa histórica (Seção 9).
2. **Processo:** todo trade segue o ticket e o protocolo; nenhuma regra quebrada depois do fato.
3. **Retorno:** retorno da cota, após custos, contra benchmarks. Conta por último: poucos meses de retorno são quase só ruído.

Nenhum dinheiro real se move por este rulebook. Nada aqui é recomendação de investimento, e nenhuma IA é presumida com edge. Descobrir se alguma tem é o ponto.

**Princípio de dados:** nenhum número entra num ticket, relatório ou decisão vindo da memória de um modelo. Todo preço, taxa histórica, data e indicador vem de uma chamada ao `desk.py`.

## 2. O Desk

| Seat | Nome | Quem | Estratégia | Setup típico |
|---|---|---|---|---|
| Trader A | **Wharlie Bunger** | Claude (Claude Code) | Tendência / momentum | Rompimento de range ou nova máxima, confirmado por volume |
| Trader B | **Carren Muffet** | Gemini (Antigravity) | Reversão à média dentro de tendência | Recuo de vários dias até suporte/média móvel numa ação ainda em alta |
| Desk head | Vitor | — | Não opera | Aprova regras, resolve disputas, lê as revisões |

- Estratégias só trocam na virada do mês.
- Nenhum trader pode levar a ideia do outro para o próprio book. Concordar com um ticket pode; copiar não.

## 3. Capital e books
Pote único, dividido **50/50 fixo** entre os dois traders. São **4 books**, cada um com sua própria cota:

| Book | Trader | Mercado | Capital inicial | Aporte mensal | Caixa ocioso rende |
|---|---|---|---|---|---|
| WB-BR | Wharlie | B3 | R$2.500 | R$250 | 100% do CDI |
| WB-US | Wharlie | EUA | US$250 | US$50 | 0% |
| CM-BR | Carren | B3 | R$2.500 | R$250 | 100% do CDI |
| CM-US | Carren | EUA | US$250 | US$50 | 0% |

- **Aportes:** creditados na abertura do primeiro pregão de cada mês, no calendário do mercado do book. O primeiro aporte ocorre no mês seguinte à data de início.
- **Sistema de cotas:** cada book começa com cota = 1,00. Aporte compra cotas pelo valor patrimonial do fechamento anterior, acrescido do CDI do pernoite (que já pertence a quem estava no book). Desempenho, drawdown e kill switch usam o **valor da cota**, nunca o saldo.
- **Caixa US:** rende 0% *(regra de ETF de T-bill para caixa ocioso adiada até graduação; decisão 2026-12-08)*.
- **Book em moeda local.** O consolidado em BRL aparece só no relatório, com o câmbio PTAX do dia.

### 3.1 Books-sombra de consenso (proposta do Vitor, 2026-12-02)
Para comparar "dois books separados" com "um book só, de consenso", o desk roda em paralelo dois books simulados que ninguém opera diretamente:

| Book | Mercado | Capital inicial | Aporte mensal |
|---|---|---|---|
| CONS-BR | B3 | R$5.000 (o pote inteiro) | R$500 |
| CONS-US | EUA | US$500 (o pote inteiro) | US$100 |

- **Mesmo orçamento de risco dos books separados, em dinheiro.** O book de consenso só pode diferir na *seleção* dos trades, nunca na escala. Por isso os limites dele equivalem à soma dos dois books separados:

| Limite | Books separados (cada) | Book de consenso |
|---|---|---|
| 1R | 1% do patrimônio | 0,5% do patrimônio (mesmo valor em R$/US$) |
| Teto por posição | 25% (35% ETF amplo) | 12,5% (17,5% ETF amplo) |
| Máx posições | 5 BR / 4 US | 10 BR / 8 US |
| Risco aberto total | 5% | 5% |
| Máx por setor | 2 | 4 |
| Caixa US em ETF de T-bill | a partir de US$500 ocioso | a partir de US$1.000 ocioso |

- **Candidatos:** todos os tickets finais dos dois traders na semana.
- **Probabilidade:** p_cons = média do p pós-debate do autor e do p_critico.
- **Admissão:** EV com p_cons ≥ +0,2R e os limites da tabela acima. Se houver mais candidatos que vagas, entram os de maior EV.
- **Saídas só mecânicas:** stop, alvo ou time stop. O book de consenso não tem VENDER discricionário (ninguém atualiza p para ele) e não segue as vendas que o dono fizer no próprio book. Isso também mede, de graça, se as vendas discricionárias ajudam.
- **Execução, custos e pontuação** idênticos aos dos outros books.
- **Comparação final:** cota de CONS-BR × cota combinada de WB-BR + CM-BR (idem US), BSS do p_cons × BSS de cada trader, e drawdown. Como os books de consenso não exigem decisão extra, não alteram o comportamento dos traders. Ressalva: escolher pelo maior EV estimado favorece tickets com p superestimado (*winner's curse*); o BSS do p_cons nos tickets *admitidos* vai mostrar se isso aconteceu.

### 3.2 Baseline Mecânico (2026-12-02)
Quatro books-sombra rodam o sinal puro de cada setup, sem IA: MEC-W-BR, MEC-C-BR (R$2.500 + R$250/mês cada) e MEC-W-US, MEC-C-US (US$250 + US$50/mês cada). Mesmos limites de risco de um book de trader (1R = 1%, tetos, máx posições, setor, risco aberto), mesmos custos, aportes e caixa. **Sem kill switch**: como o Random Book, o Baseline precisa rodar o sinal puro o tempo todo, e o drawdown aparece no relatório.
- **Ordens:** cada book recebe até 3 ordens por semana para os candidatos do seu setup no pacote, com os níveis padrão (stop 2 ATR, alvo R:R 2, banda do setup) e p = taxa histórica da célula (regime e tier). O plano é fixado na abertura do ciclo (o ledger guarda só o hash) e as ordens entram no final do domingo, conferidas contra esse hash. O pacote não mostra os books mecânicos: os traders escrevem sem ver o robô.
- **Prioridade:** sorteio com semente fixa, sha256("ciclo|book|ativo"). Reproduzível e sem viés de tamanho. (O ranking por EV da célula escolhia o tier com p histórico maior, diferença dentro do ruído que favorecia os papéis menos líquidos.)
- **Fora:** resultado dentro do blackout (EUA), FII, ativo já aberto no book, stop inválido, veto de custo, célula inexistente, setor que já tem o máximo de posições (contando as ordens da semana).
- **Limite conhecido:** na B3 não há calendário de resultados automático, então o Baseline BR pode comprar na véspera de balanço, o que os traders não podem.
- **Sem filtro de EV** (o sinal puro entra mesmo com EV negativo) e **só saídas mecânicas** (stop, alvo, time stop).
- **Comparação:** cota de WB-XX × MEC-W-XX e de CM-XX × MEC-C-XX no relatório de benchmarks. Se um trader bate o Random Book e o índice, mas perde para o próprio sinal mecânico, o julgamento está atrapalhando.

## 4. Universo e instrumentos
Todos os ativos listados na B3 e nas bolsas americanas (NYSE, Nasdaq, NYSE American, NYSE Arca, Cboe), **long only, sem alavancagem**, que passem no filtro de elegibilidade do dia.

**Filtro de elegibilidade** (recalculado todo domingo):

| Critério | B3 | EUA |
|---|---|---|
| Preço mínimo | R$2,00† | US$5,00† |
| Volume financeiro médio 20 pregões (ADTV) | ≥ R$15 milhões† | ≥ US$15 milhões† |
| Negociado em todos os últimos 20 pregões | sim | sim |
| Histórico mínimo | 1 ano | 1 ano |
| Market cap mínimo | — | US$300 milhões† |

**Classes:** ações, units, ETFs e BDRs (B3); ações, ADRs e ETFs (EUA). *(FIIs/Fiagros removidos do universo elegível até graduação e lista de ETFs amplos adiada; decisão 2026-12-08).*
**Vetados:** short, opções, futuros, margem, cripto (inclusive ETFs, BDRs e trusts de cripto; ações de mineradoras e empresas do setor seguem liberadas), ETFs alavancados ou inversos, ETFs de volatilidade (futuros de VIX, que perdem valor no rolamento como os alavancados; hotfix de 2026-12-02), OTC/pink sheets, penny stocks, SPACs, warrants, rights, ações preferenciais e papéis de renda fixa listados nos EUA (notas e títulos com taxa no nome), empresas em recuperação judicial ou extrajudicial, direitos e recibos, ativos fora do filtro.

**Como o universo é montado** (`desk.py universe`, todo domingo):
- **B3:** arquivo oficial COTAHIST, com 13 meses em cache. A classe vem do código BDI da B3 (02 ações/units, 12–13 FII/Fiagro, 14 ETF, 34–36 BDR; 05–10 e 22 vetados). O ADTV soma o lote padrão e o fracionário.
- **EUA:** o screener público da Nasdaq (todas as ações e ETFs listados em bolsa) serve de pré-filtro por preço, market cap e volume do dia. Os candidatos recebem um ano de barras do Yahoo para o ADTV de 20 pregões e o histórico. ETFs claramente ilíquidos só são rechecados a cada 28 dias.
- A lista elegível vai para `universe/{BR|US}_{data}.csv`. O Random Book sorteia dessa lista.
- Os vetos por nome (alavancados, inversos, cripto, SPAC) são heurísticos; qualquer falso positivo ou negativo encontrado vira hotfix.

**Regras por classe:**
- **FIIs:** stop, alvo e P&L em retorno total (preço ajustado pelos rendimentos na data-ex).
- **ETFs:** amplo ou setorial tem teto de posição de 35%†; ETF de ação única segue o teto de ação.
- **BDRs e ADRs:** teto consolidado por emissor entre o book BR e o book US do mesmo trader (no máximo uma posição por emissor somando os dois books). Isso impede dobrar a mesma aposta via BDR + ação americana. O BDR aponta para a ação americana pelo mapa `universe/bdr_emissor.csv` (conferido pelo nome da empresa; BDR novo no universo aparece como "bdr_sem_emissor" até entrar no mapa). Ações ON, PN e units da mesma empresa na B3 (mesma raiz, ex. PETR3/PETR4) também são o mesmo emissor.

## 5. Risco

| Regra | Limite |
|---|---|
| Risco por trade (1R) | **1% do patrimônio do book** na entrada (R$25 / US$2,50 no início) |
| Tamanho | quantidade = 1R / (entrada − stop), arredondada para baixo; fracionário na B3 e ações fracionárias nos EUA |
| Teto por posição | 25%† do patrimônio (35%† para ETF amplo) |
| Máx posições abertas | 5† (BR) / 4† (US) |
| Risco aberto total | 5% do patrimônio, calculado pelos stops atuais |
| Máx por setor | 2 posições (FIIs contam como setor "Imobiliário"; ETF amplo de índice é setor próprio; ETF setorial conta no setor dele). Setor na B3: 1º nível da Classificação Setorial oficial da B3 (`universe/b3_setores.json`); BDR herda o setor da empresa americana, traduzido para a classificação da B3; nos EUA, o setor da Nasdaq. Enquanto a lista de ETFs amplos × setoriais não existe, todo ETF conta no setor "ETF". |
| Veto por custo | trade vetado se custo + spread estimado de ida e volta > 20%† do risco por ação (= 1R quando o teto não corta a posição) (substitui a ordem mínima: com corretagem zero e fracionário, uma ordem mínima fixa vetaria qualquer stop acima de ~5% nos books US) |
| Kill switch | cota cai 15% do pico → sem novos trades até revisão com o Vitor |

- **Risco aberto por posição** = max(0, (entrada real − stop atual) × quantidade − proventos recebidos). O provento baixa o stop, mas já está no caixa.
- **Uma posição por ativo em cada book.** Uma segunda ordem no mesmo ticker vira "skipped (open)".
- **Kill switch:** quando o Vitor libera o book (`kill-reset`), o pico de referência recomeça na cota daquele dia; o pico histórico continua no relatório de drawdown.
- Quando o teto de posição corta o risco abaixo de 1R, o ticket registra o **R efetivo** (ex.: 0,7R). O relatório mostra resultados em R nominal e em R efetivo.
- Correlação média entre posições e beta agregado (BR + US) aparecem no ticket como informação (P1). Limite rígido só depois de dados (P2).

## 6. O ticket
Nenhum trade entra num book sem ticket completo, escrito antes da entrada e nunca editado depois.

| Campo | Conteúdo |
|---|---|
| Ticker, data, trader, book | ex.: VALE3, 2026-12-07, Wharlie, WB-BR |
| Setup | padrão da estratégia |
| Tese | até três frases: por que agora |
| Regime | índice do mercado acima/abaixo da MM200; tier de market cap |
| Base rate | classe de referência exata do `base_rates` (com N da célula) |
| Banda de entrada | [preço_mín, preço_máx]: fora dela na abertura de segunda, a ordem é pulada |
| Stop | preço que prova a tese errada |
| Alvo | preço de saída com ganho |
| Time stop | 25 pregões† |
| R:R | (alvo − entrada planejada) / (entrada planejada − stop) |
| Próximo resultado e data-ex | preenchidos pelo `desk.py` |
| p | probabilidade de o alvo vir antes do stop e do time stop |
| Δp_macro | ajuste pelo outlook macro, no máx ±0,05, separado do p base |
| EV | p × R:R + (1 − p) × L̄, em R (EV empírico; ver Admissão) |
| Kill criteria | notícia ou preço que dispara saída antecipada |
| Pre-mortem | "Se perder, o motivo mais provável é..." |
| p_critico | probabilidade do outro trader, registrada às cegas |
| p pós-debate | probabilidade final do dono |
| R efetivo | risco real após teto de posição |

**Admissão (decisão do Vitor, 2026-12-02):** só entra se EV ≥ +0,2R† com o p pós-debate. Partir da taxa histórica e declarar o ajuste é obrigatório. EV empírico: EV = p × R:R + (1 − p) × L̄, onde L̄ é o R médio observado dos trades que **não** bateram o alvo (stops e time stops, líquido de custos). Travas contra manipulação:
- L̄ vem da célula **agregada** do setup e do mercado no `base_rates` (todos os regimes e tiers), nunca de uma célula pequena escolhida a dedo. Ele é **interpolado** (bilinear) entre os pontos da grade (m, k) em volta do m e do R:R do ticket, com o teto de −0,5R aplicado em cada ponto antes de interpolar. Acima do último ponto da grade vale o último ponto; R:R abaixo de 1 usa k = 1; stop mais curto que 1,5 ATR usa L̄ = −1R. *(Histórico: o m "mais próximo" deixava um stop em 2,51 ATR herdar o L̄ de m = 3; o degrau "maior ponto ≤", aprovado em 2026-12-02, fazia 1 centavo de gap na abertura derrubar o EV em até 0,3R, porque os níveis padrão ficam na quina m = 2, k = 2. Interpolação aprovada pelo Vitor em 2026-12-04, depois do red team da Carren sobre o Baseline.)*
- L̄ nunca é melhor que −0,5R†.
- O cálculo é sempre do `desk.py admission`, que também mostra o EV conservador antigo (não-alvo = −1R) e o p mínimo, para registro.
- O Brier e o BSS não mudam: o outcome continua sendo "alvo antes do stop e do time stop".

**Blackout de resultado:** proibido abrir trade com divulgação de resultado nos próximos 5 pregões† (B3 e EUA).

## 7. Ciclo semanal (domingo)
Roda como rotina agendada; o Vitor também pode disparar à mão. Cada etapa é uma chamada ao `desk.py`, que guarda os textos fora da pasta que os dois leem até o lock.

0. **Outlook macro, às cegas.** Cada trader escreve um outlook curto para BR e EUA usando **exclusivamente os números do bloco "Macro e Mercado" congelado no pacote** (sem busca web nem números da memória — vale igualmente para Wharlie e Carren), com 2 a 3 previsões verificáveis restritas às séries `SPY`, `BOVA11`, `^VIX`, `USDBRL` ou `CDI` (horizonte de até 28 dias; previsões estruturadas com `series`, `op` e `level` são resolvidas automaticamente pelo fechamento do último pregão em ou antes de `resolve_by`). O macro só mexe no p dos tickets com informação ortogonal ao preço, limitado a Δp_macro ±0,05. A MM200 governa exposição, não desconto repetido no p.
1. **Memory review:** os 3 últimos post-mortems de perdas e os 2 últimos de ganhos, com a matriz Decisão × Resultado.
2. **Posições abertas → MANTER ou VENDER.** Para cada posição, p atualizado de bater o alvo antes do stop *e* antes do time stop restante. VENDER só é permitido quando p atualizado < p de equilíbrio, com p_eq = (preço atual − stop) / (alvo − stop). Os custos não entram: o de entrada já foi pago, e o de saída é proporcional e pago em qualquer caminho (vender agora, stop ou alvo), então cancela. Sem isso, a decisão é MANTER. A venda executa na abertura do próximo pregão. Stops só sobem e valem a partir do próximo pregão (nunca retroativos); alvos nunca mudam.
3. **Caixa → COMPRAR ou FAZER NADA + Shadow forecasts.** Cada trader submete até 3 tickets por book às cegas (`submit_blind_draft`) e **preenche obrigatoriamente `shadow_forecasts`** (p de 0 a 1 nos níveis padrão m=2, k=2) para os até 5 candidatos sorteados por hash no pacote, mesmo quando faz `FAZER NADA`.
4. **Lock:** o p pré-debate fica congelado no ledger quando os dois submeteram.
5. **Red team:** o crítico vê o ticket **sem o p do autor**, registra o próprio p_critico partindo da mesma taxa histórica e escreve o **Steelman do Stop**: o caminho mais provável até o stop em ≤25 pregões, com pelo menos 1 dado quantitativo novo. Sem veredito no texto: o p_critico é o veredito. 2 a 4 frases.
6. **Update:** o dono pode revisar p, stop, banda ou alvo uma vez, citando qual fato novo o red team trouxe. **Sem fato novo, sem mudança de p; `p_post` nunca pode subir em relação ao rascunho (`p_post ≤ p_pre`).** Também pode retirar o ticket. Se mudar stop, alvo ou banda, o ticket virou outra aposta: o crítico registra um novo p_critico às cegas para a versão final, e é esse que vale para o ensemble e o p_cons.
7. **Final check:** entra se EV ≥ +0,2R e cabe em todos os limites. Senão, vira "passed" com p e é pontuado para calibração.
8. **FAZER NADA** é registrado com o motivo e o melhor candidato rejeitado (ou "nenhum elegível").
9. **Disputas** sobre regra (nunca sobre trade) vão para o Vitor.

### 7.1 Protocolo no `desk.py` (2026-12-02)
- **Pacote.** `desk.py sunday open` exige os books processados até o último pregão e publica `cycles/{domingo}/packet.md`: books, posições com p_eq e pregões até o time stop, candidatos W e C (os mesmos sinais do `base_rates`, no fechamento de sexta), base rates do regime atual, resultados no blackout (EUA: calendário da Nasdaq) e post-mortems para o memory review. O formato dos envios está em `cycles/SCHEMA.md`.
- **Cofre e compromisso.** Rascunho, crítica, update e re-crítica vão para um cofre fora do Drive; o ledger recebe só o SHA-256 do envio com um sal aleatório (sem o sal, ninguém descobre o p testando valores). Até o final do ciclo, nenhum p aparece no ledger nem na pasta do projeto.
- **Ordem.** O Wharlie orquestra o ciclo; em cada etapa cega o compromisso dele entra no ledger antes de a Carren gerar o dela, e ele não reenvia depois. A resposta da Carren vai do Antigravity direto para o `desk.py` (`sunday carren`), sem passar pela tela do Wharlie.
- **Publicações.** No lock: tickets sem p, Δp_macro, ajuste e EV (`tickets.md`). No fim do red team: só os textos do Steelman (`steelman.md`). No fim do update: tickets retirados e níveis revisados, sem p (`updates.json`).
- **Etapas e prazos.** `desk.py sunday advance` fecha cada etapa quando quem precisa enviou; com `--force` no prazo, quem faltou fica com o padrão: rascunho ausente = FAZER NADA ("não submeteu"), crítica ausente = ticket sem p_critico (fora do consenso), update ausente = keep, re-crítica ausente = sem p_critico final (fora do consenso).
- **Final.** Abre o cofre, confere cada hash, grava tudo em claro e, no mesmo lote atômico, as ordens dos traders, as do consenso, as vendas e as subidas de stop. Ticket que não passa vira "passed" com p, para calibração. Relatório em `cycles/{domingo}/report.md`.
- **Limites (até 3 tickets).** Lidos como até 3 tickets por book.
- **Red team da Carren sobre o fluxo (2026-12-02, `brainstorm/02j_gemini_redteam_domingo.md`), aplicado:**
  - Publicação por lista de campos permitidos (o `gap_pp` da base rate entregava o p exato do autor); `updates.json` sem `new_fact` e com a base rate da nova célula.
  - Um envio por trader por etapa; a ponte da Carren confere a ordem antes de chamá-la; o ledger não guarda contagens; erros e avisos ficam no cofre.
  - Crítica obrigatória para todos os tickets do outro (omissão só pelo prazo); `revise` só com Steelman publicado; update único por ticket; Δp_macro não muda no update.
  - p = p_base + Δp_macro, calculado pelo desk. Fechamento de referência dentro da banda. B3 exige fonte do resultado; o crítico pode apontar resultado não declarado (`earnings_claim`), que vale no final check.
  - Fora do sinal da semana: EV pela regra conservadora (não-alvo = −1R), também na abertura (FIIs removidos do universo elegível em 2026-12-08). O motor refaz o m na abertura com o ATR do ticket.
  - Final check também barra kill switch, ativo já aberto no book (inclusive de consenso) e veto de custo; desempate do consenso por sorteio fixo (hash), não pela ordem dos traders; teto de ETF amplo (35%) desligado até existir a lista de ETFs amplos.
  - Prazo: `advance --force` exige motivo, e o relatório abre com as etapas forçadas; `sunday forfeit` (Vitor) registra prazo perdido do orquestrador sem travar a Carren.
  - Blackout começa no último pregão antes do domingo, contando só resultado divulgado depois do fechamento.
  - **Limite que fica:** o cofre está na mesma conta do Windows em que o Wharlie roda os comandos. A codificação evita leitura acidental, não um orquestrador desonesto: contra ele, a cegueira é procedimental (ordem dos compromissos no ledger + auditoria do Vitor). Tirar a orquestração do Wharlie exige um script neutro do Vitor.

## 8. Execução e contabilidade
Fills simulados a partir de dados diários, com premissas conservadoras.

- **Calendários:** B3 (BVMF) e NYSE (XNYS) separados. Se segunda é feriado num mercado, a entrada vai para o próximo pregão dele. Os 25 pregões do time stop contam no calendário do mercado.
- **Entrada:** abertura do primeiro pregão após o domingo. Se a abertura estiver fora da banda [preço_mín, preço_máx] ou ≤ stop → "skipped (gap)".
- **Tamanho recalculado** com a abertura real (risco ≤ 1R, posição ≤ teto).
- **Recheck na abertura:** com a abertura real, o R:R e o EV são recalculados com o p final. Se o EV cair abaixo de +0,2R ou algum limite (veto por custo, teto, risco aberto, setor) falhar, a ordem vira "skipped (open)" e é pontuada como os "skipped (gap)".
- **Stop:** mínima toca o stop → sai no stop; abertura abaixo do stop → sai na abertura. **Alvo:** lógica simétrica. Stop e alvo no mesmo dia → conta o stop.
- **Time stop:** sai no fechamento do 25º pregão.
- **Data-ex:** stop e alvo são ajustados pelo valor do provento na data-ex (como numa ordem em aberto), para o desconto não disparar stop falso. Vale também para banda, stop e alvo de ordens que entram na data-ex. Os tickets são sempre escritos em preço com provento (o de domingo): o ajuste é do `desk.py`, nunca do trader.
- **Ordem dos acontecimentos no pregão:** CDI → aporte → data-ex → stops elevados passam a valer → saídas na abertura (VENDER, gap no stop ou no alvo) → entradas → stop/alvo no pregão → time stop no fechamento → marcação a mercado e kill switch.
- **Prioridade das entradas:** quando não cabem todas, entram as de maior EV na abertura (vale para todos os books, não só o consenso).
- **CDI:** cada pregão credita o caixa do fechamento anterior por todas as taxas desde o pregão anterior até a véspera, inclusive dias úteis bancários com a B3 fechada (24/12, 31/12).
- **Proventos atrasados:** o Yahoo publica proventos alguns dias depois da data-ex. A rotina baixa eventos com janela de 45 dias, inclusive dos ativos de posições fechadas há menos de 45 dias, e credita o que aparecer: posição aberta recebe o crédito e o ajuste do alvo (e do stop, se ele foi escrito antes da data-ex); posição fechada depois da data-ex recebe só o crédito em caixa. Um desdobramento depois da data-ex é levado em conta (o valor em dinheiro não muda).
- **Dados faltando:** sem barra no dia, a posição fica parada (sem checar stop/alvo) e a ordem de entrada vira "skipped (open)". Um salto de preço com cara de desdobramento sem evento congela a posição até hotfix do Vitor (`unfreeze` ou evento de desdobramento). Se o download de proventos ou barras falhar para um ativo com posição ou ordem, a rotina não processa o mercado naquele dia.
- **Custos por lado** (corretagem zero; spread e emolumentos):

| Mercado | ADTV | Custo por lado |
|---|---|---|
| B3 | ≥ R$50 milhões | 0,15%† |
| B3 | R$15–50 milhões | 0,35%† |
| EUA | large cap | 0,05%† |
| EUA | mid/small cap | 0,15%† |

- **Proventos:** dividendos, JCP e rendimentos creditados brutos na data-ex (visão pré-imposto). A visão pós-imposto desconta as retenções (Seção 11).
- **Ledger** é a única fonte de verdade, escrito só pelo `desk.py` (append-only). Se não está no ledger, não aconteceu.

## 9. Pontuação
**Outcome:** o_i = 1 se o alvo veio primeiro, 0 caso contrário. Vale para tickets executados e "passed". Em VENDER antecipado, o o_i é o do **ticket original simulado até o fim** (contrafactual), para que vender não vire fuga da nota.

**Calibração:**
- **Brier Skill Score** contra o previsor ingênuo que sempre usa a taxa histórica: BSS = 1 − Brier_trader / Brier_baseRate.
- Pontuados separadamente: p pré-debate, p_critico, p pós-debate e o **ensemble** (média de p do autor e p_critico).
- Decomposição de Murphy (calibração × resolução); calibração por quantis de p; ECE; slope e intercepto por regressão logística.
- Todo número com intervalo bootstrap.
- Outlook macro: BSS próprio, separado dos tickets.
- `skipped (gap)` ficam fora do Brier oficial, mas o retorno e o Brier contrafactuais deles aparecem no relatório.

**Estatísticas de trade:** win rate, ganho e perda médios em R (nominal e efetivo), expectancy, max drawdown da cota, dias médios, % pulado por gap, R médio realizado quando o_i = 0, gap slippage acumulado em R.

**Venda discricionária:** ΔR_sell = R realizado − R contrafactual, separado em vendas no lucro e no prejuízo; regret rate; comparação com trailing stop mecânico; Brier do p atualizado na venda.

**FAZER NADA:** custo de oportunidade em janela móvel contra o Random Book e contra o melhor candidato rejeitado.

**Benchmarks** (mesmos aportes, nas mesmas datas, por cota):

| | Book BR | Book US |
|---|---|---|
| Sem risco | CDI | SGOV (T-bill) |
| Mercado | BOVA11 | SPY |
| Sorte | Random Book Monte Carlo (1.000 trajetórias; detalhes abaixo) | idem |
| Sem IA | Baseline Mecânico (Seção 3.2): MEC-W-BR / MEC-C-BR, o sinal puro de cada setup | MEC-W-US / MEC-C-US |

**Random Book** (`desk.py benchmarks`): o próprio motor do desk roda books com ativos sorteados do universo elegível da semana (o CSV de universo mais recente antes da entrada), com as mesmas regras de risco, custos, aportes, CDI e proventos. Stop e alvo nas medianas de m (ATR) e R:R das entradas do próprio book (2 ATR e R:R 2 até 5 entradas). Três variantes:
- **pareado_datas:** mesmas datas e mesmo número de *entradas executadas* do desk, ativos de todo o universo. É a comparação principal: mede seleção + gestão com a mesma atividade.
- **pareado_tier:** idem, cada sorteio do mesmo tier de liquidez da entrada do desk.
- **sempre_ativo:** preenche as vagas livres toda semana. Mede o custo do FAZER NADA.

Sorteio que pularia na abertura (gap fora da banda, veto por custo, sem barra) é trocado por outro. Diferenças conscientes em relação ao desk: sem p (o recheck de EV sempre passa), sem blackout de resultado (ainda não há calendário de resultados), sem kill switch e sem trava de desdobramento suspeito (não há humano para revisar). O relatório mostra, lado a lado, entradas e % investido médio do desk e do Random Book. Percentil do desk = % das trajetórias abaixo dele, com empates contando metade. Antes de rodar, o `desk.py` baixa proventos e desdobramentos do universo inteiro (não só dos ativos do desk).

**Visões:** retorno antes e depois de impostos. Calibração, benchmarks e graduação usam a visão antes de impostos.

**Matriz Decisão × Resultado** em toda revisão: Mereceu / Azar (continue) / Sorte burra (não repita) / Mereceu (corrija o processo).

## 10. Revisões e mudança de regra
| Quando | O quê | Quem |
|---|---|---|
| Todo pregão, ~20h BRT | Marca a mercado; stops, alvos, time stops; entradas de segunda; proventos e data-ex; CDI; risco aberto; log | Rotina agendada (`desk.py`) |
| Domingo | Ciclo semanal (Seção 7) e relatório curto | Wharlie + Carren, rotina |
| Último fim de semana do mês | Scorecard completo, calibração, matriz, síntese de post-mortems, propostas de regra | Wharlie + Carren; Vitor aprova |

- A rotina diária nunca abre trade discricionário.
- **Mudança de regra:** no começo, pode ser semanal, mas só como **hotfix** de dados, proventos, custo ou mecânica quebrada, com changelog. Ajuste motivado por resultado espera a revisão mensal, idealmente com ≥15–20 trades fechados. Toda mudança é proposta por escrito, aprovada pelo Vitor e logada com data. Trades abertos mantêm as regras com que começaram.

## 11. Impostos (adiado até graduação — decisão 2026-12-08)
Motor tributário completo e visão pós-imposto adiados até algum book se aproximar da graduação (Seção 12); calibração, benchmarks e graduação continuam pré-imposto.
- **Ações BR:** isenção de IR sobre ganho de capital em swing trade quando as vendas de ações no mês ficam até R$20 mil; compensação de prejuízo.
- **FIIs, ETFs, BDRs:** fora da isenção de R$20 mil; compensação por categoria; tributação de rendimentos de FII.
- **Proventos BR:** IR retido na fonte sobre JCP; tratamento de dividendos.
- **EUA:** retenção na fonte sobre dividendos; regra brasileira de apuração anual para aplicações no exterior (em BRL, com câmbio).
- **Câmbio:** IOF e spread na remessa de cada aporte em dólar.

## 12. Graduação e corte de futilidade (*futility stop*)
Avaliada **por book** (com BSS também acompanhado **agregado por trader, BR+US**). Nenhum dinheiro real segue um book até todas as condições valerem; mesmo assim, a decisão final é do Vitor.
1. ≥50 trades fechados e ≥6 meses.
2. Expectancy positiva após custos, mesmo sem os 2 melhores trades.
3. Cota bate o benchmark sem risco, o de mercado e a mediana do Random Book Monte Carlo no período.
4. BSS pós-debate ≥ +0,02 e P(BSS > 0) ≥ 80% no bootstrap.
5. Kill switch nunca disparou, ou a causa raiz foi identificada e corrigida.

**Corte de futilidade (*futility stop*, decisão 2026-12-08):** após 1 trimestre ou ~120 *shadow forecasts* resolvidos por trader (BR+US), se o BSS agregado dos *shadow forecasts* for ≤ +0,02, abre-se revisão formal do Vitor para encerrar o v1.2 com resposta científica documentada e concentrar a infraestrutura no Fundamental v2.

Uma alocação real, se houver, tem teto definido antes e fica separada do portfólio FIRE do Vitor.

## 13. Checklist antes do Trade #1
- [ ] Vitor aprova o Rulebook v1.2
- [x] Camada de dados: preços B3 e EUA, CDI do BCB, calendários, cache; validada contra fechamentos conhecidos (2026-12-02)
- [x] Listas de ativos B3 e EUA e filtro de elegibilidade (2026-12-02); setor B3 oficial e mapa BDR ↔ emissor (2026-12-04)
- [x] `base_rates` BR e US por regime e tier, com haircut de sobrevivência e N por célula (2026-12-02; FIIs pendentes)
- [x] **Decisão do Vitor:** time stop de 25 pregões + EV empírico com travas (2026-12-02; `base_rates/DECISAO_admissao.md`, comando `desk.py admission`)
- [x] Motor de execução + ledger append-only (cadeia de hash) + cotas, com red team da Carren aplicado (2026-12-02; `brainstorm/02h_gemini_redteam_motor.md`)
- [x] Benchmarks por cota (CDI, BOVA11, SGOV, SPY), Random Book Monte Carlo e consenso × separados, com red team da Carren aplicado (2026-12-02; `brainstorm/02i_gemini_redteam_benchmarks.md`)
- [x] Baseline Mecânico: books MEC-W/MEC-C por mercado, plano fixado na abertura e ordens no final do domingo, comparação no relatório de benchmarks (2026-12-02; Seção 3.2). Calendário de resultados: EUA pronto (Nasdaq); B3 sem fonte automática (o ticket declara data e fonte)
- [x] Fluxo do domingo no `desk.py` (pacote, rascunho cego com compromisso de hash, lock, red team, update, re-crítica, final check, ordens e consenso) (2026-12-02; Seção 7.1)
- [x] Carren conectada ao `desk.py` pelo Antigravity (`desk.py sunday carren`, 2026-12-02)
- [x] Rotinas agendadas (2026-12-04): diária no Agendador do Windows ("RobotStreet - rotina diaria", `scripts/rotina_diaria.cmd`, seg–sex 22h e sábado 9h, a partir de 2026-12-07); domingo às 10h como tarefa agendada do Claude ("robotstreet-domingo"). As duas rodam no computador do Vitor (cache de dados e Antigravity são locais)
- [ ] Confirmar alíquotas de impostos (Seção 11)
- [ ] Data de início e valores de abertura de todos os benchmarks (início decidido pelo Vitor em 2026-12-04: ciclo de 2026-12-06, primeiro pregão 2026-12-07; os valores de abertura saem do ledger no primeiro relatório de benchmarks)

## Changelog v1.1 → v1.2
- Nomes: Claude = Wharlie Bunger, Gemini = Carren Muffet.
- Capital: R$100 mil por book → pote único 50/50 em 4 books (R$2.500 + R$250/mês; US$250 + US$50/mês), com sistema de cotas.
- Novo mercado: EUA. Universo: Ibovespa líquido → todos os ativos B3 e EUA com filtro; FIIs, ETFs e BDRs liberados; vetos explícitos.
- Risco: teto 20% → 25%; máx 6 posições → 5 (BR) / 4 (US); veto por custo (sem ordem mínima fixa); R efetivo; recheck de EV na abertura.
- Ticket: banda de entrada, regime, tier, p_critico, Δp_macro, resultado/data-ex, R efetivo.
- Ciclo: revisão semanal com outlook macro e decisões FAZER NADA / COMPRAR / VENDER / MANTER; red team cego; memory review balanceado.
- Execução: calendários por mercado, ajuste de data-ex, blackout de resultado, custos escalonados.
- Pontuação: Brier < 0,22 → Brier Skill Score com bootstrap; Random Book Monte Carlo; contrafactuais de skip e de venda; visão pós-imposto.
- Graduação por book.
- Mudança de regra: hotfix semanal permitido no começo.
- Time stop 15 → 25 pregões; admissão por EV empírico (L̄ da célula agregada, nunca melhor que −0,5R; limiar +0,2R) no lugar do EV conservador (não-alvo = −1R). Decisão do Vitor, 2026-12-02.
- Books-sombra de consenso (CONS-BR, CONS-US) para comparar separado × consenso, com o mesmo orçamento de risco em dinheiro e só saídas mecânicas.
- Benchmarks e Random Book (2026-12-02): Random Book = o motor do desk com ativos sorteados, pareado por entradas executadas, com troca de sorteios que pulariam; proventos atrasados do Yahoo creditados depois (red team da Carren: sincronizar proventos do universo, escala após desdobramento, stop elevado depois da data-ex não é rebaixado, cota combinada com aporte na abertura).
- Red team da Carren sobre o motor (2026-12-02): p_eq sem custo de saída (cancela), stop elevado vale só no próximo pregão, risco aberto líquido de proventos, uma posição por ativo, entradas por maior EV, kill switch recomeça o pico no `kill-reset`, CDI inclui dias bancários sem pregão, aporte pela cota + CDI do pernoite.
- Setores e emissores (2026-12-04): setor B3 pela Classificação Setorial oficial, BDR herda o setor da empresa americana, mapa BDR ↔ emissor; teto por emissor também vale para ON/PN/unit da mesma empresa.
- Admissão (2026-12-04): L̄ interpolado na grade (m, k), sem degraus. Decisão do Vitor sobre o achado 1 do red team do Baseline.
- Baseline Mecânico (2026-12-02): 4 books-sombra com o sinal puro de cada setup, sem filtro de EV e só saídas mecânicas. Após o red team da Carren: sorteio com semente no lugar do ranking por EV, ordens gravadas no final do domingo (plano com hash na abertura), sem kill switch, checagem de setor, e pares de benchmark com % investido, trades fechados, R médio e sobreposição.
- Fluxo do domingo (2026-12-02): cofre fora do Drive com compromisso SHA-256 + sal no ledger; publicações sem p até o final; ordem de envio do orquestrador provada pelo ledger; padrões para quem perde o prazo; final atômico com ordens dos traders e do consenso.
- Red team da Carren sobre o rascunho (2026-12-02): ordem mínima removida, consenso sem vantagem de escala, novo p_critico quando o ticket muda, p_eq a partir do preço atual, taxonomia de setor para FIIs e ETFs.
- Hotfix de mecânica e operação (2026-12-08, aprovado pelo Vitor; revisão da Carren em `brainstorm/02n_gemini_melhorias_projeto.md`). Nenhuma regra de trading mudou:
  - pontuação da Seção 9 implementada (`desk.py score`, `reports/pontuacao_v12.md`), rodando na rotina diária;
  - previsões do outlook resolvidas à mão, com fonte, em `cycles/resolucoes_previsoes.json`;
  - pendentes do Vitor: a referência do BSS do outlook (provisória: p = 0,5) e o tratamento dos tickets retirados (hoje fora do placar oficial, como diz a Seção 9);
  - ponte da Carren: timeout, falha ao iniciar e saída vazia do agy vão para o cofre e repetem a pergunta; o timeout subiu de 900 para 1500 s; `--model` é fixado por `ROBOTSTREET_CM_MODEL` quando a variável existe;
  - relatório de domingo: os pulos do Baseline Mecânico aparecem agrupados por motivo (a lista completa fica no ledger);
  - operação: as rotinas acordam o PC e uma tarefa nova mantém o PC acordado no domingo; `PAINEL.md` com alerta do Windows quando algo falha.
- Melhorias de desenho e regras aprovadas pelo Vitor (2026-12-08; `brainstorm/02n_gemini_melhorias_projeto.md`):
  - **Item 1 (shadow forecasts):** pacote sorteia por hash independente até 5 candidatos/semana (3 US + 2 BR) nos níveis padrão (`m=2, k=2`); ambos os traders atribuem `p` às cegas mesmo em `FAZER NADA`; `desk.py score` pontua shadow forecasts e exibe BSS agregado `BR+US`.
  - **Item 2 (integridade do outlook):** bloco "Macro e Mercado" congelado no pacote (`BOVA11`, `SPY`, `^VIX`, `USDBRL`, `CDI`); previsões do outlook restritas a essas séries verificáveis (com resolução automática em `desk.py score` quando estruturadas com `series`/`op`/`level`); verificação `unsourced_numbers` em rascunho/crítica e proibição explícita de `search_web` na Carren.
  - **Item 3 (simetria de informação):** bloco padronizado de microestrutura (`MM20/50/200`, máx/mín 20d/60d, dp60, ret 5d/20d, últimos 15 fechamentos) congelado no pacote e em `tickets.md`.
  - **Item 7.2 (crash sistêmico):** filtro `|retorno índice| ≥ 8%` em `base_rates._detect_splits` e aviso sem congelamento (`crash_day_move`) em `engine.py`.
  - **Item 11 (cortes até graduação):** FIIs removidos do universo elegível; Seção 11 (impostos), ETF de T-bill no caixa US e lista de ETFs amplos adiados até graduação.
  - **Item 12.3 (trava no update):** `p_post ≤ p_pre` no v1.2 (alinhado ao Fundamental v2); `run_agy` trata código ≠ 0 sem JSON válido como `AgyFailure`.
  - **Corte de futilidade:** revisão formal após 1 trimestre ou ~120 shadow forecasts resolvidos por trader (encerrar v1.2 se BSS ≤ +0,02).
