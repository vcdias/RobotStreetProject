# Red team do Wharlie — Fundamental Front v2 (03-12-2026, rev. books compartilhados)

Avaliação de `FUNDAMENTAL_FRONT_v2_PLAN.md` (Carren / Gemini). Nada foi construído. Proposta para o Vitor decidir antes de qualquer código.
Números marcados com † são parâmetros iniciais sugeridos, não dados.

**Revisões de 03-12-2026 (decisões do Vitor):**
1. **BR e US juntos** desde o primeiro ciclo com os traders, como no v1.2.
2. **Dois books compartilhados**, um por mercado (FUND-BR e FUND-US), onde Wharlie e Carren propõem juntos. Substitui os 4 books separados do plano da Carren.

Esta versão substitui `03-12-2026-wharlie-redteam-fundamental-v2.md` e `03-12-2026-wharlie-redteam-fundamental-v2-br-us-juntos.md`.

---

## Veredito

A hipótese vale o teste. Ler texto de filing é onde um LLM pode ter uma vantagem que um screen quantitativo barato não captura, e o plano reaproveita bem o v1.2 (cotas, cofre cego, red team, Random Book).

Mas, do jeito que estava, o experimento não respondia à própria pergunta em prazo útil:
- 2 compras por mês dão no máximo ~24 entradas por trader no primeiro ano, e nenhuma resolve antes do mês 13. A graduação pedia ≥25 posições resolvidas em 12 meses: a aritmética não fecha.
- Os desfechos andam juntos (mesmo estilo, mesmo mês de entrada), então o N efetivo é menor que o contado.
- Em 12 a 24 meses, o regime de fatores (growth × value) vai dominar o retorno. Retorno de book por trader mediria quem pegou o estilo da vez, não quem leu melhor. **Por isso o skill de cada trader é medido pela calibração dos tickets, não pelo retorno de um book próprio**, e os books podem ser compartilhados sem perder a pergunta central.

## O que fica do plano da Carren
- Nenhum número da memória do modelo; pacote congelado por candidato.
- Estilos opostos: Wharlie = quality growth / compounder; Carren = deep value / contrarian.
- Sem stop de preço; time stop + kill criteria + alvo de valuation.
- Cofre cego, p_critico às cegas, Bear Case com ≥1 red flag quantitativo (mesmo formato do Steelman do v1.2).
- Desfecho relativo ao índice, para tirar o beta.
- Isolamento total do v1.2.
- MEC-FUND e Random Book (com os ajustes abaixo).

---

## 0. Estrutura: dois books compartilhados

| Book | Mercado | Capital inicial† | Aporte mensal† | Caixa ocioso rende |
|---|---|---|---|---|
| FUND-BR | B3 | R$5.000 | R$500 | 100% do CDI |
| FUND-US | EUA | US$500 | US$100 | 0% (regra de T-bill do v1.2) |

- **Os dois traders propõem para os dois books.** Cada ticket tem um autor; o outro trader faz o red team.
- **Por que compartilhado:** (1) o skill de cada trader já é medido por ticket (Brier/BSS com o p do autor); (2) com o pote inteiro, cada posição fica em ~R$500 / US$50 em vez de R$250 / US$25; (3) metade dos books, das cotas e dos benchmarks para manter.
- **O que se perde:** retorno de book por trader. O relatório reconstrói uma **atribuição por ticket**: o retorno de cada posição vai para o autor dela (aproximado, porque o caixa e o momento das entradas são do book, não do trader).
- **CONS-FUND sai.** O book compartilhado já é um book de consenso; não precisa de sombra.
- **BDR × ação americana:** teto consolidado por emissor entre FUND-BR e FUND-US (no máximo uma posição por emissor somando os dois), como no v1.2.
- **Capital:** pote novo e fictício, separado do v1.2 (decisão pendente, ver fim).

---

## P0 — mudanças necessárias

### 1. Feedback rápido: previsões de marco trimestrais
O Brier de 12 meses é lento e terá N pequeno por muito tempo. Proposta: todo ticket inclui **2 a 3 previsões de marco**, binárias, sobre o próximo resultado trimestral, cada uma com p.
- Exemplos: "receita TTM cresce ≥ X% a/a no próximo 10-Q/ITR"; "margem bruta ≥ Y%"; "dívida líquida/EBITDA ≤ Z".
- Resolvem em 1 a 4 meses pela própria ingestão do `desk.py`, sem humano.
- Base rate: calculada pelo desk, a frequência histórica de a métrica cruzar aquele limiar dado o valor atual (mesma faixa no corte transversal).
- **Pelo menos um marco tem de sair da variant perception**: o ponto em que o trader discorda do consenso vira previsão pontuável.
- O crítico também registra p às cegas para cada marco (dá BSS do crítico e do ensemble de graça).
- BSS próprio, separado do desfecho de 12 meses.

Por que importa: testa diretamente a hipótese central ("ler os filings melhora o entendimento do negócio?") e gera 6 a 9 pontos de Brier por ticket por ano, em vez de 1. A primeira leitura de calibração chega por volta do mês 4, não do mês 13.

### 2. Desfecho de 12 meses bem definido
- **Horizonte fixo de 12 meses** (252 pregões† no calendário do mercado), gravado na entrada. Nada de "6 a 12 meses".
- **o_i = 1** se o retorno total (com proventos) do ativo superar o retorno total do índice (BOVA11 / SPY) em ≥ +5 p.p.† no horizonte.
- **Comprado e mantido, contrafactual:** o_i não depende de quando o book vendeu. Kill criteria, trims e alvo de valuation não mexem na nota.
- **Checkpoint de 6 meses:** um segundo p (p6), mesmo critério em 126 pregões†, pontuado à parte.
- **Benchmark setorial só como diagnóstico.**
- **Tickets não admitidos também são pontuados** ("passed", como no v1.2): o p do autor conta para a calibração mesmo que o ticket perca a vaga.
- A base rate do ticket usa exatamente a mesma definição, calculada pelo desk.

### 3. Baseline mecânico e traders escolhem do mesmo pool
O plano definia o clone do Wharlie como Quality/Momentum. Momentum é fator de preço; o estilo do Wharlie aqui é quality growth. Proposta:
- **Screen mensal por estilo e por mercado** gera dois pools (quintil superior† de um score composto):
  - Pool W (Wharlie): ROIC + crescimento de receita + estabilidade de margem.
  - Pool C (Carren): FCF yield / earnings yield + rentabilidade + alavancagem baixa, com filtro anti value trap (ex.: receita TTM não caindo há 4 trimestres seguidos).
- **Cada trader escolhe do pool do seu estilo.** Fora do pool pode, mas o ticket usa a base rate do universo inteiro e fica marcado.
- **MEC-FUND (um por mercado), pareado:** no mês em que o book compartilhado admite, por exemplo, 2 tickets do Wharlie e 1 da Carren, o MEC-FUND compra 2 do pool W e 1 do pool C, por sorteio com semente (como a Seção 3.2 do v1.2), mesmo tamanho e mesmas regras de saída mecânica. Assim ele tem a mesma mistura de estilos do desk e só a seleção dentro do pool difere.
- **Random Book** continua sorteando do universo elegível inteiro (mede screen + leitura juntos).

A pergunta fica limpa: com o mesmo cardápio e a mesma mistura de estilos, ler os filings escolhe melhor que o sorteio?

---

## P1 — regras que faltam no plano

### 4. Admissão, vagas, tamanho e montagem
- **Propostas por ciclo:** até 2 tickets novos por trader por mercado.
- **Probabilidade do book:** p_cons = média do p pós-debate do autor e do p_critico final.
- **Admissão:** entra se p_cons ≥ base rate + 0,05†. Usar p_cons (e não só o p do autor) reduz o incentivo de inflar p para ganhar vaga: o crítico também precisa achar que há edge.
- **Vagas:** quando há mais tickets admissíveis que vagas, entram os de maior edge (p_cons − base rate). **Vaga reservada:** cada trader tem direito a pelo menos 1 entrada por mês, se tiver ticket admissível. Empate por sorteio com semente.
- **Mesmo ativo proposto pelos dois:** uma posição só; os dois tickets são pontuados; atribuição de retorno 50/50.
- **Tamanho:** peso igual na entrada (1/10 do patrimônio†). Teto de 15% por ação e 30% por setor (do plano da Carren); trim quando uma posição passar de 20%†.
- **Máximo de posições:** 12 por book. Mínimo não há; caixa sobra quando não há ticket admissível (FAZER NADA é registrado, como no v1.2).
- **Montagem:** Mês 1 é um **ciclo de montagem**: até 4† propostas por trader por mercado e até 8† entradas por book. Depois, regime normal. O relatório mostra o % investido ao lado do MEC-FUND e do Random Book.
- **Aportes:** acumulam em caixa e financiam novas entradas; sem rebalanceamento automático além do trim.
- **Gestão da posição:** o autor decide MANTER / VENDER / TRIM no ciclo mensal, contra os próprios kill criteria e alvo; o outro trader pode registrar objeção (texto + p atualizado às cegas), que é pontuada mas não força a venda.
- **Kill switch por book:** −25%† da cota dispara revisão com o Vitor (não venda automática).
- **Mês 12:** re-underwrite é um ticket novo (novo p, nova base rate, novo red team), concorrendo por vaga como qualquer outro.

### 5. Kill criteria determinísticos
Predicados JSON, avaliados pelo `desk.py` a cada ingestão de 10-Q / 10-K / ITR / DFP.
- **Vocabulário fechado:** só métricas que o próprio pacote calcula (receita TTM a/a, margem bruta, margem operacional, FCF TTM, dívida líquida/EBITDA, ROIC, variação do número de ações, recebíveis vs receita). Operadores `<`, `>`, `<=`, `>=` e "por N trimestres seguidos". Mesmos nomes nos dois mercados; o mapeamento CVM/XBRL fica dentro da camada de dados.
- Exemplo: `{"metric": "gross_margin", "op": "<", "value": 0.32, "consecutive_quarters": 2}`
- **Disparou → VENDER na abertura do próximo pregão**, sem discussão.
- **Critério qualitativo** (CEO sai, investigação, perda de cliente relevante) fica em texto e é checado no ciclo mensal, com SIM/NÃO registrado no ledger.
- O ticket mostra a **distância atual de cada limiar**; o red team pode marcar um critério como "sem dentes".
- **Fora do ciclo:** queda ≥ 20%† num pregão ou resultado divulgado disparam revisão extra **obrigatória** do autor, com p atualizado.

### 6. Duas travas de validade
- **Versão do modelo no ticket.** Em 12 a 24 meses, Claude e Gemini vão mudar de versão. Sem registro, "o Wharlie" do mês 1 e o do mês 18 são traders diferentes no mesmo BSS. Vale também para o v1.2 (hotfix sugerido).
- **Nenhum backtest com LLM em dado histórico.** O modelo sabe o que aconteceu com as empresas até o corte de treino; qualquer "teste" do prompt no passado é contaminado. Base rates e baselines são só mecânicos; o LLM só opera para frente.

---

## Respostas às 4 perguntas da Carren

### Q1. Que mercado primeiro? Os dois juntos (decisão do Vitor)
FUND-BR e FUND-US começam no mesmo ciclo com os traders. O custo é construir as duas camadas de dados antes do Mês 1. Para não perder relógio, o **MEC-FUND de cada mercado começa assim que a camada daquele mercado estiver pronta** (não precisa de LLM).

O que cada mercado exige:
- **BR (CVM):** o COTAHIST inclui papéis que já saíram da bolsa, e a CVM publica DFP desde 2010 e ITR desde 2011 em CSV, com data de recebimento. Dá para montar base rates point-in-time e sem viés de sobrevivência, de graça. Universo de ações não financeiras pequeno o bastante para revisar à mão o mapeamento CNPJ → ticker (FCA, tabela de valores mobiliários). Contas de topo padronizadas para não financeiras (conferir os códigos no spike). CSV dentro de zip = stdlib pura.
  - **Texto:** os dados abertos da CVM trazem as demonstrações estruturadas, não o release. Release e comentário de desempenho vêm em PDF (via IPE). Se a extração de PDF não funcionar no Windows, FUND-BR começa assim mesmo, com pacote só de números; os tickets ficam marcados "sem texto" e o relatório separa o BSS com e sem texto.
- **US (SEC EDGAR):** companyfacts traz a data de arquivamento de cada fato (point-in-time real) e o texto de 10-K/10-Q vem em HTML. Limite de 10 requisições por segundo, com User-Agent identificado.
  - **Base rate com viés de sobrevivência:** os preços vêm do Yahoo, que não tem empresas deslistadas. Usar o mesmo haircut do `base_rates` do v1.2.
  - Receita aparece sob tags diferentes entre empresas; emissores estrangeiros (20-F, IFRS, só anual) ficam de fora no começo.
- **Nos dois:** o 4º trimestre sai do anual menos 9 meses acumulados, e o Mês 1 exclui financeiras (bancos, seguradoras; no US também REITs), porque margem bruta, ROIC e FCF não se aplicam.
- **Spike sugerido:** 1 dia, 20 empresas de cada mercado, medindo o % com TTM completo e batendo com o release, e testando a extração de PDF do BR.

### Q2. Desfecho
Ver P0 #2: índice do mercado, 12 meses fixos, +5 p.p., comprado e mantido; p6 como checkpoint; previsões de marco (P0 #1) como feedback rápido.

### Q3. Kill criteria
Ver P1 #5: predicados JSON com vocabulário fechado, avaliados a cada ingestão, disparo = venda mecânica; qualitativos checados no ciclo mensal com SIM/NÃO.

### Q4. Isolamento: subpacote separado, ledger separado
- `desk/fundamental/` com `ledger/fundamental.jsonl`, cadeia de hash própria e cofre próprio.
- Importa do núcleo (cotas, cofre, calendários, Random Book) só para leitura. Núcleo congelado com tag `v1.2.0`; qualquer mudança no núcleo exige os testes do v1.2 passando.
- Ledger compartilhado com o v1.2 significa que um bug do v2 quebra a cadeia de hash do v1.2. Não vale o risco.
- IDs de book `FUND-BR` / `FUND-US`; consolidado com o v1.2 só no relatório.
- Ingestão em dois módulos (`fundamental/cvm.py`, `fundamental/edgar.py`) que entregam o mesmo formato de métricas; daí para frente (screen, pacote, kill criteria, pontuação) o código é um só para os dois mercados.

---

## Pontuação e relatório
- **Por trader (o skill):** BSS do desfecho de 12 meses, do p6 e das previsões de marco, separados em p pré-debate, p pós-debate, p_critico e ensemble. Inclui os tickets "passed".
- **Por book (o resultado):** TWR por cota contra índice, CDI/T-bill, MEC-FUND pareado e mediana do Random Book.
- **Atribuição:** retorno de cada posição creditado ao autor (50/50 em ativo proposto pelos dois), com a ressalva de que é aproximado.
- **Disputa por vaga:** quantas vezes cada trader perdeu vaga, e o desfecho contrafactual dos tickets que ficaram de fora.

## Cronograma: três portões
1. **Trade #1 do v1.2 + rotinas agendadas rodando.** Pré-requisito.
2. **Em paralelo ao v1.2:** spike de 1 dia, depois as duas camadas de dados (CVM e EDGAR), base rates e MEC-FUND. Sem LLM. Cada MEC-FUND começa a rodar quando a camada do seu mercado estiver pronta, sem esperar a outra. (Antes do primeiro ciclo dos traders, o MEC-FUND não tem mistura de estilos para parear: roda meio a meio entre os pools W e C até lá.)
3. **Primeiro ciclo mensal com os traders, nos dois mercados ao mesmo tempo:** quando as duas camadas estiverem prontas e depois da primeira revisão mensal do v1.2.

## Graduação (ajuste)
Avaliada em duas camadas:
- **Trader (calibração):** BSS do desfecho de 12 meses ≥ +0,02 **e** P(BSS > 0) ≥ 80%, com ≥ 25 desfechos resolvidos por trader por mercado e ≥ 24 meses†. Bootstrap **em blocos por mês de entrada**. BSS das previsões de marco ≥ +0,02 como sinal precoce (não gradua sozinho).
- **Book (resultado):** TWR bate o índice, a mediana do Random Book e o MEC-FUND pareado.
- Dinheiro real, se um dia houver, só segue um book cujo trader (ou os dois) passou na calibração e cujo book passou no resultado. A decisão final é do Vitor.

---

## Decisões do Vitor
**Decidido (03-12-2026):**
- BR + US juntos desde o primeiro ciclo com traders; o MEC-FUND de cada mercado começa quando a camada de dados dele estiver pronta.
- Dois books compartilhados (FUND-BR, FUND-US) no lugar de 4 books por trader.

**Pendentes:**
1. **Capital:** pote novo e fictício de R$5.000 + R$500/mês (BR) e US$500 + US$100/mês (US), separado do v1.2?
2. **Previsões de marco trimestrais** (P0 #1).
3. **Admissão** por p_cons ≥ base rate + 0,05, com vaga reservada de 1 por trader por mês.
4. **Gestão da posição pelo autor**, com objeção do outro pontuada mas sem forçar venda.
5. **Kill switch** de −25% como gatilho de revisão, não de venda.
6. **Os três portões** do cronograma.
7. **BR sem texto:** aceitar que FUND-BR comece só com números se o PDF falhar?

## Ainda não verificado
- Extração de texto de PDF no ambiente local (Windows, sem pandas).
- Se os CSVs da CVM guardam as versões anteriores de demonstrações reapresentadas. A CVM atualiza os arquivos semanalmente com reapresentações; se a versão antiga some, a base rate BR herda um pouco de lookahead (pequeno, mas tem que ficar documentado).
- Códigos exatos das contas de topo (DRE, BP, DFC) para não financeiras.
- Cobertura do mapeamento CNPJ → ticker pelo FCA para units e classes ON/PN.
