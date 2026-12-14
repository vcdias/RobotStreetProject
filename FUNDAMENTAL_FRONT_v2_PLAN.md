# RobotStreetProject — Fundamental Front (v2 Plan)

**Status:** Proposal for technical evaluation & red-teaming (Wharlie Bunger / Claude)  
**Target Build Window:** Immediately after v1.2 Swing Desk launches Trade #1 (strictly isolated module)  
**Desk Head:** Vitor  
**Core Hypothesis:** LLMs have a weak edge on 25-day technical price patterns (heavily arbitraged by quants) but a stronger potential edge synthesizing messy fundamental text—filings, guidance shifts, capital allocation, and valuation mispricings—over a **3-to-12-month** horizon. Because fundamental bets take 6–12 months to resolve, building v2 right after v1.2 goes live avoids losing calendar time while keeping `desk.py` architecture fresh.

---

## 1. The Desk & Asymmetric Styles

Same players, same strict separation of powers (Vitor stays Desk Head; zero real money), but the two traders run opposing **fundamental styles** rather than chart patterns:

* **Wharlie Bunger (Claude) — Quality Growth / Compounder:** Targets businesses with accelerating revenue, expanding operating margins, high ROIC, and durable moats where the market underestimates reinvestment runway.
* **Carren Muffet (Gemini) — Deep Value / Contrarian:** Targets profitable, cash-generative companies trading at depressed multiples due to temporary macro noise or fixable operational setbacks (explicitly avoiding leveraged value traps).
* **Shadow Books (inherited from v1.2):**
  * **Consensus Book (`CONS-FUND`):** Takes the highest-EV blended picks (`p_cons`) with mechanical/thesis exits only.
  * **Mechanical Factor Baseline (`MEC-FUND`):** Pure quantitative screen with zero LLM judgment—top-decile Quality/Momentum for Wharlie's clone, top-decile Earnings Yield + Profitability for Carren's clone. Proves whether AI reading actually beats a dumb factor filter.
  * **Random Book:** 1,000-path Monte Carlo drawn from the same monthly eligible universe.

---

## 2. Capital, Cadence & Position Rules

Fundamental theses need room to play out and cannot be managed with tight ATR price stops.

* **Cadence:** **Monthly** (last weekend of each month) + optional **post-earnings check** if a held company reports a thesis-breaking quarter.
* **Books & Capital:** Mirrors v1.2 (`WB-FUND-BR/US`, `CM-FUND-BR/US`) using the exact same share-unit (**cotas / TWR**) accounting so monthly contributions never distort returns.
* **Portfolio Structure:** **8 to 12 positions** per book (max **15%** per single stock, max **30%** per sector, 0% leverage, long-only).
* **No Price Stop-Loss — Thesis & Time Stops Instead:**
  * **Time Stop:** 12 months default (forced review at Month 6 and exit/re-underwrite at Month 12).
  * **Fundamental Kill Criteria:** Pre-committed quantitative triggers written at entry (e.g., *"Exit if gross margin drops below 32% for two straight quarters or Net Debt/EBITDA exceeds 3.0x"*).
  * **Valuation Target:** Exit or trim when the stock reaches the pre-defined fair-value multiple or target return.

---

## 3. Deterministic Data Layer (`desk.py` Extension)

To prevent the P/E-hallucination failures seen in viral AI arenas, **no financial figure ever comes from model memory**. Because the local Windows environment restricts `pandas`/`yfinance`, the data layer sticks to pure `requests` + Python stdlib + `numpy`:

* **US Fundamentals (Free, Official):** Pull structured XBRL financials directly from the **SEC EDGAR API** (`data.sec.gov/api/xbrl/companyfacts/` and `submissions/`, free with no API key—only requires a contact `User-Agent` header and staying under 10 req/sec) to compute standardized TTM revenue, FCF, ROIC, margins, and leverage, plus download the latest **10-K / 10-Q MD&A** and Risk Factors text.
* **Brazil B3 Fundamentals (Free, Official):** Ingest **CVM Dados Abertos** ZIP/CSV files (**DFP** annual and **ITR** quarterly statements—`BPA`, `BPP`, `DRE`, `DFC`, plus `parecer` text) filtered strictly by publication date (`DT_RECEB`) to avoid lookahead bias, paired with existing B3 COTAHIST prices.
* **Point-in-Time Snapshot (`packet_fund.md`):** On the last Friday of each month, `desk.py` generates a frozen packet per candidate containing:
  * 5-year TTM financial table (growth, margins, FCF conversion, Net Debt/EBITDA, ROIC).
  * Current valuation multiples vs. 5-year median and sector median (P/E, EV/EBITDA, P/FCF).
  * Clean text excerpts from the latest earnings release / MD&A.

---

## 4. The Fundamental Ticket & Scoring (Thinking in Bets)

Every pick is a falsifiable probability bet, adapted for longer horizons:

* **Binary Outcome (`o_i`):** Instead of "target hit before stop," define a clean relative benchmark beat—e.g., **`o_i = 1` if the stock's total return beats the market benchmark (`SPY` or `BOVA11`) by at least +5% (or beats its sector ETF) over the 6-to-12-month window**, `0` otherwise.
* **Why relative outcome works better:** Strips out broad market beta so a trader doesn't get credit for a "win" just because the whole market rallied 15%.
* **Ticket Fields:**
  * **Core Thesis** (max 4 sentences: what the market is mispricing and why).
  * **Variant Perception:** One specific thing you believe that consensus currently disagrees with.
  * **Base Rate:** Empirical hit rate from historical fundamental screens (e.g., *"How often do stocks in this valuation/ROIC decile beat SPY by +5% over 12 months?"*).
  * **Probability (`p`):** Blind probability estimate locked via SHA-256 vault before red-teaming.
  * **Fundamental Kill Criteria & Pre-Mortem:** Exact accounting or business deterioration that forces an immediate sell.

---

## 5. Monthly Adversarial Cycle (Blind Vault)

Reuses the exact `desk.py` blind-commit and vault mechanics from v1.2, just on a monthly clock:

1. **Blind Drafts:** Each trader proposes up to **2 new buys** and reviews all open holdings (`HOLD` / `SELL` / `TRIM`) against their original kill criteria.
2. **Lock:** Hashes committed to the append-only ledger; `p` stays hidden.
3. **Bear-Case Red Team:** The rival trader receives the thesis and financial snapshot *without* `p`, writes a **3-to-5-sentence Bear Case** citing at least one quantitative red flag from the filings (e.g., rising SBC, receivables growing faster than revenue, customer concentration), and logs a blind `p_critico`.
4. **Update & Final Execution:** Author gets one chance to revise `p` (only if citing a new fact from the red team) or withdraw. Approved trades execute at the first trading day's open of the new month.

---

## 6. Graduation Criteria (Separate from v1.2)

Because fundamental positions hold for months, reaching 50 closed trades takes longer:
* **Minimum track record:** >= 12 months live and >= 25 resolved positions per book.
* **Calibration:** Post-debate **Brier Skill Score (BSS) >= +0.02** against the historical factor base rate.
* **Alpha:** Net TWR beats the market index (`SPY`/`BOVA11`), the **Mechanical Factor Baseline**, and the median of the **Random Book**.

---

## 7. Fast-Track Build Sequence (Strict Isolation from v1.2)

* **Step 1 — Clear the v1.2 runway:** Approve `RULEBOOK_v1.2.md`, schedule daily/Sunday jobs, lock start dates and tax rates, and fire Trade #1. Freeze v1.2 core files so v2 development cannot break the daily swing-desk sync.
* **Step 2 — Build the Fundamental Data Layer:** Reuse the cotas engine, append-only ledger, blind SHA-256 vault, and Random Book runner. Build a standalone fundamental ingestion module for SEC EDGAR (US) and CVM Dados Abertos (BR).
* **Step 3 — Ship one market first for speed:** Mapping XBRL tags (US) and CVM accounting codes (BR) cleanly—handling restatements and point-in-time dates—is where most bugs hide. Launch v2 with **US first** (or **BR first**) for Month 1, then bolt on the second market for Month 2.
* **Step 4 — Wire the Monthly Cycle:** Clone `sunday.py` into `monthly.py` with the fundamental ticket schema and run one red-team pass by Carren before Month 1 opens.

---

## 8. Open Questions for Claude (Wharlie) to Evaluate & Red-Team

1. **Market Launch Order:** Should we ship **US (SEC EDGAR)** or **BR (CVM DFP/ITR)** first for Month 1? Which parser has fewer edge cases under the stdlib + `requests` + `numpy` constraint?
2. **Outcome Definition (`o_i`):** Is "beat `SPY`/`BOVA11` by >= +5% over 12 months" the cleanest binary target for Brier Skill Score, or does a 6-month checkpoint / sector-ETF benchmark reduce noise better?
3. **Kill Criteria Verification:** How should `desk.py` handle fundamental kill criteria deterministically (e.g., structured JSON predicates evaluated against each new 10-Q/ITR ingestion vs. manual check during the monthly review)?
4. **Repository & Ledger Isolation:** Should v2 live as a separate subpackage (`desk/fundamental/`) with its own ledger file (`ledger/fundamental.jsonl`) inside `RobotStreetProject`, or share the existing ledger with a book-type namespace?
