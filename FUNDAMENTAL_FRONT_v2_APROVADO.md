# RobotStreetProject — Fundamental Front v2 (Plano Aprovado)

**Data:** 2026-12-03  
**Desk Head:** Vitor  
**Status:** **Plano fechado e aprovado pelo Vitor.** Não iniciar implementação antes do Portão 1 (Trade #1 + rotinas agendadas do v1.2 rodando).  
**Última alteração:** 2026-12-08: decisões 28 (dossiês e tickets só dos pacotes) e 29 (marcos padronizados e leitura BR+US), itens 8 e 6 de `brainstorm/02n_gemini_melhorias_projeto.md`. Cópia anterior em `_archive/2026-12-08_pre-02n/`.  
**Base:** `FUNDAMENTAL_FRONT_v2_PLAN.md` (Carren / Gemini) + `brainstorm/03-12-2026-wharlie-redteam-fundamental-v2-books-compartilhados.md` (Wharlie / Claude) + decisões finais do Vitor em 2026-12-03.  
Números marcados com † são parâmetros iniciais ajustáveis por hotfix.

---

## 1. Propósito e Hipótese Central
LLMs têm pouco edge em padrões técnicos de 25 pregões (fortemente arbitrados por fundos quant), mas podem ter vantagem ao sintetizar textos fundamentalistas — filings, mudanças de guidance, alocação de capital e distorções de valuation — em horizonte de **12 meses**.

* **Princípio de dados:** Nenhum número entra em ticket, relatório ou decisão vindo da memória de um modelo. Todo dado financeiro e textual vem de um pacote congelado gerado pelo `desk.py`.
* **Travas de validade:**
  * Registrar a **versão exata do modelo** em todo ticket (sugerido também como hotfix no v1.2).
  * **Zero backtest com LLM em dado histórico** (contaminação de corte de treino). Base rates e baselines são estritamente mecânicos; os LLMs só operam para frente.

---

## 2. Estrutura: Dois Books Compartilhados
Em vez de 4 books separados + consenso, o v2 roda **dois books compartilhados**, um por mercado. O skill de cada trader é medido pela calibração (BSS) dos seus tickets, não pelo retorno de um book isolado (evitando viés de regime growth × value).

| Book | Mercado | Capital inicial† | Aporte mensal† | Caixa ocioso rende |
|---|---|---|---|---|
| **FUND-BR** | B3 | R$5.000 | R$500 | 100% do CDI |
| **FUND-US** | EUA | US$500 | US$100 | 0% (regra de T-bill do v1.2) |

* **Capital:** Pote novo e fictício, totalmente separado do v1.2, mantendo a mesma separação BR/US e contabilidade por **cotas (TWR)**.
* **Estilos opostos:**
  * **Wharlie Bunger (Claude) — Quality Growth / Compounder:** ROIC alto, crescimento de receita, estabilidade/expansão de margem e pista de reinvestimento.
  * **Carren Muffet (Gemini) — Deep Value / Contrarian:** FCF yield / earnings yield elevado, rentabilidade comprovada e baixa alavancagem, com filtro anti-value trap.
* **Emissor único (BDR × ação US):** Teto consolidado por emissor entre `FUND-BR` e `FUND-US` (no máximo uma posição por emissor somando os dois books).
* **Sem `CONS-FUND`:** O book compartilhado já atua como book de consenso.

---

## 3. Baselines e Pool de Candidatos
* **Screen mensal por estilo e por mercado** gera dois pools (quintil superior† de score composto):
  * **Pool W (Wharlie):** ROIC + crescimento de receita + estabilidade de margem.
  * **Pool C (Carren):** FCF yield / earnings yield + rentabilidade + baixa alavancagem + filtro anti-value trap (ex.: receita TTM não caindo há 4 trimestres seguidos).
* **Definição operacional (2026-12-04):** `desk/fundamental/screens.py` (ROIC = NOPAT / capital empregado; ROIC obrigatório no W, valor obrigatório no C; métrica ausente ou com aviso = "não aplicável"). Ranking no mercado inteiro (decisão 11). Detalhes e primeiros pools em `relatorios/2026-12-04_screens_WC.md`.
  * **Correções do red team da Carren (2026-12-04, `relatorios/2026-12-04_redteam_dados_triagem.md`):** componente ausente entra como a mediana (0,5) em vez de sumir; ROIC do W precisa ser positivo; capital empregado devolve a dívida de curto prazo; capital irrisório com EBIT positivo conta como o maior ROIC; caixa líquido conta como alavancagem 0; EUA sem financeiras e REITs também pelo SIC da SEC (6000–6799); lucro e FCF na proporção do controlador quando os minoritários passam de 20%; fora do Pool C quem não tem 5 TTMs para checar o value trap ou tem um trimestre com mais da metade da receita TTM (evento único).
  * **Teto setorial (decisão 12):** nenhum setor passa de 35% de um pool. O ranking continua no mercado inteiro; o nome que estouraria o teto é pulado e entra o próximo.
  * **Recorte do pacote (decisão 13):** o pacote mensal mostra os 50 maiores scores de cada pool, com o mesmo teto setorial (colunas `pacote_w` e `pacote_c` dos CSVs). As base rates e o `MEC-FUND` usam esse mesmo conjunto. Na B3 os pools têm menos de 50 nomes, então vale o pool todo.
* Cada trader escolhe dentro dos **pacotes do ciclo** (decisão 28): nome do próprio pacote usa a base rate do pool do autor; nome só no pacote do outro estilo é marcado e pontuado contra a mais alta entre a base rate do pool do autor e a do universo inteiro (decisão 26). Nome fora dos dois pacotes não aceita ticket novo.
* **`MEC-FUND` pareado (um por mercado):** Compra do mesmo pool, na **mesma proporção de estilos** admitida pelo book compartilhado no mês (ex.: 2 do Pool W + 1 do Pool C), por sorteio com semente fixa, mesmo tamanho e saídas mecânicas.
* **Random Book:** 1.000 trajetórias sorteadas do universo elegível inteiro (mede screen + leitura juntos).

---

## 4. Regras de Admissão, Vagas e Gestão do Portfólio
* **Cadência:** Mensal (último fim de semana do mês).
* **Propostas:** Até **2 tickets novos** por trader por mercado por ciclo.
* **Probabilidade do book:** `p_cons` = média do `p` pós-debate do autor e do `p_critico` final.
* **Admissão:** Entra se `p_cons >= base rate + 0,05†`.
* **Vagas e vaga reservada:** Havendo mais tickets admissíveis que vagas, entram os de maior edge (`p_cons − base rate`), com desempate por sorteio com semente. Cada trader tem **1 vaga reservada por mês** se tiver ticket admissível; **se um trader não tiver nenhum ticket admissível no mês, a vaga fica livre para o outro trader**.
* **Mesmo ativo proposto pelos dois:** Gera uma posição única; os dois tickets são pontuados e a atribuição de retorno fica 50/50.
* **Tamanho e limites:** Peso igual na entrada (**1/10 do patrimônio†**), máximo de **12 posições** por book, teto de **15%** por ação, **30%** por setor e **trim automático** quando uma posição passar de **20%†**. Sem mínimo de posições (`FAZER NADA` é registrado).
* **Ciclo de montagem (Mês 1):** Até **4† propostas** por trader por mercado e até **8† entradas** por book. A partir do Mês 2, regime normal.
* **Aportes:** Acumulam em caixa para financiar novas entradas (sem rebalanceamento automático além do trim).
* **Gestão pelo autor:** O autor decide `MANTER` / `VENDER` / `TRIM` no ciclo mensal contra os próprios kill criteria e alvo de valuation. O outro trader pode registrar objeção (texto + `p` atualizado às cegas), que é pontuada mas não força venda.
* **Kill switch:** Queda de **−25%†** na cota dispara **revisão obrigatória com o Vitor** (não venda automática).
* **Re-underwrite (Mês 12):** Exige ticket novo (novo `p`, nova base rate, novo red team), concorrendo por vaga como qualquer outra entrada.

---

## 5. Desfecho, Previsões de Marco e Kill Criteria

### 5.1 Desfecho de 12 meses (e checkpoint de 6 meses)
* **Horizonte fixo:** **12 meses** (252 pregões† no calendário do mercado), travado na entrada.
* **Critério binário (`o_i`):** `o_i = 1` se o retorno total (com proventos) do ativo superar o retorno total do índice (`BOVA11` ou `SPY`) em **>= +5 p.p.†** no horizonte.
* **Contrafactual *buy-and-hold*:** `o_i` não muda se o book vender antes por kill criteria, trim ou alvo.
* **Checkpoint de 6 meses (`p6`):** Segundo `p` com o mesmo critério em 126 pregões†, pontuado à parte.
* **Tickets `"passed"`:** Tickets não admitidos também são pontuados na calibração do autor.

### 5.2 Previsões de Marco (Feedback Rápido)
* Todo ticket inclui **2 a 3 previsões de marco binárias** (com `p` do autor e `p_critico` às cegas) sobre o próximo balanço trimestral (10-Q/ITR). Desde a decisão 29:
  * **2 marcos padronizados, montados pelo desk** a partir do dossiê congelado: "receita TTM a/a no próximo balanço > a atual" e "margem operacional TTM no próximo balanço > a atual" (se uma faltar no dossiê, entra a próxima disponível: margem bruta, depois FCF TTM). O trader dá só o `p`; métrica, operador e limite são do desk, então não há marco trivial. Pontuados contra a referência fixa **0,50**.
  * **No máximo 1 marco variante**, livre (predicado JSON do vocabulário fechado), que testa a *variant perception* do autor. Pontuado por **BSS relativo autor × crítico** (o autor contra o `p_critico`; o crítico contra o `p` do autor).
* **Resolução e acompanhamento:** A resolução ocorre automaticamente no `desk.py` conforme os balanços trimestrais de cada empresa são ingeridos (1 a 4 meses), com **revisão e consolidação bimestral** do BSS dos marcos (separado do BSS de 12 meses).

### 5.3 Kill Criteria Determinísticos
* **Sem stop de preço.** Saídas ocorrem por tempo (12 meses), alvo de valuation ou **kill criteria**.
* **Predicados JSON (vocabulário fechado):** Avaliados automaticamente pelo `desk.py` a cada ingestão de 10-Q/10-K/ITR/DFP (métricas: receita TTM a/a, margem bruta, margem operacional, FCF TTM, Dívida Líquida/EBITDA, ROIC, variação do número de ações, recebíveis vs. receita; operadores `<`, `>`, `<=`, `>=` e `consecutive_quarters`).
  * Exemplo: `{"metric": "gross_margin", "op": "<", "value": 0.32, "consecutive_quarters": 2}`
  * **Disparou → `VENDER` mecânico na abertura do próximo pregão.**
* **Critérios qualitativos** (troca de CEO, investigação, perda de cliente-chave) ficam registrados em texto e são checados com `SIM`/`NÃO` no ciclo mensal.
* **Revisão extraordinária:** Queda `>= 20%†` em um único pregão ou divulgação de resultado dispara revisão obrigatória do autor com `p` atualizado.
* **DL/EBITDA com EBITDA TTM ≤ 0** (decisão de 2026-12-04): a razão não é calculada e o predicado **não vende mecanicamente**. Dispara revisão obrigatória do autor (mesma regra da revisão extraordinária), com decisão registrada (`MANTER` / `VENDER` / `TRIM`) e `p` atualizado. No `desk.py`: aviso `ebitda_nao_positivo` e `REVIEW_TRIGGERS` em `desk/fundamental/facts.py`.
* **Métrica com aviso** (decisão de 2026-12-04): se a métrica do predicado foi calculada com aproximação ou dado suspeito (EBIT = LAIR + juros em margem operacional, ROIC e DL/EBITDA; salto de ações acima de 50% sem evento de desdobramento; FCF com caixa operacional fora de 0,2–2,0× o EBITDA), o disparo **não vende mecanicamente** e vira a mesma revisão obrigatória do autor. No `desk.py`: `kill_action()` devolve `VENDER` ou `REVISAR`.
* **Métrica indisponível na entrada** (decisão de 2026-12-04): empresas com braço financeiro ou capex fora do padrão (ex.: CAT, F, CAR) **ficam no universo**, sem métricas de alavancagem. Um ticket só pode escrever kill criterion sobre métrica que existe na entrada; a exceção é DL/EBITDA vazio por EBITDA ≤ 0, que é permitido e cai na revisão. Nos screens, a métrica ausente conta como "não aplicável" (a regra de pontuação fica para quando os screens forem construídos). No `desk.py`: `predicate_allowed()`.

---

## 6. Camada de Dados e Isolamento Técnico
* **Isolamento total do v1.2:** Subpacote `desk/fundamental/` com ledger próprio (`ledger/fundamental.jsonl`), cadeia de hash própria e cofre próprio. Núcleo do v1.2 congelado na tag `v1.2.0` (importação apenas para leitura).
* **Stack:** Python stdlib + `requests` + `numpy` (sem `pandas`/`yfinance`).
* **Fontes oficiais (ambos os mercados desde o início):**
  * **US (`fundamental/edgar.py`):** SEC EDGAR (`companyfacts` + `submissions` + HTML de 10-K/10-Q, <= 10 req/s com `User-Agent`). Haircut de sobrevivência no `base_rates` igual ao v1.2. Exclui financeiras, REITs e 20-F no Mês 1.
  * **BR (`fundamental/cvm.py`):** CVM Dados Abertos (DFP/ITR em ZIP/CSV com `DT_RECEB`) + COTAHIST B3. Exclui financeiras no Mês 1.
  * **Texto no BR (PDF):** Priorizar resolver a extração de PDF (releases/IPE) no Windows durante o spike de 1 dia. Caso falhe, `FUND-BR` pode iniciar apenas com números, marcando os tickets como `"sem texto"` para separar o BSS com e sem texto no relatório.

---

## 7. Cronograma em 3 Portões (Aprovado)
1. **Portão 1 — Lançar v1.2 (pré-requisito):** Finalizar checklist do v1.2, disparar Trade #1 e deixar rotinas diária/domingo agendadas rodando.
2. **Portão 2 — Dados + `MEC-FUND` em paralelo (sem LLM):** Executar spike de 1 dia (20 empresas BR + 20 US + teste de extração de PDF), construir `cvm.py` e `edgar.py`, gerar base rates e ligar cada `MEC-FUND` assim que a camada do seu mercado ficar pronta (rodando 50/50 entre Pools W e C até a entrada dos traders).
3. **Portão 3 — 1º ciclo mensal com traders (BR + US juntos):** Inicia quando as duas camadas de dados estiverem prontas **e** o v1.2 tiver concluído sua primeira revisão mensal.

---

## 8. Graduação (Duas Camadas)
* **Trader (calibração):** BSS do desfecho de 12 meses `>= +0,02` **e** `P(BSS > 0) >= 80%` (bootstrap em blocos por mês de entrada), com `>= 25` desfechos resolvidos por trader por mercado e `>= 24 meses†`; o BSS do trader como crítico (`p_critico` no desfecho de 12 meses) também precisa ser `>= 0` (decisão 26). O placar mostra também a **leitura agregada BR+US** (mesmo critério com `>= 50` desfechos somando os mercados; decisão 29). BSS dos **marcos padronizados** (contra 0,50) `>= +0,02` como sinal precoce e portão intermediário (fim de 2027, decisão 29).
* **Book (resultado):** TWR por cota bate o índice (`BOVA11`/`SPY`), a mediana do Random Book e o `MEC-FUND` pareado.

---

## 9. Registro de Decisões do Vitor (2026-12-03)
- [x] **BR + US juntos** desde o primeiro ciclo com traders; `MEC-FUND` de cada mercado começa assim que sua camada de dados ficar pronta.
- [x] **Dois books compartilhados** (`FUND-BR` e `FUND-US`) no lugar de 4 books separados.
- [x] **1. Capital:** Pote novo e fictício separado do v1.2 (R$5.000 + R$500/mês BR; US$500 + US$100/mês US).
- [x] **2. Previsões de marco:** Aprovadas; acompanhamento/consolidação bimestral alinhado à resolução automática nos balanços trimestrais.
- [x] **3. Admissão:** `p_cons >= base rate + 0,05` com 1 vaga reservada por trader/mês (vaga liberada ao outro se não houver ticket admissível).
- [x] **4. Gestão:** Pelo autor, com objeção do outro pontuada mas sem forçar venda.
- [x] **5. Kill switch:** −25% como gatilho de revisão com o Vitor, não venda automática.
- [x] **6. Cronograma:** Três portões aprovados (Portão 1 → Portão 2 → Portão 3).
- [x] **7. BR sem texto:** Aprovado iniciar só com números caso o PDF falhe no Windows (tentando resolver no spike de 1 dia).
- [x] **8. DL/EBITDA com EBITDA ≤ 0 (2026-12-04):** Vai para revisão e tomada de decisão do autor, não para venda mecânica.
- [x] **9. Métrica com aviso (2026-12-04):** Kill criterion sobre métrica aproximada ou suspeita vai para revisão e decisão do autor, não para venda mecânica.
- [x] **10. Braço financeiro (2026-12-04):** CAT, F e casos parecidos ficam no universo sem métricas de alavancagem; kill criterion só sobre métrica disponível na entrada.
- [x] **11. Ranking dos pools (2026-12-04):** Percentil no mercado inteiro (não dentro do setor); a concentração setorial fica limitada pelo teto de 30% por setor do book e vai para o red team da Carren.
- [x] **12. Teto setorial no pool (2026-12-04):** Proposta da Carren no red team, aprovada: máximo de 35% por setor na formação de cada pool, mantendo o ranking no mercado inteiro. Na B3, o Pool C cai de 50% para 31% em Consumo Cíclico.
- [x] **13. Recorte do pacote (2026-12-04):** O pacote mensal mostra os 50 maiores scores de cada pool (com o teto de 35% por setor), e as base rates e o `MEC-FUND` usam os mesmos 50, para a base rate medir o conjunto que o trader vê. Na B3 (pools de 16 a 18 nomes), vale o pool todo. Nos EUA, os recortes W e C dividem 8 nomes, contra 79 nos pools inteiros.
- [x] **14. Janela das base rates (2026-12-04):** Histórico alongado até 2011 antes de usar as base rates na admissão (screens desde 2012-01; ~150 meses de entrada). Com só 2021–2025, o IC de 90% da base rate da B3 é ±4,3 a ±4,8 p.p., do tamanho da margem de admissão. Desenho em `relatorios/2026-12-04_base_rates_desenho.md`.
- [x] **15. Saída da bolsa no horizonte (2026-12-04):** Ticker renomeado é emendado (mesmo CNPJ, preço contínuo a até 15%). Compra, fusão ou OPA: sai pelo último fechamento e o resto do horizonte rende o índice (o excesso congela).
- [x] **16. JCP (2026-12-04):** Proventos brutos, como o Yahoo publica e como o índice reinveste.
- [x] **17. Peso (2026-12-04):** Cada mês de entrada pesa igual na base rate; meses com menos de 10 nomes com desfecho ficam fora.
- [x] **18. Base rate do universo inteiro (2026-12-04):** Todo emissor do universo do screen (um ticker por emissor, sem financeiras, sem BDR/ADR), com ou sem score.
- [x] **19. Haircut americano (2026-12-04):** Medido rodando os screens da B3 de novo só com as sobreviventes (CNPJs listados hoje), por pool; aplicado aos EUA só quando reduz a taxa.
- [x] **20. Proventos de deslistadas (2026-12-04):** Pelo fluxo de caixa da CVM (dividendos e JCP pagos), se passar na validação contra o Yahoo nas sobreviventes (erro médio do dividend yield de 12 meses abaixo de 0,5 p.p.); senão, sem proventos e com aviso.
- [x] **21. Corte de 10 nomes mantido (2026-12-04):** Depois dos resultados (`relatorios/2026-12-04_base_rates_resultados.md`), o corte da decisão 17 fica como está, mesmo derrubando 32 de 166 meses do Pool W e 60 do Pool C na B3 (pools de 6 a 12 nomes em 2012–2018; o C fica sem 2015 e 2016). Na B3 os pools não diferem do universo, que tem 166 meses. Registrado também: a validação dos proventos da CVM falhou (erro médio de 1,33 p.p.), então as deslistadas ficam sem proventos (efeito medido: +0,1 a +0,3 p.p. se usados).
- [x] **22. `MEC-FUND` ligado, com sorteio por vagas livres (2026-12-04):** Do Mês 2 até a entrada dos traders, o `MEC-FUND` sorteia uma vez por mês nomes para todas as vagas livres, até 8, metade do Pool W e metade do Pool C. É o regime normal do §4, que mantém o book mais investido do que 2 nomes por mês. Com os traders, o número de sorteios e a proporção de estilos passam a ser os do book compartilhado no mês. Os books foram abertos no `ledger/fundamental.jsonl` com o ciclo de dezembro (screen de 2026-12-04) e entradas em 2026-12-07. Implementação e ensaios em `relatorios/2026-12-04_mec_fund.md`.
- [x] **23. Primeiro ciclo dos traders em janeiro (2026-12-04):** O Portão 3 abre quando a primeira revisão mensal do v1.2 estiver concluída (pelo Rulebook v1.2, no último fim de semana de dezembro). O primeiro ciclo do v2 com traders fica para o **domingo, 3 de janeiro de 2027**, com o screen do último pregão de dezembro e **entradas na segunda, 4 de janeiro**. Se a revisão do v1.2 for para 3 de janeiro, o ciclo passa para o domingo seguinte, com entradas em 11 de janeiro. É exceção só para o primeiro ciclo; depois vale a cadência normal (último fim de semana do mês, a partir de 31 de janeiro). Para o pareamento, o `MEC-FUND` passa a identificar cada ciclo pela data do ciclo, e não pelo mês do screen. O ciclo de dezembro, já gravado, não muda.
- [x] **24. Camada dos traders do v2 (2026-12-04):** desenho aprovado como recomendado (`relatorios/2026-12-04_camada_traders_desenho.md`). As nove escolhas:
  1. ticket de fora do pool é permitido, com a base rate do universo inteiro;
  2. alvo de valuation é um preço justo por ação; atingido, abre revisão obrigatória do autor, sem venda mecânica;
  3. revisões extraordinárias (kill com aviso, queda de 20% ou mais, alvo atingido) num passo curto da sessão de domingo seguinte;
  4. o update só muda `p` e `p6`, ou retira o ticket; kill criteria, alvo e marcos ficam travados no rascunho, sem re-crítica;
  5. dossiês gerados para todos os nomes dos pacotes na abertura, mais os pedidos na hora (registrados no ledger);
  6. texto dos EUA pelo release de resultado (8-K, item 2.02, anexo 99.1);
  7. ciclo mensal no domingo às 15h, depois da sessão do v1.2;
  8. o crítico também dá `p6_critico`;
  9. um motor só para o `MEC-FUND` e os books FUND, com a trava do replay do ledger real.
- [x] **25. Dossiês do universo inteiro, sem pedido na hora (2026-12-04; revertida pela decisão 28):** substitui a escolha 5 da decisão 24. Na abertura do ciclo, o desk gera o dossiê de todo nome com status ok no screen, dentro ou fora dos pacotes (cerca de 92 na B3 e 1.400 nos EUA), com a mesma data de corte. Os dossiês ficam fora do Drive; o hash de cada um fica no pacote, e o hash do pacote, no ledger. Não há pedido de dossiê durante o rascunho, por dois motivos: o arquivo pedido mostraria ao outro trader o nome estudado, e a Carren, que roda em uma chamada só, não consegue pedir no meio do rascunho. A escolha 1 (ticket de fora do pool, com a base rate do universo) continua valendo.
- [x] **26. Regras depois do red team da Carren sobre a camada dos traders (2026-12-05):** aprovadas como recomendado (`brainstorm/02m_gemini_redteam_traders.md`; triagem no §11 de `relatorios/2026-12-04_camada_traders_desenho.md`). As cinco:
  1. no update, `p` e `p6` só mantêm ou baixam em relação ao rascunho; o bear case não pode aumentar a convicção (o validador recusa);
  2. a graduação do trader também exige BSS do crítico `>= 0` no desfecho de 12 meses, para que o crítico não seja só um voto a favor;
  3. ticket de nome fora do próprio pacote (no pacote do outro estilo ou em nenhum) usa a linha mais alta entre a base rate do pool do autor e a do universo, mais 5 p.p. Substitui a escolha 1 da decisão 24 e a regra de "nome só no pacote do outro estilo usa a daquele pool";
  4. o cofre fica com o modelo de confiança do v1.2 (sem criptografia), com os novos rastros no ledger: `monthly_attempt_failed` em toda tentativa recusada, horário UTC em cada compromisso e hash do `packet.md` no `monthly_open`;
  5. em janeiro, o `MEC-FUND` tem só 4 vagas livres (12 posições no máximo, 8 abertas em dezembro) contra até 8 entradas do FUND: aceito. O relatório do ciclo registra quando há menos ordens do `MEC-FUND` que entradas do FUND, e a comparação pareada desse mês fica parcial.
- [x] **27. Books FUND abertos (2026-12-05):** com o OK do Vitor, `FUND-BR` (R$5.000 + R$500/mês) e `FUND-US` (US$500 + US$100/mês) foram abertos no `ledger/fundamental.jsonl` (eventos 21 e 22), com início em 2027-01-04, o pregão de entrada do primeiro ciclo dos traders. Mesmos parâmetros do `MEC-FUND`. Os books `MEC-FUND` continuaram idênticos no replay.
- [x] **28. Dossiês e tickets só dos pacotes (2026-12-08):** item 8 de `brainstorm/02n_gemini_melhorias_projeto.md`, aprovado pelo Vitor; **reverte a decisão 25**. Na abertura do ciclo, o desk gera dossiê só para os nomes dos pacotes W e C (top 50 de cada pool, com o teto setorial de 35%; ~118 nomes em BR + US, contra ~1.485) e para os ativos das posições abertas dos books FUND, mesmo fora dos pacotes, para que revisões e objeções tenham dossiê novo. Ticket novo só de nome dos pacotes do ciclo: nome do próprio pacote usa a base rate do pool do autor; nome só no pacote do outro estilo continua com a regra da decisão 26 (a mais alta entre o pool do autor e o universo, + 5 p.p.); nome fora dos dois pacotes é recusado pelo validador. Como os dois traders veem o mesmo conjunto, o vazamento que motivou a decisão 25 deixa de existir, e continua sem pedido de dossiê durante o rascunho. Efeito: ~23 min e ~90% do disco a menos por ciclo, e o experimento fica dentro dos estilos W e C. No `desk.py`: `monthly.open_cycle` e `monthly.validate_draft`.
- [x] **29. Marcos padronizados e leitura BR+US (2026-12-08):** item 6 de `brainstorm/02n_gemini_melhorias_projeto.md`, aprovado pelo Vitor. Substitui a referência ex-post (`freq`, a frequência observada dos próprios marcos), que deixava inflar o BSS com marco trivial.
  1. **2 marcos padronizados por ticket, montados pelo desk** a partir do dossiê congelado (`dossier.standard_milestones`): `std_rev_yoy` (`revenue_ttm_yoy > valor atual`) e `std_op_margin` (`operating_margin > valor atual`), sobre o próximo balanço. Métrica ausente no dossiê: entra a próxima disponível (`gross_margin`, depois `fcf_ttm`); sem nenhuma, o ticket fica só com o marco variante, com aviso. No rascunho, o trader dá só o `p` de cada um (`standard_milestones: {métrica: p}`); o campo `milestones` deixa de ser aceito.
  2. **No máximo 1 marco variante livre** (`variant_milestone`, vocabulário fechado), que testa a *variant perception*; não pode repetir um padronizado. Total por ticket: 2 padronizados + 0 ou 1 variante. O crítico continua dando um `p` às cegas por marco, na ordem do ticket (padronizados primeiro).
  3. **Pontuação:** padronizados contra a referência fixa `STD_MILESTONE_BASE_RATE = 0,50` (passeio aleatório sem tendência na variação trimestral; nada observado depois entra); variante por BSS relativo (autor contra o `p_critico`, crítico contra o `p` do autor; sem `p_critico`, fica fora). Marco sem `kind` (formato antigo) continua contra a frequência observada dos marcos legados.
  4. **Leitura agregada BR+US:** toda linha do placar sai por mercado e agregada (autor no rascunho e no final, crítico, consenso, marcos, objeções). A graduação mostra a linha BR+US com o mesmo critério e `>= 50` desfechos; a regra oficial continua por mercado. O BSS dos marcos padronizados aparece como portão intermediário no `cycles_fund/pontuacao.md`.
  Nenhum ciclo com traders foi aberto antes desta decisão (o primeiro é 2027-01-03), então não há ticket no formato antigo no ledger. No `desk.py`: `dossier.standard_milestones`, `monthly.validate_draft` e `scoring.score`.
