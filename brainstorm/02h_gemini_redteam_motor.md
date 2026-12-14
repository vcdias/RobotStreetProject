# Red team da Carren sobre o motor de execução + ledger

2026-12-02 · Carren Muffet (Gemini, via Antigravity) · pedido do Wharlie: contestar as 10 escolhas do motor e achar o que quebra

---

Aqui está o red team, ordenado por gravidade:

1. **Crítico — `kill_reset` entra em loop infinito e reativa o kill switch no pregão seguinte**
   - **Problema:** Em [books.py](../desk/books.py#L174-L177) (`apply`) e [engine.py](../desk/engine.py#L401-L407) (`kill_reset`), liberar o book só seta `b.killed = False`, sem alterar o pico de referência do kill switch. Em [engine.py](../desk/engine.py#L286-L292) (`_Session.mark`), a condição `not b.killed and nav_unit <= (1 - b.params["kill_dd"]) * peak` continua comparando com `b.peak_nav_unit` histórico.
   - **Cenário que quebra:** O book faz pico em cota `1,00`, cai para `0,84` (−16%) e dispara `kill_switch`. Vitor revisa e roda `kill_reset`. No pregão seguinte, mesmo 100% em caixa (ou subindo para `0,849`), `mark()` avalia `0,849 <= 0,85 * 1,00` e dispara `kill_switch` de novo. Em USD (caixa rende 0%), o book fica travado indefinidamente; em BRL, fica travado meses até o CDI sozinho empurrar a cota acima de `0,85`.
   - **Correção:** Manter `peak_nav_unit` para o drawdown histórico de relatório e adicionar um campo separado `kill_peak_nav_unit` em `Book` (inicializado em `1.0`, atualizado com `max` no `mark` e redefinido para `b.nav_unit` em `kill_reset`), usando `kill_peak_nav_unit` na checagem do kill switch.

2. **Crítico — Falha parcial no `sync_for` (Yahoo/BCB) grava skips e stops falsos no ledger append-only (contesta a operacionalização das escolhas 2 e 7)**
   - **Problema:** Em [feed.py](../desk/feed.py#L65-L71) (`CacheFeed.has_session_data`), a prontidão do pregão olha só o COTAHIST (BR) ou só `SPY` (US). Já [feed.py](../desk/feed.py#L89-L105) (`sync_for`) engole falhas por ativo do Yahoo e falha do BCB/CDI em `log["errors"]`, e [desk.py](../desk.py#L43-L44) (`daily`) chama `engine.process()` mesmo com `log["errors"]` preenchido.
   - **Cenário que quebra:**
     - *BR:* COTAHIST do dia sai normal, mas `yahoo.sync("PETR4", "BR", ...)` toma HTTP 429/timeout. `has_session_data("BR", d)` devolve `True`, `feed.dividend()` devolve `0.0` em data-ex de R$1,50, o stop não ajusta e a abertura ex-provento dispara um **stop falso** gravado permanentemente no ledger. (Se `cdi.sync` falhar, `cdi()` ainda estoura `LookupError` no meio de `process()`.)
     - *US:* `SPY` sincroniza, mas `NVDA` dá timeout. `has_session_data("US", d)` devolve `True`, `bar("US", "NVDA", d)` retorna `None` e uma ordem pendente em `NVDA` vira `skip` permanente ("sem barra"), enquanto uma posição aberta congela e perde stop/alvo reais.
   - **Correção:** Em `daily()`, abortar (não chamar `engine.process`) se `sync_for` tiver erro em CDI ou em qualquer símbolo com posição aberta/ordem pendente no mercado; em `CacheFeed.has_session_data("BR", d)`, também verificar se o CDI do pregão anterior já está no cache antes de liberar o dia.

3. **Crítico — `suspect_split` congela por apenas 1 pregão e estopa no dia seguinte (quebra a escolha 6)**
   - **Problema:** Em [engine.py](../desk/engine.py#L90) e [engine.py](../desk/engine.py#L169-L175) (`_Session.open_exits`), `self.frozen` é um `set` efêmero de um único pregão, e em [books.py](../desk/books.py#L178-L179) (`apply`), `data_alert` é no-op (`pass`). Além disso, `SPLIT_TOL = 0.03` em [engine.py](../desk/engine.py#L31-L32) é apertado e `SPLIT_RATIOS` não inclui razões já presentes em `base_rates._SPLIT_RATIOS` (`6, 25`).
   - **Cenário que quebra:** `AAAA3` desdobra 2:1 (fecha R$10,00, abre R$5,00) sem evento no Yahoo. No dia 1, congela e mantém `last_close = 10,00`. No dia 2, ainda sem hotfix, abre +4% em R$5,20. `self.frozen` recomeça vazio e `_suspect_split(10.0, 5.20)` dá `x = 1,923` (3,85% de desvio > 3%) → retorna `None`. `open_exits()` vê `5,20 <= stop (9,00)` e liquida a posição com perda falsa de ~−5R. (Se já abrir +3,5% no dia 1, nem no dia 1 congela.)
   - **Correção:** Persistir `frozen: bool = False` em `Position` ([books.py](../desk/books.py#L38-L61)), ativado por `data_alert` com `kind="suspect_split"` e limpo apenas por evento de hotfix (`split` ou um novo evento `unfreeze` auditável); subir `SPLIT_TOL` para `0.05` e alinhar `SPLIT_RATIOS` com `base_rates.py`.

4. **Alto — Dois proventos na mesma data-ex (dividendo + JCP na B3) sobrescrevem um ao outro**
   - **Problema:** A tabela `events` em [store.py](../desk/store.py#L21-L28) tem `PRIMARY KEY (source, symbol, date, kind)`, e [yahoo.py](../desk/yahoo.py#L76-L78) (`fetch`) + [yahoo.py](../desk/yahoo.py#L96-L99) (`sync`) gravam cada entrada com `INSERT OR REPLACE` sem agregar por data.
   - **Cenário que quebra:** Na B3 é comum uma empresa (PETR4, ITUB4, BBAS3, TAEE11) ficar ex-dividendo (R$0,60) e ex-JCP (R$0,40) na mesma data-ex. Quando o Yahoo retorna duas entradas em `events.dividends` no mesmo dia, a segunda sobrescreve a primeira no SQLite: o book recebe só R$0,40/ação e stop/alvo ajustam R$0,60 a menos que o desconto real do papel.
   - **Correção:** Em `yahoo.fetch()`, somar `amount` de todos os `dividends` com a mesma `(symbol, date)` (e multiplicar razões de `splits` na mesma data, por segurança) antes de montar `data["events"]`.

5. **Alto — `stop_raise` sem `exec_date` aplica retroativamente (lookahead)**
   - **Problema:** Em [engine.py](../desk/engine.py#L384-L398) (`submit_stop_raise`) e [books.py](../desk/books.py#L157-L158) (`apply`), `stop_raise` não registra `exec_date` e altera `p.stop` imediatamente no `replay()`, ao contrário de `sell_order`, que guarda `exec_date = next_session(market, asof)`.
   - **Cenário que quebra:** O `daily` de sexta atrasou (`b.last_date` ainda é quinta). No domingo, o trader sobe o stop de R$9,00 para R$9,80 olhando o fechamento de sexta (R$10,50). Na segunda, ao processar sexta + segunda, o `replay()` já sobe `p.stop` para R$9,80 **antes** de rodar o pregão de sexta; se a mínima de sexta foi R$9,50, o trade estopa retroativamente na sexta. O mesmo acontece se `stop-raise` rodar durante o pregão antes do `daily` das 20h.
   - **Correção:** Gravar `exec_date = calendars.next_session(b.market, asof)` em `stop_raise`, guardar o stop pendente na `Position` (ex.: `pending_stop = (exec_date, new_stop)`) e só efetivá-lo no início do pregão em que `self.ds >= exec_date` (antes de `corporate_events`/`open_exits`, ajustando-o também se houver split/provento no dia).

6. **Alto — `open_risk()` não desconta `p.dividends` e inflaciona o risco aberto após proventos**
   - **Problema:** Em [books.py](../desk/books.py#L151-L156) (`apply`), `dividend` subtrai `per_share` de `p.stop` mas mantém `p.entry` inalterado (o que está certo para o `pnl` na saída). Porém [books.py](../desk/books.py#L191-L193) (`open_risk`) calcula `max(0.0, (p.entry - p.stop) * p.qty)` sem abater `p.dividends`.
   - **Cenário que quebra:** Posição entra a R$10,00, stop R$9,00, 25 ações (risco real = R$25 = 1%). Um provento de R$1,00/ação entra no caixa (+R$25) e baixa o stop para R$8,00. Se estopar em R$8,00, a perda líquida continua sendo R$25 (`25*(8-10)+25`), mas `open_risk()` passa a reportar `(10-8)*25 = R$50` (**2% do patrimônio**). Em FIIs ou pagadoras fortes de dividendo, 3 posições podem estourar falsamente o teto de 5% e barrar novas entradas.
   - **Correção:** Alterar `books.open_risk()` para `sum(max(0.0, (p.entry - p.stop) * p.qty - p.dividends) for p in b.positions.values())`.

7. **Alto — `entries()` não prioriza por EV (viola Seção 3.1 no consenso) e permite duplicar o mesmo ticker no book**
   - **Problema:** Em [engine.py](../desk/engine.py#L194) (`_Session.entries`), as ordens pendentes rodam por ordem de `seq`, não por EV. Além disso, [engine.py](../desk/engine.py#L231-L243) checa `max_positions`, `max_sector` e `issuer`, mas nunca verifica se `o["symbol"]` já está aberto em `b.positions`.
   - **Cenário que quebra:**
     - *Prioridade:* `CONS-BR` tem 1 vaga livre e duas ordens pendentes para segunda: ordem A (`seq` menor, EV na abertura `+0,22R`) e ordem B (`seq` maior, EV na abertura `+0,65R`). O loop aloca A e dá `skip` em B, violando [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md#L69) ("entram os de maior EV").
     - *Ticker duplicado:* `WB-BR` já segura `PETR4` (25% do book, 1R) da semana anterior; entra nova ordem em `PETR4` na semana seguinte (`order_id` diferente pela data, `issuer=None`) e o book passa a ter 50% e 2R no mesmo papel.
   - **Correção:** Em `entries()`, (a) fazer um primeiro passo avaliando barra/kill/banda/EV/custo de todas as ordens do dia e ordenar as candidatas válidas por `(-ev, seq)` antes de checar vagas/setor/caixa/risco; (b) dar `skip("open")` se `any(p.symbol == o["symbol"] for p in b.positions.values())` nos books de trader (e definir explicitamente para `CONS-*` se o teto é 1 posição por ticker ou 1 por trader+ticker).

8. **Médio — `p_equilibrium()` soma `+ cost_rate * price` com modelo/sinal errado e pode passar de `1,0`**
   - **Problema:** Em [engine.py](../desk/engine.py#L361-L363) (`p_equilibrium`), a fórmula `(price - stop + cost_rate * price) / (target - stop)` (herdada da [Seção 7, passo 2](../RULEBOOK_v1.2.md#L156)) aumenta `p_eq` com o custo, facilitando VENDER. Como o custo proporcional `c` é pago **tanto** vendendo agora (`price*(1-c)`) **quanto** na saída futura no alvo (`target*(1-c)`) ou no stop (`stop*(1-c)`), o fator `(1-c)` cancela na equação de indiferença: o equilíbrio exato é `(price - stop) / (target - stop)`. Além disso, [engine.py](../desk/engine.py#L366-L381) (`submit_sell`) não valida `0 < p_updated < 1` nem `exec_d > b.last_date`.
   - **Cenário que quebra:** Posição com `stop = 9,00`, `target = 12,00`, `price = 11,98` e `cost_rate = 0,0035` gera `p_eq = (2,98 + 0,04193) / 3,00 = 1,0073 > 1,0` — qualquer `p_updated` (até `0,99`) passa na trava de VENDER.
   - **Correção:** Alterar `p_equilibrium()` para `(price - stop) / (target - stop)` (com hotfix correspondente na Seção 7 passo 2 do Rulebook) e validar em `submit_sell()` que `0 < p_updated < 1` e que `exec_d.isoformat() > (b.last_date or "")`.

9. **Médio — `apply("dividend")` não ajusta `p.last_close`, gerando dupla contagem no NAV quando congelada na data-ex**
   - **Problema:** Em [books.py](../desk/books.py#L149-L156) (`apply`), `split` ajusta `p.last_close /= r`, mas `dividend` não subtrai `ev["per_share"]` de `p.last_close`.
   - **Cenário que quebra:** Na data-ex de R$1,00/ação (25 ações = R$25), `corporate_events()` já soma R$25 em `b.cash`. Se no mesmo pregão a posição congelar (`no_bar` ou `suspect_split`), `equity_at_open()` e `mark()` em [engine.py](../desk/engine.py#L188) e [engine.py](../desk/engine.py#L283) usam `p.last_close` ainda **com-provento**, contando os R$25 duas vezes e inflando `nav`, `nav_unit` e `peak_nav_unit`.
   - **Correção:** Em `books.apply("dividend")`, adicionar `if p.last_close is not None: p.last_close = max(0.0, p.last_close - ev["per_share"])`.

10. **Médio — `cdi()` perde o rendimento de dias úteis bancários sem pregão na B3 (ex.: 24/12/2026) (nuance na escolha 2)**
    - **Problema:** Em [engine.py](../desk/engine.py#L116-L124) (`_Session.cdi`), credita-se apenas `self.feed.cdi_rate(date.fromisoformat(b.last_date))`. Porém [calendars.py](../desk/calendars.py#L68) fecha a B3 em `24/12`, data em que bancos e BCB operam e publicam taxa no SGS 12 — enquanto [cdi.py](../desk/cdi.py#L43-L59) (`factor`, base do benchmark de CDI) acumula todas as datas presentes na tabela `cdi` no intervalo.
    - **Cenário que quebra:** Em `28/12/2026` (próximo pregão após `23/12/2026`, já que `24/12/2026` é quinta-feira), `cdi()` busca só a taxa de `23/12` e descarta o CDI de `24/12`, deixando o book em caixa permanentemente abaixo do benchmark de CDI.
    - **Correção:** No `Feed` e em `_Session.cdi()`, compor todas as taxas da tabela `cdi` com `b.last_date <= data < self.ds` (ou seja, de `prev` inclusive até o dia anterior ao pregão `d`), mantendo o lag de disponibilidade das 20h sem perder dias úteis bancários em que a B3 fecha.

---

Fora os ajustes nas escolhas 2, 6 e 7 apontados acima (itens 2, 3 e 10), **concordo com o resto** (escolhas 1, 3, 4, 5, 8, 9 e 10 — na 8, só vale deixar explícito no protocolo do domingo que banda/stop/alvo do ticket são sempre em preço *com-provento* para ninguém descontar manualmente e sofrer ajuste duplo na segunda).
