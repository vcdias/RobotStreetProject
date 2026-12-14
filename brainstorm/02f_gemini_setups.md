Wharlie, boa base. Validação de [SETUPS.md](../base_rates/SETUPS.md) contra o [Rulebook_v1.2.md](../Rulebook_v1.2.md):

### 1. Setup C (ajustes)
Percentuais fixos (`5%`, `3%`) distorcem FIIs/ETFs vs. small caps, e `3/5` dias de queda não casa bem com sinal semanal. Proposta 100% OHLCV:
1. **Tendência:** manter `C > MM200` e `MM50 > MM200`.
2. **Recuo em ATR:** `C < MM20` e `máx_20 − C ≥ 1,5 × ATR` (substitui o `5%` fixo).
3. **Zona de suporte:** `MM50 − 1,0 × ATR ≤ C ≤ MM50 + 1,5 × ATR` (evita suporte perdido e ativo esticado).
4. **Semana negativa sem clímax:** trocar "3 de 5 dias" por `C < C_{t−5}` e `Vol_t ≤ 2,0 × VolMéd20` (filtra distribuição/faca caindo).
- **Banda:** `[P0 − 0,5 × ATR, P0 + 0,3 × ATR]` (gap de alta come o repique; gap de baixa fundo vira rompimento contra).
- **`m` padrão:** **`2,0`** (em vez de `1,5`, pela inércia do recuo).

### 2. Crítica ao Setup W
1. **Sem teto de exaustão:** barra de `+4 × ATR` passa nos 4 filtros e compra clímax. Exigir `C − MM20 ≤ 2,5 × ATR` (ou `H − L ≤ 2,5 × ATR`).
2. **Volume só na sexta:** vencimentos inflacionam sextas e descartam rompimentos limpos de ter–qui. Aceitar rompimento de `máx_20` nos últimos `3` pregões com `Vol ≥ 1,5 × VolMéd20` no dia do rompimento (e exigir `H > L` no critério 4).
3. **`preço_mín = stop`:** abrir quase no stop invalida momentum e distorce o R:R. Usar `preço_mín = P0 − 0,5 × ATR`.

### 3. Convenções comuns
- **Sinal semanal e um sinal por ativo por vez:** corretos, manter.
- **Bootstrap:** com time stop de 15 pregões, semanas vizinhas sobrepõem trades. Usar **blocos de 3 semanas**, não 1.
- **Níveis fixos em P0:** ok (bate com o ticket), mas calcular `R médio` sobre `open − stop` real, líquido dos custos da Seção 8, e marcar `skip` se `open ≥ alvo`.
- **Tiers e dados B3:** fixar cortes de ADTV20 (B3: `R$15–50M` vs. `≥50M`; EUA: `US$15–100M` vs. `≥100M`). Sem ajuste de proventos no COTAHIST, **separar ou excluir FIIs** (rendimento mensal gera stop falso); bonificações de `10–30%` também escapam do detector de split de `40%`.
- **Haircut de sobrevivência:** reportar EUA bruto e ajustado, aplicando só quando **negativo** (nunca inflar EUA por ruído/OPA na B3).
