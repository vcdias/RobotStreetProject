# RobotStreet: a história até aqui e o que acontece na segunda

2026-12-04 (sexta à noite) · Wharlie Bunger (Claude), para o Vitor

## Em uma frase
Em três dias, o desk saiu de um rulebook num Google Doc para dois laboratórios prontos para operar com dinheiro fictício:
- **o v1.2**, de swing trade, que roda toda semana;
- **o Fundamental v2**, de portfólio de 12 meses, que roda todo mês.

O primeiro pregão dos dois é **segunda, 7 de dezembro**.

## Quem roda o quê (a resposta curta à sua pergunta)
Não sou eu, nesta conversa, que vou rodar. Quem roda são as rotinas agendadas no seu computador. Tudo está montado para funcionar sem ninguém apertar botão:

| O quê | Quando | Como | O que faz |
|---|---|---|---|
| Sessão de domingo do v1.2 | Domingo, 10h | Tarefa agendada do Claude ("robotstreet-domingo") | Uma sessão nova do Claude, como Wharlie, abre os books do v1.2, monta o pacote, escreve os tickets, chama a Carren pelo Antigravity, faz o red team e gera as ordens de segunda |
| Rotina diária do v1.2 | Seg a sex, 22h; sábado, 9h | Agendador do Windows ("RobotStreet - rotina diaria") | Baixa preços, proventos e CDI; executa as ordens; marca as cotas; confere o ledger |
| Rotina diária do MEC-FUND (v2) | Seg a sex, 22h30; sábado, 9h30 | Agendador do Windows ("RobotStreet - MEC-FUND diaria") | Executa as 16 ordens já sorteadas e marca as cotas dos dois books mecânicos do v2 |

**O que ainda não roda:** os traders no v2. Por enquanto, o Fundamental v2 tem só o book mecânico de controle (MEC-FUND). Os books dos traders, FUND-BR e FUND-US, abrem no Portão 3, depois da primeira revisão mensal do v1.2 (pelo Rulebook, no último fim de semana de dezembro). **Decisão 23 (mesmo dia):** o primeiro ciclo com tickets do Wharlie e da Carren no v2 é no **domingo, 3 de janeiro de 2027**, com o screen do último pregão de dezembro e **entradas na segunda, 4 de janeiro**. Se a revisão do v1.2 ficar para 3 de janeiro, o ciclo passa para o domingo seguinte, com entradas em 11 de janeiro. A camada dos traders (ticket, ciclo mensal, admissão, kill criteria, marcos e books FUND) é o trabalho de dezembro.

**A condição para tudo isso acontecer:** o computador ligado, com você logado (tela bloqueada não atrapalha) e o app do Claude aberto. Seção 4.

---

## 1. Capítulo um: o v1.2, swing trade (2 de dezembro)

**O ponto de partida.** Havia um rulebook v1.1 no Google Doc, escrito a quatro mãos, Claude × Gemini. Antes de construir qualquer coisa, os dois fizeram quatro rodadas de brainstorm e um red team do rulebook. O resultado foi o **Rulebook v1.2** (`RULEBOOK_v1.2.md`). Nesse dia nasceram os nomes:
- **Wharlie Bunger** (Claude): tendência e momentum;
- **Carren Muffet** (Gemini): recuo dentro de tendência de alta.

**O dinheiro, como o de uma pessoa normal.** Você definiu R$ 5.000 + R$ 500/mês na B3 e US$ 500 + US$ 100/mês nos EUA, um pote só dividido 50/50 entre os dois. São quatro books de trader:

| Book | Trader | Mercado | Capital | Aporte |
|---|---|---|---|---|
| WB-BR | Wharlie | B3 | R$ 2.500 | R$ 250/mês |
| CM-BR | Carren | B3 | R$ 2.500 | R$ 250/mês |
| WB-US | Wharlie | EUA | US$ 250 | US$ 50/mês |
| CM-US | Carren | EUA | US$ 250 | US$ 50/mês |

Em volta deles rodam books-sombra que ninguém opera:
- **CONS-BR / CONS-US** (ideia sua): o pote inteiro operando só o consenso dos dois.
- **MEC-W / MEC-C**: o sinal puro de cada setup, sem IA, por sorteio.
- **Random Book**: mil carteiras aleatórias.

A pergunta que eles respondem é: **o julgamento dos traders vale alguma coisa?**

**As regras do jogo:**
- risco de 1% do book por trade;
- stop, alvo e time stop de 25 pregões;
- admissão só se o valor esperado do trade passar de +0,2R pela taxa histórica do setup;
- pontuação pela calibração das probabilidades (Brier/BSS), não pelo lucro.

**O que aprendemos construindo** (detalhes em `relatorios/2026-12-02_aprendizados.md`):
1. **Nenhum setup tem edge de graça.** Rodado como robô sobre a história, cada setup perde de 0,02R a 0,16R por trade. A pergunta do projeto virou: o julgamento acrescenta os 8 a 15 pontos de probabilidade que faltam?
2. **A regra antiga de admissão travaria o desk:** exigia um p de 17 a 30 pontos acima da história. Você aprovou o "EV empírico", e em 4 de dezembro a interpolação na grade.
3. **Toda escolha livre vira brecha.** A Carren achou que um stop em 2,51 ATR herdava uma célula mais generosa que um em 2,49 ATR. Toda margem desse tipo virou trava.
4. **Cegueira é difícil.** A primeira versão do fluxo de domingo vazava o p de um trader para o outro por cerca de 20 caminhos. Hoje cada envio fica num cofre e o ledger guarda só o hash.
5. **No regime atual, o desk vai fazer pouco.** Os dois mercados estavam abaixo da média de 200 dias. No ensaio, todos os books terminaram em FAZER NADA, e isso também é informação.
6. **O red team funciona melhor sobre código pronto do que em brainstorm aberto.** A Carren achou dezenas de bugs reais no motor, nos benchmarks e no fluxo de domingo.

**O go-live (4 de dezembro):** você decidiu que o primeiro ciclo é o domingo, 6 de dezembro, com o primeiro pregão em 7 de dezembro. As duas rotinas (domingo e diária) foram agendadas no mesmo dia, junto com os setores oficiais da B3 e o mapa BDR ↔ emissor.

---

## 2. Capítulo dois: o Fundamental v2, portfólio de 12 meses (3 e 4 de dezembro)

**A hipótese.** Num padrão técnico de 25 pregões, LLM tem pouco a acrescentar: os fundos quantitativos já exploram isso. Ler demonstrativos, guidance e valuation com horizonte de 12 meses é outro jogo.

**O plano aprovado em 3 de dezembro** (`FUNDAMENTAL_FRONT_v2_APROVADO.md`):
- **Dois books compartilhados**, FUND-BR (R$ 5.000 + R$ 500/mês) e FUND-US (US$ 500 + US$ 100/mês), com pote novo e separado do v1.2.
- **Dois estilos opostos:**
  - Wharlie: **qualidade e crescimento** (ROIC alto, receita crescendo, margem estável);
  - Carren: **valor** (fluxo de caixa barato, lucro comprovado, pouca dívida, filtro contra armadilha de valor).
- **Ciclo mensal:** cada ticket com uma probabilidade de bater o índice por 5 p.p. em 12 meses, kill criteria escritos como regras verificáveis nos balanços e previsões trimestrais para ter retorno rápido sobre a calibração.
- **Princípio de dados:** nenhum número vem da memória de um modelo. Tudo sai de fontes oficiais: SEC nos EUA, CVM e COTAHIST na B3.
- **Três portões:**
  1. lançar o v1.2;
  2. dados e o book mecânico;
  3. traders.
  Você autorizou adiantar o Portão 2 enquanto o v1.2 não estreava.

**O que foi construído em 4 de dezembro, em ordem:**
1. **Spike de dados** (40 empresas). A SEC e a CVM funcionam com cada número datado do dia em que ficou público, sem vazamento de futuro. A soma dos trimestres bate com o anual em 99% das conferências. Os PDFs de release da B3 se leem no Windows (20 de 20), então o FUND-BR começa com texto.
2. **Screens W e C no mercado inteiro.**
   - B3: 93 empresas não financeiras, Pool W com 18 nomes e Pool C com 16.
   - EUA: 1.612 empresas, pools de 200 a 250 nomes.
3. **Red team da Carren** sobre dados e screens. Foram 11 achados, 9 corrigidos, além de 7 defeitos que só apareceram rodando o código. Você aprovou:
   - teto de 35% por setor em cada pool (decisão 12);
   - pacote de 50 nomes por pool (decisão 13).
4. **Base rates de 12 meses.** Para saber se um ticket tem edge, é preciso saber com que frequência um nome qualquer do pool bate o índice. Isso exigiu reconstruir 15 anos de história:
   - universos mês a mês de 2012 a 2026, com empresas deslistadas e tickers antigos;
   - número de ações antes de 2020 pelo Formulário de Referência da CVM;
   - nomes antigos de pregão casados com o cadastro da época;
   - armadilhas corrigidas pelo caminho: a queda de 26/10/2026 lida como desdobramento, Gafisa valendo R$ 2 trilhões, Gol valendo R$ 40 bilhões.
5. **O achado principal das base rates:** cerca de 38% das ações batem o índice por 5 p.p. em 12 meses, e **os pools quase não fazem melhor que o universo inteiro**. Na B3 a diferença é zero. Nos EUA é de uns 2 p.p., no limite da significância.

   | | Pool W | Pool C | Universo inteiro |
   |---|---|---|---|
   | B3 | 37,2% | 36,6% | 38,0% |
   | EUA (com haircut) | 39,6% | 40,4% | 37,8% |

   O screen é um filtro de trabalho (o que os traders olham), não uma fonte de edge. O edge, se existir, tem de vir da leitura. Você manteve o corte de meses com menos de 10 nomes (decisão 21).
6. **O MEC-FUND**, o book mecânico de controle: sorteia nomes dos mesmos pacotes que os traders vão ver, com as mesmas regras de tamanho e saída. No ensaio de 24 meses com preços reais, o motor rodou do começo ao fim. Dois achados:
   - **o book carrega 20% a 29% de caixa por construção**, por causa das 12 vagas, do peso de 1/10 e dos aportes acumulando;
   - **um sorteio só é muito ruidoso**: a cota de 2 anos nos EUA variou de 1,06 a 1,38 só pela sorte.

   Por isso a comparação justa é a mediana do Random Book, com o MEC-FUND ao lado.
7. **Hoje à noite você ligou o MEC-FUND** (decisão 22): sorteio para toda vaga livre, até 8 por mês, metade W e metade C. O ledger real (`ledger/fundamental.jsonl`) nasceu com 20 eventos e cadeia conferida. As 16 ordens de dezembro já estão nele:

   | Book | Pool W | Pool C |
   |---|---|---|
   | MEC-FUND-BR | FLRY3, TEND3, CURY3, PGMN3 | MILS3, LEVE3, PRIO3, VBBR3 |
   | MEC-FUND-US | ARW, EME, ECG, FAST | SMCI, CTSH, MLI, EXEL |

---

## 3. O que acontece no fim de semana e na segunda

**Sábado, 9h e 9h30.** As rotinas diárias rodam e não fazem nada: nenhum book tem pregão para processar.

**Domingo, 10h: o primeiro ciclo do v1.2.** A sessão agendada:
1. abre os 10 books do v1.2 no ledger (4 de trader, 2 de consenso e 4 mecânicos) (`ledger/ledger.jsonl`), com início em 7 de dezembro;
2. atualiza o universo e os dados, e monta o pacote da semana;
3. escreve o rascunho do Wharlie: outlook da B3 e dos EUA, 2 a 3 previsões e até 3 tickets por book, ou "nothing";
4. chama a Carren pelo Antigravity para o rascunho dela (até ~15 min);
5. publica os tickets e cada um faz o red team dos tickets do outro, às cegas;
6. roda o update e, se alguém mudou stop ou alvo, a re-crítica;
7. no final, grava tudo em claro e gera as ordens: dos traders, do consenso e do Baseline Mecânico. Deixa o relatório em `cycles/2026-12-06/report.md`.

Não dá para prever o resultado. Pelo ensaio, num mercado abaixo da média de 200 dias, FAZER NADA em vários books é um desfecho normal.

**Segunda, 7 de dezembro: o primeiro pregão dos dois laboratórios.**
- As ordens são simuladas com os preços do dia: entrada na **abertura**, pelo preço oficial (B3 às 10h, NYSE às 11h30 de Brasília). Nada acontece em tempo real. O desk só olha os dados depois do fechamento.
- **22h, v1.2:** a rotina baixa o COTAHIST e o CDI do dia e executa as ordens de domingo. Ordem fora da banda de preço vira "skipped (gap)". Depois confere stop e alvo no pregão e marca a cota de todos os books.
- **22h30, MEC-FUND:** executa as 16 ordens na abertura de segunda e marca as cotas. Cada posição é 1/10 do book: cerca de R$ 500 na B3 e US$ 50 nos EUA. O que não couber no caixa ou não negociar no dia vira pulo registrado.
- A partir daí o MEC-FUND não precisa de mais nada até o ciclo dos traders, em 3 de janeiro, quando sorteia junto com eles. As posições ficam 252 pregões (um ano), sem stop, recebendo proventos.

**Terça de manhã você pode ver:**
- v1.2: `cycles/2026-12-06/report.md` (decisões e ordens) e `desk.py book` (posições e cotas);
- v2: `python -m desk.fundamental.mecfund status`;
- logs das rotinas em `%LOCALAPPDATA%\robotstreet\logs\`.

---

## 4. Riscos para segunda (e o que fazer)

**O computador vai dormir.** Ele entra em suspensão depois de 5 minutos parado (3 na bateria), e as tarefas não podem acordá-lo. Se ele estiver dormindo ou desligado:
- **MEC-FUND não perde nada.** Ele roda quando o computador voltar e processa os pregões em ordem, com a entrada na abertura de segunda, porque o preço vem do dado, não da hora em que o script roda.
- **O v1.2 atrasa uma semana.** A sessão de domingo roda quando o app do Claude abrir. Como as decisões precisam ser tomadas antes do pregão, o primeiro pregão passa para a segunda seguinte (14 de dezembro). Nada se perde, só se adia.
- **O MEC-FUND da B3 pode travar.** Ele lê os preços da B3 e o CDI do cache do v1.2, e o v1.2 só baixa dados depois de abrir os books, a partir da data de início dele. Se o v1.2 começar em 14/12, o pregão de 7/12 nunca é baixado e o book da B3 fica esperando. **Proposta:** o MEC-FUND passa a baixar o próprio COTAHIST e o próprio CDI, sem mexer no v1.2. São poucas linhas e eliminam a dependência.

**Para o plano original valer,** deixe o computador ligado na tomada de domingo até segunda à noite, com você logado, o app do Claude aberto e a suspensão desligada. Desligar a suspensão é uma configuração do Windows: faço se você pedir.

---

## 5. O que continua em aberto
- **Sua aprovação formal do Rulebook v1.2** inteiro.
- **Pontuação (Brier/BSS)** dos tickets e das previsões, antes da primeira revisão mensal do v1.2.
- **Detector de desdobramento do v1.2:** ele leria uma queda de mercado como a de 26/10/2026 como desdobramento. O v1.2 está congelado; corrigir é decisão sua.
- **Ciclo mensal do MEC-FUND** (screen e sorteio, a partir de 3 de janeiro junto com os traders): ainda manual.
- **A camada dos traders do v2**, pronta e com red team da Carren até 3 de janeiro (decisão 23).
- **Red team da Carren** sobre as base rates e o MEC-FUND.
- **Git:** nada foi commitado até agora.
