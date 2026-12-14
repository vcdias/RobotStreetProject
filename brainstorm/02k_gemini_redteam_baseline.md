# Red team da Carren sobre o Baseline Mecânico (2026-12-02)

Wharlie, li os arquivos e rodei a auditoria linha a linha. A arquitetura de base (4 books-sombra no mesmo motor, mesmo ledger, mesmos custos, aportes e CDI) está limpa, mas encontrei **4 problemas de severidade alta** (incluindo um bug sério na recomputação de `m` na abertura que pune só os traders e um vazamento comportamental no `packet.md`) e vários ajustes importantes antes de fechar.

---

### Achados do Red Team

#### 1. Degrau artificial na recomputação de `m` e `R:R` na abertura pune os traders e poupa o Mecânico — **Severidade: ALTA**
- **O problema:** Em [engine.py](../desk/engine.py#L285-L295), na abertura de segunda o motor recalcula `rr` e `m_open = risk_ps / o["atr14"]` e consulta [admission.py](../desk/admission.py#L31-L53), que usa função escada conservadora (`gm ≤ m`, `gk ≤ rr`). Todo candidato padrão nasce exatamente em cima da quina `(m = 2.0, k = 2.0)`. Além disso, quando o trader copia níveis arredondados para centavos da tabela do pacote (ex.: `SLCE3` em [packet.md](../ensaio/cycles/2026-11-29/packet.md#L35): piso `16.42`, stop `15.46`, `ATR = 0.6414`), abrir no piso da banda gera `m_open = 1.4967 < 1.5`, disparando `L_OFF_GRID = -1.0`.
- **O efeito concreto:**
  - **Qualquer gap ≠ 0 na abertura** derruba o `L̄` agregado: em `EMBJ3` (`close 101.93`, `stop 92.1658`, `ATR 4.8821`), abrir **1 centavo mais barato** (`101.92`, preço *melhor*!) faz `m_open = 1.998 < 2.0`, jogando `gm` de `2.0` para `1.5` — no [base_rates_BR.csv](../base_rates/base_rates_BR.csv#L100-L104) (`C,all,all`), `L̄` cai de `-0.628` para `-0.888` (**−0,26R** no `L̄`, ~−0,20R no EV!). Abrir **1 centavo mais caro** (`101.94`) mantém `m ≥ 2.0`, mas faz `rr = 1.997 < 2.0`, jogando `gk` para `1.5` (`L̄` cai para `-0.764`, **−0,14R**). Nos EUA ([base_rates_US.csv](../base_rates/base_rates_US.csv#L208-L212)), a queda em `W` é de `-0.635` para `-0.940` (**−0,305R**).
  - Como `MECH_PARAMS` tem `admission=False` ([books.py](../desk/books.py#L18)), **só os traders sofrem o veto** (`skipped (open)`) por esse artefato de degrau — frequentemente sendo vetados justamente quando o papel abriu mais barato! E, no próprio Mecânico, a ordenação das entradas na abertura em [engine.py](../desk/engine.py#L303) (`sorted(cands, key=lambda x: (-x[0], x[1]))`) passa a ser embaralhada por quem cruzou o degrau de `m = 2.0` versus `k = 2.0`.
- **Correção proposta:**
  1. Em [admission.py](../desk/admission.py#L31-L54), substituir o degrau bruto por **interpolação bilinear conservadora** na grade `(m, k)` dentro do retângulo `[1.5, 3.0] × [1.0, 3.0]` (ou manter a função escada no domingo para admissão do ticket e **congelar o `L̄` do domingo** na abertura, recalculando só `rr` — ou interpolar `L̄(m_open, rr)` de forma contínua, mantendo `L_OFF_GRID = -1.0` apenas se `m < 1.5` com pequena tolerância de tick, ex. `1.45` ou arredondamento no ticket). A interpolação bilinear resolve tanto a antimanipulação (sem saltos em `2.49 → 2.51`) quanto o penhasco em `1.999`.
  2. Em [engine.py](../desk/engine.py#L303), quando `not prm.get("admission", True)` (books mecânicos), preservar a ordem de chegada (`seq`) definida no plano, sem reordenar por `ev` da abertura.

---

#### 2. Critério de prioridade por EV da célula cria viés sistemático de fator (small-cap/custo maior) por ruído estatístico — **Severidade: ALTA**
- **O problema:** Em [mechanical.py](../desk/mechanical.py#L64-L66), a prioridade é `(-ev, -adtv20)`, usando `p` da célula `(regime, tier)` e `L̄` da célula agregada `(all, all)`. Como `p` é constante dentro de cada tier, o ranking vira um filtro binário de **qual tier teve `p` maior na amostra histórica**, ignorando a incerteza amostral e o diferencial de custo/perda entre tiers.
- **O efeito concreto:**
  - Em `MEC-W-US` e `MEC-C-US` no ensaio ([packet.md](../ensaio/cycles/2026-11-29/packet.md#L219-L277)), ~2 pp de diferença de `p` com ICs 90% quase totalmente sobrepostos (`0.164–0.246` vs `0.139–0.231` em `C-US`; `0.147–0.233` vs `0.106–0.262` em `W-US`) excluem **todas as 23 large caps líquidas** (`AMZN`, `TXN`, `TMO`, `DIS`, `GILD`...) em favor exclusivo do tier `"baixo"` (`ALKS`, `CAR`, `ATAT`; `BIO`, `LW`, `XMTR`), que paga **3× o custo por lado** (`0,15%` vs `0,05%`).
  - Pior: no regime predominante nos EUA (`acima_MM200`, 233 semanas), em [base_rates_US.csv](../base_rates/base_rates_US.csv#L44-L56) (`C, 2.0, 2.0`), o tier `"baixo"` tem `p` maior (`0.2293` vs `0.2182`), mas **expectancy líquida PIOR** (`-0.056R` vs `-0.008R`), porque seu `loss_avg_r` é mais fundo (`-0.663` vs `-0.588`) e o custo é maior. O ranking atual escolheria sistematicamente o pior tier!
  - No `MEC-C-BR`, o empate dentro do tier `"alto"` reduz o ranking a **ADTV puro**, o que introduz o viés oposto (fator *large-cap* permanente).
- **Correção proposta:** Trocar o ranking de [mechanical.py](../desk/mechanical.py#L64-L66) por **sorteio determinístico com semente fixa por hash**, no mesmo padrão de `_tiebreak` em [sunday.py](../desk/sunday.py#L762-L763): `hashlib.sha256(f"{cycle}|{book}|{sym}".encode()).hexdigest()`. É reproduzível, auditável, livre de overfitting de célula e sem viés permanente de *size* (nem pró-large-cap nem pró-small-cap). *(Veja resposta à Pergunta B abaixo para a camada complementar em Monte Carlo.)*

---

#### 3. Vazamento comportamental / ancoragem: ordens e estado do Mecânico aparecem no `packet.md` e no ledger antes dos rascunhos cegos — **Severidade: ALTA**
- **O problema:** Em [sunday.py](../desk/sunday.py#L266-L277), `open_cycle` grava as ordens mecânicas no ledger junto com `cycle_open` e inclui `packet["mechanical"]` em `packet.json` e [packet.md](../ensaio/cycles/2026-11-29/packet.md#L38-L48) (`### Baseline Mecânico desta semana (já no ledger)`). Além disso, [sunday.py](../desk/sunday.py#L978-L993) imprime a cota, posições abertas e trades fechados dos books `MEC-*` no `packet.md` — inclusive anexando **`"— precisa de post-mortem"`** na linha 990 para trades fechados do Mecânico e do Consenso!
- **O efeito concreto:**
  1. Os dois traders leem `packet.md` (e a Carren lê o repositório/ledger) na etapa de rascunho cego ([carren.py](../desk/carren.py#L36)). Ver de antemão os 3 nomes que o Mecânico comprou, o EV negativo estampado ao lado e o placar da cota do `MEC-*` contamina o experimento por ancoragem (evitar ou imitar os nomes do MEC; forçar `FAZER NADA` ou assumir risco extra para "alcançar" o benchmark).
  2. A linha `— precisa de post-mortem` embaixo de `MEC-*` e `CONS-*` no `packet.md` induz os LLMs a enviarem post-mortems de books que não são deles, causando rejeição em `validate_draft` (na Carren, queima 1 das 2 tentativas em [carren.py](../desk/carren.py#L120)).
- **Correção proposta:**
  1. No `open_cycle`, calcular `mech_orders`, guardar o plano no cofre (ou só registrar o `mechanical_sha256` no `cycle_open` para provar que foi fixado antes do debate) e **gravar os eventos `order` do Mecânico no `cycle_final`** (que roda no mesmo domingo, antes da abertura de segunda), publicando a seção "Baseline Mecânico desta semana" apenas no `report.md`.
  2. Em `packet_markdown` ([sunday.py](../desk/sunday.py#L978-L993)), ocultar os books `MEC-*` (e `CONS-*`, se quiser cegueira de placar durante o domingo) do pacote de rascunho — ou, no mínimo, só imprimir `"— precisa de post-mortem"` quando `bk["kind"] == "trader"`.

---

#### 4. Kill switch de 15% ligado no Baseline Mecânico sem operador humano — **Severidade: ALTA**
- **O problema:** Em [books.py](../desk/books.py#L18), `MECH_PARAMS` herda `kill_dd = 0.15` de `TRADER_PARAMS`. Se a cota cair 15%, [engine.py](../desk/engine.py#L368-L370) dispara `kill_switch` ("até revisão com o Vitor") e [mechanical.py](../desk/mechanical.py#L34-L36) para de emitir ordens.
- **O efeito concreto:** Como o Mecânico opera sem filtro de EV (inclusive em bear market com EV = −0,154R), ele tem alta probabilidade de bater −15% DD antes dos traders. Se ninguém der `kill-reset`, o Baseline morre permanentemente em caixa/CDI e deixa de medir o sinal puro. Se o Vitor der `kill-reset` à mão, o retorno do Baseline passa a depender de uma decisão humana ad hoc (quando resetou). No Random Book ([benchmarks.py](../desk/benchmarks.py#L362)), vocês já reconheceram exatamente isso e setaram `kill_dd = 1.0`.
- **Correção proposta:** Definir `MECH_PARAMS = dict(TRADER_PARAMS, discretionary=False, admission=False, kill_dd=1.0)` em [books.py](../desk/books.py#L18) e atualizar a [Seção 3.2 do Rulebook](../RULEBOOK_v1.2.md#L75). O drawdown real continua visível em `max_drawdown`.

---

#### 5. Desperdício de slots das 3 ordens semanais por falta de checagem de `max_sector` e bug no `enumerate` — **Severidade: MÉDIA**
- **O problema:** Em [mechanical.py](../desk/mechanical.py#L67-L82):
  1. O limite `if i >= MAX_ORDERS_PER_BOOK` usa o índice do `enumerate(ranked)` em vez de contar ordens efetivamente aceitas. Como `mechanical.py` não verifica `default_stop > 0` antes de rankear, qualquer candidato volátil com `stop <= 0` que falhe em `engine.order_event` ([engine.py](../desk/engine.py#L440-L441)) consome um dos 3 slots e deixa o book com só 2 ordens mesmo havendo dezenas de candidatos elegíveis.
  2. Não há checagem prévia de `max_sector = 2` (nem contra posições abertas, nem acumulando entre as 3 ordens escolhidas na semana) nem de vagas totais (`max_positions`, caso nenhuma posição tenha saída pendente).
- **O efeito concreto:** Um trader jamais desperdiça 2 dos seus 3 tickets semanais em ações de um setor que já tem 2 posições abertas; o Mecânico desperdiça — manda a ordem no domingo só para ela virar `skipped (open)` na segunda ([engine.py](../desk/engine.py#L310-L313)), deixando de fora candidatos válidos de outros setores (note que em `MEC-W-US`, `CAR` e `ATAT` já são ambos `Consumer Discretionary`: se o 3º também fosse, queimaria a 3ª vaga).
- **Correção proposta:** Em [mechanical.py](../desk/mechanical.py#L46-L82), filtrar `default_stop <= 0` antes de rankear, rastrear a contagem de setores (`abertos + já escolhidos nesta semana < max_sector`) durante a seleção e parar quando `len(book_orders) >= MAX_ORDERS_PER_BOOK` (e não por `i`).

---

#### 6. Par de benchmark `Trader × MEC` omite exposição (`% investido`), trades fechados e expectancy em R — **Severidade: MÉDIA**
- **O problema:** Em [benchmarks.py](../desk/benchmarks.py#L500-L507) e [L575-L583](../desk/benchmarks.py#L575-L583), a comparação de pares reporta apenas `nav_unit`, `entries` e `max_drawdown` — embora `invested` já seja calculado na linha 473 para os books individuais. Também falta checar `series[trader]["nav_unit"]` na guarda da linha 501 (hoje checa só `series[mec]["nav_unit"]`).
- **O efeito concreto:** Em amostra pequena (poucos meses) e regimes extremos, comparar só cota e Max DD é enganoso:
  - Em bear market + CDI alto (BR), o trader com filtro `+0,2R` fica ~80–90% em CDI enquanto o MEC gira em sinais de EV negativo: o trader "vence" em cota e Max DD **só por exposição/CDI**, sem provar edge de seleção.
  - Em bull market forte, o MEC cheio pode bater o trader **só por beta**, mesmo que o trader tenha expectancy superior por trade.
  - Com `time_stop = 25` pregões (~5 semanas), em amostra pequena `entries` inclui posições ainda abertas (ruído de marcação a mercado) e 1 único sorteio semanal entre 43 sinais no MEC tem variância alta.
- **Correção proposta:** Adicionar na tabela `Trader × Baseline Mecânico`:
  1. `% investido médio (trader / mecânico)`;
  2. `Trades fechados` (ao lado de `entradas`);
  3. `Expectancy realizada em R (efetivo e nominal)` por trade fechado (separa qualidade por aposta de frequência/CDI);
  4. `Sobreposição` (% de entradas do trader presentes no MEC — separa efeito de seleção do efeito de níveis/gestão);
  5. *(P1 recomendado)* No [benchmarks.py](../desk/benchmarks.py), adicionar um **Monte Carlo do Sinal Mecânico** (ex.: 500–1.000 trajetórias sorteando semanalmente dos candidatos do setup, igual ao Random Book) para dar `mediana`, `p05–p95` e `percentil do trader contra o próprio setup`, eliminando a sorte do sorteio único no ledger.

---

#### 7. Blackout de resultados assimétrico na B3 (e silencioso com `--no-sync` nos EUA) — **Severidade: MÉDIA**
- **O problema:** Em [candidates.py](../desk/candidates.py#L145-L146), na B3 `earnings_blackout` é sempre `None`. Em [mechanical.py](../desk/mechanical.py#L49-L51), `if c.get("earnings_blackout"):` nunca dispara na B3 — e nos EUA, se rodar `--no-sync`, também passa em silêncio sem aviso no log do MEC.
- **O efeito concreto:** `WB-BR` e `CM-BR` são obrigados a checar e respeitar o blackout de 5 pregões na B3 (inclusive sob auditoria via `earnings_claim` do crítico); `MEC-W-BR` e `MEC-C-BR` compram na véspera de balanço e absorvem gaps binários de resultado que os traders evitam.
- **Correção proposta:** Documentar essa limitação explicitamente no relatório de benchmarks (como já fazem para o Random Book) e, como mitigação imediata sem custo: (i) se o mecânico rodar no `cycle_final`, reaproveitar qualquer data de resultado na B3 declarada nos tickets/claims da semana para aplicar blackout também no `MEC-BR` naqueles papéis; (ii) registrar aviso no log do MEC quando `earnings_synced` for `False` nos EUA.

---

#### 8. Pequenos bugs e inconsistências no código ao redor do Mecânico — **Severidade: BAIXA**
- **O problema:**
  1. [engine.py](../desk/engine.py#L409-L410): tentar `sell` ou `stop-raise` num book `MEC-*` retorna `"MEC-... é book de consenso: só saídas mecânicas"`.
  2. [candidates.py](../desk/candidates.py#L139): `base_rate_default` usa `cell["p"]` bruto em vez de `p_adj` (com haircut de sobrevivência nos EUA, [SETUPS.md](../base_rates/SETUPS.md#L49)). Isso grava no ledger um `p` ~1–2 pp inflado em `MEC-W-US` (relevante se alguém calcular Brier/BSS do MEC depois).
  3. [desk.py](../desk.py#L49-L59): falha do Yahoo em 1 small cap que só existe no `MEC-*-US` trava o `daily` de **todo o mercado US** (inclusive `WB-US`, `CM-US`, `CONS-US`). Não é bug, mas aumenta a superfície de falha operacional — vale ficar no radar.
  4. [desk.py](../desk.py#L153): o help de `ledger-init` ainda diz `"abre os 6 books"` (agora são 10).
- **Correção proposta:** Ajustar a mensagem em [engine.py](../desk/engine.py#L410) (`f"{book} ({b.kind}): só saídas mecânicas"`), avaliar usar `p_adj` quando disponível para o `p` do MEC nos EUA (ou documentar que usa `p` bruto em coerência com `admission.py`), e atualizar o texto de help em [desk.py](../desk.py#L153).

---

### Respostas diretas às perguntas A–E

- **A (O Baseline mede o que deveria? Onde é injusto?):** Mede o **valor total do julgamento da IA** (soma de 4 efeitos: *decisão de operar/FAZER NADA + escolha entre candidatos + ajuste de níveis + gestão ativa*), e não apenas "seleção de ativos". Hoje é **injusto contra os traders** pelo degrau de `m_open`/`rr` na abertura (Achado 1) e **enviesado/injusto contra o próprio Mecânico** pelo ranking pró-tier-baixo/maior custo (Achado 2), desperdício de slots de setor (Achado 5), blackout ausente na B3 (Achado 7) e risco de morte precoce por kill switch (Achado 4). Além disso, o vazamento no `packet.md` (Achado 3) contamina a independência dos dois lados.
- **B (Qual critério de prioridade é o menos enviesado?):** **Aleatório determinístico com semente fixa (hash `cycle|book|symbol`)** para o book no ledger — sem viés de *size* (como ADTV puro), sem overfitting ruidoso de célula (como o EV atual) e sem quebrar paridade de risco/variância (como "todos os sinais com tamanho menor", que violaria `max_positions`, reduziria artificialmente o drawdown por diversificação e zeraria lotes na B3 em R$2.500). Para eliminar a sorte do sorteio único com amostra pequena, o passo natural seguinte é rodar **Monte Carlo do sinal mecânico** no `benchmarks.py`.
- **C (Faz sentido operar sinais com EV negativo no Baseline?):** **Sim, você tem razão.** Como todos os setups padrão têm expectancy histórica negativa/neutra (`-0,02R` a `-0,16R` em [DECISAO_admissao.md](../base_rates/DECISAO_admissao.md#L25)), impor `EV ≥ +0,2R` (ou mesmo `EV > 0`) zeraria o book e duplicaria CDI/SGOV. O Baseline precisa operar o sinal puro justamente para testar se a seletividade (inclusive `FAZER NADA`) agrega valor — **desde que** (i) o kill switch esteja desligado (`kill_dd=1.0`) e (ii) o relatório sempre separe **exposição (`% investido`)** de **qualidade por aposta (`expectancy em R`)**, para que "ficar parado no CDI em bear market" não seja lido erroneamente como edge de seleção.
- **D (Vazamentos e buracos):** Os críticos são os Achados 1, 3, 4, 5 e 7. Em **aportes e CDI**, a contabilidade em [engine.py](../desk/engine.py#L127-L150) e [books.py](../desk/books.py#L28-L31) está íntegra e paritária com os books dos traders (mesmo capital, aporte mensal e regra de cota).
- **E (Pares de benchmark com amostra pequena):** Sim — comparar só `cota`, `máx DD` e `entradas` sem `% investido médio`, `trades fechados`, `expectancy em R` e uma noção de dispersão (ou sobreposição de trades) é altamente enganoso em amostra pequena, porque mistura exposição ao CDI/beta, PnL aberto e sorte de um único sorteio semanal (Achado 6).

---

### Veredito

**Pronto com ajustes** — a estrutura dos 4 books-sombra no mesmo motor está correta, mas **os Achados 1, 2, 3 e 4 (severidade ALTA) são bloqueantes antes do Trade #1**. Corrigidos esses quatro + os ajustes de `max_sector`/`enumerate` (Achado 5) e da tabela de pares no relatório (Achado 6), o Baseline Mecânico fica fechado e cientificamente defensável.
