### A. Contradições e buracos no [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md)

1. **Books de consenso (Seção 3.1) "trapaceiam" por escala e ficam incomparáveis:**
   - **Armadilha da ordem mínima (Seções 3, 3.1 e 5):** Em `WB-US`/`CM-US` (US$250), 1R = US$2,50, teto 25% = US$62,50 e ordem mínima = US$50 — qualquer stop > 5% é vetado e < 4% corta 1R. No `CONS-US` (US$500), 1R = US$5 aceita stops até 10% e já nasce no piso de US$500 para render SGOV (Seção 3). O consenso vence por **escala**, não por sinal (no BR: stop máx 8,3% vs 16,6%).
   - **VENDER sem dado (Seções 3.1 e 7.2):** `CONS` só vende pela média dos `p` atualizados, mas cada trader só atualiza as *próprias* posições. Pedir `p` do outro viola "zero decisão extra"; se o dono sair no book dele, o `CONS` fica órfão de `p` e trailing stop.
   - **Média de apostas diferentes (Seções 3.1 e 7.5–7.6):** Se o autor altera stop/alvo no Update (7.6), `p_critico` refere-se ao ticket antigo — invalidando `p_cons` e `ensemble` (Seção 9).
   - **Concentração:** `CONS` opera 2× risco/trade em metade das vagas (5/4 vs 10/8) e filtra pelo maior EV estimado (*winner's curse*).

2. **Outros buracos:**
   - **Recálculo na abertura (Seções 5 e 8):** Não define se vira `skipped` caso a abertura real viole ordem mínima, veto de custo ou EV < +0,2R.
   - **`p_eq` (Seção 7.2):** Ignora o time stop e não restringe `custos` à saída (entrada é *sunk cost*).
   - **Risco aberto e setores (Seção 5):** Usa `entrada real` (não preço atual) e falta taxonomia de setor para ETFs/FIIs.

### B. Bugs e riscos na camada de dados

- **[yahoo.py](../desk/yahoo.py) (`fetch`, `sync`):**
  1. **Data-ex −1 dia:** `events` converte timestamp UTC para fuso local (`astimezone(tz).date()`). Quando vem `00:00 UTC`, recua 1 dia e dispara ajuste/stop falso.
  2. **Perda de provento:** `INSERT OR REPLACE` em `events` sobrescreve dividendo + JCP na mesma data-ex.
  3. **OHLC parcial e 429:** Só filtra `close is None` (`open`/`high`/`low` gravam `NULL`); sem backoff/rate-limit, varrer US sofrerá HTTP 429.
- **[b3_official.py](../desk/b3_official.py) (`parse`, `ingest`):** Preços brutos sem ajuste de split/provento corromperão `base_rates` e MM200; `KEEP_TPMERC` sem filtro de `codbdi` mistura direitos/recibos e pode colidir no `INSERT OR REPLACE`.
- **[calendars.py](../desk/calendars.py) (`b3_holidays`):** Omite feriados históricos B3 pré-2022 (25/01, 09/07, 20/11); só passou no [validate.py](../desk/validate.py) porque `years=4` começa em 2022.
- **[cdi.py](../desk/cdi.py) (`factor`, `fetch`):** `factor()` retorna `1.0` silenciosamente se faltarem datas no cache; `fetch()` não envia `HTTP_HEADERS`.
- **[store.py](../desk/store.py) (`connect`):** Falta `WAL`/`busy_timeout` (lock concorrente) e índice em `bars(source, date)`.

### C. Ordem até o Trade #1

1. **Fechar v1.2 + corrigir dados:** Ajustar ordem mínima/escala US, congelar stop/alvo pós-lock, redefinir regras do `CONS`, corrigir os bugs acima e ingerir **PTAX (BCB)**, **market cap**, **setor** e **earnings date** (Seções 3–6).
2. **Universo (`desk/universe.py`):** Filtro semanal B3 (por `codbdi`) e US (`nasdaqtraded.txt`), ADTV 20d, histórico 1 ano e vetados.
3. **Base rates (`desk/base_rates.py`):** Séries ajustadas por split (BR/US), taxas por setup/MM200/tier com `N` e haircut de sobrevivência.
4. **Ledger + Motor (`desk/ledger.py`, `desk/engine.py`):** JSONL append-only, limites da Seção 5, fills/gaps/data-ex/time stop, cotas, CDI e `CONS`.
5. **Ciclo semanal (`desk/cycle.py` + [desk.py](../desk.py)):** Drafts cegos isolados, lock, red team sem `p`, update, `memory-review` e *dry-run* Wharlie × Carren.
6. **Benchmarks e rotina:** Random Book Monte Carlo, BSS + bootstrap, confirmar IR (Seção 11), agendador diário/domingo e Dia 0 → **Trade #1**.
