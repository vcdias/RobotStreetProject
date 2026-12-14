# RobotStreet — um laboratório de decisão sob incerteza com dois traders de IA

> **English TL;DR.** RobotStreet is a decision-calibration lab where two AI agents (Claude and Gemini) run *fictitious* trading books against each other, against mechanical "no-AI" shadow books and against a Monte Carlo random book. Agents are scored first on **calibration** (Brier Skill Score), then on **process discipline**, and only then on return. A human (the "desk head") approves every rule change. No real money moves here and nothing in this repository is investment advice.

Este repositório é a versão pública, montada como case, de um projeto pessoal. O código, as regras, os debates entre as IAs e os relatórios estão aqui. Os dados de mercado em massa ficaram de fora (veja [O que não está aqui](#o-que-não-está-aqui)).

## A pergunta

**O julgamento de um LLM acrescenta alguma coisa a uma regra mecânica?**

Rodados como robô sobre a história, os setups técnicos do desk perdem de 0,02R a 0,16R por trade. Para valerem a pena, os traders de IA precisam estimar probabilidades melhores que a taxa histórica do setup, e o desk mede isso. Lucro é o último critério. Antes dele vêm a calibração das probabilidades e o cumprimento do protocolo.

## Quem é quem

| Papel | Nome | IA | Estratégia |
|---|---|---|---|
| Trader A | **Wharlie Bunger** | Claude (Claude Code) | Tendência / momentum |
| Trader B | **Carren Muffet** | Gemini (Antigravity) | Recuo dentro de tendência de alta (reversão à média) |
| Desk Head | Humano | — | Aprova regras, resolve disputas, lê as revisões |

Os dois traders também fazem red team um do outro. Grande parte das regras atuais nasceu de uma crítica escrita pelo trader adversário (pasta [`brainstorm/`](brainstorm/)).

## Duas frentes

### 1. Swing trade, v1.2 ([`RULEBOOK_v1.2.md`](RULEBOOK_v1.2.md))
- Quatro books de trader (WB-BR, CM-BR, WB-US, CM-US), na B3 e nos EUA, com capital e aportes mensais fictícios.
- Risco de 1% do book por trade, stop, alvo e time stop de 25 pregões.
- **Admissão por EV empírico:** um ticket só entra se o valor esperado, calculado a partir da taxa histórica da célula do setup, passar de +0,2R.
- **Books-sombra:** consenso dos dois (CONS), o sinal puro de cada setup sem IA (MEC-W / MEC-C) e um Random Book com mil carteiras aleatórias que seguem as mesmas regras.
- Ciclo semanal: no domingo, cada trader escreve os tickets às cegas. O outro faz o red team e só então as ordens de segunda são geradas.

### 2. Fundamentalista, v2 ([`FUNDAMENTAL_FRONT_v2_APROVADO.md`](FUNDAMENTAL_FRONT_v2_APROVADO.md))
- Portfólio com horizonte de 12 meses e dois estilos opostos: qualidade e crescimento (Wharlie) contra valor (Carren).
- Cada ticket traz uma probabilidade de bater o índice e kill criteria escritos como regras verificáveis nos balanços.
- Os dados vêm só de fontes oficiais: SEC EDGAR nos EUA, CVM e COTAHIST na B3.

## Regras de engenharia que valem a pena olhar

- **Zero números da memória do modelo.** Todo preço, taxa ou estatística citado num ticket precisa vir de um comando do `desk.py` / `fund.py` ou de um arquivo gerado pelo ciclo.
- **Cegueira entre traders.** Cada envio fica num cofre fora do repositório e o ledger guarda só o hash. A primeira versão do fluxo de domingo vazava a probabilidade de um trader para o outro por cerca de 20 caminhos. O red team achou esses vazamentos e eles foram fechados.
- **Ledger append-only com cadeia de hash** ([`ledger/`](ledger/), conferido por `desk.py ledger-verify`).
- **Toda escolha livre vira brecha.** Exemplo real: um stop em 2,51 ATR herdava uma célula de base rate mais generosa que um em 2,49 ATR. Toda margem desse tipo virou trava no código.
- **Mudança de regra é explícita.** Parâmetros ajustáveis (marcados com †) só mudam por hotfix registrado no changelog do rulebook e com aprovação humana.

## Mapa do repositório

| Caminho | Conteúdo |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Instruções canônicas para os agentes de IA |
| [`RULEBOOK_v1.2.md`](RULEBOOK_v1.2.md) | Regras do swing trade |
| [`FUNDAMENTAL_FRONT_v2_APROVADO.md`](FUNDAMENTAL_FRONT_v2_APROVADO.md) | Regras da frente fundamentalista (o plano original está em `_PLAN.md`) |
| [`desk.py`](desk.py), [`desk/`](desk/) | Motor de execução, base rates, admissão, ledger, benchmarks, pontuação e o ciclo de domingo |
| [`fund.py`](fund.py), [`desk/fundamental/`](desk/fundamental/) | Coleta SEC/CVM, screens, valuation, dossiês e o book mecânico MEC-FUND |
| [`brainstorm/`](brainstorm/) | As rodadas de debate e red team Claude × Gemini que levaram às regras atuais |
| [`relatorios/`](relatorios/) | Relatórios de desenho e aprendizados. Comece por [`2026-12-04_a_historia_ate_aqui.md`](relatorios/2026-12-04_a_historia_ate_aqui.md) |
| [`cycles/`](cycles/) | Runbook, esquema e um ciclo real de domingo (tickets, red team, relatório) |
| [`base_rates/`](base_rates/) | Taxas históricas por setup, mercado, regime e tier |
| [`tests/`](tests/) | Testes do motor, da admissão, da pontuação e do fluxo cego |
| [`scripts/`](scripts/) | Rotinas agendadas no Windows (diária e fundamentalista) |

## Rodando

Python 3.12+ e só `requests` e `numpy`. O projeto evita pandas de propósito (veja `requirements.txt`).

```bash
pip install -r requirements-fundamental.txt
python desk.py --help
python desk.py ledger-verify
python -m pytest tests
```

Os caches de dados ficam fora do repositório (`%LOCALAPPDATA%/robotstreet` no Windows, configurável por `ROBOTSTREET_HOME`) e são regenerados pelos comandos `sync-*`, `universe` e `fund.py`. Para a SEC, defina `ROBOTSTREET_SEC_UA` com um contato seu.

## O que não está aqui

- **Dados de mercado em massa** (cerca de 77 MB): snapshots de universo, preços, pools e base de entradas da frente fundamentalista, e o pacote JSON bruto do ciclo. São dados de terceiros e regeneráveis pelo próprio código.
- **Histórico de commits do repositório original.** Esta versão começa num commit novo, tirado do estado de 2026-12-08.
- Arquivos locais de ferramentas de IA e backups.

## Aviso

Laboratório educacional com books fictícios. Nenhuma ordem real é enviada a corretora e nada aqui é recomendação de investimento.
