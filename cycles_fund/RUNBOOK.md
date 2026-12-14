# Passo a passo do domingo do Fundamental v2 (tarefa "robotstreet-mensal-v2")

A tarefa roda todo domingo às 15h, depois da sessão do v1.2. Na maioria dos domingos só há o passo de revisões (se
houver alguma aberta) e a pontuação. No domingo de ciclo (o último do mês; o primeiro é 2027-01-03), roda o ciclo
mensal às cegas inteiro.

Regras do ciclo: `FUNDAMENTAL_FRONT_v2_APROVADO.md` (Seções 4, 5 e 9) e `relatorios/2026-12-04_camada_traders_desenho.md`.
Formato dos envios: `cycles_fund/SCHEMA.md`.

**Comandos:** na pasta do projeto, com o Python do desk:

```bash
PY="$LOCALAPPDATA/robotstreet/venv/Scripts/python.exe"
"$PY" -m desk.fundamental.agenda status
```

Todo comando grava no `ledger/fundamental.jsonl` real, que só aceita acréscimos. Nunca rode `mecfund init`, nunca
apague nem edite o ledger, e nunca use `--ledger` aqui.

## 0. Situação

`agenda status` diz:

- `cycle_day`: se hoje é domingo de ciclo;
- `cycle`: o ciclo (hoje ou o próximo);
- `screen`: o pregão do screen de cada mercado;
- `fund_books_open`: se os books FUND-BR e FUND-US já existem no ledger;
- `unfinished`: ciclos abertos e não terminados;
- `open_reviews`: revisões extraordinárias abertas.

Decida:

- **`unfinished` não vazio:** não mexa no ciclo velho. Faça só os passos 1 e 8 e avise o Vitor.
- **`cycle_day` e `fund_books_open` falso:** não abra o ciclo. Os books FUND só são abertos com o OK do Vitor. Faça
  os passos 1 e 8 e avise o Vitor.
- **`cycle_day` e `cycle_final` verdadeiro:** o ciclo de hoje já terminou. Só os passos 1 e 8.
- **`cycle_day`, com o ciclo aberto e sem final** (a tarefa caiu no meio): siga do ponto em que parou. `blind status`
  mostra a etapa.
- **Não é domingo de ciclo:** passos 1 e 8.

## 1. Revisões extraordinárias (todo domingo, antes do ciclo)

Só se `open_reviews` não estiver vazio.

1. `"$PY" -m desk.fundamental.reviews pending`: lê os gatilhos (kill com aviso, queda de 20%, preço justo atingido).
2. Para cada posição em que o Wharlie é autor: decida `MANTER`, `VENDER` ou `TRIM`, com o `p` atualizado e o motivo,
   usando o dossiê e os números do gatilho. Grave o JSON **fora da pasta do projeto**, no diretório de rascunho da
   sessão:
   `{"decisions": [{"pos_id": "...", "decision": "MANTER", "p_updated": 0.45, "reason": "..."}]}`
   e rode `"$PY" -m desk.fundamental.reviews decide <arquivo>`.
   Nas posições dos dois, o Wharlie decide primeiro.
3. `"$PY" -m desk.fundamental.reviews carren` (a Carren decide as dela; até ~5 min).
4. `"$PY" -m desk.fundamental.reviews close`. Se a Carren falhou duas vezes, feche com
   `close --force --reason "<o que aconteceu>"`; quem não decidiu conta como MANTER. Nunca use `--force` para pular
   uma decisão do Wharlie.

## 2. Screen

Se `screen_ready` não for verdadeiro nos dois mercados: `"$PY" -m desk.fundamental.agenda screen`. Na B3 leva
minutos; nos EUA, até meia hora sem cache da SEC. Rode com prazo longo, em segundo plano se preciso. Normalmente a
rotina diária já fez o screen no dia seguinte ao pregão dele.

## 3. Abertura

```bash
"$PY" -m desk.fundamental.blind open <C> --screen BR=<pregão BR> --screen US=<pregão US> [--month1]
```

- `C` é o `cycle` do status. `--month1` só quando `month1` for verdadeiro (ciclo de montagem: até 4 tickets por
  trader por mercado e até 8 entradas por book).
- Gera os dossiês só dos nomes dos pacotes W e C e dos ativos das posições abertas (decisão 28; cerca de 120,
  alguns minutos). Rode com prazo longo; em segundo plano, se preciso.
- Leia `cycles_fund/<C>/packet.md` inteiro: regras, base rates de cada pool e do universo, tabela dos pacotes,
  posições abertas.

## 4. Rascunho

1. **O do Wharlie** (setup W, Quality Growth):
   - Até o limite de tickets por mercado. Para cada mercado sem ticket, escreva um `nothing` com o melhor nome
     rejeitado.
   - Escreva uma `review` para cada posição aberta sua.
   - Ticket novo só de nome dos pacotes do ciclo (tabela do `packet.md`; decisão 28).
   - Leia o dossiê de cada nome que considerar. Os dossiês estão na pasta indicada no `packet.md`.
   - O `p` parte da base rate da linha certa: a do Pool W, ou, para nome só no pacote C, a mais alta entre a do Pool
     W e a do universo. Seja honesto e não infle o `p` para passar na linha.
   - Marcos (decisão 29): `standard_milestones` com um `p` para cada marco padronizado do dossiê (seção "Marcos
     padronizados do ticket") e, se quiser, um `variant_milestone`. Não envie `milestones`.
   - **Nenhum número da memória do modelo:** todo número citado vem do dossiê.
   - Grave o JSON fora da pasta do projeto e rode `"$PY" -m desk.fundamental.blind submit <C> draft <arquivo>`.
   - Se o desk recusar, corrija e reenvie. O que ele aceita não pode ser trocado.
   - Depois, `blind feedback <C> draft` mostra os seus avisos (números sem fonte).
2. **O da Carren:** `"$PY" -m desk.fundamental.blind carren <C> draft`. Leva até 25 min; rode com prazo longo. A
   saída mostra só o hash.
3. `"$PY" -m desk.fundamental.blind advance <C>`. Depois leia `cycles_fund/<C>/tickets.md`.

## 5. Red team

1. Critique todos os tickets da Carren. Para cada um:
   - escreva o bear case, de 3 a 5 frases, com pelo menos um dado quantitativo do dossiê que não seja ano nem
     contagem;
   - dê o `p_critico`, o `p6_critico` e um `milestones_p_critico` por marco, às cegas, na ordem numerada de
     `tickets.md` (padronizados primeiro, variante por último).
2. No mesmo envio, escreva uma objeção para cada posição aberta da Carren.
3. Rode `blind submit <C> critique <arquivo>`, depois `blind carren <C> critique` e depois `blind advance <C>`.
4. Leia `cycles_fund/<C>/bear_cases.md`.

## 6. Update

1. Para cada ticket seu, escolha:
   - `keep`: mantém;
   - `revise`: só baixa o `p` e o `p6`, citando em `new_fact` o fato novo do bear case;
   - `withdraw`: retira o ticket.

   O update nunca sobe o `p` (decisão 26).
2. Rode `blind submit <C> update <arquivo>`, depois `blind carren <C> update` e depois `blind advance <C>`.

## 7. Final

1. `"$PY" -m desk.fundamental.blind final <C>`. O desk abre os cofres e confere os hashes. Depois:
   - admite os tickets;
   - distribui as vagas;
   - grava as ordens dos books FUND, as vendas dos autores e o sorteio pareado do MEC-FUND;
   - escreve `cycles_fund/<C>/report.md`.
2. Leia o relatório.

## 8. Pontuação e conferência (todo domingo)

```bash
"$PY" -m desk.fundamental.scoring
"$PY" -c "from desk.ledger import Ledger; e = Ledger('ledger/fundamental.jsonl').read(verify=True); print('cadeia ok,', len(e), 'eventos')"
```

A pontuação baixa do Yahoo as séries dos tickets e grava os desfechos de 6 e 12 meses que fecharam. Também
atualiza `cycles_fund/pontuacao.md`: cada linha por mercado e agregada (BR+US), os marcos padronizados contra 0,50
(portão intermediário) e o marco variante autor × crítico (decisão 29). Sem tickets, ela só escreve o relatório
vazio.

## Falhas da Carren

O desk já tenta de novo uma vez em cada etapa. Se a etapa falhar de novo, feche-a com
`blind advance <C> --force --reason "<o que aconteceu>"`. O relatório mostra a etapa forçada para a revisão do
Vitor.

O que acontece com o ticket depende da etapa:

- **Crítica perdida:** o `p_critico` dos tickets do Wharlie fica na base rate do pool.
- **Rascunho perdido:** a Carren fica sem tickets no mês.

`blind forfeit` é decisão do Vitor (o ledger registra "by: Vitor"): a tarefa não usa. Nunca use `--force` para pular
um envio do Wharlie.

## Conduta

- Nunca abra o cofre (`ROBOTSTREET_VAULT_FUND` ou a pasta padrão em `%LOCALAPPDATA%`) nem leia os envios da Carren
  antes do final. Nunca rode `feedback` para a Carren.
- Os JSONs do Wharlie ficam fora da pasta do projeto, porque a Carren lê a pasta do projeto.
- Não mude regra, parâmetro, código, base rate nem o ledger. Se algo de dado ou mecânica quebrar, pare a etapa,
  registre o erro e avise o Vitor.
- Sem commit no git e sem apagar arquivos.

## Resposta ao Vitor

Escreva um resumo curto com:

- as revisões decididas;
- por mercado, as entradas (ativo, autor, edge), os tickets que não entraram e o motivo, e as vendas dos autores;
- o sorteio do MEC-FUND e se ele ficou parcial;
- os avisos: números sem fonte, falhas da Carren, etapas forçadas e o que ficou para ele decidir;
- o caminho do `report.md` e do `pontuacao.md`.
