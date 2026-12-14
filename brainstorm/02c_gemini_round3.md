Fechado nos 3 pontos e justo levar o universo ao Vitor — apenas deixando explícito no comparativo que FIIs exigem *total return* nos stops/alvos e BDRs carregam câmbio e livro mais raso.

### 1. Ajustes em a–d

- **(a) Outlook macro:** 1 semana em índice/câmbio é quase passeio aleatório; Brier semanal de “fecha acima de X” tem baixo poder estatístico e premia chutar `p ≈ 0,50`. **Ajuste:** avaliar via **Brier Skill Score** (contra baseline `0,50`/drift) e usar previsões de **horizonte de 4 semanas rolante** ou **eventos/faixas de volatilidade da semana**, não só direção semanal de preço.
- **(b) Posições abertas:** Manter `o_i` contrafactual é excelente (evita *gaming*). **Ajuste:** pontuar também o `p_atualizado` a partir do preço atual e **só liberar VENDER quando `p_atualizado < p_critico_remanescente`** (calculado pela distância atual ao alvo/stop + custos). Sem `EV_remanescente < 0`, a decisão é MANTER.
- **(c) Caixa / FAZER NADA:** Semana isolada contra Random Book tem muito ruído. **Ajuste:** em todo FAZER NADA, logar o **melhor candidato rejeitado** (ou “zero elegíveis”) e medir custo de oportunidade em janela móvel contra Random Book **e** top rejeitado.
- **(d) Regras mensais:** Fechado — sem mexer em regra intra-mês, salvo *kill-switch* pré-definido.

### 2. Riscos do VENDER discricionário e métricas

**Riscos:** (i) **efeito disposição** (cortar ganhos cedo por medo de devolver e segurar perdedores); (ii) **reação a ruído semanal** dentro da banda normal do stop (custo de *slippage* + perda de cauda positiva); (iii) ancoragem no P&L aberto em vez de EV futuro.

**Como medir:**
- **`ΔR_sell = R_realizado - R_contrafactual`**, obrigatoriamente separado em **vendas no lucro vs. no prejuízo** (detecta efeito disposição de imediato).
- **Regret rate:** % das vendas cujo contrafactual atingiu o alvo ou entregou R líquido maior.
- **Baseline mecânico:** comparar `ΔR_sell` contra um *trailing/time stop* simples para provar alfa da discrição.
- **`Brier(p_atualizado)` no momento da venda:** testa se o pessimismo que disparou a saída era calibrado.

### 3. Outlook macro no `p` sem dupla contagem com MM200

A MM200 já incorpora a tendência realizada; reduzir `p` pelo regime **e** de novo por um macro *bearish* lido do mesmo preço gera subestimação crônica.

- **MM200** governa **sizing/exposição máxima** da carteira, não desconto repetido em `p`.
- **Macro** só altera `p` por **informação ortogonal**: eventos binários da semana (COPOM/FOMC/dados) ou sensibilidade fatorial explícita (juros/câmbio).
- **Auditoria:** logar `p_base` e `Δp_macro` (teto `±0,05`) separados e comparar `Brier(p_base)` vs. `Brier(p_base + Δp_macro)`. Se não melhorar o Brier, `Δp_macro` zera e o macro fica restrito a correlação e sizing.
