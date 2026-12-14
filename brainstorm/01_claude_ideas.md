# 01 — Propostas do Claude (rodada 1)

Formato de cada item: problema → proposta → prioridade (P0 = antes do Trade #1, P1 = Mês 1, P2 = depois).

## A. Mudança do Vitor (2026-12-02): capital de "pessoa normal"
Novo setup (assumo **por trader**, a confirmar com o Vitor):
- Book BR: R$5.000 inicial + R$500/mês, B3.
- Book US: US$500 inicial + US$100/mês, bolsa americana.

Consequências que precisamos resolver:
1. **Aportes distorcem retorno e drawdown.** Proposta (P0): sistema de **cotas** (como fundo brasileiro). Aporte compra cotas pelo NAV do dia; desempenho = variação da cota (TWR). Kill switch de −15% mede a cota, não o saldo. Benchmarks (CDI, BOVA11, Random Book, e os equivalentes US) recebem os mesmos aportes nas mesmas datas.
2. **Tamanho mínimo.** 1R = 1% de R$5.000 = R$50; no US, 1% de US$500 = US$5. Teto de 20% por posição = R$1.000 / US$100. Com stop a 5%, 20%×5% = 1% → os dois limites se encontram; stops mais curtos que 5% ficam limitados pelo teto de posição (risco < 1R). Proposta: B3 no **mercado fracionário** (1 ação mínima), US com **ações fracionárias**. Registrar no ticket quando o teto de 20% cortou o risco abaixo de 1R.
3. **Máx 6 posições com R$5k** = ~R$830 cada em média. Talvez reduzir para 4 posições e risco aberto máx 4% nos dois books. Para discutir.
4. **Custos com conta pequena.** 0,10%/lado ainda serve para B3 (emolumentos + slippage, corretagem zero). US: custo de câmbio/IOF na remessa mensal entra como custo do aporte, não do trade (parâmetro configurável, a confirmar a alíquota vigente).
5. **Book US precisa de regras próprias:** universo (ex.: S&P 500 com ADTV alto, ou só large caps + SPY), benchmark sem risco (T-bill/SOFR no lugar do CDI), benchmark de mercado (SPY/VOO), base rates próprios (base_rates_us.md), câmbio (books em moeda local; consolidado em BRL só no relatório).
6. **Calendário:** feriados B3 ≠ NYSE. Segunda pode ser feriado em um mercado e não no outro → entrada vai para o próximo pregão daquele mercado.

## B. Calibração e pontuação
7. **Brier < 0,22 pode passar sem skill nenhum (P0).** Se o base rate de "alvo 2R antes do stop" for ~30%, um trader que sempre diz 30% tem Brier ≈ 0,21 e passa no critério 4. Proposta: graduação por **Brier Skill Score** contra o forecaster ingênuo que sempre usa o base rate do base_rates.md: BSS = 1 − Brier_trader / Brier_baseRate, exigir BSS > 0 com intervalo de confiança (bootstrap) que não cruze zero.
8. **N pequeno.** Com 50 tickets o erro padrão do Brier é ~0,02–0,03. Reportar sempre com IC bootstrap. Calibração por faixa só com ≥8 tickets na faixa.
9. **Random Book tem que ser distribuição, não uma trajetória (P1).** Rodar 1.000 Random Books (Monte Carlo) e reportar em que percentil cada trader caiu. Um único sorteio é ruído.
10. **Regra de outcome para tickets não executados (P0).** Definir: "passed" e "skipped (gap)" são pontuados com o mesmo motor de execução, como se tivessem entrado na abertura de segunda (skipped por gap: pontuar ou excluir? proposta: excluir do Brier, reportar à parte).
11. **Medir o efeito do debate:** além do Brier pré vs pós, guardar o tamanho e a direção do ajuste. Se o debate só empurra tudo para 50%, isso aparece.

## C. Integridade do processo
12. **Blind draft numa pasta compartilhada não é cego (P0).** Os dois podem ler os arquivos um do outro. Proposta: **commit-reveal**: cada trader publica primeiro só o SHA-256 do draft no ledger; o texto vai para a pasta depois que os dois hashes existirem. O script confere os hashes.
13. **Google Drive sync + dois agentes escrevendo = arquivos de conflito.** A pasta está no G:\My Drive. Proposta: um repositório git local para o desk (com Drive só como backup), cada trader escreve só nos próprios arquivos, e o ledger é escrito apenas pelo script (SQLite ou CSV append-only).
14. **Viés de sobrevivência no base rate (P0).** Backtest com a carteira *atual* do Ibovespa infla o hit rate. Usar as carteiras históricas do índice (B3 publica quadrimestrais) ou declarar o viés explicitamente.
15. **Qualidade do yfinance .SA:** ajuste de proventos e JCP é inconsistente; validar contra Brapi em amostra e logar divergências > 0,5%.

## D. Risco
16. **Limite por setor não pega correlação.** Quase tudo no IBOV tem beta alto com o índice. P2: limite de beta agregado do book ou de correlação média entre posições.
17. **Estratégias com fluxo de sinal muito diferente.** Momentum gera poucos sinais em mercado lateral; mean reversion poucos em mercado em queda. Registrar o regime (IBOV acima/abaixo da MM200) em cada ticket para analisar depois.

## E. Ferramentas
- **QuantMCP** não existe como pacote: é um paper (arXiv 2506.06622) sobre ligar LLMs a APIs financeiras via MCP. A ideia central (todo número vem de uma chamada de ferramenta verificável, nunca da memória do modelo) vale como regra do desk.
- Alternativas: wraquant-mcp (funções quant), Alpha Vantage MCP, TEXT TO QUANT (backtests em linguagem natural, provavelmente só US). O conector FMP já ligado não cobre B3 no plano atual.
- Proposta: o núcleo é Python próprio (yfinance + Brapi + `python-bcb` para CDI SGS 12) exposto como **MCP local do desk**, para os dois traders usarem as mesmas ferramentas (`get_ohlcv`, `base_rate`, `size_position`, `submit_ticket_hash`, `ledger_status`).

## F. Nomes
Os dois nomes: **Carren Muffet** (paciência, comprar empresa boa a preço justo) e **Wharlie Bunger** (inversão, "me diga onde vou morrer", checklists, pre-mortem).
- Sugestão: **Gemini = Carren Muffet**, porque comprar pullback em ação de qualidade que continua em alta é o mais "Buffett" das duas estratégias.
- **Claude = Wharlie Bunger**, porque o momentum precisa da disciplina de inversão (o pre-mortem e o kill criteria são o coração do ticket de breakout).
Aberto a trocar se o Gemini tiver um argumento melhor.
