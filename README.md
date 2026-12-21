# NPCI UPI Growth, Concentration & App Strategy

**Start here — 1-page faculty summary:** **[reports/research_memo.pdf](reports/research_memo.pdf)** | **[reports/research_memo.md](reports/research_memo.md)**

- Combines **Real NPCI Data** (Days 1–3, Charts 1–5: 68 complete macro months Apr 2021–Nov 2026 and 24 monthly app share files Dec 2024–Nov 2026) with **Calibrated Simulations** (Days 5–7, Charts 6–8: a 15,000-user A/B test and a 1,200-user head-to-head choice survey).
- Every regression and choice model is **verified independently in both Python and R** and checked end to end by `.venv/bin/python tests/verify_repo.py`.
- Raw NPCI files in `data/raw/` remain untouched; technical validation checks (including serial-correlation robustness) and simulation disclaimers live in [DECISIONS.md](DECISIONS.md).

---

## Day 1 — Multi-Year Volume Growth & Smaller Ticket Sizes *(Real NPCI Data)*

- **Clean calendar-day totals:** Divided monthly totals by exact calendar days (`days_in_month`) to fix 28-day February and 30-day November dips. Partial December 2026 (16 of 31 days recorded) is kept for transparency but excluded from all trends.
- **Volume scale (Apr 2021–Nov 2026, n = 68 months):** Daily UPI volume rose **9.4x** from **88.0M** to **823.8M transactions/day** (seasonal trend: **+47.0%/yr**, R² = 0.959, p < 0.001).
- **Smaller everyday payments:** Average transaction size fell **32.6%** from **INR 1,869** to **INR 1,260** (trend: **-7.8%/yr**, R² = 0.982, p < 0.001), confirming deep everyday retail adoption.

![UPI Daily Transaction Volume Growth](reports/figures/01_upi_volume_growth.png)

![UPI Average Ticket Size Compression](reports/figures/02_upi_ticket_compression.png)

---

## Day 2 — Python–R Verification & App Market Concentration *(Real NPCI Data)*

- **Cross-language verification:** Re-ran both Day 1 trend regressions in R and matched Python results to within `< 1e-11`.
- **App market concentration (Dec 2024–Nov 2026, 97.5%–99.5% coverage):** Monthly HHI fell **623.0 points** (**-16.5%**) from **3,780.5** to **3,157.5** (**-26.1 points/mo**, R² = 0.989, p < 0.001). PhonePe + Google Pay moved from **85.6%** to **77.0%**, first dipping below 80% in **April 2026 (79.7%)**.
- **November 2026 rolling 3-month shares & 30% cap pace:**
  - **Google Pay:** **32.0%** (-0.264 pp/mo, R² = 0.983, p < 0.001) — crosses 30% around **July 2027** at current linear pace.
  - **PhonePe:** **45.4%** (-0.105 pp/mo, R² = 0.820, p < 0.001) — crosses 30% around **May 2039** at current linear pace.
  - **Paytm & challengers:** Paytm **8.0%** (+1.1 pp), Navi **5.1%** (+3.7 pp), super.money **1.7%** (+0.9 pp).

![UPI Rolling 3-Month App Shares vs. 30% Cap](reports/figures/03_upi_tpap_duopoly_cap.png)

![UPI Monthly App HHI Concentration](reports/figures/04_upi_hhi_concentration.png)

---

## Day 3 — Testing Whether UPI Growth Is Slowing Down *(Real NPCI Data)*

- **Actual growth vs. trend shape (n = 68 months, Python & R match to `< 1e-11`):** Actual November 2026 daily volume grew **+20.8% YoY**, and a **curved slowing trend (R² = 0.998, p < 0.001)** fits far better than a constant trend (R² = 0.959) or a single September 2022 shift (R² = 0.993).
- **Curve edge caveat:** Along the curved fit, implied slope bends down to **+9.0%/yr** at the November 2026 edge — faster bending than actual **+20.8% YoY** growth — so the curve measures smooth slowing, not a forecast past 2027.

![UPI Volume Growth Deceleration](reports/figures/05_upi_growth_deceleration.png)

---

## Day 4 — Plain-Language Research Note

- Synthesizes all findings into a strict 1-page Letter PDF: **[reports/research_memo.pdf](reports/research_memo.pdf)** (editable source: **[reports/research_memo.md](reports/research_memo.md)**).

---

## Day 5 — A/B Test Setup & Randomization Check *(Calibrated Simulation)*

- **Simulated 10-week experiment:** 15,000 simulated active UPI users anchored to the real November 2026 NPCI average payment size (~INR 1,260; realized pre-test average: **INR 1,258**).
- **Balanced random split:** **4,933 Control**, **4,975 Cashback**, **5,092 Credit on UPI** (split check **p = 0.257**; max standardized difference **0.058**, all `< 0.10`; parallel pre-trends **p = 0.468** and **p = 0.955**). Day 6 baseline regressions also adjust directly for the minor random multi-app difference (`0.058`).
- **Sample size savings:** Baseline correlation **r = 0.72** cuts required sample size by **51.4%**, allowing 5,000 users/group (80% power) to detect a **1.8% lift** vs. **2.6%** for a simple A/B test.

![UPI A/B Test Setup and Pre-Test Group Balance](reports/figures/06_ab_setup_and_balance.png)

---

## Day 6 — A/B Test Results & Retention *(Calibrated Simulation)*

- **Active 4-week lifts (baseline-controlled, Python & R match to `< 1e-9`):** **Cashback Nudge** lifted total transactions **+6.4%** (95% CI: +5.2% to +7.6%, p < 0.001) with no clear gain in high-value spend (+1.9%, p = 0.252). **Credit on UPI** lifted high-value spend (`> INR 2,000`) **+30.9%** (95% CI: +27.5% to +34.4%, p < 0.001) and total transactions **+2.1%** (p < 0.001).
- **Post-promo retention (Weeks 5–6):** Cashback dropped to **+2.0%** (**31% kept**, p = 0.006), while Credit on UPI kept **+22.1%** high-value spend (**71% kept**, p < 0.001).
- **Subgroups & illustrative unit cost assumptions (see `DECISIONS.md`):** Cashback lifted multi-app users more (**+8.4%** vs. **+5.4%** single-app) at an illustrative **~INR 50/extra transaction** over 4 weeks (INR 43 over 6 weeks); Credit on UPI stays **self-funding** (+INR 18.90/user net) under an illustrative 0.40% yield on incremental `> INR 2,000` spend.

![UPI A/B Test Results and Post-Promo Retention](reports/figures/07_ab_results_and_retention.png)

---

## Day 7 — User Feature Preference Study *(Calibrated Simulation)*

- **Simulated choice survey (9,600 tasks):** 1,200 simulated Indian UPI users choosing between two challenger apps or staying on their current app (Python & R match to `< 1e-13`).
- **Feature importance (sums to 100%):** Payment reliability **39.0%**, cashback rate **27.3%**, instant Credit on UPI **21.1%**, and 1-tap checkout speed **12.6%**.
- **Cashback avoided per upgrade:** Cutting failures 1.0% → 0.2% equals **1.35% cashback** (3.0% → 0.2%: **2.86%**), Credit on UPI equals **1.55%**, and 1-tap speed equals **0.93%**.
- **Head-to-head switch share vs. a single current app *(not national market share)*:** **Bundle A (Cashback Only, 2%)** wins **32.7%**, **Bundle B (Reliability + Speed, 0% cashback)** wins **36.7%**, and **Bundle C (Balanced Offer, 1% + Credit + 0.2% failures)** wins **74.8%** (**2.3x** pure cashback at half the subsidy).

![UPI User Feature Preferences and Challenger Switch Share](reports/figures/08_upi_feature_preferences.png)

---

## Reproduce & Verify Everything

Run the single automated verification suite from the repository root (runs all 5 Python scripts, all 5 R scripts, deterministic `.csv.gz` checks, CSV baseline checks, cross-document consistency checks, 300-DPI `#FFFFFF` chart checks, 1-page PDF check, and the plain-English jargon audit):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
.venv/bin/python tests/verify_repo.py
```

Individual pipelines live in `scripts/python/` (sharing `plot_style.py`) and `scripts/r/`, outputs in `data/processed/`, and charts in `reports/figures/`.

---

## Project Standards

- **[DECISIONS.md](DECISIONS.md)** — Full technical log covering calendar normalization, partial December 2026 exclusion, app name cleaning, Python–R verification checks, serial-correlation robustness checks, simulation disclaimers, and statistical formulas.
- **[AGENTS.md](AGENTS.md)** — Bold high-contrast Swiss visual system and plain-language standard for all professor-facing outputs.
