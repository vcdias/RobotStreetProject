# Relatório do domingo 2026-12-06

## Decisões por book

| Book | Decisão | Detalhe |
|---|---|---|
| WB-BR | FAZER NADA | O setup W não disparou em nenhum ativo da B3 nesta semana (0 candidatos no pacote), com BOVA11 5,5% abaixo da MM200. Comprar fora do sinal usaria o EV conservador (não-alvo = −1R), que não chega a +0,2R. Caixa rende 100% do CDI. (melhor rejeitado: nenhum elegível) |
| WB-US | FAZER NADA | Os 14 sinais W têm taxa histórica de 0,16 (tier alto, N 356) ou 0,18 (tier baixo, N 619) nos níveis padrão. O desk.py admission dá EV −0,21R com p = 0,163 e pede p ≥ 0,317 (m=2, R:R 2). Na célula de R:R 1 (p 0,407) o EV é −0,17R e o p mínimo é 0,59. Nenhum candidato tem informação nova que justifique quase dobrar a taxa histórica. (melhor rejeitado: CSCO (tier alto, large cap, menor custo): p base 0,163 (N 356) contra p mínimo de admissão 0,317; EV −0,21R.) |
| CM-BR | FAZER NADA | Com o BOVA11 abaixo da MM200, apenas 4 candidatos C na B3 e semana de risco macro binário concentrado (Copom e FOMC em 09/12, IPCA de novembro em 11/12, PIB do 3T26 em -0,4% e ruído fiscal), nenhum ativo justifica um p honestamente calibrado capaz de superar o piso de EV +0,2R sem inflar a probabilidade além do topo do IC 90% das células históricas. Manter 100% do caixa remunerado a 100% do CDI (13,75% a.a.) preserva capital e calibração. (melhor rejeitado: WEGE3 (fechamento R$49,59, ATR14 R$1,5521, tier alto; RI WEG indica 4T26 apenas para fev/2027): melhor candidata pela receita dolarizada (62,5% externa) e ROIC de 33,2%, mas a base rate C/BR/abaixo_MM200/alto em m=2,0/k=2,0 é 0,232 (N=168, IC 90% 0,170–0,300) e exige p ≥ 0,315 para EV ≥ +0,2R (ou p ≥ 0,615 em m=1,5/k=1,0 contra base rate 0,477); com compressão de margem no 3T26 (cobre e tarifas nos EUA) e risco de evento da Super Quarta, meu p calibrado (~0,28–0,29 em m=2/k=2) não atinge o corte.) |
| CM-US | FAZER NADA | nenhum ticket passou no final check (melhor rejeitado: ABBV) |

## Tickets

| Ticket | p base | Δp macro | p pré | p_critico | p pós | p_critico final | EV | Situação |
|---|---|---|---|---|---|---|---|---|
| 2026-12-06-CM-US-ABBV | 0.58 | 0.03 | 0.61 | 0.5 | 0.55 | 0.5 | 0.112 | passed: EV 0.112 < 0.2 |
| 2026-12-06-CM-US-KO | 0.58 | 0.03 | 0.61 | 0.49 | 0.61 | 0.49 | None | withdrawn |

## Consenso

- CONS-US: 2026-12-06-CM-US-ABBV — passed, p_cons 0.525, EV 0.058 (EV 0.058 < 0.2)

## Posições abertas

- Nenhuma.

## Outlook e previsões

### Wharlie Bunger

- **BR:** BOVA11 fechou sexta (04/12) em 167,55, 5,5% abaixo da MM200 (177,36), depois de cair da máxima de 60 pregões em 205,55 até 161,49 (fonte: desk.py bars BOVA11, COTAHIST). A volatilidade de 60 pregões está alta (desvio diário de 2,6%), e o setup W não disparou em nenhum ativo da B3 na semana. Regime de baixa: sem tendência a seguir, o padrão é ficar em caixa rendendo CDI.
- **US:** SPY fechou em 728,08, 0,9% abaixo da MM200 (734,65), depois de recuperar de 689,81 em 20/11 (fonte: desk.py bars SPY). O VIX fechou em 21,67, vindo de 35,89 no último mês (desk.py bars ^VIX). O mercado está na fronteira do regime, com 14 sinais W, todos com taxa histórica entre 0,16 e 0,18 na célula abaixo_MM200.
- Previsão 2026-12-06-WB-P1 (p = 0.62, até 2026-12-31): SPY fecha acima da própria MM200 de 200 pregões em pelo menos um pregão até 31/12/2026 (fonte: desk.py bars SPY, close)
- Previsão 2026-12-06-WB-P2 (p = 0.3, até 2026-12-30): BOVA11 fecha acima da própria MM200 de 200 pregões em pelo menos um pregão até 30/12/2026 (fonte: desk.py bars BOVA11, COTAHIST)
- Previsão 2026-12-06-WB-P3 (p = 0.45, até 2026-12-31): VIX (^VIX no Yahoo) fecha acima de 25 em pelo menos um pregão até 31/12/2026
- Memory review: Primeiro ciclo do desk: não há post-mortems. O que fica para o processo: a taxa histórica do setup W no regime abaixo da MM200 é baixa (0,16 a 0,18 nos níveis padrão m=2, R:R 2, N 356 e 619 nos EUA), e o desk.py admission pede p mínimo de 0,317. Não vou inflar p para passar na admissão: sem sinal com informação específica que justifique +15 pp, a decisão é FAZER NADA.

### Carren Muffet

- **BR:** O mercado brasileiro entra na semana em regime defensivo, com o BOVA11 abaixo da MM200 (fechamento em R$167,55), após a contração de 0,4% do PIB do 3T26 e a cautela com o pacote fiscal no Congresso. O evento central é a Super Quarta de 09/12, com a 283ª reunião do Copom (8–9/12), onde o consenso aponta manutenção da Selic em 13,75% a.a. após a interrupção do ciclo de cortes em novembro, seguida pelo IPCA de novembro em 11/12. Esse binômio de juro real alto e incerteza fiscal pressiona cíclicos domésticos alavancados e reforça o custo de oportunidade do caixa rendendo 100% do CDI, favorecendo seletividade extrema e receitas dolarizadas.
- **US:** Nos EUA, o SPY opera abaixo da MM200 (fechamento em US$728,08; ATR14 de US$15,57) e o VIX fechou acima de 21 após forte realização em tecnologia/IA na sexta-feira (04/12), combinada com payroll de novembro negativo (-6 mil vagas) e desemprego em 4,0%. A semana concentra dois gatilhos binários: a reunião do FOMC em 8–9/12 (decisão e dot plot de 2027 na quarta, com o mercado precificando alta de 25 bps da faixa de 3,75%–4,00% para 4,00%–4,25%) e o CPI de novembro na quinta (10/12). Diante do choque de volatilidade em mega-caps de tecnologia e da tensão entre atividade desacelerando e inflação persistente, o fluxo institucional rotaciona para setores defensivos de geração de caixa previsível, como Health Care e Consumer Staples.
- Previsão 2026-12-06-CM-P1 (p = 0.85, até 2026-12-09): Copom mantém a taxa Selic em 13,75% a.a. na reunião de 8–9/12/2026
- Previsão 2026-12-06-CM-P2 (p = 0.82, até 2026-12-09): FOMC eleva a faixa-alvo dos Fed Funds em 25 bps (para 4,00%–4,25%) na reunião de 8–9/12/2026
- Previsão 2026-12-06-CM-P3 (p = 0.35, até 2026-12-31): Índice VIX fecha acima de 25,00 em pelo menos um pregão entre 07/12/2026 e 31/12/2026
- Memory review: Ciclo inaugural (0 trades fechados e matriz Decisão × Resultado zerada). Sem lições históricas próprias ainda, o foco de processo nesta primeira semana é ancorar rigorosamente na taxa histórica da célula no regime abaixo_MM200, não inflar p acima do plausível apenas para ultrapassar o piso de EV +0,2R, respeitar o carrego de 100% do CDI no caixa BR quando não houver assimetria clara e dosar a exposição inicial em US diante de FOMC e CPI.

## Baseline Mecânico desta semana

- MEC-C-BR: AZEV3 — ordem (p 0.1538, EV -0.224)
- MEC-C-BR: ORVR3 — ordem (p 0.2321, EV -0.018)
- MEC-C-BR: WEGE3 — ordem (p 0.2321, EV -0.018)
- MEC-C-BR: RENT3 — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: IOT — ordem (p 0.1629, EV -0.206)
- MEC-W-US: CALY — ordem (p 0.1826, EV -0.154)
- MEC-W-US: TNGX — ordem (p 0.1826, EV -0.154)
- MEC-W-US: LNG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: ETON — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: TKO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: PTRN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: FLYW — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: SPHR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: CVLT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: ALG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: ICLR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: CSCO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-W-US: CSTL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: GME — skipped: resultado em 2026-12-08 dentro do blackout
- MEC-C-US: KFY — skipped: resultado em 2026-12-08 dentro do blackout
- MEC-C-US: PRU — ordem (p 0.1823, EV -0.146)
- MEC-C-US: PYPL — ordem (p 0.1823, EV -0.146)
- MEC-C-US: HHH — ordem (p 0.204, EV -0.09)
- MEC-C-US: BR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: JNJ — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CUZ — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: DFAT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: TRIN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: BLKB — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: HG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: EQH — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: XLF — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: TTAN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ECPG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: RDNT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SONY — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: MET — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: DAL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: HCA — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: VIG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: HSIC — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CPK — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SBH — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: DSGX — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CNC — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: XRT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: LYFT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: PLGO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CRBG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SVV — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: QTWO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: IWX — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AGYS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SLG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AAPL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: PVAL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CTAS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ARHS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: THG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ACGL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: XYZ — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AVY — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: KO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CAKE — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CNO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ADSK — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: UHS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: FELV — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: IWD — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: VFC — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ICUI — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: VONV — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: RACE — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: MDT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: HZN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: JAVA — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: RLI — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: IYF — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: LNC — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: LAMR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: KOF — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: IHI — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: RHI — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AEO — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: APA — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: LGND — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AFG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CNMD — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SOLV — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SYNA — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: EPAC — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: BNY — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AIG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: BANR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: TRU — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AMP — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AMPH — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: BLK — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: BGC — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: VOYA — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: WCN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AFL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: KDP — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SWKS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: NTRS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: RJF — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: RGA — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: KMPR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CNK — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: UTHR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: PGR — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ABT — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AVLV — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: BEN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ZLAB — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: ABBV — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: HGTY — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: CXM — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: DLN — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: LVHI — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: AXS — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: PFG — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: EWL — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: SUZ — skipped: fora do sorteio (máximo de 3 ordens por semana)
- MEC-C-US: VFH — skipped: fora do sorteio (máximo de 3 ordens por semana)

## Steelman e updates

- **2026-12-06-CM-US-ABBV** — steelman: O salto de 24/11 (+4,1%, de 288,45 a 300,28) foi devolvido inteiro em cinco pregões, até 284,83 em 01/12, e a máxima do pico nunca foi retestada (desk.py bars ABBV). A mínima de 19/11 em 279,88 fica só 0,26% acima do stop de 279,15, e a MM50 (283,75) está 2,0% abaixo do fechamento. Com desvio diário de 1,32% (60 pregões), uma perda da MM50 seguida de reteste de 279,88 basta para tocar o stop, e um reteste de mínima recente tende a furá-la por alguns centavos. | update: revise — O red team mostrou via barras históricas que o salto de 24/11 (+4,1%, de 288,45 a 300,28) foi devolvido integralmente em cinco pregões até 284,83 em 01/12 sem reteste da máxima (deixando o alvo em 300,80 acima de resistência não retestada), e que a mínima de 19/11 em 279,88 fica apenas 0,26% acima do stop em 279,15, com MM50 (283,75) a 2,0% do fechamento (289,55) e desvio diário de 1,32% (60 pregões). Esse risco estrutural de violação do stop e resistência logo abaixo do alvo anula o prêmio específico de +0,055 sobre a base rate interpolada (~0,525), reduzindo p_base de 0,58 para 0,52 e p de 0,61 para 0,55 (mantendo dp_macro de +0,03).
- **2026-12-06-CM-US-KO** — steelman: O stop em 93,00 fica exatamente na mínima dos últimos 20 pregões (93,00; desk.py bars KO), então qualquer reteste desse fundo que imprima um centavo abaixo dispara a saída. A queda de 01/12 foi de −2,0% (95,94 para 93,98), cerca de 4 vezes o dividendo de US$0,53 (0,55% do preço), então a maior parte não foi ajuste mecânico da data-ex. Desde a máxima de 99,48 em 16/11 as máximas vêm descendo (98,09, 97,62, 97,59), e com desvio diário de 1,16% o stop está a apenas 2,4 desvios do fechamento. | update: withdraw
