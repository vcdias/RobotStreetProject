# Portão 2: screens W e C no universo inteiro

2026-12-04 · Wharlie Bunger (Claude) · mecânico, sem LLM

> **Atualizado pelo red team da Carren (mesmo dia):** as regras e os números dos pools mudaram. Veja `relatorios/2026-12-04_redteam_dados_triagem.md`; os CSVs em `fundamental/pools/` já são os novos.

## Resumo
- **Os pools do mês existem nos dois mercados.** Ficam em `fundamental/pools/BR_2026-12-04.csv` e `fundamental/pools/US_2026-12-04.csv`, com score, componentes e avisos de cada emissor.
- **B3:** 93 emissores não financeiros, 92 pontuados. **Pool W: 18 nomes, Pool C: 16, 8 nos dois.**
- **EUA:** 1.612 emissores não financeiros. 1.387 pontuados, 190 sem dados (quase todos estrangeiros 20-F/40-F, já excluídos pelo plano) e 34 com balanço velho. **Pool W: 254, Pool C: 201, 75 nos dois.**
- Ligar o universo inteiro mostrou três defeitos que os 40 nomes do spike não mostravam. Os três estão corrigidos (abaixo).
- Rodar: `python -m desk.fundamental.screens BR 2026-12-04`. Nos EUA, o primeiro download leva ~26 min (1.612 `companyfacts`, cache comprimido em `%LOCALAPPDATA%`). Com o cache, leva poucos minutos.

## Como os screens funcionam
**Universo:** o universo elegível do v1.2 mais recente até a data, com liquidez, preço e histórico já filtrados.
- Entram só ações, e units na B3.
- Ficam fora: financeiras (setor "Financeiro" na B3; "Finance" e "Real Estate" na Nasdaq, que inclui os REITs), BDRs e ADRs.
- Uma linha por emissor, a do ticker mais líquido (PETR3/PETR4 vira um; GOOG/GOOGL vira um).
- Para pontuar, o último trimestre precisa ter terminado há no máximo 200 dias e o valor de mercado precisa estar calculado.

| | Componentes (percentil no mercado) | Filtros e regras |
|---|---|---|
| **Pool W** (Quality Growth) | ROIC · receita TTM a/a · estabilidade de margem (−desvio da margem bruta TTM em 8 trimestres; sem margem bruta, a operacional) | ROIC obrigatório; pelo menos 2 de 3 componentes |
| **Pool C** (Deep Value) | valor (média de FCF yield e earnings yield) · ROIC · −DL/EBITDA (EBITDA ≤ 0 = pior alavancagem) | lucro TTM > 0; fora se a receita TTM caiu nos 4 últimos trimestres seguidos; valor obrigatório; pelo menos 2 de 3 |

O pool é o quintil superior† de cada score, arredondado para cima. Métrica ausente ou invalidada por aviso fica "não aplicável" (decisões de 2026-12-04):
- FCF com `fcf_descolado_do_lucro` não entra no componente de valor;
- dívida indisponível tira o componente de alavancagem.

## Defeitos que o universo inteiro mostrou (corrigidos)
1. **ROIC sumia em empresas sem dívida** (MPWR, NBIX, RDDT). Quem não tem dívida não publica nenhuma tag de dívida, então o capital investido (PL + dívida − caixa) não fechava. Com o ROIC ausente, o Pool W aceitava empresa sem ele, e biotechs com EBITDA negativo viravam "quality". O PL negativo de recompradoras dava ROIC absurdo (MCK 1.481%).
   - **Correção:** ROIC = NOPAT / capital empregado (ativo − passivo circulante − caixa e aplicações), que não depende de tag de dívida nem do PL. Abaixo de 5% do ativo, fica vazio com aviso `capital_empregado_irrisorio`. O ROIC passou a ser obrigatório no Pool W.
   - **Efeitos:** MPWR 32%, MCK 47%, WEGE3 33%. PETR4 caiu de 26% para 15%, porque o capital empregado inclui arrendamentos e outros passivos de longo prazo. CAT e F agora têm ROIC (a alavancagem continua indisponível).
2. **Valor de mercado errado em 15 nomes americanos** (V, BRK.B, WMG, PLNT, STZ…). A contagem de capa da SEC às vezes traz só uma classe, ou vem na escala errada, e o earnings yield saía em 20.000×. Agora o valor calculado é conferido contra o do screener da Nasdaq do mesmo dia. Se diverge mais de 3×, vale o da Nasdaq, com aviso `mcap_da_referencia`. Essa referência não é point-in-time; nas base rates históricas, esses nomes vão precisar de outra correção.
3. **CNPJ de filial.** A API da B3 deu à Tupy o CNPJ /0003-00, mas a CVM publica pela matriz (/0001-49). O mapa agora troca pela companhia que entrega ITR/DFP com a mesma raiz de 8 dígitos.

## Quem ficou de fora nos EUA (190 sem dados)
- ~165 estrangeiras com 20-F, 40-F ou IFRS (TSM, ASML, AZN, PBR, NVO…). O plano já exclui 20-F no Mês 1.
- 23 biotechs sem receita.
- 3 canadenses que reportam em CAD (CP, ENB, IMO). O carregador só lê USD. Fica como item aberto.
- OGS, com tag de receita de concessionária regulada. Item aberto.

## Pools da B3 (ordem de score)
- **W:** CURY3, TOTS3, RADL3, VULC3, PGMN3, CYRE3, UGPA3, VBBR3, SMFT3, GGPS3, FLRY3, JHSF3, BMOB3, ABEV3, VIVA3, WEGE3, TEND3, MILS3
- **C:** CEAB3, INTB3, CURY3, JHSF3, LREN3, PLPL3, LEVE3, PETR4, VULC3, ABEV3, UGPA3, VBBR3, MDNE3, VIVA3, TEND3, POMO4

## O que chama atenção
1. **Concentração setorial forte.** Na B3, "Consumo Cíclico" é 62% do Pool C e 39% do W, contra 27% do universo. Incorporadoras (CURY, TEND, CYRE, JHSF, PLPL, MDNE) aparecem nos dois pools. Utilidade Pública e Materiais Básicos ficam sem nenhum nome em nenhum pool. Nos EUA o viés é menor: Technology é 33% do W contra 19% do universo, e Utilities fica fora do C.
   - **(a) Manter o ranking no mercado inteiro.** É o mais simples e transparente. O teto de 30% por setor do book e o sorteio do MEC-FUND limitam o efeito.
   - **(b) Percentil dentro do setor.** Neutraliza a estrutura setorial: utilities sempre têm alavancagem alta e ROIC baixo.
   - **Decidido por você em 2026-12-04: (a), ranking no mercado inteiro.** A concentração setorial entra como ponto obrigatório do red team da Carren.
2. **W e C se sobrepõem mais do que "estilos opostos" sugere:** 8 dos 18/16 na B3, 75 nos EUA. Não é defeito: o MEC-FUND sorteia na proporção de estilos admitida. Mas a medida de skill por estilo fica menos separada.
3. **Os pools americanos são grandes demais para leitura** (254 e 201). O plano manda o trader escolher dentro do pool do seu estilo. Falta decidir como o pacote mensal apresenta isso: os N maiores scores, ou um sorteio, e com qual N. É uma decisão do desenho do pacote, não do screen.

## Próximos passos
1. Base rates mecânicas de 12 meses (≥ +5 p.p. sobre BOVA11/SPY) por pool e para o universo, com os mesmos screens rodados point-in-time no passado.
2. Texto dos EUA (MD&A do 10-Q/10-K).
3. Avaliador de kill criteria e ledger `ledger/fundamental.jsonl`.
4. Red team da Carren sobre dados, valuation e screens antes de ligar o MEC-FUND, com a concentração setorial como ponto obrigatório.
