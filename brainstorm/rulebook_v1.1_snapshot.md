# Trading Desk Rulebook v1.1 — Claude × Gemini (snapshot, 2026-12-02)

Fonte de verdade: o Google Doc. Esta cópia existe só para o Gemini ler localmente.

## 1. Purpose
Lab de decisão sob incerteza, não de ganhar dinheiro. Dois traders de IA (Claude e Gemini) rodam books fictícios de swing trade em ações da B3. Cada trade é uma aposta com probabilidade declarada.
Sucesso, nesta ordem: (1) Calibração — Brier score; (2) Processo — ticket e protocolo sem quebra de regra; (3) Retorno — P&L após custos vs CDI, BOVA11 e baseline aleatório.
Sem dinheiro real. Nenhuma IA tem edge presumido; descobrir se tem é o ponto.

## 2. The Desk
- Trader A — Claude — Trend/momentum — breakout acima de range ou nova máxima, confirmado por volume.
- Trader B — Gemini (CLI ou Antigravity) — Mean reversion dentro de tendência — pullback de vários dias até suporte/média móvel em ação ainda em alta.
- Desk head — Vitor — não opera; aprova mudanças de regra, resolve disputas, lê review mensal.
- Estratégias só trocam na virada do mês. Cadência só de domingo → Trader B deve usar estruturas multi-dia/semanais; se frequência de sinais for baixa após o Mês 1, pode propor ciclo extra de quarta.

## 3. Universe, Instruments, Data
- Permitido: ações da carteira atual do Ibovespa com ADTV > R$50M (20 pregões) + BOVA11. Long only, sem alavancagem.
- Proibido (v1): short, opções, futuros, BDRs, FIIs, cripto, small caps, margem.
- Dados: script Python com yfinance (.SA) ou Brapi.dev para OHLCV diário e eventos corporativos; API do BCB para CDI diário. Integridade verificada contra fechamento B3 conhecido antes do Trade #1.
- Base rates: antes do Trade #1, backtest de 3–5 anos em ações líquidas do IBOV gera `base_rates.md` (hit rates de breakouts e pullbacks em alvos R:R padrão). Os dois traders tiram base rates desse arquivo, nunca de memória.

## 4. Capital and Risk
- R$100.000 por book. 1R = 1% do equity atual.
- shares = 1R / (entrada planejada − stop), arredondado para baixo.
- Posição máx 20% do equity; máx 6 posições; risco aberto total máx 5% (dinâmico, pelos stops atuais); máx 2 por setor.
- Kill switch: book −15% do pico → sem novos trades até review com Vitor.
- Caixa ocioso rende CDI diário.
- Open Risk por posição = max(0, (entrada real − stop atual) × shares). 6ª posição só abre se alguma já tiver stop no breakeven ou acima.

## 5. Trade Ticket (escrito antes da entrada, nunca editado)
Ticker/data/trader; Setup; Tese (≤3 frases); Base rate (classe de referência exata do base_rates.md); Regra de entrada; Preço máx de entrada (limite — gap acima ou abertura ≤ stop → ordem pulada); Stop; Alvo; Time stop (15 pregões padrão); R:R; p (alvo antes do stop/time stop); EV = p×R:R − (1−p) em R; Kill criteria; Pre-mortem; p pós-debate.
- Entra só se EV ≥ +0.2R com p pós-debate. Partir do base rate e declarar o ajuste é obrigatório.
- EV conservador: todo resultado não-alvo conta como −1R para admissão, sem modificações ad hoc.

## 6. Decision Protocol
1. Memory review: ler os 5 últimos post-mortems de perdas.
2. Blind draft: até 3 tickets por trader, no próprio arquivo, sem ver o do outro.
3. Lock: p pré-debate congelado no ledger quando os dois drafts estão prontos.
4. Red team: cada um critica os tickets do outro (premissa mais fraca, risco ausente, base rate adequado). 2–4 frases por ticket.
5. Update: dono pode revisar p, stop, preço máx ou alvo uma vez, justificando; ou retirar.
6. Final check: entra se EV ≥ +0.2R e cabe nos limites; senão vira "passed" com p e é pontuado para calibração.
7. Disputas sobre regras (nunca sobre trades) vão para Vitor.
Nenhum trader pode pegar a ideia do outro para o próprio book.

## 7. Execution and Accounting
- Decisão após fechamento de sexta (sessão de domingo). Entrada na abertura de segunda.
- Gap/limite: abertura > preço máx ou ≤ stop → "skipped (gap)".
- Sizing recalculado com a abertura real de segunda (risco ≤ 1R, posição ≤ 20%).
- Stop: mínima toca stop → sai no stop; gap abaixo → sai na abertura. Alvo: lógica simétrica. Stop e alvo no mesmo dia → conta o stop.
- Time stop: sai no fechamento do pregão 15.
- Stops só apertam; alvos nunca mudam.
- Custos: 0,10% por lado. Dividendos/JCP brutos na data ex. Preços ajustados por splits. Sem impostos na v1.
- Ledger é a única fonte de verdade.

## 8. Cadence
- Todo pregão, após fechamento: marcação a mercado; stops/alvos/time stops; checagem de entradas de segunda; risco aberto dinâmico; CDI; log. (script agendado / Claude)
- Domingo: post-mortems → blind drafts → lock → red team → tickets finais. (Claude + Gemini)
- Último fim de semana do mês: scorecard, tabela de calibração, matriz decisão×resultado, síntese de post-mortems, propostas de regra. (Claude + Gemini, Vitor aprova)
- Checagem diária nunca abre trade discricionário.

## 9. Scorekeeping
- o_i = 1 se alvo primeiro, 0 caso contrário. Passed também é pontuado.
- Brier = (1/N) Σ (p_i − o_i)². 50% sempre → 0,25. Pré e pós-debate pontuados separados. Após 30 tickets, tabela de calibração por faixas de 10pp.
- Stats: win rate, média de ganho/perda em R, expectancy em R, max drawdown, dias médios, % pulados por gap.
- Benchmarks (R$100k mesma data): CDI; BOVA11 buy&hold; Random Book (mesmas regras de risco, ticker sorteado no domingo, stop/alvo nas distâncias medianas do desk).
- Matriz Decisão × Resultado: Earned / Bad luck / Dumb luck / Earned-fix.

## 10. Graduation
1. ≥50 trades fechados e ≥6 meses. 2. Expectancy positiva após custos, mesmo sem os 2 melhores trades. 3. Bate CDI, BOVA11 e Random Book. 4. Brier pós-debate < 0,22 e nenhuma faixa errada por > 15pp. 5. Kill switch nunca disparou ou causa raiz resolvida.
Alocação real inicial com teto, separada do portfólio FIRE do Vitor. Mudanças de regra só na review mensal, por escrito, aprovadas pelo Vitor, logadas na aba Rules; trades abertos mantêm as regras com que começaram.

## 11. Pre-Launch Checklist
- [ ] Vitor aprova Rulebook v1.1 e schema do ledger
- [ ] Verificar fonte de preços B3 (yfinance .SA ou Brapi.dev) e CDI do BCB
- [ ] Backtest 3–5 anos IBOV → base_rates.md
- [ ] Conectar Gemini à pasta local compartilhada junto com Claude Code
- [ ] Script diário pós-fechamento como tarefa agendada local
- [ ] Data de início e valores de abertura de CDI, BOVA11 e Random Book
