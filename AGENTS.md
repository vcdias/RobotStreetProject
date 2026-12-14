# AGENTS.md — RobotStreetProject

> **Ponto de entrada canônico para agentes de IA neste repositório** (Claude Code, Gemini / Antigravity, Codex e outros).
> No repositório original, `CLAUDE.md` e `GEMINI.md` são ponteiros para este arquivo, e as regras gerais do workspace ficam um nível acima (fora desta versão pública).
> **Última atualização:** 2026-12-08

---

## 1. Propósito & Documentos Canônicos

Laboratório de decisão sob incerteza com dois traders de IA operando books fictícios (nenhum dinheiro real se move aqui; não é recomendação de investimento).

Leia os documentos canônicos conforme a frente em que for atuar:

| Frente | Documento Canônico | CLI / Código | Dados & Ciclos |
|---|---|---|---|
| **Swing Trade** | `RULEBOOK_v1.2.md` | `desk.py`, `desk/` | `universe/`, `base_rates/`, `cycles/`, `ledger/`, `reports/`, `relatorios/` |
| **Fundamentalista** | `FUNDAMENTAL_FRONT_v2_APROVADO.md` *(histórico: `FUNDAMENTAL_FRONT_v2_PLAN.md`)* | `fund.py`, `fundamental/` | `cycles_fund/`, `reports/` |
| **Testes & Scripts** | — | `tests/`, `scripts/` | `requirements.txt`, `requirements-fundamental.txt` |

---

## 2. Divisão de Papéis (Multi-IA)

| Papel | Nome | IA | Estratégia / Responsabilidade |
|---|---|---|---|
| **Trader A** | **Wharlie Bunger** | Claude (Claude Code) | Tendência / momentum (`WB-BR`, `WB-US`) |
| **Trader B** | **Carren Muffet** | Gemini (Antigravity) | Reversão à média dentro de tendência (`CM-BR`, `CM-US`) |
| **Desk Head** | Vitor | Humano | Aprova regras, resolve disputas, lê revisões |

---

## 3. Regras Inegociáveis

1. **Zero números da memória do modelo.** Nenhum preço, taxa histórica, data, indicador ou estatística entra em ticket, relatório ou decisão vindo da memória de um LLM. Todo dado deve vir de uma chamada ao `desk.py` / `fund.py` ou dos arquivos gerados pelo ciclo.
2. **Isolamento entre traders.** Nenhum trader pode copiar a ideia do outro para o próprio book. Concordar/criticar no debate pode; copiar trade, não. Respeite o papel (`Wharlie` vs `Carren`) atribuído na sessão.
3. **Sem olhar books-sombra ocultos.** Os traders não devem inspecionar planos/hashes dos books mecânicos (`MEC-*`) antes do fechamento do ciclo, conforme o `RULEBOOK_v1.2.md`.
4. **Prioridade de sucesso:** (1) Calibração (Brier Skill Score), (2) Processo (protocolo e tickets sem quebra pós-fato), (3) Retorno.
5. **Mudanças de regra são explícitas.** Ajustes de parâmetros (`†`) seguem o protocolo de hotfix/changelog do `RULEBOOK_v1.2.md` e exigem aprovação do Desk Head (Vitor).
6. **Validação de código.** Antes de encerrar alterações em `desk.py`, `fund.py`, `desk/` ou `fundamental/`, execute os testes em `tests/`.
