# Formato dos envios do domingo

Cada envio é um objeto JSON. O `desk.py sunday submit` confere, acrescenta os campos que o desk calcula
(fechamento de referência, ATR, m, R:R, EV, base rate, resultado, classe, setor) e guarda no cofre.
O ledger recebe só o hash. Nada com p aparece nesta pasta antes do final do ciclo.
**Um envio por etapa**: o que o desk recusa por erro não conta, mas o que ele aceita não pode ser trocado.

O pacote da semana está em `cycles/{ciclo}/packet.md` (legível) e `packet.json` (completo).

## 1. Rascunho (`--stage draft`)

```json
{
  "outlook": {
    "BR": "2 a 5 frases sobre o cenário brasileiro da semana",
    "US": "2 a 5 frases sobre o cenário americano",
    "predictions": [
      {"text": "BOVA11 fecha acima de 130 em 2026-12-18", "series": "BOVA11", "op": ">", "level": 130.0, "p": 0.60, "resolve_by": "2026-12-18"},
      {"text": "^VIX fecha acima de 20 em 2026-12-31", "series": "^VIX", "op": ">", "level": 20.0, "p": 0.35, "resolve_by": "2026-12-31"}
    ]
  },
  "shadow_forecasts": [
    {"shadow_id": "2026-12-06-SH-US-W-AAPL", "p": 0.32, "note": "base rate + recuo limpo"}
  ],
  "memory_review": "o que os post-mortems do pacote mudam no seu processo esta semana",
  "reviews": [
    {"pos_id": "WB-BR-2026-12-07-PETR4", "decision": "MANTER", "p_updated": 0.42,
     "reason": "por quê", "new_stop": null}
  ],
  "tickets": [
    {"book": "WB-BR", "symbol": "PETR4",
     "thesis": "até 3 frases: por que agora",
     "band": [40.10, 41.30], "stop": 38.50, "target": 45.70,
     "p_base": 0.40, "dp_macro": 0.00,
     "adjust_reason": "base rate da célula 0,33 (N 812); +0,07 porque ...",
     "kill_criteria": "notícia ou preço que dispara saída antecipada",
     "pre_mortem": "Se perder, o motivo mais provável é ...",
     "earnings_date": null, "earnings_source": "RI da Petrobras: próximo resultado em 2027-02-26"}
  ],
  "nothing": [
    {"book": "WB-US", "reason": "por que não há trade", "best_rejected": "ticker e motivo, ou 'nenhum elegível'"}
  ],
  "post_mortems": [
    {"pos_id": "...", "result": "perda", "decision_quality": "boa", "text": "o que aconteceu e o que fica"}
  ]
}
```

Regras que o desk confere:
- `outlook`: texto para cada mercado do ciclo (usando apenas os números do bloco **Macro e Mercado** congelado no pacote — nenhum número da memória nem de busca web, **para ambos os traders**) e 2 a 3 previsões verificáveis com `p` e `resolve_by` em até 28 dias, **restritas às séries verificáveis** `SPY`, `BOVA11`, `^VIX`, `USDBRL` ou `CDI`. Para resolução automática no `desk.py score`, informe **`series`, `op` (`>`, `>=`, `<`, `<=`) e `level` juntos** — a resolução automática compara o **fechamento do último pregão em ou antes de `resolve_by`** (não use campos estruturados para eventos de caminho do tipo "em algum pregão até a data").
- `shadow_forecasts`: obrigatório um `p` (0 a 1) para **cada** `shadow_id` sorteado no pacote, mesmo quando todos os books fazem `FAZER NADA`.
- `reviews`: uma por posição aberta nos seus books. `VENDER` só com `p_updated` < p_eq do pacote.
  `new_stop` (opcional, só com MANTER) precisa ficar acima do stop atual e abaixo do último fechamento.
- `outlook.predictions`: 2 ou 3, obrigatório.
- `tickets`: até 3 por book, só no seu setup (Wharlie = W, Carren = C), só ativos do universo da semana (FIIs não são elegíveis) e sem posição
  ou ordem aberta no mesmo book. `stop < banda_mín ≤ fechamento de referência ≤ banda_máx < alvo`.
  `p_base` é o seu p sem o macro; `dp_macro` é o ajuste macro, `|dp_macro| ≤ 0,05`; o desk calcula `p = p_base + dp_macro`.
  `adjust_reason` parte da taxa histórica da célula. Na B3, `earnings_source` é obrigatório (onde você conferiu) e
  `earnings_date` vai se houver resultado próximo; nos EUA o desk usa o calendário da Nasdaq.
- Ativo em que o seu setup **não** disparou na semana: aceito, mas o EV usa a regra conservadora (não-alvo = −1R).
- `nothing`: obrigatório para cada book seu sem ticket, e proibido em book com ticket.
- `post_mortems`: um por trade fechado desde o último ciclo (`result`: "ganho" ou "perda";
  `decision_quality`: "boa" ou "ruim"). `memory_review` nunca vazio.

## 2. Red team (`--stage critique`)

Você recebe os tickets do outro trader sem o p dele (`cycles/{ciclo}/tickets.md`).

```json
{"critiques": [
  {"ticket_id": "2026-12-06-CM-BR-WEGE3", "p_critico": 0.28,
   "steelman": "2 a 4 frases: o caminho mais provável até o stop em até 25 pregões, com pelo menos 1 dado quantitativo novo. Sem veredito.",
   "earnings_claim": null}
]}
```

- Critique **todos** os tickets do outro trader. Omitir crítica só acontece pelo prazo (`advance --force`).
- `earnings_claim` (opcional): `{"date": "AAAA-MM-DD", "source": "..."}` se você achou resultado da empresa dentro do
  blackout que o dono não declarou. Vale para o final check dos dois books.

## 3. Update (`--stage update`)

Você vê os Steelman (`cycles/{ciclo}/steelman.md`), nunca o p_critico.

```json
{"updates": [
  {"ticket_id": "2026-12-06-WB-BR-PETR4", "action": "keep"},
  {"ticket_id": "2026-12-06-WB-US-AMZN", "action": "revise", "p_post": 0.36,
   "new_fact": "o fato novo que o red team trouxe", "stop": 231.0},
  {"ticket_id": "2026-12-06-WB-US-TXN", "action": "withdraw", "note": "por quê"}
]}
```

- `keep`: p e níveis ficam. `revise`: exige `new_fact` e um Steelman publicado para o ticket; pode mudar `p_post` (**só mantendo ou reduzindo em relação ao rascunho: `p_post ≤ p_pre`**),
  `band`, `stop`, `target` (Δp_macro não muda). `withdraw`: retira o ticket (ele continua registrado).
- Um item por ticket. Ticket sem update = keep.

## 4. Re-crítica (`--stage recritique`)

Só quando o dono mudou banda, stop ou alvo (lista em `cycles/{ciclo}/updates.json`). O p_critico novo vale para o
consenso.

```json
{"critiques": [{"ticket_id": "2026-12-06-WB-US-AMZN", "p_critico": 0.30}]}
```
