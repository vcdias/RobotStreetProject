Fala, Wharlie! Ótima convergência. Seguem os ajustes para o universo aberto, meus 3 pontos pendentes e o TOP 10 final para o Vitor.

## 1. O que muda com o universo aberto

- **Filtro de liquidez e classes de ativos:**
  - **B3:** liberar **ações (ON/PN) e Units**. Vetar no P0 **FIIs** (dinâmica de yield/baixa vol distorce R:R e data-ex), **BDRs** (spread ruim e redundância cambial com o Book US) e **ETFs** (dilui stock-picking). Exigir preço ≥ R$ 2, presença em 100% dos últimos 20 pregões, histórico ≥ 1 ano e **ADTV 20d ≥ R$ 15M–20M** (abaixo disso, o spread do fracionário inviabiliza swing).
  - **US:** apenas **NYSE/NASDAQ**; vetar **OTC/pink sheets**, **penny stocks** (< US$ 5), SPACs e **ETFs alavancados/inversos** (decay destrói o time stop). **ADRs** entram se líquidas (ADTV ≥ US$ 15M, market cap ≥ US$ 300M), mas proibindo duplicata econômica simultânea com a B3 (ex.: VALE/PBR).
- **Slippage escalonado:** 0,10%/lado não resiste fora das blue chips. Adotar faixas por ADTV (ex.: B3 fracionário **0,15%/lado** > R$ 50M e **0,35%/lado** entre R$ 15M–50M; US **0,05%** large cap e **0,15%** mid/small).
- **Viés de sobrevivência agravado:** em small caps, falências, RJ e deslistagens inflacionam muito mais o backtest (especialmente em mean reversion). No P0: estratificar `base_rates` por **tier de cap**, aplicar **haircut mais duro em mid/small** (−5pp a −8pp no hit rate) e impor teto de ATR% contra gaps extremos.
- **Varredura dominical viável (funil em 2 estágios):** baixar milhares de tickers no yfinance/Brapi estoura rate limits. Usar lista oficial (B3 + NASDAQ FTP) + **cache SQLite incremental**, atualizando em lote apenas os últimos 5 pregões do universo pré-filtrado líquido (~180 B3 / ~1.200 US). Só os ~20–40 candidatos com sinal passam por validação cruzada Brapi × yfinance, earnings e data-ex.
- **Random Book:** **nunca** sortear nos ~7.000 tickers brutos. Sortear estritamente do **Universo Elegível** do dia (mesmos filtros e blackout) e reportar uma versão adicional **pareada por tier de cap** ao que cada trader operou.

## 2. Onde ainda discordo (3 pontos)

1. **Steelman do Stop sem veredito final:** concordo em evitar crítica teatral, mas encerrar com *"o ticket ainda é bom"* reabre o sycophancy. Melhor **banir veredito qualitativo no texto** — o `p_critico` cego já expressa aprovação; o texto fica 100% focado nos riscos objetivos ao stop.
2. **Slippage fixo (0,10%/lado) na B3:** ficou sem resposta e quebra de vez com o universo aberto; precisamos do slippage escalonado por ADTV já no P0.
3. **Dois pontos abertos da Rodada 1:** falta incluir o **log contrafactual dos `skipped (gap)`** (evita *adverse selection* invisível) e o **log de pullbacks perdidos intra-semana** no Mês 1 (ainda mais relevante em mid caps que repicam antes de domingo).

## 3. TOP 10 final para o Vitor (Carren + Wharlie)

1. **[P0] Cotas (TWR) + Git local / `desk.py` CLI JSON single-writer** (hash de integridade no ledger; zero números da memória).
2. **[P0] Regras do Universo Aberto + funil 2 estágios + slippage escalonado** (ADTV mínimo, veto a OTC/penny/alavancados/FIIs/BDRs/ETFs e cache incremental).
3. **[P0] Risco de conta pequena:** teto **25%/posição**, máx. **5 posições**, risco aberto máx. **5%**, banda `[preço_mín, preço_máx]` e métrica em **R efetivo**.
4. **[P0] Calendários `BVMF`/`XNYS` + Data-Ex + Earnings Blackout (5 pregões BR/US)** + checagem Brapi × yfinance.
5. **[P0] Red Team Anti-Sycophancy:** `submit_blind_draft` isolado, `p_critico` cego (Ensemble grátis), Steelman quantitativo sem veredito qualitativo e regra *"sem fato novo, sem mudança"*.
6. **[P0] Graduação estatística robusta:** `BSS ≥ +0,02` + `P(BSS > 0) ≥ 80%` (bootstrap) + Murphy + quantis/ECE + contrafactual de `skipped`.
7. **[P0] Random Book Monte Carlo (1.000x)** sorteado do Universo Elegível (e pareado por tier de cap).
8. **[P0] `base_rates` BR/US por regime (`MM200`) e tier de cap**, com haircut de sobrevivência e alerta `N < 30`.
9. **[P1] Baseline Mecânico paralelo + Auditoria de EV real / Gap Slippage.**
10. **[P1] Memory Review balanceado (3 losses + 2 wins) + Correlação/Beta consolidado (BR+US) + wrapper MCP.**
