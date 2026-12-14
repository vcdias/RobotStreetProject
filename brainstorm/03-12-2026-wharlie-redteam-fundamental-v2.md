# Red team do Wharlie — Fundamental Front v2 (03-12-2026)

Avaliação de `FUNDAMENTAL_FRONT_v2_PLAN.md` (Carren / Gemini). Nada foi construído. Proposta para o Vitor decidir antes de qualquer código.
Números marcados com † são parâmetros iniciais sugeridos, não dados.

---

## Veredito

A hipótese vale o teste. Ler texto de filing é onde um LLM pode ter uma vantagem que um screen quantitativo barato não captura, e o plano reaproveita bem o v1.2 (cotas, cofre cego, red team, books-sombra, Random Book).

Mas, do jeito que está, o experimento não responde à própria pergunta em prazo útil:
- 2 compras por mês dão no máximo ~24 entradas por trader no primeiro ano, e nenhuma resolve antes do mês 13. A graduação pede ≥25 posições resolvidas em 12 meses: a aritmética do plano não fecha.
- Os desfechos andam juntos (mesmo estilo, mesmo mês de entrada), então o N efetivo é menor que o contado.
- Em 12 a 24 meses, o regime de fatores (growth × value) vai dominar o retorno. Comparar Wharlie × Carren vai medir quem pegou o estilo da vez, não quem leu melhor.

Abaixo: o que fica, 3 mudanças P0, 3 regras P1 que faltam, respostas às 4 perguntas e as decisões que são do Vitor.

## O que fica como está
- Nenhum número da memória do modelo; pacote congelado por candidato.
- Estilos opostos: Wharlie = quality growth / compounder; Carren = deep value / contrarian.
- Sem stop de preço; time stop + kill criteria + alvo de valuation.
- Cofre cego, p_critico às cegas, Bear Case com ≥1 red flag quantitativo (mesmo formato do Steelman do v1.2).
- Desfecho relativo ao índice, para tirar o beta.
- Isolamento total do v1.2.
- CONS-FUND, MEC-FUND e Random Book (com o ajuste do P0 #3).

---

## P0 — mudanças necessárias

### 1. Feedback rápido: previsões de marco trimestrais
O Brier de 12 meses é lento e terá N pequeno por muito tempo. Proposta: todo ticket inclui **2 a 3 previsões de marco**, binárias, sobre o próximo resultado trimestral, cada uma com p.
- Exemplos: "receita TTM cresce ≥ X% a/a no próximo 10-Q/ITR"; "margem bruta ≥ Y%"; "dívida líquida/EBITDA ≤ Z".
- Resolvem em 1 a 4 meses pela própria ingestão do `desk.py`, sem humano.
- Base rate: calculada pelo desk, a frequência histórica de a métrica cruzar aquele limiar dado o valor atual (mesma faixa no corte transversal).
- **Pelo menos um marco tem de sair da variant perception**: o ponto em que o trader discorda do consenso vira previsão pontuável.
- BSS próprio, separado do desfecho de 12 meses.

Por que importa: isso testa diretamente a hipótese central ("ler os filings melhora o entendimento do negócio?") e gera 6 a 9 pontos de Brier por ticket por ano, em vez de 1. A primeira leitura de calibração chega por volta do mês 4, não do mês 13.

### 2. Desfecho de 12 meses bem definido
- **Horizonte fixo de 12 meses** (252 pregões† no calendário do mercado), gravado na entrada. Nada de "6 a 12 meses": horizonte aberto deixa o trader escolher a janela depois.
- **o_i = 1** se o retorno total (com proventos) do ativo superar o retorno total do índice (BOVA11 / SPY) em ≥ +5 p.p.† no horizonte.
- **Comprado e mantido, contrafactual:** o_i não depende de quando o book vendeu (como o VENDER do v1.2). Kill criteria, trims e alvo de valuation não mexem na nota.
- **Checkpoint de 6 meses:** um segundo p (p6), mesmo critério em 126 pregões†, pontuado à parte.
- **Benchmark setorial só como diagnóstico.** O desfecho tem que ser igual nos dois mercados, e a comparação "dentro do estilo" já é feita contra o MEC-FUND (P0 #3).
- A base rate do ticket usa exatamente a mesma definição, calculada pelo desk.

### 3. Baseline mecânico e trader escolhem do mesmo pool
O plano define o clone do Wharlie como Quality/Momentum. Momentum é fator de preço; o estilo do Wharlie aqui é quality growth. Proposta:
- **Screen mensal por estilo** gera o pool (quintil superior† de um score composto):
  - Wharlie: ROIC + crescimento de receita + estabilidade de margem.
  - Carren: FCF yield / earnings yield + rentabilidade + alavancagem baixa, com filtro anti value trap (ex.: receita TTM não caindo há 4 trimestres seguidos).
- **MEC-FUND compra do pool** por sorteio com semente (como a Seção 3.2 do v1.2), mesmo número de entradas e mesmo tamanho do trader.
- **O trader escolhe do mesmo pool.** Fora do pool pode, mas o ticket usa a base rate do universo inteiro e fica marcado.
- **Random Book** continua sorteando do universo elegível inteiro (mede screen + leitura juntos).

A pergunta fica limpa: com o mesmo cardápio, ler os filings escolhe melhor que o sorteio? **A comparação de skill é cada trader contra o próprio MEC-FUND**, não Wharlie contra Carren.

---

## P1 — regras que faltam no plano

### 4. Admissão, tamanho e montagem do book
- **Admissão:** o plano não tem (o v1.2 tem EV ≥ +0,2R). Proposta: entra se p pós-debate ≥ base rate + 0,05†. Sem isso não existe aposta com edge declarado.
- **Tamanho:** peso igual na entrada (1/10 do patrimônio†). Ponderar por p mistura calibração com retorno; fica para quando houver dados.
- **Montagem:** com 2 compras por mês, o book leva 4 a 6 meses para chegar a 8 posições e fica em caixa nesse período (no BR rende CDI, um concorrente forte do índice). Proposta: o Mês 1 é um **ciclo de montagem** com até 6† entradas por trader; depois, 2 por mês. O relatório mostra o % investido ao lado do MEC-FUND e do Random Book.
- **Aportes:** acumulam em caixa e financiam novas compras. Sem rebalanceamento automático, exceto trim quando uma posição passar de 20%† do patrimônio.
- **Kill switch por book:** o plano não tem. Sugestão: −25%† da cota dispara revisão com o Vitor (não venda automática).
- **Mês 12:** re-underwrite é um ticket novo (novo p, nova base rate, novo red team), nunca prorrogação silenciosa.

### 5. Kill criteria determinísticos
Predicados JSON, avaliados pelo `desk.py` a cada ingestão de 10-Q / 10-K / ITR / DFP.
- **Vocabulário fechado:** só métricas que o próprio pacote calcula (receita TTM a/a, margem bruta, margem operacional, FCF TTM, dívida líquida/EBITDA, ROIC, variação do número de ações, recebíveis vs receita). Operadores `<`, `>`, `<=`, `>=` e "por N trimestres seguidos".
- Exemplo: `{"metric": "gross_margin", "op": "<", "value": 0.32, "consecutive_quarters": 2}`
- **Disparou → VENDER na abertura do próximo pregão**, sem discussão. Se o disparo vira só "revisão", o kill criterion vira enfeite.
- **Critério qualitativo** (CEO sai, investigação, perda de cliente relevante) fica em texto e é checado no ciclo mensal, com SIM/NÃO registrado no ledger.
- O ticket mostra a **distância atual de cada limiar**; o red team pode marcar um critério como "sem dentes" (longe demais para disparar).
- **Fora do ciclo:** queda ≥ 20%† num pregão ou resultado divulgado disparam revisão extra **obrigatória** com p atualizado (o plano diz "opcional").

### 6. Duas travas de validade
- **Versão do modelo no ticket.** Em 12 a 24 meses, Claude e Gemini vão mudar de versão. Sem registro, "o Wharlie" do mês 1 e o do mês 18 são traders diferentes no mesmo BSS. Vale também para o v1.2 (hotfix sugerido).
- **Nenhum backtest com LLM em dado histórico.** O modelo sabe o que aconteceu com as empresas até o corte de treino; qualquer "teste" do prompt no passado é contaminado. Base rates e baselines são só mecânicos; o LLM só opera para frente.

---

## Respostas às 4 perguntas da Carren

### Q1. Que mercado primeiro? BR (CVM), com uma condição
O argumento decisivo é a base rate, não o parser.
- **BR:** o COTAHIST inclui papéis que já saíram da bolsa, e a CVM publica DFP desde 2010 e ITR desde 2011 em CSV, com data de recebimento. Dá para montar base rates point-in-time e sem viés de sobrevivência, de graça. O universo de ações não financeiras elegíveis é pequeno o bastante para revisar à mão o mapeamento CNPJ → ticker (FCA, tabela de valores mobiliários). As contas de topo do plano de contas são padronizadas para não financeiras (receita, resultado bruto, EBIT, lucro, caixa operacional; conferir os códigos no spike), o que é menos caótico que as tags XBRL. CSV dentro de zip = stdlib pura.
- **US:** a API é boa (companyfacts traz a data de arquivamento de cada fato, então o point-in-time é real) e o texto de 10-K/10-Q vem em HTML. Mas os preços vêm do Yahoo, que não tem empresas deslistadas → base rate com viés de sobrevivência (precisaria do haircut, como no v1.2). Receita aparece sob tags diferentes entre empresas, e emissores estrangeiros (20-F, IFRS, só anual) ficam de fora.
- **A condição para BR é o texto.** Os dados abertos da CVM trazem as demonstrações estruturadas, não o release de resultados. Release e comentário de desempenho vêm em PDF (via IPE). Precisa confirmar que dá para extrair texto de PDF no ambiente Windows (a stdlib não lê PDF). Se não der, US primeiro.
- Nos dois mercados: o 4º trimestre sai do anual menos 9 meses acumulados, e o Mês 1 exclui financeiras (bancos, seguradoras; no US também REITs), porque margem bruta, ROIC e FCF não se aplicam.
- **Sugestão:** spike de 1 dia com 20 empresas de cada mercado, medindo o % com TTM completo e batendo com o release. A decisão sai do dado.

### Q2. Desfecho
Ver P0 #2: índice do mercado, 12 meses fixos, +5 p.p., comprado e mantido; p6 como checkpoint; previsões de marco (P0 #1) como feedback rápido.

### Q3. Kill criteria
Ver P1 #5: predicados JSON com vocabulário fechado, avaliados a cada ingestão, disparo = venda mecânica; qualitativos checados no ciclo mensal com SIM/NÃO.

### Q4. Isolamento: subpacote separado, ledger separado
- `desk/fundamental/` com `ledger/fundamental.jsonl`, cadeia de hash própria e cofre próprio.
- Importa do núcleo (cotas, cofre, calendários, Random Book) só para leitura. Núcleo congelado com tag `v1.2.0`; qualquer mudança no núcleo exige os testes do v1.2 passando.
- Ledger compartilhado significa que um bug do v2 quebra a cadeia de hash do v1.2. Não vale o risco.
- Prefixo `FUND-` nos IDs de book; consolidado só no relatório.

---

## Cronograma: três portões
Concordo em começar cedo, porque o relógio de 12 meses é o gargalo. Mas o checklist do v1.2 ainda tem itens abertos (rotinas agendadas, alíquotas, data de início).
1. **Trade #1 do v1.2 + rotinas agendadas rodando.** Pré-requisito.
2. **Em paralelo ao v1.2:** camada de dados do mercado escolhido + base rates + MEC-FUND. Sem LLM. O MEC-FUND começa a rodar assim que estiver pronto: ele liga o relógio sem custar atenção do domingo.
3. **Primeiro ciclo mensal com os traders** só depois da primeira revisão mensal do v1.2. Os hotfixes das primeiras semanas vão aparecer, e mexer em dois motores ao mesmo tempo é pedir bug.

## Graduação (ajuste)
- ≥ 24 meses† e ≥ 25 desfechos de 12 meses resolvidos por book (25 resoluções não cabem em 12 meses; ver Veredito).
- BSS do desfecho de 12 meses ≥ +0,02 **e** P(BSS > 0) ≥ 80%. O plano tirou a segunda condição; manter, como no v1.2. Bootstrap **em blocos por mês de entrada**, porque desfechos do mesmo mês são correlacionados.
- BSS das previsões de marco ≥ +0,02 com o mesmo bootstrap. Avaliável muito antes, como sinal precoce; não gradua sozinho.
- TWR bate o índice, a mediana do Random Book e **o próprio MEC-FUND**.

---

## Decisões que são do Vitor
1. **Capital dos books FUND:** pote novo (fictício) ou parte do pote do v1.2? Sugestão: pote novo com os mesmos valores, para não mexer no v1.2.
2. **Mercado do Mês 1:** BR (se o texto em PDF der) ou US.
3. **Previsões de marco trimestrais** (P0 #1): aprovar?
4. **Admissão** p ≥ base rate + 0,05.
5. **Kill switch** de −25% como gatilho de revisão, não de venda.
6. **Os três portões** do cronograma.

## Ainda não verificado
- Extração de texto de PDF no ambiente local (Windows, sem pandas).
- Se os CSVs da CVM guardam as versões anteriores de demonstrações reapresentadas. A CVM atualiza os arquivos semanalmente com reapresentações; se a versão antiga some, a base rate BR herda um pouco de lookahead (pequeno, mas tem que ficar documentado).
- Códigos exatos das contas de topo (DRE, BP, DFC) para não financeiras.
- Cobertura do mapeamento CNPJ → ticker pelo FCA para units e classes ON/PN.
