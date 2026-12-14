"""Representação comum dos demonstrativos (EUA e B3) e métricas point-in-time.

Um fato é um valor de um conceito canônico num período, com a data em que ficou público (`filed`):
- duração (receita, lucro, caixa operacional...): `start` e `end`;
- instante (caixa, dívida, PL, ações): só `end` (`start` = None).

Point-in-time: com `as_of`, só valem fatos com `filed <= as_of`. Para o mesmo período, vale a divulgação mais
recente até `as_of` (reapresentações entram na data em que foram publicadas, nunca antes) e, dentro do mesmo
documento, a tag de maior prioridade (`rank` menor). Uma tag antiga não bloqueia a reapresentação publicada
depois em outra tag (red team da Carren, 2026-12-04).

Trimestres saem de valores de 3 meses publicados ou da diferença entre acumulados com o mesmo início
(6M − 3M, 9M − 6M, ano − 9M). Isso cobre o fluxo de caixa (só acumulado no 10-Q e no ITR) e o 4º trimestre
(que ninguém publica isolado). TTM = soma de 4 trimestres contíguos cobrindo 350–380 dias. Se a fonte perdeu
um documento inteiro (a SEC não tem o 10-Q do 2T de URI), o trimestre do meio sai do acumulado seguinte menos o
anterior e menos o trimestre publicado depois.

Todas as métricas são TTM (as do vocabulário dos kill criteria), salvo as marcadas `_q` (só para exibição).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

DAY = timedelta(days=1)

# Duração aceita como "um trimestre": anos fiscais de 52/53 semanas têm trimestres de 12 a 16 semanas.
Q_MIN, Q_MAX = 75, 120
# Ano (TTM ou exercício): 52 semanas = 364 dias; 53 semanas = 371.
Y_MIN, Y_MAX = 350, 380

DURATION_CONCEPTS = (
    "revenue", "cogs", "gross_profit", "operating_income", "pretax_income", "income_tax",
    "net_income", "cfo", "capex", "da", "interest_expense",
    "net_income_parent", "net_income_total",   # atribuível aos controladores / consolidado com minoritários
)
INSTANT_CONCEPTS = (
    "cash", "st_investments", "receivables", "equity", "total_assets", "current_liabilities",
    "debt_current", "debt_noncurrent", "debt_total", "shares",
)

# ROIC = NOPAT / capital empregado médio; abaixo desta fração do ativo total, o ROIC fica vazio (com aviso).
MIN_EMPLOYED = 0.05

# Caixa operacional TTM / EBITDA TTM fora deste intervalo: FCF com aviso. Baixas contábeis sem efeito caixa
# (INTC, GILD) não disparam, porque derrubam o lucro, não o EBITDA nem o caixa.
CFO_EBITDA = (0.2, 2.0)

# Minoritários acima desta fração do lucro consolidado: aviso, e os múltiplos usam a parte do controlador.
MAX_MINORITY = 0.20

# Alíquota usada no NOPAT quando a efetiva não é calculável ou sai do intervalo plausível.
DEFAULT_TAX = {"US": 0.21, "BR": 0.34}


@dataclass(frozen=True)
class Fact:
    start: date | None
    end: date
    value: float
    filed: date
    rank: int = 0          # prioridade da tag de origem (0 = preferida)
    src: str = ""          # tag/conta de origem e documento, para auditoria


@dataclass
class FactSet:
    market: str                        # "US" | "BR"
    entity: str                        # CIK ou CD_CVM
    name: str = ""
    currency: str = ""
    facts: dict[str, list[Fact]] = field(default_factory=lambda: defaultdict(list))
    notes: list[str] = field(default_factory=list)
    splits: list[tuple[date, float]] = field(default_factory=list)   # (data-ex, novo/antigo), do cache do v1.2

    def add(self, concept: str, f: Fact) -> None:
        self.facts[concept].append(f)

    # ---------------------------------------------------------------- seleção point-in-time
    def _pit(self, concept: str, as_of: date) -> dict[tuple, Fact]:
        best: dict[tuple, Fact] = {}
        for f in self.facts.get(concept, ()):
            if f.filed > as_of:
                continue
            k = (f.start, f.end)
            cur = best.get(k)
            if cur is None or (-f.filed.toordinal(), f.rank) < (-cur.filed.toordinal(), cur.rank):
                best[k] = f
        return best

    def instants(self, concept: str, as_of: date) -> dict[date, Fact]:
        return {end: f for (start, end), f in self._pit(concept, as_of).items() if start is None}

    def quarters(self, concept: str, as_of: date) -> dict[date, tuple[date, float, date]]:
        """end → (start, valor do trimestre, filed). `filed` = quando o trimestre ficou conhecido."""
        pit = {k: f for k, f in self._pit(concept, as_of).items() if k[0] is not None}
        direct: dict[date, Fact] = {}
        groups: dict[date, list[Fact]] = defaultdict(list)
        for (s, e), f in pit.items():
            n = (e - s).days + 1
            cur = direct.get(e)
            # dois valores de 3 meses com o mesmo fim e inícios diferentes: o mais recente, depois a tag preferida
            if Q_MIN <= n <= Q_MAX and (cur is None or (-f.filed.toordinal(), f.rank, s) < (-cur.filed.toordinal(), cur.rank, cur.start)):
                direct[e] = f
            groups[s].append(f)
        annual = {e: f.value for (s, e), f in pit.items() if Y_MIN <= (e - s).days + 1 <= Y_MAX}
        for e, f in list(direct.items()):
            a = annual.get(e)
            if a and abs(f.value - a) <= 0.005 * abs(a):
                del direct[e]   # "trimestre" igual ao ano que termina no mesmo dia: erro de marcação (DINO 4T24)
        out: dict[date, tuple[date, float, date]] = {e: (f.start, f.value, f.filed) for e, f in direct.items()}
        for fs in groups.values():
            fs.sort(key=lambda f: f.end)
        # Acumulados com o mesmo início: o par mais próximo (não só o vizinho na lista: um 10-KT ou um fim
        # deslocado em poucos dias no meio não quebra a derivação) cuja diferença tem a duração de um trimestre.
        for fs in groups.values():
            for i, b in enumerate(fs):
                if b.end in out:
                    continue
                for a in reversed(fs[:i]):
                    gap = (b.end - a.end).days
                    if gap > Q_MAX:
                        break
                    if gap >= Q_MIN:
                        if concept == "revenue" and b.value - a.value < 0:
                            break   # receita negativa: um dos acumulados está errado na fonte; melhor lacuna
                        out[b.end] = (a.end + DAY, b.value - a.value, max(a.filed, b.filed))
                        break
        # Documento ausente na fonte: acumulado − acumulado anterior − trimestre publicado depois = trimestre do meio.
        for fs in groups.values():
            for i, b in enumerate(fs):
                nxt = out.get(b.end)
                if nxt is None:
                    continue
                mid_end = nxt[0] - DAY
                if mid_end in out:
                    continue
                for a in reversed(fs[:i]):
                    n_mid = (mid_end - a.end).days
                    if n_mid > Q_MAX:
                        break
                    if n_mid >= Q_MIN:
                        out[mid_end] = (a.end + DAY, b.value - a.value - nxt[1], max(a.filed, b.filed, nxt[2]))
                        break
        return out

    # ---------------------------------------------------------------- agregações
    @staticmethod
    def _find_end(keys, target: date, tol: int) -> date | None:
        best = None
        for k in keys:
            d = abs((k - target).days)
            if d <= tol and (best is None or d < abs((best - target).days)):
                best = k
        return best

    def _chain(self, q: dict, end: date) -> list[date] | None:
        """Os 4 trimestres contíguos que terminam em `end` (mais recente primeiro), ou None."""
        if end not in q:
            return None
        ends, cur, first_start = [], end, None
        for _ in range(4):
            if cur is None or cur not in q:
                return None
            ends.append(cur)
            first_start = q[cur][0]
            cur = self._find_end(q.keys(), first_start - DAY, tol=7)
        return ends if Y_MIN <= (end - first_start).days + 1 <= Y_MAX else None

    def ttm(self, concept: str, end: date, as_of: date, q: dict | None = None) -> float | None:
        q = self.quarters(concept, as_of) if q is None else q
        ends = self._chain(q, end)
        return sum(q[e][1] for e in ends) if ends else None

    def _parent_consistent(self, Q: dict, end: date) -> bool:
        """Lucro do controlador trimestre a trimestre entre 0 e 105% do consolidado (quando este é positivo). Na CVM a
        conta 3.11.01 vem às vezes zerada ou só com o trimestre no acumulado (INTB3 2T26): aí não serve."""
        qt = Q["net_income_total"] if Q["net_income_total"] else Q["net_income"]
        qp = Q["net_income_parent"]
        ends = self._chain(qp, end)
        if not ends:
            return False
        for e in ends:
            t = qt.get(e)
            if t is None:
                return False
            if t[1] > 0 and not (0 <= qp[e][1] <= 1.05 * t[1]):
                return False
        return True

    def instant_obs(self, concept: str, end: date, as_of: date, after: int = 0) -> tuple[date, float] | None:
        """(data, valor) no balanço de `end`. Com `after` > 0, aceita o primeiro instante em (end, end+after] —
        a contagem de ações da capa do 10-Q é de uma data posterior ao fim do trimestre."""
        inst = self.instants(concept, as_of)
        if end in inst:
            return end, inst[end].value
        if after:
            later = sorted(k for k in inst if end < k <= end + timedelta(days=after))
            if later:
                return later[0], inst[later[0]].value
        return None

    def instant_at(self, concept: str, end: date, as_of: date, after: int = 0) -> float | None:
        o = self.instant_obs(concept, end, as_of, after)
        return o[1] if o else None

    def split_factor(self, after: date, upto: date) -> float:
        """Produto das razões de desdobramento/grupamento com data-ex em (after, upto]."""
        f = 1.0
        for d, r in self.splits:
            if after < d <= upto and r > 0:
                f *= r
        return f

    def quarter_ends(self, as_of: date) -> list[date]:
        return sorted(self.quarters("revenue", as_of))

    # ---------------------------------------------------------------- métricas
    def metrics(self, end: date, as_of: date) -> dict:
        """Métricas do trimestre encerrado em `end`, com o que era público em `as_of`."""
        Q = {c: self.quarters(c, as_of) for c in DURATION_CONCEPTS}
        T = {c: self.ttm(c, end, as_of, Q[c]) for c in DURATION_CONCEPTS}
        yago = self._find_end(Q["revenue"].keys(), end - timedelta(days=365), tol=15)

        def ttm_yago(c):
            return self.ttm(c, yago, as_of, Q[c]) if yago else None

        def inst(c, e, after=0):
            return self.instant_at(c, e, as_of, after) if e else None

        rev = T["revenue"]
        gp = T["gross_profit"]
        if gp is None and rev is not None and T["cogs"] is not None:
            gp = rev - abs(T["cogs"])
        flags = []
        ebit = T["operating_income"]
        if ebit is None and T["pretax_income"] is not None:
            # Sem linha de resultado operacional (JNJ, NKE): LAIR + despesa de juros, marcado como aproximação.
            ebit = T["pretax_income"] + abs(T["interest_expense"] or 0.0)
            flags.append("ebit_aprox_lair_mais_juros" if T["interest_expense"] is not None else "ebit_aprox_lair")
        capex = abs(T["capex"]) if T["capex"] is not None else None
        fcf = T["cfo"] - capex if T["cfo"] is not None and capex is not None else None
        da = T["da"]
        if da is None:
            # D&A trimestral ausente (CSCO só publica no 10-K): a do último exercício conhecido, com aviso.
            da = self._annual("da", end, as_of)
            if da is not None:
                flags.append("ebitda_da_anual")
        ebitda = ebit + abs(da) if ebit is not None and da is not None else None
        if (T["cfo"] is not None and ebitda is not None and ebitda > 0
                and not (CFO_EBITDA[0] <= T["cfo"] / ebitda <= CFO_EBITDA[1])):
            # Caixa operacional que a operação não explica: MGLU 6,5× o EBITDA (fluxo de recebíveis), RENT3 0,01×
            # (compra de frota no operacional). FCF dominado por fluxo que não é geração de caixa recorrente.
            flags.append("fcf_descolado_do_lucro")
        if ebitda is not None and ebitda <= 0:
            flags.append("ebitda_nao_positivo")   # DL/EBITDA indefinido: revisão, não venda (ver REVIEW_TRIGGERS)

        def debt(e):
            tot = inst("debt_total", e)
            if tot is not None:
                return tot
            cur, nc = inst("debt_current", e), inst("debt_noncurrent", e)
            if cur is None and nc is None:
                return None
            return (cur or 0.0) + (nc or 0.0)

        def liquid(e):
            c, st = inst("cash", e), inst("st_investments", e)
            return None if c is None else c + (st or 0.0)

        def employed(e):
            """Capital empregado = ativo − passivo circulante sem juros − caixa e aplicações. A dívida de curto prazo
            mora no passivo circulante, mas é capital investido: volta para o denominador (red team, 2026-12-04).
            Não depende de tag de dívida de longo prazo nem do PL (negativo em recompradoras como MCK)."""
            ta, cl, liq_e = inst("total_assets", e), inst("current_liabilities", e), liquid(e)
            if ta is None or cl is None or liq_e is None:
                return None
            dc = inst("debt_current", e) or 0.0
            return ta - (cl - min(max(dc, 0.0), cl)) - liq_e

        d_now, liq = debt(end), liquid(end)
        dt = self.instants("debt_total", as_of).get(end)
        if dt is not None and dt.src == "zero_presumida":
            # Dívida presumida zero só vale se os juros confirmam (despesa de juros TTM abaixo de 0,5% da receita).
            ie, rv = T["interest_expense"], T["revenue"]
            if ie is not None and rv and abs(ie) > 0.005 * rv:
                d_now = None
            else:
                flags.append("divida_zero_presumida")
        net_debt = d_now - liq if d_now is not None and liq is not None else None

        tax = DEFAULT_TAX[self.market]
        if T["income_tax"] is not None and T["pretax_income"] and T["pretax_income"] > 0:
            # Sinal: nos EUA a despesa é positiva (IncomeTaxExpenseBenefit); na CVM (conta 3.08), negativa.
            # Crédito fiscal dá alíquota negativa, que cai na alíquota padrão (antes o abs() o virava despesa).
            eff = (T["income_tax"] if self.market == "US" else -T["income_tax"]) / T["pretax_income"]
            if 0.0 <= eff <= 0.5:
                tax = eff
        ic = [x for x in (employed(end), employed(yago)) if x is not None]
        avg_ic = sum(ic) / len(ic) if ic else None
        roic = None
        if ebit is not None and avg_ic is not None:
            ta = inst("total_assets", end)
            if avg_ic > MIN_EMPLOYED * (ta or 0):
                roic = ebit * (1 - tax) / avg_ic
            else:
                flags.append("capital_empregado_irrisorio")   # ROIC sem sentido (divide por quase zero)

        o_now = self.instant_obs("shares", end, as_of, after=100)
        o_y = self.instant_obs("shares", yago, as_of, after=100) if yago else None
        sh = o_now[1] if o_now else None
        shares_yoy = None
        if o_now and o_y and o_y[1] > 0:
            shares_yoy = o_now[1] / (o_y[1] * self.split_factor(o_y[0], o_now[0])) - 1
            if abs(shares_yoy) > 0.5:
                flags.append("acoes_salto_sem_evento")   # emissão grande, bonificação sem evento ou erro de unidade
        rec, rec_y = inst("receivables", end), inst("receivables", yago)
        rev_y = ttm_yago("revenue")
        rev_yoy = rev / rev_y - 1 if rev is not None and rev_y and rev_y > 0 else None
        rec_yoy = rec / rec_y - 1 if rec is not None and rec_y and rec_y > 0 else None

        ni_total = T["net_income_total"] if T["net_income_total"] is not None else T["net_income"]
        ni_parent = T["net_income_parent"] if T["net_income_parent"] is not None and self._parent_consistent(Q, end)             else T["net_income"]
        parent_share = None
        if ni_parent is not None and ni_total and ni_total > 0 and ni_parent > 0:
            parent_share = min(ni_parent / ni_total, 1.0)
            if parent_share < 1 - MAX_MINORITY:
                flags.append("minoritarios_relevantes")   # GOAU4 consolida a Gerdau; PAGP consolida a PAA

        rq = Q["revenue"].get(end)
        gq = Q["gross_profit"].get(end)
        cq = Q["cogs"].get(end)
        oq = Q["operating_income"].get(end)
        gp_q = gq[1] if gq else (rq[1] - abs(cq[1]) if rq and cq else None)

        def ratio(a, b):
            return a / b if a is not None and b not in (None, 0) and b > 0 else None

        return {
            "period_end": end.isoformat(),
            "known_since": rq[2].isoformat() if rq else None,
            "revenue_ttm": rev,
            "revenue_q": rq[1] if rq else None,
            "revenue_ttm_yoy": rev_yoy,
            "gross_margin": ratio(gp, rev),
            "operating_margin": ratio(ebit, rev),
            "net_income_ttm": T["net_income"],
            "net_income_parent_ttm": ni_parent,
            "parent_share": parent_share,
            "cfo_ttm": T["cfo"],
            "capex_ttm": capex,
            "fcf_ttm": fcf,
            "ebitda_ttm": ebitda,
            "net_debt": net_debt,
            "net_debt_ebitda": net_debt / ebitda if net_debt is not None and ebitda and ebitda > 0 else None,
            "roic": roic,
            "tax_rate_used": tax,
            "shares": sh,
            "shares_yoy": shares_yoy,
            "receivables_minus_revenue_yoy": rec_yoy - rev_yoy if rec_yoy is not None and rev_yoy is not None else None,
            "equity": inst("equity", end),
            "gross_margin_q": ratio(gp_q, rq[1] if rq else None),
            "operating_margin_q": ratio(oq[1] if oq else None, rq[1] if rq else None),
            "flags": flags,
        }

    def _annual(self, concept: str, end: date, as_of: date) -> float | None:
        """Valor do exercício (350–380 dias) mais recente publicado até `as_of` que termina até 15 meses antes de `end`."""
        best = None
        for (s, e), f in self._pit(concept, as_of).items():
            if s is None or not (Y_MIN <= (e - s).days + 1 <= Y_MAX) or e > end or (end - e).days > 460:
                continue
            if best is None or e > best[0]:
                best = (e, f.value)
        return best[1] if best else None

    def latest(self, as_of: date) -> dict | None:
        ends = self.quarter_ends(as_of)
        return self.metrics(ends[-1], as_of) if ends else None

    def history(self, as_of: date, n: int = 8) -> list[dict]:
        """Métricas dos últimos `n` trimestres (mais antigo primeiro), para `consecutive_quarters`."""
        return [self.metrics(e, as_of) for e in self.quarter_ends(as_of)[-n:]]


def load_splits(symbol: str) -> list[tuple[date, float]]:
    """Desdobramentos do cache de preços do v1.2, aberto SOMENTE LEITURA (o v2 não escreve no cache do v1.2)."""
    import sqlite3
    from ..config import CACHE_DB
    from . import prices
    hist = prices.MODE == "hist"   # base rates: eventos do banco histórico do v2, coerentes com os preços dele
    if not hist and not CACHE_DB.exists():
        return []
    con = prices.shared() if hist else sqlite3.connect(f"file:{CACHE_DB.as_posix()}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT date, value FROM events WHERE symbol = ? AND kind = 'split'", (symbol.upper(),)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        if not hist:
            con.close()
    return sorted((date.fromisoformat(d), float(v)) for d, v in rows)


# Métricas do vocabulário fechado dos kill criteria (Seção 5.3 do plano aprovado).
KILL_METRICS = (
    "revenue_ttm_yoy", "gross_margin", "operating_margin", "fcf_ttm", "net_debt_ebitda",
    "roic", "shares_yoy", "receivables_minus_revenue_yoy",
)

# Métrica de kill criterion → aviso que suspende a venda mecânica e abre revisão obrigatória do autor, com decisão
# registrada (MANTER / VENDER / TRIM) e p atualizado, como na revisão extraordinária (Seção 5.3).
# Decisões do Vitor em 2026-12-04:
# - com EBITDA TTM <= 0, um predicado de DL/EBITDA não vende sozinho: vai para revisão;
# - métrica calculada com aproximação ou dado suspeito (EBIT = LAIR + juros, salto de ações sem evento) também não
#   vende sozinha: vai para revisão.
_EBIT_APROX = ("ebit_aprox_lair", "ebit_aprox_lair_mais_juros")
REVIEW_TRIGGERS = {
    "net_debt_ebitda": ("ebitda_nao_positivo", "ebitda_da_anual", "divida_zero_presumida") + _EBIT_APROX,
    "operating_margin": _EBIT_APROX,
    "roic": ("capital_empregado_irrisorio",) + _EBIT_APROX,
    "shares_yoy": ("acoes_salto_sem_evento",),
    "fcf_ttm": ("fcf_descolado_do_lucro",),
}


def predicate_allowed(metric: str, entry_metrics: dict) -> tuple[bool, str]:
    """Um kill criterion só pode usar métrica do vocabulário que existe na entrada do ticket.

    Decisão do Vitor em 2026-12-04: empresas com braço financeiro ou capex fora do padrão (CAT, F, CAR) ficam no
    universo, mas sem métricas de alavancagem. Como a dívida delas não sai das fontes, DL/EBITDA (e às vezes ROIC)
    vem vazio, e um predicado sobre isso nunca poderia disparar. A regra genérica bloqueia esse predicado na entrada.
    Exceção: DL/EBITDA vazio só por EBITDA <= 0 é permitido (a dívida existe; o caso vai para revisão)."""
    if metric not in KILL_METRICS:
        return False, f"{metric} fora do vocabulário fechado"
    if entry_metrics.get(metric) is not None:
        return True, ""
    if metric == "net_debt_ebitda" and entry_metrics.get("net_debt") is not None \
            and "ebitda_nao_positivo" in (entry_metrics.get("flags") or []):
        return True, ""
    return False, f"{metric} indisponível para esta empresa na entrada (não aplicável)"


def kill_action(metric: str, flags: list[str]) -> str:
    """'VENDER' se o predicado da métrica disparou com dado limpo; 'REVISAR' se um aviso que afeta a métrica está
    presente (revisão obrigatória do autor, com decisão MANTER / VENDER / TRIM e p atualizado)."""
    return "REVISAR" if any(f in flags for f in REVIEW_TRIGGERS.get(metric, ())) else "VENDER"
