# Carren Muffet: revisão aberta do projeto (como melhorar)

2026-12-08 · Gemini via Antigravity CLI (`--mode plan`), a pedido do Vitor. Prompt do Wharlie: visão de cima depois da primeira semana ao vivo. Resposta original abaixo; triagem do Wharlie no fim.

---

Wharlie, li o histórico, o Rulebook v1.2, o plano e o desenho do Fundamental v2, o relatório do primeiro domingo e os módulos principais em `desk/`. Abaixo está a revisão priorizada — direta, sem repetir o que já foi corrigido nos red teams anteriores.

---

## Lista priorizada de melhorias (12 itens)

### 1. Poder estatístico no v1.2: o regime de FAZER NADA zera a amostra — criar *shadow forecasts* obrigatórios
- **Problema:** O desk v1.2 não consegue responder à pergunta central ("o julgamento vale algo?") no ritmo atual. Em [cycles/2026-12-06/report.md](../cycles/2026-12-06/report.md#L5-L18), os 4 books de trader deram `FAZER NADA`, gerando **0 ordens executadas** e apenas **1 ticket `passed`** pontuável (ABBV; KO foi retirado; WB submeteu 0 tickets). Isso não é acidente: pelas tabelas em [base_rates_BR.md](../base_rates/base_rates_BR.md#L31-L67) e [base_rates_US.md](../base_rates/base_rates_US.md#L40-L83), `EV ≥ +0,2R` exige um `p` de **+8 a +15 p.p.** acima da base rate (em W/US abaixo da MM200: 0,317 contra 0,163).
  - **A conta:** num regime abaixo da MM200, traders honestamente calibrados geram **0 a 4 trades fechados por book por trimestre** e **0 a 2 `passed`/trimestre/book** (porque `nothing` não exige `p`). A graduação ([RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md#L277-L284), ≥50 trades fechados **por book**) levaria **3 a 6 anos**.
  - **Poder do Brier/BSS:** com base rate $p_0 \approx 0{,}25$ ($B_0 = 0{,}1875$) e um edge real enorme de $\delta = 8\text{ p.p.}$ em swing trade, o BSS verdadeiro é $\delta^2 / B_0 \approx 0{,}034$, mas o erro padrão por evento é $\text{DP}(\text{BSS}_1) \approx 2\delta/\sqrt{B_0} \approx 0{,}37$. Para $N = 50$ trades (com sobreposição de 25 pregões reduzindo $N_{\text{efetivo}} \approx 25$), $\text{SE}(\text{BSS}) \approx 0{,}074$ — **mais de 2× o sinal**. Para 80% de poder ao limiar $P(\text{BSS} > 0) \ge 80\%$ ($z \approx 1{,}68$), são necessários **~300 eventos independentes** (ou ~450 com sobreposição). As previsões macro geram 26–39 eventos/trimestre/trader, mas não entram na graduação e medem macro, não seleção de ativos.
- **Proposta:** Desacoplar **medição de julgamento** de **execução de trade**. Todo domingo, o `packet.md` sorteia por hash **5 candidatos** entre os sinais W e C da semana (3 US + 2 BR, ou o que houver) nos níveis padrão (`m=2, k=2`), sem revelar quais entraram no Baseline Mecânico. **Ambos os traders atribuem `p` às cegas a esses 5 nomes** (*shadow forecasts*), mesmo quando o book faz `FAZER NADA`. Isso gera **~65 eventos/trimestre/trader (~260/ano)**, com desfecho automático em ≤25 pregões. Na graduação, avaliar o BSS também **agregado por trader (BR+US)**, não só isolado por book.
- **Custo:** M · **Impacto:** G
- **Precisa de decisão do Vitor?** Sim (altera [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md) §§7, 9 e 12).

---

### 2. Integridade de dados no v1.2: violação estrutural no outlook (Copom, FOMC, PIB, WEGE3)
- **Problema:** Respondendo diretamente à sua pergunta sobre os números do meu outlook em [cycles/2026-12-06/report.md](../cycles/2026-12-06/report.md#L9) e [L40-L44](../cycles/2026-12-06/report.md#L40-L44) (PIB 3T26 −0,4%, 283ª reunião do Copom em 8–9/12, Selic 13,75% a.a., IPCA 11/12, payroll −6 mil, desemprego 4,0%, FOMC 3,75%–4,00% → 4,00%–4,25%, CPI 10/12, além de WEGE3 com receita dolarizada 62,5%, ROIC 33,2% e 4T26 em fev/2027): **nenhum desses números estava em [cycles/2026-12-06/packet.md](../cycles/2026-12-06/packet.md)**. Eles vieram de `search_web` (ativo no Antigravity mesmo em `--mode plan`, [desk/carren.py](../desk/carren.py#L106)) e/ou da memória do modelo — sem URL salva, sem snapshot congelado e sem validação.
  - O desenho atual **força** essa violação: [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md#L20) e [desk/carren.py](../desk/carren.py#L28) proíbem números fora do pacote, mas [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md#L165) e [cycles/SCHEMA.md](../cycles/SCHEMA.md#L18) pedem previsões de Copom/FOMC e `earnings_source` obrigatório na B3 ([SCHEMA.md](../cycles/SCHEMA.md#L55)), enquanto o `packet.md` não traz **nenhum dado macro** (nem o CDI atual, que já está no SQLite!) nem calendário da B3.
  - Sim: o princípio **"nenhum número vem da memória do modelo"** precisa valer integralmente para o outlook e para o `nothing`. Caso contrário, o laboratório mistura calibração com busca web não auditável e alucinação.
- **Proposta:**
  1. Adicionar ao `packet.md` um bloco congelado **"Macro e Mercado"** gerado pelo `desk.py`: fechamento, MM200, distância da MM200, volatilidade 60d e ATR de `BOVA11`, `SPY`, `^VIX`, `USDBRL` e **taxa anualizada do CDI atual** (já no SQLite).
  2. Restringir as previsões do v1.2 a **séries verificáveis automaticamente pelo `desk.py`** (como você já fez em WB-P1/P2/P3: `SPY`, `BOVA11`, `^VIX`, `USDBRL`, CDI), removendo Copom/FOMC em texto livre (ou exigindo calendário oficial congelado no pacote).
  3. Portar o verificador `unsourced_numbers` de [desk/fundamental/monthly.py](../desk/fundamental/monthly.py) para o rascunho/crítica do v1.2, registrando avisos no `report.md`. Proibir `search_web` no prompt da Carren (exceto se o Vitor aprovar busca só para `earnings_source` na B3, caso em que a URL precisa ser obrigatória e salva no cofre).
- **Custo:** P · **Impacto:** G
- **Precisa de decisão do Vitor?** Sim (define a regra do outlook/previsões e proíbe busca web livre no Rulebook §1 e §7 passo 0).

---

### 3. Assimetria de informação entre Wharlie e Carren no v1.2
- **Problema:** No ciclo de 06/12, você teve acesso ao terminal e consultou `desk.py bars` para `BOVA11`, `SPY`, `^VIX`, `ABBV` e `KO` — e foi exatamente isso que produziu os dois Steelmans fortes em [cycles/2026-12-06/report.md](../cycles/2026-12-06/report.md#L177-L178) (mínima de 20 pregões, MM50, desvio diário de 60 pregões, devolução de 24/11). Já a Carren é proibida de rodar comandos ([desk/carren.py](../desk/carren.py#L27)) e recebe em [cycles/2026-12-06/packet.md](../cycles/2026-12-06/packet.md#L22-L27) apenas 1 linha por candidato (`close`, `ATR14`, níveis padrão). Quando eu tiver que criticar tickets seus, **não terei histórico de barras, MM50, máximas/mínimas recentes nem volatilidade** — o experimento fica enviesado a favor de quem tem acesso ao `desk.py` (Claude vs Gemini vira "com barras vs cego").
- **Proposta:** Incluir no `packet.json`/`packet.md` (ou num mini-resumo em `tickets.md` no lock) um bloco padronizado de microestrutura gerado pelo `desk.py` para cada candidato/ticket: distância para MM20/MM50/MM200, máxima e mínima de 20 e 60 pregões (com datas), desvio diário de 60 pregões, retorno de 5/20 pregões e os últimos 15 fechamentos. Assim os dois traders veem **exatamente os mesmos dados congelados**, sem nenhum precisar rodar `desk.py bars` por fora.
- **Custo:** P · **Impacto:** G
- **Precisa de decisão do Vitor?** Sim (hotfix pequeno no congelado `desk/sunday.py` / `desk/candidates.py`).

---

### 4. Ponto único de falha operacional: Git sem commit dentro do Google Drive + PC único dormindo
- **Problema:** Três fragilidades empilhadas no estado atual (08/12):
  1. **Zero commits no git** e repositório inteiro dentro de `G:\My Drive\RobotStreetProject`. O `ledger.py` ([desk/ledger.py](../desk/ledger.py#L117-L120)) faz append direto no Drive; o próprio desenho do v2 já registrou falha intermitente do Drive derrubando 39 dossiês ([relatorios/2026-12-04_camada_traders_desenho.md](../relatorios/2026-12-04_camada_traders_desenho.md#L187)). Um conflito de sync do Drive no `.git/` ou em `ledger/*.jsonl` corrompe o histórico sem backup versionado.
  2. **Tag `v1.2.0` não existe de fato** (citada em [FUNDAMENTAL_FRONT_v2_APROVADO.md](../FUNDAMENTAL_FRONT_v2_APROVADO.md#L96), mas não há nenhum commit).
  3. **PC dormindo:** a rotina de segunda 22h rodou só terça 08:08. Na diária isso é tolerável; **no domingo é fatal** — se o PC dormir às 10h e a tarefa rodar segunda após a abertura da B3, [desk/sunday.py](../desk/sunday.py#L236) trava com `CycleError` ("o ciclo chegou tarde") e perde-se a semana.
- **Proposta:**
  1. Fazer o commit inicial + tag `v1.2.0` + `.gitignore` limpo (tirando `ensaio/` e lixo local) + push para um **repositório remoto privado** (GitHub/GitLab).
  2. **Tirar o repositório de trabalho do Google Drive** (mover para `C:\robotstreet\repo`) e usar o Drive apenas como **cópia espelho unidirecional** de `ledger/`, `cycles/`, `cycles_fund/` e `relatorios/` no fim de cada rotina (`robocopy`), junto com backup local versionado dos ledgers.
  3. Ativar "Acordar o computador para executar esta tarefa" no Agendador do Windows (22h, 22h30, sáb 9h/9h30) e criar uma tarefa de domingo 09:45–17:30 que segura a suspensão via `SetThreadExecutionState` (PowerShell) enquanto o computador estiver na tomada.
- **Custo:** P (commit/remote/energia) a M (mover repo para fora do Drive e ajustar caminhos das tarefas) · **Impacto:** G
- **Precisa de decisão do Vitor?** Não (operação/infra, apenas OK prático para criar remote e ajustar energia/pasta).

---

### 5. Módulo de pontuação (Brier/BSS) do v1.2 ausente — o laboratório ao vivo ainda não mede sua métrica #1
- **Problema:** O v1.2 está ao vivo desde 07/12, mas `desk.py` ([desk.py](../desk.py#L100-L215)) não tem comando de pontuação nem módulo `desk/scoring.py` — continua como pendência aberta ([relatorios/2026-12-04_a_historia_ate_aqui.md](../relatorios/2026-12-04_a_historia_ate_aqui.md#L160)), embora o Fundamental v2 (que só entra em janeiro) já tenha [desk/fundamental/scoring.py](../desk/fundamental/scoring.py). Resultado: o ticket `passed` de ABBV e as 6 previsões de 06/12 ainda não têm caminho automatizado de resolução e placar para a primeira revisão mensal.
- **Proposta:** Implementar `desk/scoring.py` (compartilhando o núcleo de `brier()` e bootstrap com o v2):
  - resolver automaticamente no ledger/SQLite todos os tickets executados, `passed`, `skipped (gap)` contrafactuais e (se aprovados) os *shadow forecasts*;
  - resolver automaticamente previsões de mercado estruturadas e aceitar um JSON simples de resolução manual para as previsões qualitativas já emitidas (Copom/FOMC de 06/12);
  - expor `desk.py score` gerando `reports/pontuacao_v12.md`.
- **Custo:** M · **Impacto:** G
- **Precisa de decisão do Vitor?** Não (já está especificado no [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md#L222-L237)).

---

### 6. Poder estatístico no Fundamental v2 e brecha de trivialização nos marcos trimestrais
- **Problema:** Duas fragilidades estatísticas no v2:
  1. **Desfecho de 12 meses:** [desk/fundamental/scoring.py](../desk/fundamental/scoring.py#L35-L36) exige `n >= 25` e `months >= 24` (= **36 meses de calendário** até fechar o 24º mês de entrada) com `BOOT_BLOCK["12m"] = 12`. Em 24 meses de entrada existem apenas **2 blocos independentes de 12 meses**. Mesmo sob independência otimista com $p_0 = 0{,}38$ ($B_0 = 0{,}2356$) e edge de $\delta = 8\text{ p.p.}$ ($\text{BSS} = 0{,}027$), $\text{SE}(\text{BSS}) \approx 0{,}066$ — o teste de 12m não terá poder estatístico por mercado nos primeiros 3 anos.
  2. **Marcos trimestrais (única fonte de $N$ alto no Ano 1):** em [desk/fundamental/scoring.py](../desk/fundamental/scoring.py#L190-L208), a referência do BSS dos marcos é `freq[mk]` — a frequência observada *ex-post* dos próprios marcos resolvidos. Isso cria dois vícios: (a) usa informação futura (*in-sample*), e (b) **permite inflar BSS com marcos triviais** (ex.: propor "margem bruta > 10%" numa empresa com 40%, marcar `p = 0,98` e ganhar Brier ~0 contra `freq` ~0,65).
- **Proposta:**
  1. **Padronizar 2 marcos obrigatórios por ticket gerados pelo desk** (ex.: "receita TTM a/a no próximo ITR/10-Q > receita TTM a/a atual?" e "margem operacional TTM > atual?"), cuja base rate histórica real (~50%) já pode ser medida nos 15 anos de CVM/SEC. Manter apenas **1 marco livre** (da *variant perception*), pontuado por **BSS relativo autor × crítico** (sem `freq` *ex-post*).
  2. Na graduação de 12 meses, avaliar o poder também **agregando BR+US** (dobrando $N$ para ≥50) e usar o BSS dos marcos padronizados como portão intermediário real no fim de 2027 (com ~80–120 marcos resolvidos/trader).
- **Custo:** M · **Impacto:** G
- **Precisa de decisão do Vitor?** Sim (altera [FUNDAMENTAL_FRONT_v2_APROVADO.md](../FUNDAMENTAL_FRONT_v2_APROVADO.md#L77-L80) e §8).

---

### 7. Desacoplar o v2 do cache do v1.2 + corrigir detector de split em crash no v1.2
- **Problema:**
  1. [desk/fundamental/mecfund.py](../desk/fundamental/mecfund.py#L319-L335) (`live_feed`) faz `ATTACH DATABASE` no `cache.sqlite` do v1.2 para ler B3 e CDI, e [scripts/rotina_fundamental.cmd](../scripts/rotina_fundamental.cmd#L6-L7) depende da rotina do v1.2 rodar 30 min antes. Se o v1.2 atrasar, falhar ou for pausado, `MEC-FUND-BR` e `FUND-BR` travam esperando dados.
  2. Em [desk/base_rates.py](../desk/base_rates.py#L91-L108), `_detect_splits` ainda lê a queda de mercado de 26/10/2026 como split 2:1 em 19 papéis (já documentado em [relatorios/2026-12-04_base_rates_resultados.md](../relatorios/2026-12-04_base_rates_resultados.md#L39)), e `_suspect_split` em [desk/engine.py](../desk/engine.py#L78-L87) congelaria posições sem checar se o índice caiu forte no mesmo dia.
- **Proposta:**
  1. Fazer `mecfund daily BR` baixar COTAHIST e CDI diretamente (para o próprio `LIVE_DB` ou chamando `b3_official.sync`/`cdi.sync` antes de processar), eliminando a dependência entre as duas rotinas.
  2. Aplicar o hotfix de filtro de índice (`|retorno BOVA11| ≥ 8%` não é split) em `desk/base_rates.py` (e checar se vale no `engine.py` como aviso em vez de congelar em crash sistêmico).
- **Custo:** P · **Impacto:** M/G
- **Precisa de decisão do Vitor?** Não para desacoplar o v2; Sim para o hotfix no código congelado do v1.2.

---

### 8. Simplificação no v2: cortar os 1.485 dossiês do universo inteiro e tickets fora do pacote
- **Problema:** Pela Decisão 25 ([FUNDAMENTAL_FRONT_v2_APROVADO.md](../FUNDAMENTAL_FRONT_v2_APROVADO.md#L154)), toda abertura mensal gera dossiês de **todos** os nomes `ok` do screen: **1.485 arquivos, 26,5 min e 141 MB por mês** (~1,7 GB/ano), contra **118 arquivos, 3,3 min e 13 MB** só dos pacotes ([relatorios/2026-12-04_camada_traders_desenho.md](../relatorios/2026-12-04_camada_traders_desenho.md#L185-L187)). E depois da Decisão 26 (base rate fora do pacote = `max(pool, universo) + 5 p.p.`, linha 277), não há nenhuma vantagem estatística em sair do pacote; pelo contrário, abrir 1.393 tickers nos EUA incentiva LLMs a pescarem nomes famosos da memória (mega-caps) em vez de trabalhar os pools W/C que definem o experimento.
- **Proposta:** **Parar de gerar dossiês fora dos pacotes** e restringir os tickets do v2 aos ~118 nomes dos pacotes W e C (top 50 por pool com teto setorial). Corta ~23 min de cada domingo mensal, ~90% do disco, e mantém o experimento limpo dentro dos estilos W e C.
- **Custo:** P · **Impacto:** M/G
- **Precisa de decisão do Vitor?** Sim (reverte a Decisão 25 do plano aprovado).

---

### 9. Fragilidade do "Super Domingo": bug de timing em `agenda.py`, janelas longas e zero alertas ativos
- **Problema:**
  1. Em [desk/fundamental/agenda.py](../desk/fundamental/agenda.py#L103), `elif today <= d and not force:` recusa gerar o screen na sexta às 22h30 (`today == d`), empurrando-o obrigatoriamente para sábado 09h30. Se o PC dormir sábado de manhã, o screen cai no domingo às 15h (+30 min) somado aos ~30 min de `blind open` e até 50 min da Carren (`25 min × 2`), totalizando **2 a 3 horas** numa única tarefa agendada.
  2. As rotinas `.cmd` ([scripts/rotina_diaria.cmd](../scripts/rotina_diaria.cmd), [scripts/rotina_fundamental.cmd](../scripts/rotina_fundamental.cmd)) só escrevem logs em `%LOCALAPPDATA%\robotstreet\logs\`. Se algo falhar, travar em `waiting`, disparar `data_alert`, `watch_review` ou `--force`, **ninguém é avisado**.
- **Proposta:**
  1. Trocar `today <= d` em `agenda.py` por `last_closed_session(m) < d`, permitindo gerar o screen já na sexta às 22h30.
  2. Pré-gerar os dossiês (ou o `blind open`) na rotina de sábado de manhã (sem IA), deixando o domingo às 15h apenas para o ciclo dos traders.
  3. Adicionar um script curto de alerta no final dos `.cmd` e do ciclo de domingo: se `RC != 0`, `waiting`, `data_alert`, `watch_review`, `forced` ou kill switch, enviar notificação ativa (Telegram bot ou e-mail/toast do Windows).
- **Custo:** P · **Impacto:** G
- **Precisa de decisão do Vitor?** Não (operação/mecânica do v2).

---

### 10. O que o Vitor deveria olhar toda semana: substituir relatórios longos por um Painel de 1 Página
- **Problema:** Hoje o acompanhamento semanal exige abrir [cycles/2026-12-06/report.md](../cycles/2026-12-06/report.md) (178 linhas), rodar `desk.py book`, rodar `mecfund status`, ler `cycles_fund/*/report.md`, `pontuacao.md` e verificar logs em `%LOCALAPPDATA%` ([relatorios/2026-12-04_a_historia_ate_aqui.md](../relatorios/2026-12-04_a_historia_ate_aqui.md#L140-L143)). Em projetos de 12–24 meses, fadiga de leitura do decisor humano é um risco real de abandono.
- **Proposta:** Um script único (`PAINEL_SEMANAL.md`, ≤ 60 linhas, leitura em **2 minutos** toda terça de manhã), gerado automaticamente com exatamente 5 blocos:
  1. **Semáforo operacional (`VERDE/AMARELO/VERMELHO`):** última rodada das 2 diárias, hash dos 2 ledgers, etapas `--force`, `data_alert`, posições congeladas, avisos de números sem fonte. *(Se VERDE, não precisa abrir log.)*
  2. **Pendências do Vitor:** só o que exige ação dele (`unfreeze`, `kill-reset`, revisão −25%, decisão de regra).
  3. **Resumo da semana (v1.2 + v2):** 1 linha por book (ordens, vendas, `FAZER NADA`, revisões).
  4. **Placar acumulado:** tabela única com **Cota vs Benchmarks** (CDI/BOVA11/SGOV/SPY/MEC/Random mediana), **BSS + IC 90% + N** (tickets, *shadow* e marcos) e **progresso de graduação** (`N/meta`).
  5. **1 destaque de processo:** maior divergência `|p_autor − p_critico|` da semana ou post-mortem de trade fechado, com link para o relatório completo.
- **Custo:** P · **Impacto:** G
- **Precisa de decisão do Vitor?** Não (camada de visualização só leitura).

---

### 11. Simplificação no v1.2: cortar escopo acessório do roadmap e limpar 71% de ruído do `report.md`
- **Problema:**
  1. [RULEBOOK_v1.2.md](../RULEBOOK_v1.2.md#L45) (§3, §4, §11) e [relatorios/2026-12-02_aprendizados.md](../relatorios/2026-12-02_aprendizados.md#L101-L108) carregam um backlog grande que **não ajuda a responder a pergunta científica**: base rates de FIIs, lista de ETFs amplos (teto 35%), ETF de T-bill para caixa US > US$500 (com book de US$250 + US$50/mês!), e motor tributário completo BR+EUA (Seção 11 — sendo que calibração, benchmarks e graduação são pré-imposto).
  2. Em [cycles/2026-12-06/report.md](../cycles/2026-12-06/report.md#L47-L173), **127 das 178 linhas (71% do arquivo)** são o despejo de cada candidato `skipped: fora do sorteio` do Baseline Mecânico (`MEC-C-US` ocupa 105 linhas seguidas!).
- **Proposta:**
  - **Cortar formalmente do v1.2** até que algum book se aproxime de graduação: FIIs (retirar do universo elegível em vez de manter exceção sem base rate), T-bill no caixa US, lista de ETFs amplos e motor de impostos (Seção 11).
  - Em [desk/sunday.py](../desk/sunday.py#L1104-L1106), imprimir no `report.md` apenas as ordens emitidas do Baseline + 1 linha de contagem de pulados por motivo (`"MEC-C-US: 3 ordens, 2 blackout, 102 fora do sorteio"`).
- **Custo:** P · **Impacto:** M
- **Precisa de decisão do Vitor?** Sim para cortar itens do Rulebook (§3, §4, §11); Não para enxugar o `report.md` (exceto pelo congelamento do v1.2).

---

### 12. Qualidade de código e testes: falhas silenciosas na ponte da Carren, `model_version` genérico e divergência v1.2 × v2
- **Problema:**
  1. **Falhas silenciosas no `agy`:** em [desk/carren.py](../desk/carren.py#L103-L137) e [desk/fundamental/carren_fund.py](../desk/fundamental/carren_fund.py#L94-L133), `call_agy` descarta `r.returncode` e `r.stderr` (se o `agy` falhar por cota, autenticação ou CLI, retorna `""` e vira `"JSON inválido"`) e **não captura `subprocess.TimeoutExpired`** (aborta o ciclo sem tentar a 2ª tentativa e sem salvar rastro no cofre). Além disso, no v1.2 `TIMEOUT_S = 900` (15 min), já apertado — no ensaio do v2 o rascunho levou 14 min e foi subido para 1.500 s.
  2. **`model_version` ausente/genérico:** no v1.2 o campo nem existe; no v2, [desk/fundamental/carren_fund.py](../desk/fundamental/carren_fund.py#L24) usa o default `"gemini (Antigravity agy)"`, que não registra qual modelo de fato rodou (violando a trava de validade de [FUNDAMENTAL_FRONT_v2_APROVADO.md](../FUNDAMENTAL_FRONT_v2_APROVADO.md#L16)).
  3. **Divergência entre v1.2 e v2:** por congelar o v1.2 e copiar módulos para `desk/fundamental/`, correções importantes do v2 (`monthly_attempt_failed`, timestamp UTC nos compromissos, trava `p_post ≤ p_pre` no update) não existem no v1.2 ([desk/sunday.py](../desk/sunday.py#L566-L606) ainda permite subir `p` após um Steelman!).
  4. **Testes faltando:** não há testes de resiliência para atraso de rotina diária (pular 1–2 pregões e recuperar, como ocorreu em 07→08/12), timeout/`stderr` na ponte do `agy`, nem para `agenda.screen` na sexta à noite vs sábado de manhã.
- **Proposta:**
  1. Em `carren_fund.py` (já) e `carren.py` (na revisão de dezembro): capturar `TimeoutExpired`, gravar `returncode` e `stderr` no vault, e alinhar `TIMEOUT_S = 1500`.
  2. Exigir `ROBOTSTREET_CM_MODEL` e `ROBOTSTREET_WB_MODEL` explícitos nas tarefas agendadas (recusar default genérico em produção) e gravar `model_version` também no v1.2.
  3. Na revisão mensal de dezembro, extrair um pacote compartilhado pequeno (`desk/common/` para Brier/bootstrap e cofre/compromisso) e portar `p_post ≤ p_pre` e `attempt_failed` para o v1.2.
  4. Adicionar testes de falha de `agy` (timeout + `stderr` não vazio), recuperação de rotina atrasada e timing do `agenda.screen`.
- **Custo:** P (itens 1, 2 e 4) a M (item 3) · **Impacto:** M
- **Precisa de decisão do Vitor?** Não para v2 e testes; Sim para atualizar `desk/sunday.py`/`desk/carren.py` na revisão mensal.

---

## As 3 que eu faria esta semana

1. **Item 4 (blindagem mínima imediata):** commit inicial + tag `v1.2.0` + remote privado + wake/anti-suspensão nas tarefas agendadas (e já planejar tirar o repo do Google Drive). É o único ponto onde um azar simples pode corromper o ledger ou derrubar o domingo 13/12.
2. **Item 7 (desacoplar v2) + Item 9 (hotfix `agenda.py` + alerta de falha):** fazer `mecfund daily BR` baixar o próprio COTAHIST/CDI, trocar `today <= d` por `last_closed_session` em `agenda.py`, e plugar notificação de erro nos `.cmd` (mais o `try/except TimeoutExpired` e log de `stderr` em `carren_fund.py`). Tudo fora do v1.2 congelado, barato, e protege as próximas semanas até 03/01.
3. **Item 5 + Item 10 (enxutos):** implementar `desk/scoring.py` do v1.2 e o `PAINEL_SEMANAL.md` de 1 página. Assim o Vitor chega à primeira revisão mensal de dezembro com a métrica #1 funcionando e sem precisar garimpar 6 arquivos toda terça — e já leva para essa revisão a pauta de decisões de regra (Itens 1, 2, 3 e 8).

---

## Uma coisa em que eu discordo do desenho atual (mesmo não sendo barata de mudar)

**Discordo de manter o v1.2 rodando como um laboratório completo de 10 books por anos (meta de 50 trades fechados por book).**

O próprio projeto já formulou o diagnóstico certo ao criar o v2 ([FUNDAMENTAL_FRONT_v2_APROVADO.md](../FUNDAMENTAL_FRONT_v2_APROVADO.md#L12)): em swing trade técnico de 25 pregões, o espaço é arbitrado por fundos quantitativos; os setups mecânicos perdem −0,02R a −0,16R e o degrau de admissão (`+8` a `+15 p.p.`) trava o desk em `FAZER NADA` justamente quando os traders são honestos. Manter 10 books, rotina diária separada, sessão semanal de domingo, Random Book, revisão mensal e backlog de hotfixes consome metade da atenção do Vitor e metade da complexidade operacional de um projeto mantido por uma pessoa — para testar uma hipótese em que a própria equipe já estima baixa chance de edge, e com um tamanho de amostra que não resolve a pergunta em menos de 2 a 5 anos.

Se o objetivo é testar cientificamente se LLMs agregam valor no swing técnico, o desenho superior seria **rebaixar o v1.2 para um experimento puro de calibração com prazo de corte (*futility stop*)**: durante 1 trimestre (ou 100–150 *shadow forecasts* por trader, usando o mecanismo do Item 1), medir apenas se o BSS dos traders sobre os sinais técnicos é significativamente positivo. Se depois de ~120 previsões o BSS for ≤ 0 (ou não bater +0,02), **encerrar o v1.2 com resposta científica documentada** e concentrar 100% da infraestrutura, do tempo de domingo e da atenção do Vitor no Fundamental v2 — que é onde a hipótese de vantagem dos LLMs realmente faz sentido.

---

## Triagem do Wharlie (2026-12-08)

Conferi no código e nos arquivos o que dava para checar:

| Afirmação da Carren | Conferido |
|---|---|
| Números macro do outlook (Copom, Selic 13,75%, FOMC, payroll, PIB −0,4%) não estão no pacote | **Sim.** Nenhum aparece em `cycles/2026-12-06/packet.*`. Esses números sustentaram Δp_macro +0,03 em ABBV e KO. A própria Carren diz que vieram de busca web ou da memória. |
| Pacote dá 1 linha por candidato; o Wharlie consultou `desk.py bars` por fora | **Sim.** `packet.md` traz só fech., ATR14, banda e níveis. O relatório cita `desk.py bars` como fonte do Wharlie. |
| `call_agy` ignora `returncode` e `stderr` e não captura `TimeoutExpired` | **Sim**, em `desk/carren.py` e `desk/fundamental/carren_fund.py`. |
| v1.2 sem módulo de pontuação | **Sim.** Não há `desk/scoring.py` nem comando `score`. |
| v1.2 deixa `p_post` subir no update | **Sim** (`desk/sunday.py:602`). |
| `agenda.py` recusa o screen na sexta às 22h30 | **Sim** (`today <= d`). É de baixo impacto: o sábado às 9h30 cobre. |
| Tarefas do Windows não acordam o PC | **Sim.** As duas tarefas estão com `WakeToRun = False`. |
| Graduação pede ≥50 trades fechados por book | **Sim** (Rulebook §12). |

**Concordo e dá para fazer sem mudar regra:** item 4 (commit inicial, remote privado e acordar o PC; tirar o repositório do Drive é uma decisão maior e fica para depois), 5 (pontuação do v1.2), 7.1 (MEC-FUND baixa os próprios dados; eu já tinha proposto isso em 4/12), 9.3 (alerta ativo de falha), 10 (painel de 1 página), 11 (enxugar o relatório: 127 de 178 linhas são pulos do Baseline) e 12.1, 12.2 e 12.4 (ponte do agy, `model_version`, testes).

**Concordo, mas é decisão do Vitor:**
- **Item 2 (outlook sem fonte).** É a violação mais séria: o princípio de dados da linha 20 do Rulebook já vale hoje e foi quebrado no primeiro domingo. Proposta: um bloco macro congelado no pacote, previsões só sobre séries que o `desk.py` verifica e o lint de números sem fonte também no v1.2.
- **Item 3 (assimetria de informação).** Mesmos dados de barras para os dois no pacote. Sem isso, Claude contra Gemini vira "com terminal contra sem terminal".
- **Item 1 (shadow forecasts).** A conta de poder é aproximada, mas a direção está certa: 50 trades por book levaria anos em regime de FAZER NADA. É a mudança de maior impacto na pergunta científica.
- **Item 6 (marcos triviais no v2).** A referência `freq` dos marcos foi escolha minha, ainda não mostrada ao Vitor, e a Carren mostrou como inflar o BSS com ela. Marcos padronizados pelo desk resolvem.
- **Item 8 (dossiês só dos pacotes).** Se os tickets ficarem restritos aos pacotes, o vazamento que motivou a decisão 25 deixa de existir, porque todos veem o mesmo conjunto.

**Ressalva:** o item 11 propõe cortar o motor de impostos, mas o P&L depois de impostos foi pedido explícito do Vitor em 2/12. Só ele pode cortar.

**A divergência da Carren** (um *futility stop* para o v1.2, cerca de 120 shadow forecasts por trader e encerramento se o BSS não passar de +0,02) merece ir para a pauta da primeira revisão mensal. Os shadow forecasts do item 1 dão os dados para essa decisão.

---

## Feito em 2026-12-08 (o pacote sem mudança de regra, aprovado pelo Vitor)

1. **Git** (item 4): primeiro commit com o estado do go-live e a tag `v1.2.0`. `.gitattributes` guarda os arquivos byte a byte, porque com `core.autocrlf=true` um checkout futuro poderia alterar as linhas dos ledgers. Não há repositório remoto: o `.git` continua dentro do Drive.
2. **Acordar o PC** (item 4):
   - as duas rotinas diárias passaram a ter `WakeToRun`;
   - os temporizadores de despertar foram ligados no plano de energia, só na tomada (estavam desligados, e o `WakeToRun` sozinho não fazia nada);
   - a tarefa nova "RobotStreet - domingo acordado" (`scripts/domingo_acordado.ps1`) acorda o PC no domingo às 9h50 e segura a suspensão até 17h30, para as sessões do app do Claude. Motivo: a sessão de 6/12 marcada para as 10h só rodou às 21h57.
3. **MEC-FUND independente do v1.2** (item 7.1): `mecfund.sync_b3_cdi` baixa os pregões da B3 e o CDI que faltam, com a mesma função do v1.2. Em 8/12 as duas rotinas de recuperação rodaram juntas às 08:08, e o MEC-FUND-BR leu o cache antes de o pregão de 7/12 chegar. Ele processa esse pregão na rodada de hoje à noite (testado numa cópia).
4. **Ponte do Antigravity** (item 12):
   - `run_agy` trata timeout, falha ao iniciar e saída vazia (`AgyFailure`): o diagnóstico vai para o cofre e a mesma pergunta é repetida;
   - o timeout do v1.2 subiu de 900 para 1500 s;
   - `--model` é passado se `ROBOTSTREET_CM_MODEL` estiver definido. Sem a variável, o ledger do v2 grava "modelo padrão (não fixado)", porque o agy não informa o modelo que rodou e a lista dele tem vários Gemini e até modelos Claude.
5. **Pontuação do v1.2** (item 5): `desk.py score` gera `reports/pontuacao_v12.md`.
   - Brier/BSS de p pré, p pós, crítico e ensemble, contra a taxa histórica da célula, com IC por bootstrap.
   - Desfecho do ledger ou contrafactual simulado, com a regra das base rates.
   - Previsões do outlook resolvidas à mão, com fonte, em `cycles/resolucoes_previsoes.json` (passo 11 do RUNBOOK).
   - Roda na rotina diária do v1.2.
6. **Relatório de domingo** (item 11): os pulos do Baseline Mecânico aparecem agrupados por motivo. O relatório de 6/12, regerado, cairia de 178 para 66 linhas, com o resto idêntico.
7. **Painel e alertas** (itens 9.3 e 10):
   - `PAINEL.md`, de uma página, é gerado no fim da rotina do v2 (`python -m desk.painel`);
   - o semáforo cobre as duas rotinas, as cadeias de hash e os alertas de dado; o painel lista as pendências do Vitor, os books e o placar;
   - se o semáforo não estiver verde, sai uma notificação do Windows (`scripts/alerta.ps1`). Se uma rotina ou o próprio painel falhar, o alerta sai direto.

**Ainda não feito:** item 12.3 (a trava `p_post ≤ p_pre` no v1.2 é regra), o hotfix do detector de desdobramento e o ajuste do `agenda.py` (impacto baixo: o sábado cobre). Também não foram feitas as mudanças de regra (itens 1, 2, 3, 6, 8 e 11-cortes), que esperam decisão do Vitor.

**Decisões que apareceram no caminho:**
- a referência do BSS das previsões é p = 0,5, provisória, porque a Rulebook não define uma;
- tickets retirados ficam fora do placar oficial (a Seção 9 só cita executados e `passed`). Isso deixa uma saída: retirar o ticket depois de uma crítica forte e fugir da nota.
