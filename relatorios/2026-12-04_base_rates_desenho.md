# Desenho das base rates de 12 meses do Fundamental v2 (2026-12-04)

**Aprovado pelo Vitor em 2026-12-04, todas as recomendações (decisões 14 a 20 do plano aprovado).** Resultados em `relatorios/2026-12-04_base_rates_resultados.md`. Nada foi calculado ainda além do dimensionamento do ruído (seção 6), que usa só preço e serve para medir a largura do intervalo, não a taxa.

## Resumo
- **O que é:** para cada mercado e pool (W, C e o universo inteiro), a fração dos nomes do pacote que bateram o índice por **+5 p.p. ou mais em retorno total em 12 meses** (o desfecho `o_i` da Seção 5.1 do plano), média de todos os meses de entrada. Mesma conta em 6 meses para o `p6`.
- **Retorno total:** preço oficial da B3 (COTAHIST) ou do Yahoo, com desdobramentos e proventos reinvestidos na data-ex. Para quem saiu da bolsa e não tem proventos no Yahoo, os proventos saem do fluxo de caixa da CVM, depois de validar esse caminho contra o Yahoo nas sobreviventes.
- **Saída da bolsa no meio do horizonte:** ticker renomeado é emendado (ELET3 → AXIA3). Compra, fusão ou fechamento de capital: o nome sai pelo último fechamento, e o resto do horizonte rende o índice. Afeta 62 de 1.627 entradas da B3 (3,8%).
- **Viés de sobrevivência nos EUA:** haircut medido na B3 por pool, aplicado só quando reduz a taxa, como no v1.2.
- **O problema principal é o ruído.** Com 58 meses de entrada (2021-01 a 2025-11), o intervalo de 90% da base rate da B3 tem **±4,3 a ±4,8 p.p.**, o mesmo tamanho da margem de admissão (+5 p.p.). **Recomendo alongar o histórico até 2011** antes de usar as base rates para admitir tickets. Isso dá ~150 meses e um intervalo estimado de ±2,5 a ±3 p.p.
- **Sete decisões suas** na seção 9.

## 1. Definição
- **Entrada:** o screen roda no último pregão do mês com o que foi publicado até aquele dia. A posição entra na **abertura do pregão seguinte**: o screen usa o fechamento, então não há lookahead de 1 dia.
- **Desfecho (`o_i`):** `1` se o retorno total do ativo da abertura de entrada até o fechamento do **252º pregão** superar o retorno total do índice no mesmo intervalo em **≥ +5 p.p.** O índice é BOVA11 (o Ibovespa já reinveste os proventos, e o BOVA11 não distribui) ou SPY com dividendos reinvestidos. `p6`: o mesmo critério em 126 pregões.
- **Conjunto de cada mês:** o pacote do pool (decisão 13): os 50 maiores scores com o teto setorial de 35%; na B3, o pool inteiro. O **universo inteiro**, para nomes fora do pool, é todo emissor do universo do screen (um ticker por emissor, sem financeiras, sem BDR/ADR), com ou sem score.
- **Base rate = média dos meses**, cada mês com o mesmo peso, e não a média de todas as entradas juntas. Um mês com pool maior não pesa mais. Meses com menos de 10 nomes com desfecho ficam fora.
- **Por mercado e pool, sem quebrar por regime ou setor.** O N não comporta (seção 6).

## 2. Retorno total
| | B3 | EUA |
|---|---|---|
| Preço | COTAHIST oficial (sem ajuste) do cache do v1.2, só leitura | Barras do Yahoo do cache do v1.2 (já ajustadas por desdobramento) |
| Desdobramentos e grupamentos | Eventos do Yahoo + o detector de saltos do COTAHIST que o v1.2 já usa nas base rates técnicas (importado só para leitura) | Já no preço |
| Proventos | Eventos do Yahoo (dividendos + JCP somados na data-ex), levados à base de ações da época. Ticker renomeado: os proventos ficam no ticker novo (AXIA3 tem os da ELET3 desde 2020) | Eventos do Yahoo |
| Reinvestimento | No fechamento da data-ex | Idem |

- **Proventos de quem saiu da bolsa.** O Yahoo devolve 404 para todos os deslistados que testei (LAME4, CRFB3, GNDI3, ENBR3, PORT3…). Fonte de reserva: as linhas de dividendos e JCP pagos do fluxo de caixa da CVM, por trimestre, divididas pelas ações. A data é a do pagamento (não a data-ex) e o valor é por trimestre. **Antes de usar, valido nas sobreviventes:** o provento em 12 meses pela CVM contra o do Yahoo. Aceito se o erro médio absoluto do dividend yield ficar abaixo de 0,5 p.p.; se não, esses nomes ficam sem proventos, com aviso.
- **JCP bruto ou líquido:** decisão sua (seção 9). O Yahoo dá o bruto.

## 3. Saída da bolsa dentro do horizonte
Contei nas 1.627 entradas da B3 com desfecho fechado (2021-01 a 2025-11, pools W e C): **62 (3,8%)** têm o ticker parando de negociar antes de 12 meses.

| Caso | Entradas | Regra proposta |
|---|---|---|
| Renomeado, mesmo CNPJ (ELET3→AXIA3, BRDT3→VBBR3, DTEX3→DXCO3, ARZZ3→AZZA3, EMBR3→EMBJ3, ODPV3→SAUD3) | 35 | Emenda o preço no ticker novo, se o primeiro preço dele estiver a até 15% do último do antigo. ELET3 fechou a 58,68 e AXIA3 abriu a 59,50 no pregão seguinte. Fora dos 15%, vale a regra de baixo. |
| Compra, fusão, OPA (LAME4, GNDI3, BOAS3, PORT3, BRFS3, NEOE3, STBP3) | 27 | **Sai pelo último fechamento** (mais os proventos até ali) e o resto do horizonte rende o índice: o excesso congela na data da saída. |

Por que congelar no índice: o último preço já embute o valor da oferta (em dinheiro ou em ações da compradora). Depois disso, quem tinha a ação passa a ter dinheiro ou ações de outra empresa, e o desempenho dessa outra coisa não diz nada sobre a seleção. Seguir a razão de troca de cada fusão exigiria levantar a razão à mão, caso a caso, e não seria mecânico. **Alternativa** (decisão sua): o resto do horizonte rende CDI. Isso pune quem foi comprado em mercado de alta.

Saída por falência ou recuperação judicial: na B3 a ação continua negociando com outro código BDI e o preço segue (Americanas e Light continuaram). Se a ação parar de negociar sem oferta nenhuma, vale o último fechamento, com aviso. No período não achei nenhum caso assim nos pools.

## 4. Viés de sobrevivência (EUA)
- A B3 tem o universo completo. Os EUA só têm os ativos listados hoje.
- **Haircut por pool:** rodo os screens da B3 de novo **só com as sobreviventes** (os CNPJs listados hoje, renomeados inclusive), refazendo percentis e pools, porque é isso que o universo americano é. A diferença `p(todos) − p(só sobreviventes)` em cada pool é aplicada à taxa americana **só quando a reduz**, como no v1.2. A taxa americana sai em duas colunas, bruta e ajustada.
- **Multiclasse:** ~19 domésticas sem contagem única de ações (V, HSY, STZ…) ficam fora do histórico americano. É ~1% do universo e não deve mexer na taxa.

## 5. Saídas
- `fundamental/base_rates/entradas_{BR,US}.csv`: uma linha por mês × pool × ticker, com preços de entrada e saída, proventos, eventos, saída da bolsa, retorno do ativo e do índice, `o_i` (12 m) e `o6`. É a trilha de auditoria, e o `MEC-FUND` deve acertar perto dessa taxa.
- `base_rates/fund_base_rates_{BR,US}.md` e `.csv`: por pool, `p12` e `p6`, número de meses e de entradas, IC de 90% (bootstrap em blocos de 12 meses de entrada, como no BSS do plano), a taxa por ano e, nos EUA, o haircut.
- Recalculado uma vez por mês, depois do screen, só com os desfechos que fecharam.

## 6. Ruído: quanto o histórico atual consegue medir
Dimensionei com os pools da B3 já calculados (71 meses), retorno só de preço contra o BOVA11 e o critério de +5 p.p. Sem proventos, a taxa sai subestimada, mas a largura do intervalo, que é o que importa aqui, quase não muda.

| Pool (B3) | Meses de entrada | Entradas | Desvio da taxa entre meses | IC 90%, bootstrap em blocos de 12 meses |
|---|---|---|---|---|
| W | 58 | 1.010 | 11,2 p.p. | ±4,8 p.p. |
| C | 58 | 902 | 8,7 p.p. | ±4,3 p.p. |

- As janelas de 12 meses se sobrepõem, então 58 meses equivalem a uns 5 períodos independentes. O que domina o ruído é o mercado de cada ano, não o número de nomes, e por isso os pools maiores dos EUA não estreitam muito o intervalo.
- **±4,5 p.p. é do tamanho da margem de admissão (+5 p.p.).** Um ticket com `p_cons` 5 p.p. acima da base rate não está, com confiança, acima da taxa real.
- **Alongar até 2011** (~150 meses de entrada, ~13 períodos independentes) estreita o intervalo pela raiz da razão: para ±2,5 a ±3 p.p. É estimativa; o número real sai da conta.
  - **B3:** COTAHIST anuais de 2010 a 2019 (arquivos públicos da B3) num banco próprio do v2, sem tocar no cache do v1.2. A CVM tem ITR desde 2011, então o screen começa em 2012-01.
  - **EUA:** barras do Yahoo das sobreviventes desde 2010, também num banco do v2; os Data Sets da SEC vão até 2009. Custo: o viés de sobrevivência americano cresce com a janela, e o haircut da B3 cobre isso só em parte.
- **Sem alongar:** a alternativa é aceitar o intervalo largo e mostrar o IC junto da taxa em cada ticket, sem mudar a regra de admissão.

## 7. O que fica fora
- Quebra por regime, setor ou tamanho. Mesmo com 2011, o N por célula não sustenta.
- Custos e impostos: o desfecho do plano é retorno total bruto contra o índice bruto.
- Os traders não entram em nada disto: base rate é estritamente mecânica (Seção 1 do plano, sem LLM em dado histórico).

## 8. Testes previstos
- Retorno total com desdobramento, grupamento e provento numa série sintética (com e sem reinvestimento).
- Emenda de ticker renomeado: dentro e fora dos 15%.
- Saída por OPA: o excesso congela na data da saída.
- Proventos de deslistada pela CVM: soma trimestral, ações da época, data de pagamento.
- Média por mês contra média de entradas, e o corte de 10 nomes.
- Bootstrap em blocos: semente fixa, resultado reprodutível.
- Haircut: só aplica quando reduz.

## 9. Decisões para você
1. **Alongar o histórico até 2011 antes de usar as base rates** (recomendo). A alternativa é seguir com 2021–2025 (IC ±4,5 p.p.) e mostrar o IC em cada ticket.
2. **Saída da bolsa:** último fechamento e depois o índice (recomendo), ou depois o CDI.
3. **JCP:** bruto, como o Yahoo dá e como o índice reinveste (recomendo); ou líquido de IR (15%), como o book de paper trading receberia.
4. **Peso:** cada mês de entrada pesa igual (recomendo), ou cada entrada pesa igual.
5. **Universo inteiro, para quem escolhe fora do pool:** todo emissor do universo do screen, com ou sem score (recomendo), ou só os que têm score.
6. **Haircut americano:** rodar os screens da B3 de novo só com as sobreviventes (recomendo, é o que espelha o universo americano), ou só tirar as não sobreviventes dos pools já formados.
7. **Proventos de deslistadas pela CVM:** usar se passar na validação contra o Yahoo (erro médio abaixo de 0,5 p.p. de dividend yield), ou deixar essas entradas sem proventos, com aviso.
