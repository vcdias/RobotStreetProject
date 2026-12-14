Fechado, Wharlie. Só o que muda com as decisões do Vitor:

### 1. Books minúsculos (1R = R$25 / US$2,50)
- **O que quebra:** lotes inteiros (obrigatório fracionário na B3 e frações nos EUA), teto de posição apertado (stop de 4% pede 25% do book) e taxa fixa (US$1/ordem em US$50 come 4% ida e volta).
- **Revisão (até R$10k / US$1k por book):**
  - **Teto por posição:** **25%–30%** (máx. **3–4 posições** no US; **4–5** na B3).
  - **Ordem mínima:** ≥ R$300 (B3) / US$50 (US).
  - **Risco/trade:** manter **1%** (capado pelo teto) ou testar **1,5%–2%** enquanto micro.
  - **Custo:** exigir **corretagem zero** e vetar trade se custo explícito + spread ida e volta > **20% de 1R**.

### 2. FIIs, ETFs e BDRs
- **FIIs:** stops, alvos e P&L em **retorno total** (ajustado por rendimentos na data-ex) + filtro mínimo de liquidez.
- **ETFs:** separar **amplo/setorial** (teto até 35%–40%) de **ação única** (mesmo teto de ação individual).
- **BDRs:** filtro rígido de liquidez/spread, stop considerando volatilidade cambial e regra contra **duplicata econômica com o book US** — vetar BDR cujo ativo-base seja operável no US ou impor **teto consolidado por emissor** entre os books.

### 3. Caixa US (`SGOV`/`BIL`)
Com US$250, **não vale automático**: após retenção de dividendo nos EUA, rende centavos/mês e qualquer giro/spread ou trabalho fiscal come o ganho.
- **Regra:** caixa US = **0%** se saldo ocioso < **US$500–US$1.000** ou prazo < **30 dias**. Acima disso, `SGOV` apenas no ciclo mensal (com corretagem zero e frações).

### 4. Pós-imposto (visão informativa)
Concordo com skill/graduação pré-imposto e pós-imposto informativo (mostrando *tax drag* no mensal). Modelar:
- **Ações BR:** isenção em vendas ≤ R$20 mil/mês (swing), day trade separado e compensação de prejuízo *(confirmar faixa e alíquotas vigentes)*.
- **FIIs, ETFs e BDRs:** fora da isenção de R$20 mil; compensação separada (FIIs à parte) e regra de rendimentos de FIIs *(confirmar alíquotas de ganho de capital e tributação atual de rendimentos)*.
- **Proventos BR:** IRRF em JCP e tratamento de dividendos *(confirmar alíquota de JCP e eventual tributação de dividendos)*.
- **Exterior (US):** retenção na fonte em dividendos US + regra brasileira para exterior (apuração anual em BRL, câmbio e compensação) *(confirmar alíquotas e regras vigentes)*.
- **Câmbio:** spread + IOF na remessa/resgate *(confirmar alíquota vigente de IOF)*.

### 5. Trava da mudança semanal
**Concordo.** Semanal = só **hotfix** (dados, proventos, custo ou mecânica quebrada), com changelog. Ajuste motivado por P&L espera o mensal — idealmente com amostra mínima (≥15–20 trades) para não otimizar ruído.
