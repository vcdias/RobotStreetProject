# Desenho da camada dos traders do Fundamental v2 (2026-12-04)

Wharlie Bunger (Claude), para o Vitor. **Aprovado pelo Vitor em 2026-12-04, as 9 escolhas como recomendado (decisão 24).** Objetivo: o primeiro ciclo mensal com traders no domingo, 3 de janeiro de 2027, com entradas na segunda, 4 de janeiro (decisão 23). As regras de negócio já estão aprovadas (plano, Seções 4 e 5). Este documento traduz essas regras em peças de software e lista **as 9 escolhas que o plano deixou abertas** (seção 9), com recomendação.

## Resumo
- **Seis peças novas:**
  1. pacote mensal com dossiês congelados;
  2. formato do ticket fundamentalista;
  3. ciclo mensal às cegas;
  4. admissão e vagas;
  5. books FUND-BR e FUND-US no mesmo motor do MEC-FUND;
  6. vigilância diária de balanços (kill criteria e previsões de marco), mais a pontuação.
- **Reaproveitamento:**
  - do v1.2, o protocolo de cegueira (cofre, compromisso SHA-256, publicação por lista de campos) e a ponte com a Carren, copiados para `desk/fundamental/`, porque o v1.2 está congelado;
  - do v2, os dados point-in-time, os screens, as base rates, o motor e o ledger do MEC-FUND;
  - o desfecho de cada ticket é calculado pela mesma função das base rates, para a comparação ser exata.
- **Cronograma:** quatro semanas.
  - 7 a 13/12: pacote e ticket.
  - 14 a 20/12: ciclo, admissão e books.
  - 21 a 27/12: vigilância de balanços e ensaio completo com a Carren de verdade.
  - 28/12 a 2/01: red team da Carren, correções e agendamento.
- **O maior risco é o tamanho do pacote americano** (até 92 nomes). Seção 1.

---

## 1. Pacote mensal (`fund.py monthly open`)
Gerado no dia do ciclo, a partir do screen do último pregão do mês. É congelado: o hash entra no ledger.

- **Tabela dos pacotes:** os 50 de cada pool (na B3, o pool todo), com score, componentes e avisos. É o CSV de hoje em forma legível.
- **Dossiê por empresa, um arquivo por ativo:**
  - 5 anos de TTM trimestral (receita, margens, EBIT, lucro, FCF, DL/EBITDA, ROIC, ações em circulação);
  - múltiplos de hoje contra a mediana dos 5 anos (P/L, EV/EBIT, P/FCF, FCF yield);
  - as métricas do vocabulário dos kill criteria, com os avisos de cada uma;
  - trechos do último release: na B3, PDF da CVM (já funciona, 20 de 20); nos EUA, ver a escolha 6;
  - base rate aplicável (p12 e p6, com IC) e a linha de admissão (base rate + 5 p.p.).
- **Tamanho:** a B3 tem uns 26 dossiês; os EUA, até 92. Um trader não lê 92 dossiês com cuidado. Por isso o pacote abre com a tabela, e o trader escolhe o que ler.
- **Nome de fora dos pacotes:** ~~o trader pede o dossiê durante a etapa de rascunho~~. Pela decisão 25, o desk gera na abertura o dossiê de todo nome com status ok no screen, e não há pedido na hora.
- **Posições abertas:** cada uma ganha uma página com o desempenho desde a entrada, o status dos kill criteria e dos marcos e o alvo de valuation.

**Princípio de dados na prática:** os números do ticket que o desk usa (métricas na entrada, base rate, múltiplos) são preenchidos pelo desk, nunca pelo trader. Nos textos, um verificador compara cada número citado com os do dossiê e registra os que não aparecem lá. Isso é aviso, não bloqueio: o red team e o relatório mostram.

## 2. O ticket
```json
{
  "book": "FUND-BR", "symbol": "WEGE3",
  "thesis": "até 4 frases: o que o mercado está precificando errado e por quê",
  "variant_perception": "1 frase: no que você discorda do consenso",
  "p": 0.47, "p6": 0.44,
  "adjust_reason": "parte da base rate do pool (0,372) e diz o que muda",
  "fair_value": {"per_share": 52.0, "method": "EV/EBIT de 14× sobre o EBIT TTM de set/26 (dossiê)"},
  "kill_criteria": [
    {"metric": "gross_margin", "op": "<", "value": 0.30, "consecutive_quarters": 2},
    {"metric": "net_debt_ebitda", "op": ">", "value": 2.5}
  ],
  "kill_qualitative": ["troca de CEO", "perda do contrato X"],
  "milestones": [
    {"text": "receita TTM a/a ≥ 10% no próximo ITR", "metric": "revenue_ttm_yoy", "op": ">=", "value": 0.10,
     "p": 0.65, "variant": true},
    {"text": "margem bruta ≥ 31% no próximo ITR", "metric": "gross_margin", "op": ">=", "value": 0.31, "p": 0.70}
  ],
  "pre_mortem": "se perder, o motivo mais provável é ..."
}
```

**O que o desk confere:**
- até 2 tickets por trader por mercado (até 4 no Mês 1);
- ativo do universo do screen, sem posição aberta no book;
- kill criteria de 1 a 3 predicados, no vocabulário fechado e só sobre métrica disponível na entrada (`predicate_allowed`, já existe);
- 2 ou 3 marcos, com pelo menos 1 marcado `variant`;
- `p` e `p6` entre 0,01 e 0,99.

**O que o desk acrescenta:**
- pool do ticket (W, C, os dois ou fora), base rate, métricas e múltiplos na entrada;
- a versão exata do modelo (plano, Seção 1);
- o hash do dossiê.

**No mesmo envio vêm também:**
- `reviews`: uma por posição aberta do autor (MANTER / VENDER / TRIM, `p_updated`, motivo, conferência SIM/NÃO dos critérios qualitativos);
- `nothing`: por mercado sem ticket, com o melhor rejeitado;
- `post_mortems`: das posições fechadas.

## 3. Ciclo mensal às cegas (`desk/fundamental/monthly.py`)
Mesmo protocolo do domingo do v1.2: cofre fora do Drive, só o compromisso SHA-256 no ledger, publicação por lista de campos, um envio por etapa. O Wharlie orquestra e o compromisso dele entra antes da geração da Carren.

1. **Abertura:** pacote e dossiês congelados; o plano do MEC-FUND ainda não sai.
2. **Rascunho** dos dois, às cegas.
3. **Lock:** publica os tickets sem `p`, `p6` e `adjust_reason`.
4. **Red team:** cada um critica todos os tickets do outro.
   - **Bear case** de 3 a 5 frases, com pelo menos um dado quantitativo do dossiê (receivables crescendo mais que receita, SBC, concentração…), mais `p_critico` e `p6_critico` às cegas.
   - No mesmo envio, **objeções** às posições abertas do outro (texto e `p` às cegas). São pontuadas e não forçam venda (decisão 4).
5. **Update:** o autor vê o bear case, nunca o `p_critico`. Pode manter, revisar só o `p` e o `p6` (com fato novo do bear case) ou retirar (escolha 4).
6. **Final:**
   - o desk abre o cofre e confere os hashes;
   - calcula `p_cons` (média do `p` pós-debate e do `p_critico`);
   - admite, distribui as vagas e grava as ordens e o plano do MEC-FUND no mesmo lote: mesma quantidade de entradas e mesma proporção W/C;
   - gera o relatório.

**Etapas com a Carren:** a ponte com o Antigravity segue a do v1.2, com prompts novos (ticket, bear case, update). No domingo do v1.2, as etapas da Carren levam até ~15 minutos cada.

## 4. Admissão e vagas (regras aprovadas, Seção 4)
- **Entra** se `p_cons ≥ base rate + 0,05`. A base rate é a do pool do ticket; fora do pool, a do universo inteiro (decisão 18). *Mudou na decisão 26: fora do próprio pacote, vale a mais alta entre a do pool do autor e a do universo.* A linha de admissão hoje:

  | | Pool W | Pool C | Fora do pool |
  |---|---|---|---|
  | B3 | 42,2% | 41,6% | 43,0% |
  | EUA (com haircut) | 44,6% | 45,4% | 42,8% |

  Nome nos dois pools usa a base rate do pool do autor (W para o Wharlie, C para a Carren).
- **Vagas:** livres = 12 − posições − ordens, e no Mês 1 no máximo 8 entradas. Cada trader tem 1 vaga reservada, se tiver ticket admissível; se não tiver, a vaga passa ao outro. O resto vai por maior edge (`p_cons − base rate`), com desempate por sorteio com semente.
- **Limites na entrada:**
  - 1/10 do patrimônio;
  - 15% por ação e 30% por setor;
  - emissor único entre FUND-BR e FUND-US (BDR × ação americana, pelo mapa que já existe);
  - caixa: compra parcial a partir de 50%, como no MEC-FUND.
- **Mesmo ativo pelos dois:** uma posição só, os dois tickets pontuados, atribuição 50/50.
- **MEC-FUND pareado:** sorteia `n` = entradas admitidas no mês, com a proporção W/C das admitidas. Se o book compartilhado não admitir nada, o MEC-FUND não sorteia.

## 5. Books FUND-BR e FUND-US
- **No mesmo motor e no mesmo ledger do MEC-FUND** (`ledger/fundamental.jsonl`): cotas, CDI, aportes, proventos, desdobramentos, trim acima de 20%, saída por tempo no 252º pregão, 5 pregões sem negociar.
- **O que o book compartilhado tem a mais:**
  - venda do autor (VENDER / TRIM no ciclo, executada na abertura seguinte);
  - venda por kill criterion (abertura seguinte à ingestão do balanço que disparou);
  - revisão obrigatória: kill com aviso, queda de 20% ou mais num pregão ou no resultado, alvo de valuation atingido, cota −25% com o Vitor.
- **Refatoração:** o motor do MEC-FUND vira um módulo comum aos dois tipos de book. Trava de segurança: o replay do ledger real tem de dar exatamente o mesmo estado antes e depois. Os 17 testes do MEC-FUND continuam valendo.

## 6. Vigilância diária de balanços
Entra na rotina das 22h30 que já está agendada.

- **Fontes:** para cada ativo com posição aberta ou ticket pendente de marco, novos 10-Q/10-K pela SEC (submissions) e novos ITR/DFP pela CVM (o arquivo do ano, baixado de novo a cada rodada).
- **Ao entrar um trimestre novo:**
  - recalcula as métricas e avalia os predicados;
  - kill disparado com dado limpo: ordem de VENDER na abertura seguinte;
  - kill disparado com aviso, ou EBITDA ≤ 0: evento de revisão obrigatória;
  - resolve as previsões de marco: o primeiro trimestre com fim depois da entrada decide. Sem balanço em 150 dias, o marco é anulado.
- **Revisão extraordinária:** queda de 20% ou mais num pregão, ou na divulgação de resultado, também abre revisão (plano, Seção 5.3; escolha 3).

## 7. Pontuação
- **Desfecho de 12 meses e de 6 meses de cada ticket,** admitido ou não ("passed" também conta), pela mesma função das base rates: retorno total contra BOVA11 ou SPY, +5 p.p., buy-and-hold contrafactual.
- **Brier e BSS por trader, por mercado e do `p_cons`:**
  - de 12 meses, de 6 meses e dos marcos;
  - referência: a base rate do ticket;
  - IC por bootstrap em blocos por mês de entrada, como na graduação (Seção 8);
  - consolidação bimestral do BSS dos marcos, como aprovado (decisão 2).
- **O módulo de pontuação do v1.2 também está pendente.** Os dois podem compartilhar o núcleo (Brier, BSS, bootstrap), cada um com seu adaptador.

## 8. Agendamento
- **Tarefa agendada do Claude "robotstreet-mensal-v2"**, no domingo do ciclo, às 15h, depois da sessão do v1.2 das 10h. O prompt segue o da sessão de domingo, com o passo a passo de `monthly.py`.
- **Screen do último pregão do mês:** entra na rotina diária, que roda o screen quando o pregão processado é o último do mês. BR leva minutos; EUA, poucos minutos com cache.
- **Revisões extraordinárias:** na sessão de domingo seguinte (escolha 3).

---

## 9. As escolhas abertas (recomendação primeiro)
1. **Ticket de fora do pool:** **permitido, com a base rate do universo inteiro** (é o que a decisão 18 já prevê) e dossiê pedido na hora; ou só nomes dos pacotes. Os pools quase não batem o universo, então fechar o trader nos pools não protege nada.
2. **Alvo de valuation:** **preço justo por ação no ticket; atingido, abre revisão obrigatória do autor** (MANTER / VENDER / TRIM, com p atualizado); ou venda mecânica no alvo. O plano diz que o autor decide contra o alvo, e a revisão mantém isso sem deixar o alvo de enfeite.
3. **Revisões extraordinárias (kill com aviso, −20% num pregão, alvo):** **no domingo seguinte, num passo curto da sessão semanal**, com o autor decidindo antes da abertura de segunda; ou numa sessão própria no dia seguinte ao gatilho. Uma sessão por gatilho custa mais e fica menos auditável, e o horizonte é de 12 meses.
4. **O que o update pode mudar:** **só `p` e `p6`, ou retirar.** Kill criteria, alvo e marcos ficam travados no rascunho. Assim não há re-crítica e o ciclo fica mais curto. A outra opção é deixar mudar tudo, com re-crítica como no v1.2.
5. **Dossiês:** **gerados para todos os nomes dos pacotes na abertura, mais os pedidos na hora;** ou só os pedidos. Pré-gerar congela tudo de uma vez e fica auditável; os pedidos ficam registrados no ledger.
6. **Texto dos EUA:** **o release de resultado (8-K, item 2.02, anexo 99.1)**, que equivale ao release da B3 e é curto; ou a seção MD&A do 10-Q/10-K, que é mais completa e muito mais longa. Os dois saem da SEC.
7. **Horário do ciclo mensal:** **domingo às 15h**, depois da sessão do v1.2; ou sábado. No domingo, o screen e os dados de sexta já estão no cache.
8. **`p6` do crítico:** **sim, o crítico também dá `p6_critico`**, para os dois traders serem pontuados nas mesmas perguntas; ou só o autor.
9. **Motor:** **um módulo comum ao MEC-FUND e aos books FUND**, com a trava do replay; ou um motor separado para os books FUND. Dois motores divergem com o tempo, e o pareamento depende de as regras serem idênticas.

## 10. Riscos
- **Prazo:** quatro semanas com o fim de ano no meio. O ensaio completo com a Carren (21 a 27/12) é o que não pode cair. Se cair, o ciclo vai para 10 de janeiro (o plano B da decisão 23).
- **Pacote americano grande:** se os rascunhos saírem rasos, a solução é limitar quantos dossiês cada trader abre, não aumentar o prazo.
- **Primeira revisão mensal do v1.2:** se for em 3 de janeiro, os dois ciclos caem no mesmo dia (escolha 7 e decisão 23).
- **Kill criteria dependem do dado:** um defeito no balanço vira venda. Os avisos que já existem desviam para revisão, e o ensaio deve incluir casos de balanço reapresentado.

---

## 11. Andamento da construção
- **2026-12-04: dossiê pronto** (`desk/fundamental/dossier.py`, 3 testes em `tests/test_dossier.py`). Testado em CURY3 e WEGE3 (B3) e em EME e MLI (EUA): de 0,2 a 6 s por empresa, com o release de resultado nos quatro.
  - **Histórico trimestral:** até 20 trimestres, com os valores como são conhecidos hoje, incluindo reapresentações.
  - **Múltiplos ao longo do tempo:** point-in-time, a cada 3 meses, com o que se sabia e o preço daquela data. A primeira versão datava o preço pelo último arquivo que reapresentou o trimestre, o que distorcia a mediana (P/L de 14,0× contra 11,9× na CURY3); foi corrigida antes de seguir.
  - **Na B3,** o histórico point-in-time vai até onde os ITR abertos da CVM cobrem no modo ao vivo (cerca de 3,5 anos).
  - **Também no dossiê:** base rate e linha de admissão, métricas permitidas em kill criteria (e se o disparo vende ou abre revisão) e o release. B3: PDF do IPE da CVM. EUA: 8-K item 2.02, anexo 99.1.
- **2026-12-04: pacote mensal e validador do ticket prontos** (`desk/fundamental/monthly.py`, 6 testes em `tests/test_monthly.py`).
  - **Abertura (`open_cycle`):** gera os dossiês de todos os nomes dos pacotes, escreve `packet.json` e `packet.md` (tabela, base rates, hashes dos dossiês, erros, universo, posições abertas) e grava `monthly_open` no ledger com o hash do pacote e a data de entrada de cada mercado. Abrir o mesmo ciclo duas vezes é recusado.
  - **O ledger do MEC-FUND aceita os eventos `monthly_*`** sem mudar o estado dos books. O ledger real continua lendo igual (20 eventos).
  - **Validador (`validate_draft`):**
    - **Recusa o envio:** ativo fora do universo ou sem dossiê; posição já aberta no mesmo book; texto acima do limite; p e p6 fora da faixa; preço justo sem valor ou método; kill criteria fora do vocabulário ou fora de 1 a 3; menos de 2 marcos ou nenhum marco variant; mais tickets que o limite; book sem ticket e sem "nothing"; posição do autor sem revisão.
    - **Preenche pelo desk:** pool, base rate e linha de admissão, métricas na entrada, preço de referência, hash do dossiê, modelo e ID do ticket.
    - **Números nos textos:** cada número citado precisa conferir com algum valor do dossiê, arredondado às casas citadas. O que não confere vira aviso, sem bloquear.
  - **Ensaio com os screens reais de 2026-12-04,** em ledger e pasta temporários: 118 dossiês (26 da B3 e 92 dos EUA) em 197 s, sem nenhum erro, ocupando 13 MB. 117 têm o release de resultado. FSS ficou sem, porque o 8-K dela não segue o padrão do anexo 99.1.
  - **Problema de cegueira encontrado** com o dossiê pedido na hora (escolha 5): o arquivo gerado na pasta do ciclo mostra ao outro trader que nome está sendo estudado. Além disso, a Carren no modo de uma chamada não consegue pedir dossiê no meio do rascunho. **Resolvido pela decisão 25:** dossiês do universo inteiro gerados na abertura, fora do Drive (`%LOCALAPPDATA%\robotstreet\fundamental\dossies\{ciclo}\{mercado}`). Uma abertura interrompida reaproveita os dossiês já gravados com a mesma data de corte.
  - **Ensaio do universo inteiro (screens de 2026-12-04):** 92 dossiês da B3 e 1.393 dos EUA, em 26,5 min, ocupando 141 MB fora do Drive. A B3 tem release em todos os 92; os EUA, em 1.390. Na primeira passada, o Drive deixou de entregar a tabela de base rates por um instante e 39 dossiês falharam. Correção: a tabela passa a ser lida uma vez por processo, e quem falha ganha uma segunda tentativa no fim. A reabertura levou 20 s, reaproveitou o resto e terminou sem erro.
- **2026-12-04: etapas cegas e ponte da Carren prontas** (`desk/fundamental/blind.py`, `desk/fundamental/carren_fund.py`, formato dos envios em `cycles_fund/SCHEMA.md`, 4 testes em `tests/test_blind.py`).
  - **Protocolo do v1.2:** cofre fora do Drive (`%LOCALAPPDATA%\robotstreet\vault_fund`); no ledger, só o compromisso SHA-256 com sal; o Wharlie envia primeiro em cada etapa; um envio por etapa; prazo perdido só com decisão do Vitor (`forfeit`) ou fechamento forçado com motivo.
  - **Lock:** publica os tickets sem `p`, `p6`, `adjust_reason` e sem o `p` dos marcos. **Crítica:** bear case de 3 a 5 frases com pelo menos um número; `p_critico`, `p6_critico` e um `p_critico` por marco, às cegas; objeções às posições abertas do outro. Publica só os textos. **Update:** só `p` e `p6` (com fato novo do bear case) ou retirada; publica só as retiradas.
  - **Final (parte pronta):** abre o cofre, confere cada hash e calcula `p_cons`, `p6_cons`, o edge e se o ticket passa na linha de admissão. Se o crítico perdeu o prazo, o `p_critico` vale a base rate do pool, e o ticket fica marcado.
  - **Ponte da Carren:** a mesma do v1.2 (a resposta não passa pela tela do Wharlie; uma nova tentativa com a lista de erros; as falhas vão para o cofre). Ela lê o projeto e a pasta de dossiês do ciclo; o cofre fica fora do alcance dela.
  - **Ensaio com dado real:** um rascunho do Wharlie sobre a CURY3, no ledger temporário, passou sem aviso.
  - **Limite do verificador de números:** o dossiê real tem de 7 mil a 8 mil números (o release responde pela maior parte). Um número inventado com uma casa decimal escapa em cerca de 30% dos casos na B3 e 10% nos EUA; com duas casas, quase nunca. No release, só vale a citação literal. Continua como aviso, e o red team e o relatório cobrem o resto.
- **2026-12-04: motor comum e final do ciclo prontos** (`desk/fundamental/mecfund.py` estendido; `blind.final`; 2 testes novos do motor e 4 do final).
  - **Motor comum:** os books FUND-BR e FUND-US entram no mesmo motor e no mesmo ledger do MEC-FUND, com o mesmo capital, os mesmos aportes e as mesmas regras de entrada, trim, saída por tempo e falta de negócio. O que muda:
    - a posição guarda autores, tickets e `p_cons`;
    - há ordem de venda decidida (do autor no ciclo, ou de kill criterion, a ligar na vigilância), executada na abertura do pregão marcado;
    - o tipo do book fica registrado.
  - **Trava do replay:** o estado do ledger real (20 eventos) foi fotografado antes da mudança; o replay depois dá o mesmo estado. Os 17 testes antigos do MEC-FUND passam sem mudança.
  - **`init` sem `--books` continua abrindo só os MEC-FUND.** Os books FUND abrem com `mecfund init --books FUND-BR FUND-US --start 2027-01-04 --confirmo`, com o OK do Vitor, antes do final do primeiro ciclo.
  - **Final, num único lote:** revelação, `p_cons`, admissão, vagas, ordens dos books FUND, vendas decididas pelos autores (VENDER = tudo; TRIM = metade, parâmetro inicial), sorteio pareado do MEC-FUND e o `monthly_final`, mais o `report.md`. Se o book FUND não estiver aberto, nada é gravado.
  - **Vagas:** 12 − posições − ordens; no ciclo de montagem, até 8.
    - Cada trader com ticket admissível tem 1 vaga reservada (o melhor edge dele, mesmo que seja um ativo proposto pelos dois); o resto vai por edge, com desempate por sorteio com semente.
    - Mesmo ativo pelos dois: uma ordem, com os dois como autores.
    - Teto setorial de 30% conferido na escolha, como no MEC-FUND.
  - **MEC-FUND pareado:** sorteia o mesmo número de entradas, com a proporção de estilos pelo autor (W do Wharlie, C da Carren; ativo dos dois conta meio a meio). Se o book compartilhado não admitir nada, o MEC-FUND não sorteia.
  - **Emissor único entre FUND-BR e FUND-US:** o screen da B3 do v2 não tem BDRs, então a regra não tem caso hoje; não foi implementada.
- **2026-12-04: vigilância diária pronta** (`desk/fundamental/watch.py`, 4 testes em `tests/test_watch.py`), ligada em `scripts/rotina_fundamental.cmd` depois do `daily` de cada mercado.
  - **O que vigia:** as posições abertas dos books FUND e os marcos de todo ticket não retirado, admitido ou não. Tudo sai do ledger.
  - **Trimestre novo** (publicado depois da entrada): evento `watch_filing`.
  - **Kill criteria:** avaliados nos últimos `consecutive_quarters` trimestres, e o mais recente tem de ser novo.
    - Disparo com dado limpo: `sell_order` para a abertura do pregão seguinte, que o motor executa.
    - Disparo com aviso na métrica, ou métrica indisponível: `watch_review` obrigatória, sem venda.
  - **Marcos:** o primeiro trimestre com fim depois da entrada decide (1 ou 0). Métrica indisponível nesse trimestre, ou nenhum trimestre novo em 150 dias: anulado. Falha de leitura do balanço não anula; tenta de novo no dia seguinte.
  - **Revisões extraordinárias,** pelas marcações do motor, sem rede: queda de 20% ou mais num pregão (fora de dia de desdobramento) e fechamento no preço justo do ticket. Cada gatilho é gravado uma vez só.
  - **Ensaio com balanços reais** (CURY3, PETR4, EME, FTI): leitura em 5 s na B3 e em menos de 1 s nos EUA, com cache. Os predicados do rascunho da CURY3 foram avaliados nos 4 últimos trimestres. Rodar sem posições não grava nada, e o ledger real seguiu com 20 eventos.
  - **Falta:** o passo curto de domingo, em que o autor decide as revisões pendentes (`watch.pending_reviews`, com o evento `watch_review_decision`).
- **2026-12-04: posição de dois autores, passo de domingo e pontuação prontos** (`desk/fundamental/reviews.py`, `desk/fundamental/scoring.py`; 3 testes em `tests/test_reviews.py`, 3 em `tests/test_scoring.py`).
  - **Posição de dois autores:** antes, se os dois autores decidissem vender a mesma posição, o final gravava duas ordens de venda e a segunda quebrava o motor. Agora a decisão é por posição: a fração vendida é a média das decisões dos autores (VENDER = 1, TRIM = 0,5, MANTER = 0), e quem não decidiu conta como MANTER. Exemplo: um VENDER e um MANTER vendem metade. Vale no final do ciclo e no passo de domingo.
  - **Passo de domingo** (`python -m desk.fundamental.reviews pending | decide arquivo.json | carren | close`):
    - o Wharlie decide primeiro, a Carren pela ponte (`carren_fund.run_reviews`, uma nova tentativa com a lista de erros);
    - cada autor dá MANTER, VENDER ou TRIM, com `p` atualizado e motivo, uma vez por revisão (`watch_review_decision`);
    - `close` junta as decisões por posição, grava a venda para a abertura do pregão seguinte (tipo `revisao`) e o `watch_review_close`, que tira os gatilhos da lista de pendentes;
    - não é etapa cega: é o autor decidindo a própria posição.
  - **Pontuação** (`python -m desk.fundamental.scoring`; sincroniza o Yahoo dos ativos dos tickets, grava os desfechos e escreve `cycles_fund/pontuacao.md`):
    - desfecho de 6 e de 12 meses de todo ticket, admitido ou não, pela mesma função das base rates (`baserates.outcome`), a partir da abertura do pregão de entrada do ciclo; gravado uma vez no ledger (`score_outcome`) quando o horizonte fecha; falta de preço não grava e tenta de novo;
    - Brier e BSS por trader e mercado: `p` do rascunho, `p` final, `p_critico` do outro, `p_cons` do desk; referência = base rate do ticket;
    - ticket retirado no update: contam só o `p` do rascunho e o do crítico;
    - marcos: `p` do autor e do crítico; referência = frequência observada dos marcos resolvidos no mesmo mercado (não existe base rate histórica de marco); consolidação por bimestre de resolução;
    - objeções: o `p` às cegas do crítico contra o desfecho de 12 meses do ticket que abriu a posição; referência = base rate desse ticket;
    - IC de 90% e P(BSS > 0) por bootstrap circular em blocos de 3 meses de entrada (semente fixa); a linha de graduação (BSS ≥ +0,02, P ≥ 80%, n ≥ 25, ≥ 24 meses) aparece no relatório e não muda nada no book.
  - **Motor:** eventos `score_` são ignorados no replay, como `monthly_` e `watch_`. O replay do ledger real (20 eventos) segue igual à foto, exceto pelo campo `kind` do book, que veio depois dela.
- **2026-12-04: ensaio completo com a Carren (agy de verdade), num ledger de rascunho fora do Drive.** O ledger real seguiu com 20 eventos.
  - **Fluxo inteiro rodou:**
    - abertura dos 4 books e do ciclo 2026-12-06: 17 s, reaproveitando os 1.485 dossiês;
    - rascunhos: Wharlie com 2 tickets (CURY3, EME); Carren com 8 (4 por mercado);
    - críticas cegas, updates e final;
    - 3 ordens FUND: CURY3, dos dois autores; LREN3; ADBE;
    - MEC-FUND pareado: 2 sorteios no BR, com 25% do pool W, porque o nome compartilhado conta meio a meio; 1 nos EUA, só C;
    - preços simulados depois do final: entradas, queda de 23% na CURY3 e de 22% na LREN3, 2 revisões abertas;
    - decisões: Wharlie MANTER na CURY3; Carren MANTER na CURY3 e TRIM na LREN3; a metade da LREN3 foi vendida na abertura de segunda;
    - a pontuação rodou contra o banco de preços real, sem nenhum horizonte fechado.
  - **Tempos da Carren:** rascunho 14 min (2 tentativas); crítica 2 min; update 3 min; revisões 2,4 min. A primeira tentativa do rascunho foi recusada por uma variant perception com mais de uma frase. O prompt agora diz os limites (1 frase; tese até 4).
  - **Bug corrigido no lint de números:** um número negativo do dossiê citado em valor absoluto ("caixa líquido de 313", "as ações caíram 8,0%") virava aviso. Os 5 avisos da Carren e os 2 do Wharlie eram todos isso. Com a correção, os dois rascunhos ficam com zero avisos.
  - **O que o ensaio mostrou sobre o julgamento (para o Vitor):**
    - os `p` da Carren no rascunho ficaram entre 0,49 e 0,58, contra base rates de 0,37 e 0,40, uns 13 p.p. acima em média; o `p_critico` do Wharlie ficou entre 0,28 e 0,45. O `p_cons` fez o trabalho para o qual foi desenhado: 4 dos 10 tickets passaram a linha;
    - a Carren revisou 6 dos 7 tickets dela citando como "fato novo" números que já estavam no dossiê. A regra "sem fato novo, sem mudança" não é conferível por código. Revisar na direção do crítico é saudável, mas o rótulo está errado;
    - a crítica da Carren à CURY3 trouxe fatos reais do release (distratos em 15,0% das vendas brutas, VGV repassado −35,8%), e o Wharlie revisou de 0,47 para 0,43;
    - a Carren retirou a CENX depois do bear case de lucro de pico de ciclo.
- **2026-12-05: red team da Carren sobre a camada de traders** (`brainstorm/02m_gemini_redteam_traders.md`; 16 min no agy). Foram 15 achados (8 altos, 5 médios, 2 baixos), todos conferidos no código antes de mexer. Os bugs foram corrigidos com testes novos; o replay do ledger real segue igual.
  - **Corrigidos:**
    1. **Marcos pulavam o 4T26** no ciclo de janeiro: comparavam o fim do trimestre com a data de entrada. Agora o marco é o primeiro trimestre depois do último do dossiê, publicado depois da entrada.
    2. **Decisão de revisão antiga valia para a revisão seguinte** da mesma posição (podia repetir um TRIM). Agora a decisão vale só para os gatilhos abertos.
    3. **Segunda venda marcada quebrava o replay:** o final agora não grava venda em posição já marcada. Venda fracionada que arredonda para zero ação cancela a marca (`sell_cancel`), em vez de travá-la.
    4. **Objeções eram pontuadas contra o desfecho da entrada original,** com o caminho do preço já conhecido. Agora a objeção tem desfecho próprio de 12 meses a partir da entrada do ciclo dela, com a base rate do universo daquele pacote. O trader não objeta mais à posição de que é coautor.
    5. **Vaga reservada:** quando o nome dos dois era o melhor, o Wharlie ganhava uma segunda vaga reservada (ordem alfabética). Agora o nome dos dois satisfaz as duas vagas, e os desempates são por hash.
    6. **PnL da posição depois de trim** somava a receita bruta do trim (+250 no teste, com preço parado). Agora soma só o resultado realizado. Caixa e cota não eram afetados.
    7. **Pontuação:** bloco do bootstrap de 12 meses para desfechos de 12 meses (era 3, o que inflava P(BSS > 0)); crítico ausente fora do placar do crítico; desfecho não é gravado quando o sync do ativo falhou.
    8. **Vigilância:** queda de 20% conferida em todos os pregões desde a entrada (a rotina pode pular dias) e no primeiro dia contra o preço de entrada; preço justo ajustado por desdobramento; aviso em qualquer trimestre da janela do kill manda para revisão; o gatilho grava o trimestre e o valor da métrica.
    9. **Posição de dois autores:** quem vende a própria parte sai da autoria do resto (`exit_authors`), nas vendas do ciclo, do domingo e do kill. O kill limpo do ticket de um autor vende só a parte dele.
    10. **Passo de domingo:** a Carren só decide depois do Wharlie nas posições dos dois; fechar com decisão faltando exige `--force --reason`.
    11. **Rastro da orquestração no ledger:** envio recusado vira `monthly_attempt_failed` (sem conteúdo); compromisso com hora UTC; hash do `packet.md` na abertura, conferido a cada leitura; o resumo da ponte não mostra mais o número de avisos da Carren.
    12. **Ponte da Carren:** prazo de 25 min (era 15; o rascunho levou 14); dossiês de todos os ciclos nas revisões; o update dela recebe a pasta dos dossiês, os kill criteria, os marcos e o pre-mortem; o prompt define o horizonte da objeção.
    13. **Lint:** razão acima de 300% (ROIC de 352%), datas que viravam números, negativo do release em valor absoluto; o bear case precisa de um número que não seja ano nem contagem; o lint do bear case aceita os números do próprio ticket.
    14. **Meia vaga no sorteio do MEC-FUND:** ia sempre para o mesmo estilo (arredondamento bancário). Agora a meia vaga é decidida por hash.
  - **Para o Vitor decidir** (mudam regra aprovada):
    - travar `p_post ≤ p_pre` no update (o bear case não aumenta a convicção);
    - dar pele em jogo ao crítico na graduação (BSS do crítico ≥ 0);
    - linha de admissão de nome fora do próprio pacote = máx(base rate do próprio pool, base rate do universo) + 5 p.p. Isso fecha a arbitragem nos EUA (universo 37,8% contra pools de 39,6% e 40,4%) e a divergência entre código e plano para nome do pacote do outro;
    - sigilo do cofre: cifrar com chave do Vitor (o final passaria a depender dele, e a tarefa agendada de domingo não roda sozinha) ou manter o modelo de confiança do v1.2 com o rastro novo no ledger;
    - MEC-FUND em janeiro: tem 4 vagas livres (8 posições desde dezembro) contra até 8 entradas do FUND no ciclo de montagem; o pareamento fica limitado nesse mês.
  - **Não corrigidos, com motivo:** os aliases da B3 na pontuação (a tabela é histórica e não conhece renomeação futura; renomeação depois da entrada cai na regra de saída da bolsa, decisão 15); o teto setorial conferido na escolha com o fechamento de sexta (diferença pequena; a abertura confere de novo); emissor único entre BR e EUA (sem caso até haver BDR ou 20-F); a versão exata do modelo da Carren (o agy não informa; segue a variável `ROBOTSTREET_CM_MODEL`); revisão a cada divulgação de resultado (o texto do plano é ambíguo; a queda de 20% no pregão da divulgação já abre revisão).
- **2026-12-05, decisão 26 (as cinco aprovadas como recomendado) implementada:**
  1. o update recusa `p` ou `p6` acima do rascunho (`blind.py`);
  2. a graduação mostra o BSS do crítico e exige `>= 0` (`scoring.py`);
  3. nome fora do próprio pacote usa a linha mais alta entre o pool do autor e o universo (`monthly.validate_draft`); o ticket grava `fora_do_pacote`, e o relatório do ciclo o marca na tabela. Com as base rates de hoje, isso dá a linha do pool do autor nos dois mercados: o universo é mais baixo. No teste do final, o YYY (fora dos pacotes) perdeu a vantagem de edge que tinha com a base rate do universo;
  4. cofre sem mudança, com os rastros do item 11 acima;
  5. o final grava quantas ordens o `MEC-FUND` emitiu e, se forem menos que as entradas do FUND, uma nota no relatório (comparação pareada parcial no mês).
  Plano (§8 e §9), `SCHEMA.md`, prompt da Carren e textos do pacote atualizados. Todas as suítes passam.
- **2026-12-05, agendamento:**
  - **`desk/fundamental/agenda.py`:** diz que domingo é ciclo e de que pregão é o screen.
    - Ciclo: o último domingo do mês. O primeiro é 2027-01-03; o plano B, 2027-01-10, vem pela variável `ROBOTSTREET_FIRST_CYCLE_FUND`.
    - Screen: o último pregão de cada mercado antes do domingo do ciclo. Para janeiro, B3 em 2026-12-30 e EUA em 2026-12-31.
    - Ciclo de montagem: quando nenhum ciclo anterior foi aberto.
  - **Screen na rotina diária:** `agenda screen` entrou em `scripts/rotina_fundamental.cmd`. Ele roda o screen do próximo ciclo quando o pregão dele já fechou e o arquivo ainda não existe; não refaz o que existe.
  - **Tarefa agendada `robotstreet-mensal-v2`:** todo domingo às 15h, salva em modo Auto. Segue `cycles_fund/RUNBOOK.md`:
    - revisões extraordinárias, se houver;
    - no domingo de ciclo, o ciclo às cegas inteiro;
    - sempre, a pontuação e a conferência da cadeia.
  - **Limites da tarefa:**
    - não abre os books FUND: avisa o Vitor;
    - não usa `forfeit`, que o ledger registra como decisão do Vitor;
    - se a Carren falhar duas vezes, fecha a etapa com `--force` e um motivo, e a etapa forçada aparece no relatório.
  - **Testes:** `tests/test_agenda.py` e o fechamento forçado sem `forfeit` em `test_blind.py`.
  - **Decidido pelo Wharlie, para o Vitor ver:** o §8 dizia "screen do último pregão do mês", mas o ciclo é no último domingo. Quando o mês fecha no meio da semana (março de 2027: ciclo no dia 28, último pregão no dia 31), o screen é o último pregão antes do ciclo. O pacote não pode usar um pregão que ainda não aconteceu.
- **2026-12-05, books FUND abertos no ledger real** (decisão 27), com o OK do Vitor: eventos 21 e 22, início em 2027-01-04. Antes, ensaio numa cópia do ledger: o processamento diário ignora os pregões anteriores ao início. Depois: cadeia válida (22 eventos), `MEC-FUND` idêntico ao snapshot no replay, e a agenda já vê os books.
- **Próximo:**
  - o primeiro ciclo, domingo 2027-01-03 (screen da B3 em 30/12 e dos EUA em 31/12, pela rotina diária);
  - se a revisão mensal do v1.2 for para 3 de janeiro, ligar o plano B (`ROBOTSTREET_FIRST_CYCLE_FUND=2027-01-10`).
