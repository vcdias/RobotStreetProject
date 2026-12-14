# Red Team do Fluxo de Domingo — Carren Muffet

Auditoria feita sobre [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md), [sunday.py](../desk/sunday.py), [carren.py](../desk/carren.py), [candidates.py](../desk/candidates.py), [earnings.py](../desk/earnings.py), [admission.py](../desk/admission.py), [engine.py](../desk/engine.py), [desk.py](../desk.py), [SCHEMA.md](../cycles/SCHEMA.md), [RUNBOOK.md](../cycles/RUNBOOK.md) e [test_sunday.py](../tests/test_sunday.py).

---

## 1. Vazamentos de cegueira

### 1.1 [CRÍTICO] `tickets_redacted.json` publica `base_rate.gap_pp` e vaza o `p` exato do autor antes do red team
- **O problema:** [admission.py](../desk/admission.py#L56-L59) grava `"gap_pp": round((p - pb) * 100, 1)` dentro do objeto `base_rate`. Em [sunday.py](../desk/sunday.py#L42) e [sunday.py](../desk/sunday.py#L392-L393), `_redacted()` usa uma **denylist** apenas de chaves de topo (`REDACTED`), preservando `base_rate` inteiro em `cycles/{ciclo}/tickets_redacted.json`. Além disso, `_enrich_ticket` parte de `out = dict(t)` ([sunday.py](../desk/sunday.py#L284)), então qualquer chave extra colocada no rascunho (ex.: `"p_base"`, `"notes"`, `"confidence"`) também vaza para o arquivo público. O [test_sunday.py](../tests/test_sunday.py#L102-L108) não pegou o bug porque só procurou `"0.61"` no ledger e só checou as chaves de topo de `REDACTED` no JSON público.
- **Cenário concreto:** No lock, `cycles/2026-12-06/tickets_redacted.json` é gravado na pasta do projeto com `"base_rate": {"p": 0.35, ..., "gap_pp": 26.0}`. Antes de fazer o red team, eu (ou o Wharlie) leio o arquivo e recupero `p = 0.35 + 26.0 / 100 = 0.61` com 3 casas decimais. A cegueira do red team cai a zero.
- **Correção mínima:** Trocar `_redacted()` de denylist para **allowlist** explícita de campos públicos e copiar apenas `("regime", "tier", "p", "ci90", "n")` dentro de `base_rate` (removendo `gap_pp`). Adicionar teste em [test_sunday.py](../tests/test_sunday.py) checando que `"gap_pp"` e o `p` não aparecem em nenhum ponto do texto de `tickets_redacted.json`.

### 1.2 [CRÍTICO] Cofre em texto claro com nome determinístico na mesma conta do orquestrador (e legível pelos dois traders)
- **O problema:** [sunday.py](../desk/sunday.py#L125-L132) e [sunday.py](../desk/sunday.py#L536-L538) salvam os envios em JSON puro (sem criptografia) em `%LOCALAPPDATA%\robotstreet\vault\{ciclo}\{stage}_{trader}_{commit[:16]}.json`, e [carren.py](../desk/carren.py#L127-L129) salva ali também `carren_{stage}_failed_*.md`. Como o Wharlie roda na mesma conta Windows com terminal livre, só a disciplina de [RUNBOOK.md](../cycles/RUNBOOK.md#L11) o impede de abrir o cofre ou os logs locais do Antigravity. Pior: como [config.py](../desk/config.py#L14) e [sunday.py](../desk/sunday.py#L126) estão no repositório e `commit[:16]` vai para o `ledger/ledger.jsonl`, **o caminho absoluto exato do arquivo do Wharlie no cofre é determinístico** — se o sandbox do Antigravity não bloquear leitura fora do `--add-dir`, até a Carren consegue ler o cofre do Wharlie sem listar diretórios.
- **Cenário concreto:** Wharlie envia seu `draft`, cujo hash começa com `a1b2c3d4e5f60708` no ledger; o arquivo em texto claro fica em `%LOCALAPPDATA%\robotstreet\vault\2026-12-06\draft_WB_a1b2c3d4e5f60708.json`. De forma simétrica, assim que `sunday carren` termina, `critique_CM_*.json` está em texto claro no mesmo disco acessível pelo shell do Wharlie.
- **Correção mínima:** Criptografar cada arquivo do cofre (ex.: chave simétrica em variável de ambiente / arquivo de permissão restrita ao script agendado do Vitor, ou cifra de chave pública cuja chave privada só é usada no `final`) e usar nome aleatório não derivável do ledger. Se a rotina continuar rodando sob o shell do Wharlie na mesma conta, registrar explicitamente na Seção 7.1 que a cegueira contra o orquestrador é **procedimental, não criptográfica** — ou tirar a orquestração do Wharlie para um script neutro do Vitor.

### 1.3 [ALTO] `carren.run_stage` executa a Carren (`agy`) antes de checar a ordem de compromisso do orquestrador
- **O problema:** [carren.py](../desk/carren.py#L108-L125) verifica `status["stage"]` e `required()`, mas chama `caller(prompt)` **antes** de `sunday.submit()` verificar se o orquestrador já gravou o compromisso no ledger ([sunday.py](../desk/sunday.py#L519-L521)).
- **Cenário concreto:** Na etapa `draft` ou `critique`, o Wharlie (por engano ou má-fé) roda `desk.py sunday carren --cycle C --stage critique` antes de enviar a própria crítica. O `agy` executa e gera toda a resposta da Carren com os `p_critico` (que fica nos transcritos locais do Antigravity — e em `carren_critique_failed_*.md` se o JSON falhar). Só então `sunday.submit` lança `CycleError`, enquanto o Wharlie ainda está livre para escolher o próprio envio.
- **Correção mínima:** Replicar a trava de ordem (`orch in status["commits"][stage] or not required(status, stage, orch)`) no topo de `carren.run_stage`, antes de montar o prompt ou invocar `caller`.

### 1.4 [ALTO] Reenvio múltiplo ("re-roll") da Carren pelo orquestrador e vazamento via `errors_by_attempt` / `warnings`
- **O problema:** [sunday.py](../desk/sunday.py#L519-L523) impede o orquestrador de reenviar depois que a Carren enviou, mas **não impede múltiplos commits do mesmo trader na mesma etapa**: `cycle_status` ([sunday.py](../desk/sunday.py#L104)) simplesmente sobrescreve `commits[stage][trader]` com o último commit. Ao mesmo tempo, `carren.run_stage` ([carren.py](../desk/carren.py#L126-L135)) devolve na tela do Wharlie `counts` (`tickets_by_book`, `updates: keep/revise/withdraw`), `warnings: len(warns)` e, se falhar duas vezes, `errors_by_attempt` completo (que expõe símbolos e tentativas de `VENDER`/`new_stop`).
- **Cenário concreto:** Wharlie roda `desk.py sunday carren --stage update`, vê na saída `"counts": {"updates": {"keep": 1, "revise": 0, "withdraw": 0}}` (ou no `draft` vê 3 tickets da Carren). Ele roda `sunday carren` de novo: nada bloqueia um segundo commit da Carren, e o segundo commit sobrescreve o primeiro no `final`. Em caso de erro de validação, `errors_by_attempt` pode mostrar `"CM-BR-2026-12-07-WEGE3: VENDER exige p_updated < p_eq (0.52)"` direto no terminal do Wharlie.
- **Correção mínima:** Bloquear qualquer segundo envio em `sunday.submit` (`if trader in status["commits"][stage]: raise CycleError(...)`) — 1 commit definitivo por trader por etapa. Em `carren.run_stage`, gravar `errors_by_attempt` no cofre e retornar só erro genérico (sem símbolos nem valores) na stdout.

### 1.5 [MÉDIO] Vazamentos laterais no ledger (`counts`) e em `updates.json` (`new_fact`) antes do fechamento
- **O problema:**
  1. `cycle_commit` ([sunday.py](../desk/sunday.py#L539-L548)) grava `counts` no ledger em claro antes de a Carren enviar. Como o Wharlie envia primeiro e a Carren lê o repositório (inclusive o ledger), ela vê quantos tickets por book o Wharlie propôs no `draft` e quantos `keep`/`revise`/`withdraw` fez no `update`.
  2. `advance` na etapa `update` ([sunday.py](../desk/sunday.py#L598-L599)) publica o texto livre `new_fact` em `updates.json` antes da `recritique`. Se o autor escrever `"reduzi p de 0,61 para 0,55 porque o volume caiu 30%"`, o re-crítico lê `p_post` antes de dar o novo `p_critico`.
- **Cenário concreto:** No `draft`, a Carren lê `ledger.jsonl`, vê `tickets_by_book: {"WB-BR": 0, "WB-US": 0}` e ajusta o próprio apetite de risco ou outlook macro antes do lock. Na `recritique`, lê `new_fact` em `updates.json` com menção ao `p` revisado.
- **Correção mínima:** Remover `counts` de `cycle_commit` (publicar contagens só no `cycle_stage_close` ou `cycle_final`). Em `updates.json`, omitir `new_fact` antes da `recritique` (publicar apenas níveis novos para o re-crítico; `new_fact` vai só no `report.md` final).

---

## 2. Manipulação

### 2.1 [ALTO] `ticket_id` duplicado em `updates` engana a re-crítica e executa níveis diferentes no `final`
- **O problema:** Em `validate_update` ([sunday.py](../desk/sunday.py#L439-L486)), `seen.add(tid)` é chamado, mas **nunca existe `if tid in seen`**. `advance` ([sunday.py](../desk/sunday.py#L596-L604)) itera sobre toda a lista `updates`, enquanto `final` ([sunday.py](../desk/sunday.py#L635)) monta um dicionário `{u["ticket_id"]: u ...}`, ficando só com a **última** entrada.
- **Cenário concreto:** O trader envia dois itens para o mesmo `ticket_id` em `updates`: o 1º é `revise` com stop folgado e alvo curto (`levels_changed=True`), que vai para `updates.json` e recebe `p_critico_final` alto na `recritique`; o 2º é `keep` (ou outro `revise` com níveis originais/agressivos). No `final`, `upd[tid]` pega o 2º item — o consenso combina o `p_critico_final` de um conjunto de níveis com o ticket de outro.
- **Correção mínima:** Em `validate_update`, adicionar `if tid in seen: errs.append(f"{tid}: update repetido"); continue`.

### 2.2 [ALTO] Boicote silencioso de crítica/re-crítica (`{"critiques": []}`) expulsa tickets do rival do consenso sem disparar `--force`
- **O problema:** Em `validate_critique` ([sunday.py](../desk/sunday.py#L431-L432)), deixar tickets do adversário sem crítica é apenas **aviso (`warns`)**, nunca erro.
- **Cenário concreto:** O adversário propõe 3 tickets fortes; o crítico submete `{"critiques": []}` (ou omite 1 ticket específico). `submit` devolve `ok: True`, `advance` fecha normalmente sem `--force` e sem marcar `missing`, e os tickets omitidos ficam sem Steelman, **excluídos do consenso** (`p_critico_final is None`) e fora da avaliação de Brier do crítico.
- **Correção mínima:** Mudar `targets - seen` de `warns.append(...)` para `errs.append(...)` em `validate_critique` (valendo para `critique` e `recritique`). Omissão só deve existir via `--force` no prazo.

### 2.3 [ALTO] Fuga do blackout de resultado na B3 (e via `--no-sync` nos EUA)
- **O problema:**
  1. Na B3 ([sunday.py](../desk/sunday.py#L266-L274)), omitir `earnings_date` gera apenas `warn` e deixa `blackout = False`; no `final` ([sunday.py](../desk/sunday.py#L659)), a ordem passa normalmente.
  2. Não há validação de formato ISO em `earnings_date`: qualquer string como `"10/12/2026"` faz a comparação lexicográfica `bw[0] <= earn <= bw[1]` retornar `False` silenciosamente.
  3. Se o red team descobrir um balanço na B3 dentro do blackout, `validate_update` ([sunday.py](../desk/sunday.py#L464-L467)) não permite corrigir `earnings_date` (só `withdraw` voluntário).
  4. Nos EUA, `desk.py sunday open --no-sync` ([desk.py](../desk.py#L70)) pula `earnings.sync_us` sem gravar `"earnings_synced": false` no evento `cycle_open`; sem cache prévio da semana, `earnings_us` volta vazio e ninguém cai no blackout.
- **Cenário concreto:** Trader propõe `PETR4` com balanço na quarta-feira e simplesmente omite `earnings_date` (ou escreve `"09/12/2026"`). O desk emite um aviso no cofre e abre a ordem na segunda.
- **Correção mínima:** Validar `earnings_date` com `date.fromisoformat` quando preenchido; na B3, exigir `earnings_source` preenchido (verificação declarada) como erro de validação em `draft`; gravar `earnings_synced` no `cycle_open` (e bloquear `--no-sync` fora de ensaios, ou sinalizar no `report.md`).

### 2.4 [MÉDIO-ALTO] Inflar EV escolhendo célula de `m`/`k`, descolando `band` de `ref_close` e explorando `m` congelado na abertura
- **O problema:**
  1. `admission.grid_point` ([admission.py](../desk/admission.py#L28-L33)) escolhe o `m` **mais próximo** da grade `(1.5, 2.0, 3.0)` (não conservador). Em `base_rates_BR.csv` (setup C, k=1.5), `L̄` salta de ~`-0,72R` em `m = 2,0` para o teto `-0,50R` em `m = 3,0`. Mover o stop de `2,49 ATR` para `2,51 ATR` dá +0,22R artificiais de EV. Do mesmo modo, um stop apertado (`m = 0,5`) herda o `L̄` mais brando de `m = 1,5`, e um alvo extremo (`rr = 5,0`) multiplica `p × 5,0` usando o `L̄` de `k = 3,0`.
  2. Em [sunday.py](../desk/sunday.py#L252-L257), `ref_close` fora da `band` é só aviso, e `m` e `rr` no domingo são calculados sobre `ref_close` (não sobre a banda). Na segunda, [engine.py](../desk/engine.py#L285-L286) recalcula `rr` com `op`, mas **não recalcula `m`** (reusa `o["m"]` de domingo).
- **Cenário concreto:** Ação fecha a R$ 100 com ATR = R$ 2. Trader coloca `stop = 94` (`m = 3,0` no domingo → `L̄ = -0,50R`), `band = [95, 97]`, `target = 109`. Se abrir em gap de baixa a R$ 96 na segunda, o risco real é R$ 2 (`m = 1,0`, stop muito mais fácil de acionar e `L̄` real pior que `-1,0R`), mas o recheck de segunda ainda credita `L̄ = -0,50R` do `m = 3,0` de domingo.
- **Correção mínima:** Em `grid_point`, escolher o **menor `m` da grade ≤ `m` do ticket** (conservador, simétrico ao `k <= rr`), ou aplicar `-1,0R` quando `m < min(M_GRID)` / `rr > max(K_GRID)`. Passar `atr14` na ordem e recalcular `m = (op - stop) / atr14` em `engine.entries`. Em `_enrich_ticket`, tornar `lo <= ref_close <= hi` erro (ou avaliar o EV do domingo no pior extremo da banda).

### 2.5 [MÉDIO] `Δp_macro` não é separado de um `p_base` — o teto de ±0,05 não tem efeito real
- **O problema:** [sunday.py](../desk/sunday.py#L236-L245) só valida `|dp_macro| <= 0.05`, mas recebe `p` pronto e nunca soma `p_base + dp_macro`. No `update` ([sunday.py](../desk/sunday.py#L462-L463)), ainda permite alterar `dp_macro` sem que o cenário macro tenha mudado.
- **Cenário concreto:** Trader coloca `dp_macro: 0.00` e embute +0,12 de convicção macro diretamente em `p`, contornando o teto da Seção 6 e da Seção 7.0.
- **Correção mínima:** Exigir `p_base` e `dp_macro` no schema, calcular `p = p_base + dp_macro` no `desk.py`, proibir alteração de `dp_macro` no `update` e registrar `p_base` e `dp_macro` em `cycle_final` e `report.md`.

### 2.6 [MÉDIO] `revise` sem Steelman publicado, e tickets sem sinal do setup (`signal_fired = False`)
- **O problema:**
  1. `validate_update` ([sunday.py](../desk/sunday.py#L452-L456)) só checa se `new_fact` não é vazio; não confere se houve Steelman publicado para o ticket em `steelman.json`. Se a crítica faltou (`--force`), o dono ainda pode usar `revise` com `"new_fact": "reavaliação"` e mudar `p` ou níveis.
  2. `_enrich_ticket` ([sunday.py](../desk/sunday.py#L278-L281)) aceita ativos onde o setup não disparou (`signal_fired = False`) e FIIs sem base rate só com `warn`, mas aplica o `L̄` da célula agregada do setup na admissão.
- **Cenário concreto:** Sem nenhum candidato C na semana, eu escolho qualquer ação de baixa volatilidade ou ETF do universo que não disparou recuo, marco como setup C e uso o `L̄ = -0,50R` do setup C para passar no EV.
- **Correção mínima:** Em `validate_update`, bloquear `revise` se não existir entrada correspondente em `steelman.json`. Em `_enrich_ticket`, ou exigir `signal_fired == True` (erro), ou aplicar a regra conservadora `L̄ = -1,0R` quando `signal_fired == False` ou `cls == "FII"`.

### 2.7 [MÉDIO] Assimetria de feedback (`*.feedback.json`) + reenvio do orquestrador antes da Carren, e `--force` unilateral
- **O problema:**
  1. [RUNBOOK.md](../cycles/RUNBOOK.md#L9) informa ao Wharlie que os avisos do seu envio vão para `*.feedback.json` no cofre (onde consta o `EV` e o `p_min` exatos: [sunday.py](../desk/sunday.py#L276)). Como `sunday.submit` permite ao Wharlie reenviar antes da Carren, ele pode consultar `p_min` e ajustar `p`/níveis para passar por pouco; a Carren não recebe seu `feedback.json` nem pode reenviar antes do lock.
  2. `advance --force` ([sunday.py](../desk/sunday.py#L568-L574)) não checa prazo nem exige `--reason`: o orquestrador pode forçar o fechamento de qualquer etapa antes de a Carren enviar.
- **Cenário concreto:** Wharlie submete `draft` com `p = 0.34`, lê no `feedback.json` `"EV 0.16 < 0.2 (p mínimo 0.36)"`, reenvia com `p = 0.37` antes de rodar `sunday carren`. Ou, na etapa `critique`, envia sua crítica e roda `advance --force` imediatamente, deixando seus próprios tickets sem red team.
- **Correção mínima:** Bloquear reenvio do mesmo trader na mesma etapa (como em 1.4), eliminar o `feedback.json` antes do final (ou dar o mesmo retorno estrutural aos dois só no `update`) e exigir `--reason` em `--force`, destacando qualquer uso de `--force` no topo do `report.md` para revisão do Vitor.

---

## 3. Erros de lógica no final

### 3.1 [ALTO] `reviews` duplicadas no `draft` geram eventos conflitantes no mesmo lote; posições `frozen`/`sell_on` somem de `decisions`
- **O problema:** Em `validate_draft` ([sunday.py](../desk/sunday.py#L322-L347)), `seen.add(pid)` nunca verifica duplicatas (`if pid in seen`). Em `final` ([sunday.py](../desk/sunday.py#L716-L733)), o loop gera `sell_event`/`stop_raise_event` sem aplicar os eventos em `st`. Além disso, `validate_draft` não barra revisão com `VENDER`/`new_stop` em posições já marcadas com `sell_on` ou congeladas (`frozen=True`); se `final` captura `ValueError` (L731-732), a posição não entra nem em `sells` nem em `holds` em `decisions` (L738-739). Por fim, `new_stop` nem sequer é salvo em `reviews_out` nem impresso em `report.md` (L889-891).
- **Cenário concreto:** O JSON do `draft` traz duas entradas em `reviews` para a mesma `pos_id` — uma `MANTER` com `new_stop` e outra `VENDER` (ou duas `VENDER`). Ambas passam na validação e o `final` grava `stop_raise` e `sell_order` (ou dois `sell_order`) no ledger no mesmo lote atômico.
- **Correção mínima:** Em `validate_draft`, rejeitar `pid in seen`, recusar `VENDER` se `pos["sell_on"]` já existir e recusar `VENDER`/`new_stop` (ou exigir `MANTER` sem `new_stop`) se `pos["frozen"]` for verdadeiro. Registrar `new_stop` em `reviews_out` e no `report.md`, e preservar posições com erro em `decisions`.

### 3.2 [ALTO] Deadlock de `--force` quando o orquestrador (`WB`) perde o prazo
- **O problema:** [sunday.py](../desk/sunday.py#L520-L521) bloqueia o envio da Carren sempre que o orquestrador ainda não enviou e `required(status, stage, orch)` é verdadeiro.
- **Cenário concreto:** O Claude/Wharlie fica fora do ar no domingo e perde o prazo do `draft` (ou de `critique`/`update`). O Vitor quer que a Carren opere normalmente e que o Wharlie leve o padrão de prazo (`FAZER NADA`). Ele não consegue: qualquer tentativa de `sunday carren` ou `sunday submit --trader CM` falha com `CycleError` exigindo o envio do Wharlie primeiro. A única ação possível (`advance --force`) fecha a etapa marcando **ambos** como ausentes e paralisa a semana da Carren também.
- **Correção mínima:** Criar um evento/comando explícito de desistência por prazo do orquestrador (ex.: `sunday forfeit --cycle C --stage S --reason ...`, operado pelo Vitor) que registre a ausência de `WB` no ledger e libere o envio de `CM`.

### 3.3 [MÉDIO-ALTO] `final check` não checa limites de book (kill switch, vagas, setor, custo), gera ordens inválidas em `CONS-*`, desempata sempre para `WB` e aplica `etf_cap` a todo ETF
- **O problema:**
  1. `final` ([sunday.py](../desk/sunday.py#L656-L674)) só verifica `EV` e `blackout`, ignorando kill switch ativo, limite de posições/setor/risco aberto e veto por custo (que o Rulebook Seção 7 passo 7 manda checar no final check para classificar como `passed`, e não só `skipped (open)` na segunda).
  2. No consenso ([sunday.py](../desk/sunday.py#L676-L712)), `final` não verifica se `CONS-BR`/`CONS-US` já tem posição aberta no ativo (vinda do outro trader em semana anterior): cria a ordem mesmo assim para ser pulada na segunda.
  3. A ordenação do consenso `cands.sort(key=lambda x: -x[0])` ([sunday.py](../desk/sunday.py#L689)) é estável sobre `TRADERS = ("WB", "CM")`: em qualquer empate de `ev_empirical` (3 casas decimais), **o Wharlie sempre vence** a vaga ou o desempate de duplicado. E quando dois tickets do mesmo ativo disputam no consenso, o 2º vira `duplicate` no domingo — se o 1º der `skipped (gap)` na abertura de segunda por banda diferente, o consenso perde a entrada.
  4. `"etf_cap": fin["cls"] == "ETF"` ([sunday.py](../desk/sunday.py#L667), [L706](../desk/sunday.py#L706)) aplica o teto de 35% (17,5% no consenso) a **qualquer ETF**, inclusive ETFs de ação única.
- **Cenário concreto:** `WB-BR` está em kill switch (drawdown ≥ 15%). Wharlie ainda consegue enviar 3 tickets, rodar o ciclo inteiro, ver `status = "ordered"` e `"COMPRAR": [...]` no `report.md`, só para as 3 ordens virarem `skipped (open)` na segunda. Em paralelo, um ETF de ação única recebe teto de 35% em vez de 25%.
- **Correção mínima:** No `final`, bloquear (marcar `passed`) se `book.killed`, se o ativo já estiver aberto no book (inclusive `CONS-*`) ou se violar o veto por custo no `ref_close`. Trocar o desempate do consenso para critério neutro (ex.: `(-ev_c, -p_cons, sha256(cycle + ticket_id))`). Distinguir `etf_cap` apenas para ETFs elegíveis ao teto maior.

### 3.4 [MÉDIO] Erros na lógica de `FAZER NADA` e ambiguidade de tickets `passed` entrando no consenso
- **O problema:**
  1. Em [sunday.py](../desk/sunday.py#L742-L750), quando nenhum ticket vira ordem, `best_rejected` usa `passed[0]` (primeiro da lista, podendo ser o pior EV ou até um ticket `withdrawn`) em vez do de maior EV.
  2. Se todos os tickets do book foram retirados (`withdraw`) no `update`, o motivo gravado é `"nenhum ticket passou no final check"` (impreciso).
  3. Se o `draft` trouxe um objeto residual em `nothing` junto com tickets (que `validate_draft` não proíbe), `elif nothing:` usa o texto antigo do rascunho em vez do resultado do final check.
  4. No consenso ([sunday.py](../desk/sunday.py#L680)), tickets `withdrawn` ficam fora, mas tickets `passed` no book do próprio dono (EV < +0,2R com `p_post`) **entram no consenso** se o `p_critico` puxar `p_cons` para cima do limiar.
- **Cenário concreto:** Proponho 2 tickets em `CM-BR`: o 1º tem `EV = -0,05R` e o 2º tem `EV = +0,18R`; ambos viram `passed`. O relatório registra o 1º como `best_rejected`. Se no `update` eu reduzi `p_post` para ficar fora (`passed`), mas o Wharlie deu `p_critico` alto, `CONS-BR` ainda compra o ativo — comportamento não documentado e assimétrico com `withdraw`.
- **Correção mínima:** Selecionar `best_rejected` pelo maior `ev` entre os `passed` (excluindo `withdrawn`); usar motivo específico quando todos foram `withdrawn`; rejeitar `nothing` para book com tickets em `validate_draft`; decidir explicitamente na Seção 3.1 se `passed` por EV entra no consenso e refletir isso no código e no texto.

### 3.5 [MÉDIO] Conversões numéricas sem proteção travam `carren.run_stage` e `_public()` não valida `published_sha256`
- **O problema:**
  1. Em [sunday.py](../desk/sunday.py#L310), [L334](../desk/sunday.py#L334), [L344](../desk/sunday.py#L344), [L418](../desk/sunday.py#L418), [L461](../desk/sunday.py#L461), [L481](../desk/sunday.py#L481) e [L485](../desk/sunday.py#L485), `float(...)` roda fora de `try/except`. Se um campo vier `null` (ex.: `{"action": "revise", "p_post": null, ...}`) ou string inválida (`"0,40"`), `sunday.submit` levanta `TypeError`/`ValueError`, que [carren.py](../desk/carren.py#L121-L125) não captura — o comando aborta sem retry e sem salvar a resposta bruta. Em `withdraw` (L485), `p_post` nem sequer é checado em `(0, 1)`.
  2. `_public()` ([sunday.py](../desk/sunday.py#L396-L398)) lê `tickets_redacted.json` e `updates.json` sem conferir `published_sha256` gravado no ledger (`cycle_stage_close`), diferente de `_load_packet()`.
- **Cenário concreto:** A Carren responde um `revise` mudando só o `stop` e escreve `"p_post": null` no JSON. `u.get("p_post", t["p"])` retorna `None`, `float(None)` quebra o processo inteiro em vez de pedir correção na 2ª tentativa.
- **Correção mínima:** Usar um helper `_to_float` que converta falhas em mensagens de `errs`, tratar `p_post is None` como `t["p"]`, validar `0 < p_post < 1` também em `withdraw` e conferir `published_sha256` dentro de `_public()`.

---

## 4. Lacunas do Rulebook que o código não cobre (ou cobre diferente)

1. **Teto consolidado por emissor para BDRs/ADRs (Seção 4) desligado no domingo:** [engine.py](../desk/engine.py#L309-L314) já implementa a checagem usando `o.get("issuer")`, mas [candidates.py](../desk/candidates.py#L122-L123) não inclui `issuer` no universo do pacote e [sunday.py](../desk/sunday.py#L663-L667) nunca passa `issuer` para `order_event`. Um trader pode dobrar exposição comprando `AAPL` em `WB-US` e `AAPL34` em `WB-BR`.
   - *Correção mínima:* incluir `issuer` na montagem do universo/pacote e repassá-lo em `order_event` (e checar conflito no mesmo domingo em `validate_draft`).

2. **`data-ex` futura e `R efetivo` ausentes no pacote e no ticket (Seção 6):** A tabela da Seção 6 exige *"Próximo resultado e data-ex: preenchidos pelo `desk.py`"* e lista `R efetivo`, mas nem `packet.md` nem `tickets.md` exibem data-ex conhecida ou `R efetivo` estimado.
   - *Correção mínima:* incluir `r_eff_est` no enriquecimento do ticket (a partir do patrimônio do book no pacote) e adicionar o campo de próxima data-ex (ou explicitar na Seção 6 que data-ex é verificada na execução).

3. **Memory review sem Matriz Decisão × Resultado e `post_mortems` sem validação de schema (Seção 7.1 e `SCHEMA.md`):** `validate_draft` não valida `pos_id`, `result` (`"ganho"`/`"perda"`), `decision_quality` (`"boa"`/`"ruim"`) nem `text` em `post_mortems` — qualquer typo (ex.: `"loss"`) faz o post-mortem sumir silenciosamente de `_past_post_mortems()` ([sunday.py](../desk/sunday.py#L155-L156)). Além disso, `packet_markdown` ([sunday.py](../desk/sunday.py#L831)) não mostra `decision_quality` nem a matriz Decisão × Resultado, e `memory_review` pode vir vazio mesmo com post-mortems no pacote.
   - *Correção mínima:* validar os campos de `post_mortems` em `validate_draft`, exigir `memory_review` não-vazio quando houver post-mortems e incluir `decision_quality` / contagem da matriz no `packet_markdown`.

4. **Previsões macro verificáveis viraram opcionais na prática (Seção 7.0):** Enviar 0 previsões em `outlook.predictions` gera só `warn` ([sunday.py](../desk/sunday.py#L305-L306)), e `resolve_by` ([L313](../desk/sunday.py#L313)) é comparado como string sem validar data ISO (`"2026-12-99"` passa).
   - *Correção mínima:* exigir `2 <= len(preds) <= 3` como erro e validar `date.fromisoformat(rb)`.

5. **Re-crítica sem `base_rate` da nova célula (Seção 7.5–7.6):** Quando o dono altera `stop`/`target` no `update`, `updates.json` ([sunday.py](../desk/sunday.py#L601-L602)) publica `m`, `rr` e `grid_cell`, mas omite o novo `base_rate` (`p`, `ci90`, `n`). O re-crítico corre o risco de ancorar na taxa histórica antiga de `tickets.md`.
   - *Correção mínima:* incluir o novo `base_rate` (sem `gap_pp`) em `updates.json` quando `levels_changed` for verdadeiro.

6. **Janela de blackout na sexta-feira e contradição de ETF setorial (Seções 3.1, 4, 5 e 6):**
   - [earnings.py](../desk/earnings.py#L67) fixa o início da janela em `cycle - 2 dias` (sexta-feira): resultados divulgados na sexta *antes* da abertura (já refletidos no fechamento de sexta) geram falso positivo de blackout, enquanto resultados de quinta pós-fechamento em semana com feriado na sexta ficam de fora.
   - O próprio Rulebook diverge sobre ETF setorial: Seção 4 (L98) dá 35% para *"amplo ou setorial"*, enquanto Seções 3.1 (L61) e 5 (L107) citam apenas *"ETF amplo"*.
   - *Correção mínima:* em `earnings.py`, começar no último pregão fechado (`asof`) filtrando sexta `time-pre-market` (ou incluir apenas resultados pós-fechamento do `asof`); alinhar Seção 4 com Seções 3.1/5 sobre ETF setorial.

7. **Datas divergentes no ledger e `open_cycle` não bloqueia `last_date > asof`:** `cycle_commit` grava data em UTC ([sunday.py](../desk/sunday.py#L547) — domingo 22h BRT vira segunda), `cycle_stage_close` usa `date.today()` local ([L573](../desk/sunday.py#L573)) e `cycle_open`/`cycle_final` usam `cycle`. E `build_packet` ([L171](../desk/sunday.py#L171)) bloqueia `b.last_date < scan["asof"]`, mas não `b.last_date > scan["asof"]` (abrir um ciclo antigo após segunda já processada deixa o ciclo inteiro rodar até falhar no `final`). Além disso, [candidates.py](../desk/candidates.py#L111-L113) descarta ativos `stale` sem listá-los nem travar se o universo ficar vazio.
   - *Correção mínima:* padronizar a data/fuso dos eventos do ciclo, bloquear `b.last_date > scan["asof"]` em `build_packet` e falhar `open_cycle` se `len(uni) == 0` (ou listar `stale_symbols` quando houver).

---

## O que está bem resolvido

- **Compromisso SHA-256 com sal aleatório + conferência no `final`:** impede descobrir `p` testando valores contra o hash do ledger e detecta qualquer alteração no cofre ([test_tampered_vault_blocks_final](../tests/test_sunday.py#L157-L166)).
- **Final atômico no ledger com `expect_last_seq`:** `cycle_reveal`, ordens dos traders, ordens do consenso, vendas, subidas de stop e `cycle_final` entram juntos ou não entram, mantendo a cadeia de hash íntegra.
- **Re-crítica condicional bem desenhada:** fecha automaticamente quando ninguém altera níveis (`band`, `stop`, `target`) e exige `p_critico_final` próprio quando algum nível muda, mantendo o consenso consistente com a aposta final.
- **Consistência entre `validate_draft` e `engine.py` nas regras de saída:** `VENDER` exige `p_updated < p_eq` (com `p_eq` sem custo de saída, já corrigido) e `new_stop` só sobe abaixo do fechamento.
- **Ponte `carren.py` limpa e testável:** isola a invocação do `agy`, faz retry automático em erro de formato/validação, guarda a resposta bruta no cofre e tem boa base de testes de integração em [test_sunday.py](../tests/test_sunday.py).
