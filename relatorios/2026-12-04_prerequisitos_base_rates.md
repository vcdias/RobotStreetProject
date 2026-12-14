# Pré-requisitos das base rates de 12 meses: universo histórico e SEC Financial Statement Data Sets (2026-12-04)

## Resumo
- **SEC Financial Statement Data Sets carregados** (43 trimestres, 2016T1 a 2026T3; 265.038 filings 10-K/10-Q). Completam o `companyfacts` só nos filings que ele perdeu. CLX, CAH, URI e XOM voltaram a ter TTM até 2026-09-30; DUK, NEE e SO ganharam o 2º trimestre. O 3º trimestre das utilities só chega com o arquivo de 2026T4, que a SEC publica em janeiro.
- **XOM resolvido**: a ExxonMobil virou holding nova (CIK 2115436) em 2026, e o histórico está no CIK antigo (34088). Uma tabela de antecessores emenda os dois. A mesma busca achou NWN (2018) e SWX (2017). O histórico do CIK antigo só vale até o primeiro filing da holding nova, porque a antiga continua entregando como subsidiária.
- **Universo histórico da B3, mês a mês, de 2021-01 a 2026-11** (71 meses, de 95 a 143 elegíveis por mês), com deslistadas e tickers antigos. Tabela de aliases: 195 tickers ativos, 23 renomeados (ELET3→AXIA, EMBR3→EMBJ, VIIA3→BHIA…), 29 deslistados e 1 sem CNPJ (BRPR3).
- **Universo histórico dos EUA, mês a mês, de 2021-01 a 2026-11** (71 meses, de 1.099 a 1.817 elegíveis por mês). Começa em 2021, como a B3: o cache do Yahoo do v1.2 só tem barras desde 2020 para quase todos os ativos. Só tem os ativos listados hoje: a SEC dá os demonstrativos das deslistadas, mas não há preço delas. O plano aprovado já prevê isso: haircut de sobrevivência medido na B3, como no v1.2.
- **Quatro defeitos achados no caminho e corrigidos.** Raiz de ticker reaproveitada na B3 (EMBR hoje é outra empresa). FCA da CVM falho de ano a ano. Âncora de ações que falhava em data passada. Tag de receita das utilities.
- **Screen histórico da B3 rodado nos 71 meses**: 95,3% dos emissor-meses com score. Pool W com 15 a 21 nomes, Pool C com 13 a 19. 9% dos lugares nos pools (178 de 1.928) são de tickers hoje deslistados ou renomeados (Atacadão, Arezzo, Intermédica, Lojas Americanas, Marfrig, Embraer como EMBR3…): é o tamanho do viés que o universo de sobreviventes teria. Nos EUA, um teste em 2023-06-30 deu 98% com dados.
- **O screen de hoje não mudou na B3** (mesmos pools W e C). Nos EUA, os Data Sets devolveram 21 empresas ao score (20 utilities que estavam com `dados_velhos`, mais HUN): Pool W de 216 para 222, Pool C de 201 para 206. Nos pacotes de 50, só uma troca: MPC entra e IDCC sai do C. O CSV `US_2026-12-04.csv` foi regravado.
- Testes: 36 de 36 passam (7 novos). Nada foi commitado. Nenhum arquivo congelado do v1.2 mudou; o cache de preços do v1.2 só é lido.

## O que foi construído

| Peça | Arquivo | O que faz |
|---|---|---|
| Data Sets da SEC | `desk/fundamental/fsds.py` | Baixa os ZIPs trimestrais da DERA e guarda só 10-K/10-Q, valores sem dimensão, da própria registrante, nas tags que o `edgar.py` usa (banco local `fsds.sqlite`, 2,4 GB, mais 3,8 GB de ZIPs; tudo regenerável). Devolve as linhas no formato do `companyfacts`. |
| Fusão no EDGAR | `desk/fundamental/edgar.py` (`load`) | `companyfacts` + os filings que só os Data Sets têm, por número de accession (nada é substituído), + o histórico de registrante antecessora (`PREDECESSORS`). |
| Universo histórico | `desk/fundamental/history.py` | Regras do universo do v1.2 (preço, ADTV20 de lote + fracionário, 20 pregões, 1 ano de histórico, vetos) aplicadas no último pregão de cada mês. Saída em `fundamental/universe_hist/`. |
| Aliases e setores da B3 | `fundamental/universe_hist/aliases_BR.csv`, `b3_setores_hist.json` | Ticker histórico → CNPJ → raiz de hoje. Setor da B3 pelo código CVM (responde também para deslistadas com registro ativo) e, se a B3 não responde, o setor do cadastro da CVM traduzido. |
| Screens no passado | `screens.run(..., hist=True)` | Lê o universo histórico. Nos EUA, sem a referência de valor de mercado da Nasdaq (não existe no passado). |

## Decisões de método (minhas, para você revisar)
1. **Janela: 2021-01 a 2026-11 nos dois mercados (71 meses).** O cache de preços do v1.2 tem a B3 contínua desde 2020, e no Yahoo quase todos os ativos também começam em 2020. O universo pede 1 ano de histórico. O último mês com desfecho de 12 meses fechado é 2025-11, então ficam 59 meses de entradas. Os Data Sets da SEC vão até 2016, e a CVM até antes disso. Para alongar a janela faltam preços: os COTAHIST anuais de 2011 a 2019 na B3 e barras mais antigas do Yahoo nos EUA, num banco próprio do v2. Não fiz porque não estava no pedido.
2. **Escala das ações na B3 (unidades × milhares) decidida pela série inteira.** A unidade em que a companhia publicou é formato, não informação de mercado. A contagem usada em cada data continua sendo a do documento publicado até ela. Antes, um screen de 2021 comparava o documento de 2021 com a contagem de hoje da B3, e qualquer emissão ou grupamento no meio tirava o valor de mercado: 23 nomes em 2021-06, quase todos em crise (Marisa, Via, Gafisa, Light). Tirá-los seria viés de sobrevivência. Agora:
   - screen de hoje (até 45 dias): a mesma âncora estrita de antes, na contagem da B3 (−15% a +20%);
   - screen histórico: a âncora só decide a unidade, com a mesma janela da harmonização (≈3×). Se nem assim bate (grupamento fora da tabela de eventos), a unidade sai do P/VPA na data do documento, entre 0,05 e 40 (faixa de menos de 1000×, então só uma escala cabe);
   - companhia fora da B3 hoje: só o P/VPA.
   Sobram sem valor de mercado as que têm patrimônio negativo e grupamento fora da tabela (AZUL4, GOLL4).
3. **Data Sets só completam, nunca substituem.** Onde o `companyfacts` tem o filing, vale ele. Nos Data Sets o início do período não vem (só o fim e o número de trimestres): é estimado pelo mês e encaixado no início conhecido mais próximo da mesma empresa (até 10 dias).

## Defeitos achados no caminho
1. **Raiz de ticker reaproveitada na B3.** A lista de empresas da B3 de hoje diz que `EMBR` é a Embrast e `ENAT` é a Enauta Energia. No passado, EMBR3 era a Embraer (hoje EMBJ3) e ENAT3 a Enauta Participações. Um screen de 2022 carregaria o balanço da empresa errada sem nenhum erro. **Correção:** a raiz da B3 só vale se aquele CNPJ entregou ITR/DFP no período; senão vale o ticker no FCA da CVM (`cvm.resolve`). Não muda nada no screen de hoje.
2. **FCA falho de ano a ano.** Ver a cobertura abaixo: a busca do ticker agora olha todos os anos do FCA desde 2017.
3. **API da B3 responde vazio para raiz deslistada**, e o loader quebrava. Agora fica sem contagem (e vai para o P/VPA).
4. **Receita das utilities.** DUK e NEE publicam a receita total em `RegulatedAndUnregulatedOperatingRevenue`, que não estava na lista, e nos relatórios combinados as tags genéricas só vêm abertas por subsidiária. A tag entrou na lista, depois das genéricas.

## Cobertura do screen histórico da B3 (71 meses)
| | Emissor-meses | % do total |
|---|---|---|
| Com score (`ok`) | 6.857 | 95,3% |
| Último trimestre com mais de 200 dias (`dados_velhos`) | 121 | 1,7% |
| Sem valor de mercado | 111 | 1,5% |
| Sem dados na CVM (`sem_dados`) | 88 | 1,2% |
| Sem CNPJ (só BRPR3) | 18 | 0,3% |

- **Sem valor de mercado:** AZUL4 (51 meses) e GOLL4 (36) têm patrimônio negativo e grupamento fora da tabela de eventos, então nem a B3 nem o P/VPA decidem a unidade. CMIN3 (12): o P/VPA dá 44, acima da faixa. RCSL3 (10) e VIVR3 (2).
- **Por ano:** a cobertura vai de 93,7% em 2021 a 98,8% em 2026. Os meses antigos perdem mais nomes por documento antigo na CVM.
- **Nenhum nome de pool ficou sem setor:** 83 setores vieram da B3 pelo código CVM, 30 do cadastro da CVM, e só BRPR3 ficou sem.
- **Na primeira rodada, quatro tickers ficavam sem CNPJ** (MRFG3 em 56 meses, ELET3 em 12, BKBR3 em 5, BRPR3 em 18). O FCA da CVM é falho de ano a ano: ELET3 some em 2021, e MRFG3 só aparece em anos antigos. Ticker → companhia é identidade, não informação de mercado, então a busca agora olha o FCA de todos os anos desde 2017, do mais próximo para fora. Sobrou só BRPR3.

**Teste nos EUA (2023-06-30):** 1.045 emissores, 98% com dados. Pool W com 161 nomes, Pool C com 147, 50 nos dois. O pacote C tem 17 nomes de Energy (34%, abaixo do teto de 35%).

## O que ainda falta antes de calcular as base rates
- **Retorno total com proventos das deslistadas** (o desfecho do plano é retorno total contra BOVA11/SPY). O COTAHIST não tem proventos, e os eventos do v1.2 só cobrem quem existe hoje. Também falta tratar a saída de quem foi comprado ou fechou o capital (preço da OPA, troca de ações).
- **Encadear preço de ticker renomeado** (ELET3 até a troca, AXIA3 depois). A tabela de aliases já dá o par.
- **Valor de mercado point-in-time da multiclasse americana.** No universo histórico, por mês, ~180 ativos líquidos ficam sem valor de mercado calculado com a SEC. Conferi novembro de 2026: quase todos são estrangeiras com 20-F/40-F (TSM, ASML, NVS, TM: 164 das 195 que estão no universo de hoje), que o plano já exclui dos screens. Das domésticas, ~19 são multiclasse sem contagem única de ações (V, HSY, STZ, COKE, UHAL.B, WMG, BELFB, GEF…) e ficam fora do histórico, mas estão no screen de hoje (que usa a Nasdaq).
- **Setor por SIC nos EUA**: o universo histórico usa o setor da Nasdaq de hoje, que erra (PM, MO e MMM como Health Care).
- **3º trimestre de 2026 das utilities** chega no arquivo 2026T4 dos Data Sets (janeiro). Os arquivos mensais "Financial Statement and Notes" já têm até novembro, mas são outro formato e ~10× maiores. Não vale para a base rate, só para o screen de hoje.
