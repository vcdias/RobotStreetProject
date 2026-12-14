# Formato dos envios do ciclo mensal do Fundamental v2

Cada envio é um objeto JSON. O desk confere, acrescenta os campos que ele mesmo calcula (pool, base rate, linha de
admissão, métricas na entrada, preço de referência, hash do dossiê, modelo) e guarda no cofre, fora do Drive.
O ledger recebe só o hash. Nada com `p` aparece nesta pasta antes do final do ciclo.
**Um envio por etapa**: o que o desk recusa por erro não conta, mas o que ele aceita não pode ser trocado.

O pacote está em `cycles_fund/{ciclo}/packet.md` (legível) e `packet.json` (completo). Os dossiês dos nomes dos
pacotes W e C e dos ativos das posições abertas (decisão 28) ficam na pasta indicada no `packet.md`, um `{ATIVO}.md`
por empresa (mais `{ATIVO}.json` e o release).

**Princípio de dados:** todo número que você citar tem de estar no dossiê. Número citado que não aparece lá é
registrado como aviso e mostrado no relatório e no red team.

## 1. Rascunho (`draft`)

```json
{
  "tickets": [
    {"book": "FUND-BR", "symbol": "CURY3",
     "thesis": "até 4 frases: por que esta empresa, por que agora",
     "variant_perception": "1 frase: o que você vê que o preço não vê",
     "p": 0.48, "p6": 0.45,
     "adjust_reason": "parte da base rate do pool (no pacote) e diz por que o seu p difere dela",
     "pre_mortem": "se este ticket não bater o índice em 12 meses, o motivo mais provável foi...",
     "fair_value": {"per_share": 24.0, "method": "P/L de 10× sobre o lucro TTM do dossiê"},
     "kill_criteria": [
       {"metric": "gross_margin", "op": "<", "value": 0.30, "consecutive_quarters": 2}
     ],
     "standard_milestones": {"revenue_ttm_yoy": 0.55, "operating_margin": 0.50},
     "variant_milestone": {"text": "DL/EBITDA ≤ 0,5 no próximo balanço", "metric": "net_debt_ebitda", "op": "<=",
                           "value": 0.5, "p": 0.75}}
  ],
  "nothing": [
    {"book": "FUND-US", "reason": "por que nenhum nome vale a vaga", "best_rejected": "EME"}
  ],
  "reviews": [
    {"pos_id": "FUND-BR-2027-01-04-CURY3", "decision": "MANTER", "p_updated": 0.50, "reason": "por quê"}
  ]
}
```

- **`p`:** probabilidade de o retorno total do ativo (com proventos) superar o do índice (B3: BOVA11; EUA: SPY) em
  pelo menos 5 p.p. em 12 meses (252 pregões), travado na entrada; vender antes não muda o desfecho.
  **`p6`:** o mesmo em 126 pregões. Entre 0,01 e 0,99.
- **Admissão:** `p_cons` = média do seu `p` pós-debate e do `p_critico` do outro trader; entra se `p_cons` ≥ base
  rate do pool + 0,05. Nome do seu pacote usa a base rate do seu pool; nome fora do seu pacote (no do outro estilo
  ou em nenhum) usa a mais alta entre a do seu pool e a do universo inteiro (decisão 26). As três estão no `packet.md`.
- **Update:** depois do bear case, `p` e `p6` só mantêm ou baixam (decisão 26). Se a crítica não convenceu, `keep`.
- **Tickets:** até 4 por mercado no ciclo de montagem (janeiro de 2027), depois 2. **Só nomes dos pacotes W e C do
  ciclo** (a tabela do `packet.md`; decisão 28): nome fora dos dois pacotes é recusado. Não pode haver posição aberta
  no mesmo ativo e book.
- **`kill_criteria`:** de 1 a 3, só com as métricas permitidas no dossiê da empresa (seção "Kill criteria
  permitidos"). Disparo com dado limpo vende na abertura seguinte; com aviso, abre revisão.
- **Marcos (decisão 29): não envie `milestones`; o desk monta a lista.** São 2 padronizados mais 0 ou 1 variante:
  - **`standard_milestones`** (obrigatório): um `p` para cada marco padronizado da seção "Marcos padronizados do
    ticket" do dossiê, com a métrica como chave. Em geral são `revenue_ttm_yoy` e `operating_margin`: "a métrica TTM
    no próximo balanço > a de hoje". Se uma faltar no dossiê, entra a próxima (`gross_margin`, depois `fcf_ttm`).
    O desk preenche métrica, operador (`>`) e limite (o valor de hoje no dossiê congelado); você não escolhe o limite.
    São pontuados contra 0,50 fixo. Chave a mais ou a menos é erro, e a mensagem diz as chaves esperadas.
  - **`variant_milestone`** (opcional, no máximo um): `text`, `metric`, `op`, `value` e `p`, com as métricas
    permitidas no dossiê e sem `consecutive_quarters`. Testa a sua variant perception no próximo balanço e é pontuado
    contra o `p` do outro trader para o mesmo marco. Não pode repetir um padronizado.
  - Ordem final do ticket: padronizados primeiro, variante por último (a ordem do `milestones_p_critico`).
- **`nothing`:** obrigatório para cada mercado sem ticket, com o melhor nome rejeitado. Fazer nada é decisão
  legítima.
- **`reviews`:** uma por posição aberta sua (MANTER, VENDER ou TRIM, com o `p` atualizado e o motivo).

## 2. Crítica (`critique`)

```json
{
  "critiques": [
    {"ticket_id": "2027-01-03-WB-BR-CURY3",
     "bear_case": "3 a 5 frases: o caminho mais provável para este nome não bater o índice, com pelo menos um dado quantitativo do dossiê.",
     "p_critico": 0.38, "p6_critico": 0.40, "milestones_p_critico": [0.55, 0.70]}
  ],
  "objections": [
    {"pos_id": "FUND-US-2027-01-04-EME", "text": "1 a 4 frases contra a posição aberta do outro", "p": 0.40}
  ]
}
```

- Critique **todos** os tickets do outro trader listados em `tickets.md`. Lá não aparecem o `p`, o `p6` nem o ajuste
  dele.
- O `p_critico`, o `p6_critico` e o `milestones_p_critico` (um `p` por marco, na ordem numerada em `tickets.md`:
  2 padronizados e, se houver, o variante por último) são às cegas e ficam no cofre até o final. O autor só vê o
  bear case. Nos padronizados, o seu `p` é pontuado contra 0,50; no variante, contra o `p` do autor.
- **`objections`:** uma por posição aberta do outro trader, mesmo que você concorde com ela. São pontuadas e não
  forçam venda.

## 3. Update (`update`)

```json
{
  "updates": [
    {"ticket_id": "2027-01-03-CM-US-EME", "action": "revise", "p": 0.44, "p6": 0.43,
     "new_fact": "o fato novo do bear case que muda o seu p"},
    {"ticket_id": "2027-01-03-CM-US-MLI", "action": "keep"},
    {"ticket_id": "2027-01-03-CM-US-FAST", "action": "withdraw", "note": "por quê"}
  ]
}
```

- Você vê os bear cases em `bear_cases.md`, nunca o `p_critico`.
- **`keep`:** mantém o `p` e o `p6`. **`revise`:** muda só o `p` e o `p6`, citando em `new_fact` o fato novo que o bear
  case trouxe. **`withdraw`:** retira o ticket.
- Tese, preço justo, kill criteria e marcos ficam travados no rascunho. Ticket sem update é mantido.
