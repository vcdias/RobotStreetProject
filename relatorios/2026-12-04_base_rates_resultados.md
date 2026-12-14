# Base rates de 12 meses do Fundamental v2: resultados (2026-12-04)

Implementação do desenho aprovado (`relatorios/2026-12-04_base_rates_desenho.md`, decisões 14 a 20). Tudo mecânico, sem LLM em dado histórico. Nada commitado.

## Resumo
- **Histórico:** 179 meses de screen (2012-01 a 2026-11) nos dois mercados. Os desfechos de 12 meses fecham até 2025-11: **134 meses no Pool W da B3, 106 no Pool C, 166 no universo; 167 nos EUA**.
- **Taxas (p12, retorno total ≥ índice + 5 p.p.):**

| | Pool W | Pool C | Universo inteiro |
|---|---|---|---|
| B3 | **37,2%** (IC 90% 30,6–45,5) | **36,6%** (32,6–40,6) | **38,0%** (35,1–41,4) |
| EUA, bruta | 40,1% (36,8–43,5) | 40,4% (37,5–43,3) | 38,4% (36,1–40,7) |
| EUA, com haircut | **39,6%** | **40,4%** | **37,8%** |

- **O achado principal: os pools quase não batem o universo.** Diferença média mês a mês, pool menos universo (IC 90%, bootstrap em blocos de 12 meses):
  - B3: W −0,3 p.p. (−4,2 a +4,3), C −0,6 p.p. (−5,1 a +3,8).
  - EUA: W +1,7 p.p. (−2,1 a +5,4), C +2,0 p.p. (0,0 a +4,1).
  - Na B3, nada; nos EUA, uns 2 p.p., no limite da significância. A maior parte da taxa é a chance de qualquer ação bater o índice por 5 p.p. em 12 meses (~38%), não a seleção.
- **Consequência para a admissão:** a base rate de um ticket de pool é praticamente a mesma de um ticket de fora do pool. A margem de +5 p.p. sobre a base rate não fica mais fácil nem mais difícil por estar no pool. O screen serve como filtro de trabalho (o que os traders olham), não como fonte de edge medida.
- **Ruído:** nos EUA e no universo da B3 o IC ficou em ±3 a ±3,5 p.p., como estimado no desenho. No Pool W da B3 continua largo (±7,5 p.p.), porque os pools de 2012 a 2018 têm de 6 a 12 nomes e a taxa anual oscila de 15% a 71%.
- **Corte de 10 nomes mantido** (decisão 21 do Vitor, 2026-12-04; seção 6): derruba 32 meses do W e 60 do C na B3, quase todos antes de 2019.

## 1. O que foi construído
| Peça | Onde | O que faz |
|---|---|---|
| Universos mensais | `fundamental/universe_hist/` | Regras do v1.2 no último pregão de cada mês, 2012-01 a 2026-11. B3 com deslistadas (COTAHIST 2010–2019 num banco próprio do v2); EUA só sobreviventes |
| Screens mensais | `desk/fundamental/hist_screens.py` → `fundamental/pools_hist/` | Mesmo `features` + `score` do screen do mês. B3 em paralelo por mês; EUA por ativo (fatos da SEC lidos uma vez por ativo) |
| Motor | `desk/fundamental/baserates.py` | Retorno total, saídas, média por mês, bootstrap, haircut. `run_all` grava tudo |
| Trilha de auditoria | `fundamental/base_rates/entradas_{BR,BR-sobrev,US}.csv` | Uma linha por mês × conjunto × ticker, com preços, retorno, índice, excesso, `o`, `o6` e notas |
| Tabelas | `base_rates/fund_base_rates_{BR,US}.{md,csv}` | p12 e p6, IC, meses, entradas, taxa por ano; nos EUA, haircut e taxa ajustada |

## 2. Dados que faltavam e como foram resolvidos
- **Ações em circulação antes de 2020 (B3).** Os ITR/DFP abertos da CVM só têm a composição do capital de 2020 em diante. Sem isso, nenhum valor de mercado e nenhum pool antes de 2020. **Fonte:** o Formulário de Referência (FRE), tabela de capital integralizado: a contagem vigente em cada versão, datada no recebimento pela CVM, válida por até 400 dias (o FRE é anual). O FRE vem sempre em unidades, então fica fora da harmonização de escala e da âncora na B3 de hoje. Isso evita um fator 1000 por coincidência: a Gafisa, grupada depois, saía com R$ 2 trilhões. Só o P/VPA confere a contagem.
- **Ticker → CNPJ antes de 2018.** O campo de código de negociação do FCA vem vazio de 2010 a 2017, e os arquivos de ITR/DFP trazem o nome atual da companhia mesmo nos anos antigos (Tractebel aparece como ENGIE). **Solução:** casar o nome do pregão do COTAHIST com o nome da época, que vem do FCA geral, entre as companhias com ação em bolsa naquele ano. Casamento único ou, se houver dois, o que casa em mais anos. Ticker de outra raiz que descreve melhor a mesma companhia (mais palavras) fica com ela. Resolveu 20 de 25 (TBLE3, KROT3, HRTP3, AMBV4, CRUZ3, CTIP3, ALLL3, MPXE3…). TNLP4 ficou sem CNPJ, em vez de ser ligado à holding errada. BBTG11 e PARC3, que ficaram sem CNPJ, são financeiras.
- **Emenda entre classes.** Além do renomeado (ELET3 → AXIA3), o motor emenda numa outra classe da mesma companhia se ela abre a até 15% do último fechamento (CPLE6 → CPLE3). Proventos nunca vêm de uma classe não emendada.
- **Yahoo da B3.** Baixadas as séries de todo ticker que aparece nos pools (o primeiro download só pegou os que negociavam no último pregão). 103 de 116 devolvem 404 (deslistados, renomeados e AZUL4).

## 3. Correções feitas no caminho (todas com teste)
- **Queda de 2026-10-26 lida como desdobramento.** O BOVA11 caiu 16% nesse pregão e MGLU3, CYRE3, ASAI3 etc. caíram 45% a 58%, sem recuperar. O detector de saltos do v1.2 leu "desdobramento 2:1" em 19 tickers dos pools. Agora salto detectado em dia de movimento de 8% ou mais do BOVA11 não é desdobramento. **O detector do v1.2 tem o mesmo problema** e o v1.2 está congelado: as base rates técnicas do v1.2 vão ler essa queda como desdobramento quando a recalcularem. Fica o aviso.
- **Salto sem evento.** BRPR3 em 2023 teve grupamentos e uma redução de capital que não estão em nenhuma tabela de eventos (de 6 para 235 num pregão) e saía com +2.697% em 12 meses. Regra: entrada cujo horizonte contém um salto diário acima de 3× (ou abaixo de 1/3), sem evento e sem o mercado andar, fica sem desfecho (`salto_sem_evento`). Isso tirou 51 entradas da B3 (0,3%).
- **Gol e Azul.** A ON sem negociação delas é dezenas de vezes maior que a PN e vale uma fração dela; com o preço da PN, o valor de mercado saía inflado (GOLL4 com R$ 40 bi em 2017). ON sem preço maior que 5× a PN fica sem valor de mercado.
- **Receita de hospitais antes do ASC 606** (`HealthCareOrganizationRevenue`: DVA, ACHC) entrou nas tags. Fora isso, a amostra americana de 2014 tem 96% dos nomes com dado; XOM antes de 2026 continua sem receita (a fusão de CIK de 2026 não traz a tag dela).

## 4. Proventos de deslistadas (decisão 20)
- A validação contra o Yahoo foi feita em 32 sobreviventes, com 2.009 checagens mensais de 2021 a 2026. A primeira versão errava 3,58 p.p. Duas causas corrigidas:
  - o consolidado inclui o que as controladas pagam aos minoritários delas; agora vale a DFC da controladora;
  - as units contam como várias ações (TAEE11 = 3); o fator sai da razão de preço contra a PN.
- Com a data recuada em 45 dias, o erro médio ficou em **1,33 p.p.** (mediana 0,44 p.p.). **Não passa no limite de 0,5 p.p.**, então, como aprovado, as deslistadas ficam sem proventos e com aviso. Os totais anuais batem (PETR4 2022: 14,89 contra 15,17); o que sobra é a data (pagamento por trimestre contra data-ex).
- **Não muda nada:** rodando com os proventos da CVM mesmo assim, as taxas da B3 sobem 0,1 a 0,3 p.p. (W 37,4%, C 36,7%, universo 38,3%). A trilha fica em `entradas_BR_cvm.csv`.
- 18% das entradas da B3 estão sem proventos do Yahoo (7,7% no universo só de sobreviventes). São sobretudo deslistadas, mais JBSS3, BRKM5, BRFS3 e TIMP3, que o Yahoo não serve com o ticker antigo.

## 5. Viés de sobrevivência dos EUA (decisão 19)
- Os screens da B3 foram pontuados de novo só entre as sobreviventes (CNPJ listado hoje, renomeado inclusive), e as duas taxas comparadas **nos mesmos meses**: o pool só de sobreviventes é menor e perde mais meses no corte de 10 nomes.
- Na B3, as sobreviventes foram quase iguais a todas: W 36,5% contra 37,0%, C 36,9% contra 36,8%, universo 38,0% contra 38,6% (todas contra só sobreviventes, p12). Haircut: −0,5 p.p. no W, 0 no C, −0,6 p.p. no universo. Na B3, compra com prêmio conta a favor de quem sai, o que compensa as quebras.
- **Ressalva:** o universo americano histórico é menor no começo (594 emissores elegíveis em 2012, 1.615 em 2026). Os limites de ADTV e preço são nominais, e quem faliu ou foi comprado não está lá. O haircut da B3 cobre isso só em parte.

## 6. Meses com menos de 10 nomes (decidido: manter o corte)
O corte da decisão 17 derruba, na B3:
- **Pool W:** 32 de 166 meses; o primeiro mês com 10 ou mais nomes é 2012-08.
- **Pool C:** 60 de 166 meses; não há nenhum mês de 2015 e 2016.

Os pools da B3 de 2012 a 2018 têm de 6 a 12 nomes porque o universo líquido do v1.2 tinha de 45 a 80 emissores não financeiros.

Opções:
1. **Manter** (é o aprovado). As taxas acima já seguem essa regra.
2. **Juntar o trimestre:** um mês com menos de 10 nomes soma com os dois seguintes. Recupera 2015–2016, mas mistura meses de entrada.
3. **Baixar o corte para 5:** recupera quase tudo, com meses bem mais ruidosos.

**Decisão do Vitor (2026-12-04): manter** (decisão 21 do plano aprovado). Na B3 o pool não difere do universo (seção Resumo), então recuperar meses no W e no C muda pouco a pergunta que importa. O universo da B3 já tem 166 meses.

## 7. O que fica fora ou com aviso
- Ações em tesouraria não saem da contagem do FRE (antes de 2020). O valor de mercado sai um pouco alto, em geral menos de 5%.
- 19 domésticas americanas multiclasse (V, HSY, STZ…), XOM antes de 2026, Gol e Azul.
- 880 entradas da B3 e 8.340 dos EUA têm só o desfecho de 6 meses (horizonte de 12 ainda aberto).
- Ainda não há comando para o recálculo mensal. Hoje são três chamadas (`history.run`, `hist_screens.run`, `baserates.run_all`, no modo histórico de `prices`). O comando entra quando o v2 for ligado ao `desk.py`.

## 8. Testes
46 testes em `tests/test_fundamental.py`, todos passando. Novos nesta etapa:
- proventos da controladora e composição da unit;
- emenda em outra classe;
- nome do pregão contra a denominação da CVM;
- ações do FRE (data de recebimento, sem escala);
- queda do mercado inteiro não é desdobramento;
- salto sem evento deixa a entrada sem desfecho.
