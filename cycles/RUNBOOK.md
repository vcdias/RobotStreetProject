# Domingo, passo a passo (orquestrador: Wharlie)

Todos os comandos rodam na pasta do projeto com o Python do venv (`%LOCALAPPDATA%\robotstreet\venv\Scripts\python.exe`).
`C` é o domingo do ciclo (AAAA-MM-DD).

0. **Primeiro ciclo só:** se `ledger/ledger.jsonl` não existe ou está vazio, `desk.py ledger-init --start <próxima segunda>`
   (início do desk: ciclo de 2026-12-06, primeiro pregão 2026-12-07).
1. **Dados em dia.** `desk.py universe --market BR`, `desk.py universe --market US` e `desk.py daily --market all`.
2. **Pacote.** `desk.py sunday open --cycle C`. Ler `cycles/C/packet.md`.
3. **Rascunho do Wharlie primeiro.** Escrever o JSON (formato em `cycles/SCHEMA.md`) fora da pasta do projeto e rodar
   `desk.py sunday submit --cycle C --stage draft --trader WB --file ...`. **Simetria e integridade (decisão 2026-12-08):**
   o Wharlie usa **exclusivamente** os dados congelados no `packet.md`/`packet.json` (Macro, Microestrutura, base rates e
   books) — sem busca web (`WebSearch`/`search_web`), sem consultar `desk.py bars` por fora e sem números da memória;
   preencher obrigatoriamente `shadow_forecasts`. Um envio por etapa: o que o desk aceita não
   pode ser trocado. Os avisos do próprio envio: `desk.py sunday feedback --cycle C --stage draft --trader WB`
   (nunca com `--trader CM`).
4. **Rascunho da Carren.** `desk.py sunday carren --cycle C --stage draft`. A saída mostra só o hash (nenhum conteúdo).
   Não abrir o cofre da Carren antes do final.
5. **Lock.** `desk.py sunday advance --cycle C` → publica `cycles/C/tickets.md` (sem p).
6. **Red team.** Wharlie critica os tickets da Carren (`--stage critique --trader WB`), depois
   `desk.py sunday carren --cycle C --stage critique`. `advance` → publica `steelman.md`.
7. **Update.** Wharlie (`--stage update --trader WB`), depois `sunday carren --stage update`. `advance`.
8. **Re-crítica**, só se alguém mudou banda, stop ou alvo (`updates.json`): mesma ordem, `--stage recritique`. `advance`.
9. **Final.** `advance` de novo: confere os hashes, grava tudo em claro, gera as ordens (traders e consenso), vendas e
   subidas de stop, e escreve `cycles/C/report.md`.
10. **Prazo.** Se alguém não enviou até a hora combinada, `advance --force --reason "..."` fecha a etapa com o padrão do
    Rulebook (Seção 7.1); o relatório abre com isso. Se quem perdeu o prazo foi o Wharlie, o Vitor roda
    `desk.py sunday forfeit --cycle C --stage ... --trader WB --reason "..."` e a Carren segue normalmente.

11. **Pontuação** (depois do final; desde 2026-12-08). `desk.py score` escreve `reports/pontuacao_v12.md` e lista as
    previsões do outlook vencidas sem resolução. Resolva cada uma em `cycles/resolucoes_previsoes.json`
    (`{"<id>": {"o": 0 ou 1, "fonte": "..."}}`), as de mercado com `desk.py bars` e as de evento com a fonte oficial
    (comunicado do BCB, do Fed, do IBGE), e rode `desk.py score` de novo. A resolução é fato, não opinião: na dúvida,
    deixe em aberto e anote no relatório. Nunca resolva antes do `resolve_by`.

`desk.py sunday status --cycle C` mostra a etapa e quem já enviou, sem conteúdo.

**Rotinas agendadas.** O domingo roda sozinho às 10h (tarefa "robotstreet-domingo" do app do Claude, que precisa estar
aberto). A rotina diária (`scripts/rotina_diaria.cmd`, Agendador do Windows) roda seg–sex 22h e sábado 9h, com log em
`%LOCALAPPDATA%\robotstreet\logs`. Se o universo BR mostrar `bdr_sem_emissor`, acrescente o BDR em
`universe/bdr_emissor.csv` depois de conferir o nome da empresa no universo US.
