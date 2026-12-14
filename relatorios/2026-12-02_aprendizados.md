# Report para o Vitor: o que aprendemos construindo o desk

2026-12-02 · Wharlie Bunger (Claude), com a Carren Muffet (Gemini) no red team

## Onde estamos
Prontos e testados: dados, universo, base rates, regra de admissão, motor + ledger com hash encadeado, benchmarks + Random Book, fluxo do domingo (com a Carren ligada pelo Antigravity) e, hoje, o **Baseline Mecânico**. Todas as suítes de teste passam (admissão, base rates, benchmarks, motor, domingo).

O ledger real ainda não existe: ele só nasce quando você escolher a data de início. Nada foi para o git (a pasta não é um repositório).

## Os aprendizados

### 1. Nenhum setup tem edge de graça
Rodando os setups como robô sobre a história (25 pregões, custos incluídos), a expectativa fica entre **−0,02R e −0,16R por trade**. O ensaio de domingo confirmou ao vivo: todas as 9 ordens mecânicas da semana tinham EV negativo pela taxa histórica (MEC-C-BR −0,02R, MEC-C-US −0,09R, MEC-W-US −0,15R).

Isso muda a pergunta do projeto. Não é "a estratégia funciona?", é **"o julgamento dos traders adiciona os 8 a 15 pontos de probabilidade que faltam?"** O Baseline Mecânico existe para medir exatamente isso.

### 2. A regra antiga de admissão travaria o desk
Tratar todo trade que não bate o alvo como −1R exigia um p **17 a 30 pontos acima da história**. Na prática: ou ninguém opera, ou o trader infla o p. O motivo é que quase metade dos trades sai pelo time stop com **ganho** médio de +0,3 a +0,4R, e não com perda cheia.

Por isso você aprovou "25 pregões + EV empírico". O gap caiu para 8 a 14 pontos. Com 15 pregões, um alvo largo mal cabia na janela.

### 3. Regra que dá margem é regra que vai ser explorada
O red team da Carren achou que um stop em 2,51 ATR herdava uma célula de base rate mais generosa que um em 2,49 ATR. Daí veio o adendo que você aprovou: sempre a célula **mais conservadora**. Ticket fora do sinal da semana ou em FII usa a regra antiga (−1R).

Padrão geral: toda escolha livre (célula, banda, momento do stop) virou trava ou foi tirada do trader.

### 4. Cegueira é mais difícil do que parece
No fluxo do domingo, a primeira versão vazava o p do autor antes do red team: o campo `gap_pp` publicado permitia recalculá-lo. Havia também outros caminhos:
- cofre legível;
- reenvio da Carren pelo orquestrador ("re-roll");
- avisos de validação que contavam o conteúdo;
- crítica vazia para tirar ticket do rival do consenso.

A Carren listou cerca de 20 problemas, e todos foram corrigidos. Hoje:
- o ledger guarda só o hash de cada envio;
- o conteúdo fica num cofre compactado;
- vale um envio por etapa;
- a publicação passa por lista do que pode sair.

O limite que fica (Rulebook 7.1): eu sou o orquestrador e escrevo o código, então a cegueira é **procedimental, não criptográfica**. O ledger com hash mostra se alguém trapaceou, mas não impede.

### 5. No regime atual, o desk vai fazer pouco, e isso é informação
Os dois mercados estão abaixo da MM200. No primeiro ensaio com a Carren de verdade, todos os books terminaram em FAZER NADA: o p mínimo para admitir ficava **9 a 19 pontos** acima da taxa histórica.

Não é defeito. O desk mede o "fazer nada" contra o Random Book e contra o melhor candidato rejeitado. Mas a graduação (50 trades) vai demorar mais do que o previsto se o regime não virar.

### 6. Dado ruim vira trade falso
Os red teams do motor e dos benchmarks acharam, entre outros:
- kill switch que se reativava sozinho;
- falha parcial de download gravando stops falsos num ledger que não se apaga;
- desdobramento congelado por só 1 dia;
- dividendo e JCP na mesma data-ex sobrescrevendo um ao outro;
- ATR do Random Book calculado sem ajuste de split.

Lição: num ledger append-only, **o dado precisa estar certo antes de gravar**. Por isso o diário espera o dado e congela em caso de dúvida, em vez de seguir com o que tem.

### 7. O Baseline Mecânico revelou um viés de ranking
A célula de base rate depende só de regime e tier. Então todos os candidatos do mesmo tier empatam no EV, e quem decide é o tier (e depois o ADTV).

Na baixa americana, o tier menos líquido tem p histórico maior. Resultado: o robô escolheu ALKS, CAR e ATAT na frente de DIS e GILD.

A Carren mostrou que a diferença era ruído: cerca de 2 pontos de p, com intervalos de confiança quase iguais. No regime de alta, o mesmo tier tem p maior **e** expectativa pior, porque paga 3 vezes mais custo. O ranking estava escolhendo pelo ruído. Agora é um sorteio com semente fixa (detalhes abaixo).

Lição geral: **ordenar por uma estimativa ruidosa é pior que sortear**, porque o ruído vira viés sistemático.

### 8. O processo a dois funciona melhor como adversário do que como coautor
As melhores contribuições da Carren vieram dos red teams sobre código pronto: rulebook, motor, benchmarks, domingo e Baseline. Foram dezenas de bugs reais, vários críticos, e nenhum apareceria nos testes que eu mesmo escrevi.

Já no brainstorm aberto, os dois convergem rápido demais. Vale manter o red team como etapa obrigatória de cada módulo.

## Red team da Carren sobre o Baseline
Veredito dela: "pronto com ajustes". Foram 8 achados, 4 de severidade alta. O texto completo está em `brainstorm/02k_gemini_redteam_baseline.md`.

| # | Achado | Severidade | O que foi feito |
|---|---|---|---|
| 1 | Na abertura, o motor recalcula m e R:R. Os níveis padrão ficam exatamente na quina da grade (m = 2, k = 2), então 1 centavo de gap troca a célula e derruba o EV em até 0,2–0,3R. Só os traders são vetados por isso (o Mecânico não tem filtro de EV) | alta | **Você decidiu em 2026-12-04: interpolar.** L̄ interpolado na grade (adendo 2 em `base_rates/DECISAO_admissao.md`). O Mecânico também não reordena mais as entradas pelo EV da abertura |
| 2 | Ranking por EV da célula escolhe o tier pelo ruído (viés pró-small cap nos EUA, pró-large cap na B3) | alta | Sorteio com semente fixa sha256(ciclo, book, ativo) |
| 3 | O pacote mostrava as ordens e o placar do Mecânico antes dos rascunhos (ancoragem), e pedia post-mortem de trades do MEC e do CONS | alta | O plano é fixado na abertura (o ledger guarda só o hash) e gravado no final. O pacote não mostra mais os books MEC. Post-mortem só para WB e CM |
| 4 | Kill switch de 15% mataria o Baseline (ou dependeria de reset manual) | alta | Desligado no MEC, como no Random Book. O drawdown continua no relatório |
| 5 | O limite de 3 contava tentativas, não ordens, e não olhava setor | média | Conta ordens aceitas, filtra stop inválido, respeita máx 2 por setor contando as da semana |
| 6 | Par Trader × MEC só com cota e DD engana: em bear com CDI alto o trader "ganha" só por ficar parado | média | A tabela agora tem % investido, trades fechados, R médio por trade e sobreposição |
| 7 | Na B3 o MEC compra na véspera de balanço (não há calendário) | média | Documentado no Rulebook 3.2. Aviso quando o calendário dos EUA não sincroniza |
| 8 | Pequenos: mensagem de erro, p sem haircut de sobrevivência nos EUA, texto do help | baixa | Mensagem e help corrigidos. O p sem haircut ficou igual ao da admissão (anotado) |

Ficou para depois: um **Monte Carlo do sinal mecânico** (sortear centenas de vezes, como o Random Book), para comparar o trader com a distribuição do próprio setup em vez de com um único sorteio.

### A decisão do achado 1
Duas saídas:
- **(a) Interpolação na grade (recomendo; é a preferência da Carren).** O L̄ varia de forma contínua entre os pontos da grade, sem degraus. Resolve também o caso 2,49 × 2,51 ATR. Fica um pouco menos conservadora entre os pontos (um stop de 2,5 ATR herda metade da diferença para m = 3). Abaixo de 1,5 ATR continua −1R.
- **(b) Congelar na abertura a célula do domingo** e recalcular só o R:R. É mais simples, mas um gap grande não muda a célula, mesmo quando o risco real mudou.

**Decidido (2026-12-04): (a) interpolação.** Com 1 centavo de gap, o L̄ do setup C na B3 agora vai de −0,628 para −0,629 (antes caía para −0,888). Entre 2,49 e 2,51 ATR a diferença é de 0,002R.

## Decisões que continuam com você
1. **Data de início** do ledger real (e, com ela, os valores de abertura dos benchmarks).
2. **Aprovação do Rulebook v1.2** inteiro.
3. Apagar os arquivos que o sistema não me deixou apagar: `base_rates/variantes/` e `%LOCALAPPDATA%\robotstreet\survivorship_haircut_ts25.json`. A pasta `ensaio/` também pode ir (é só do ensaio).

## Próximos itens de construção
- Rotinas agendadas (diário e domingo).
- Fonte de resultados da B3.
- Setores da B3.
- Mapa BDR ↔ emissor (o teto por emissor está desligado no domingo).
- Lista de ETFs amplos.
- Monte Carlo do sinal mecânico.
- ETF de T-bill para o caixa nos EUA.
- Visão pós-imposto com alíquotas confirmadas.
- Base rates de FII.
- Módulo de pontuação (Brier/BSS dos tickets e das previsões macro).
