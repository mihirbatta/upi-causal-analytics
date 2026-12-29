# NPCI UPI Growth & App Concentration

- A reproducible Python and R project using official NPCI monthly data to track UPI volume growth, average payment size, and app market concentration ahead of the December 31, 2026 30% market share cap deadline.
- Covers 68 complete monthly macro records (April 2021–November 2026) and 24 monthly app share files (December 2024–November 2026), with raw files preserved unchanged in `data/raw/`.
- Start with the 1-page faculty summary: **[reports/research_memo.pdf](reports/research_memo.pdf)** | **[reports/research_memo.md](reports/research_memo.md)**.

---

## Day 1 — Multi-Year Volume Growth & Smaller Ticket Sizes

- **Clean calendar-day totals:** Divided monthly totals by exact calendar days (`days_in_month`) to remove artificial dips in 28-day February and 30-day November. Partial December 2026 data (16 of 31 days recorded) is kept in the CSV for transparency but excluded from all trends.
- **Volume scale (April 2021–November 2026, n = 68 months):** Daily UPI volume rose 9.4x from **88.0M** to **823.8M transactions/day** (constant trend growth: **+47.0%/yr**, R² = 0.959, p < 0.001, adjusted for monthly seasonality).
- **Smaller everyday payments:** Average transaction size fell **32.6%** from **INR 1,869** to **INR 1,260** (trend: **-7.8%/yr**, R² = 0.982, p < 0.001), pointing to steady growth in low-value retail payments.

![UPI Daily Transaction Volume Growth](reports/figures/01_upi_volume_growth.png)

![UPI Average Ticket Size Compression](reports/figures/02_upi_ticket_compression.png)

---

## Day 2 — Python–R Verification & App Market Concentration

- **Cross-language verification:** Re-ran both Day 1 trend regressions in R and matched Python results to within `< 1e-11` across all estimates.
- **App coverage:** Parsed 24 monthly app files (December 2024–November 2026), covering **97.5%–99.5%** of total NPCI volume, and calculated 22 volume-weighted rolling 3-month market share windows (February 2025–November 2026).
- **Market concentration (HHI):** Monthly HHI fell **623.0 points** (**-16.5%**) from **3,780.5** in December 2024 to **3,157.5** in November 2026 (linear trend: **-26.1 points/mo**, R² = 0.989, p < 0.001).
- **Top apps combined share:** PhonePe plus Google Pay monthly share moved from **85.6%** to **77.0%** (-8.6 pp), dipping below 80% for the first time in **April 2026 (79.7%)**. The top 3 apps combined fell from **92.6%** to **84.9%**.
- **November 2026 rolling 3-month shares & 30% cap pace:**
  - **Google Pay:** **32.0%** (-0.264 pp/mo, R² = 0.983, p < 0.001) — crosses 30% around **July 2027** if current linear trends hold.
  - **PhonePe:** **45.4%** (-0.105 pp/mo, R² = 0.820, p < 0.001) — crosses 30% around **May 2039** at the current linear pace.
  - **Paytm & challengers:** Paytm **8.0%** (+1.1 pp), Navi **5.1%** (+3.7 pp), and super.money **1.7%** (+0.9 pp).

![UPI Rolling 3-Month App Shares vs. 30% Cap](reports/figures/03_upi_tpap_duopoly_cap.png)

![UPI Monthly App HHI Concentration](reports/figures/04_upi_hhi_concentration.png)

---

## Day 3 — Testing Whether UPI Growth Is Slowing Down

- **Comparing growth shapes (n = 68 complete months, verified in Python and R to `< 1e-11`):**
  - **Curved slowing trend:** **R² = 0.998** (p < 0.001) — fits smoothly slowing volume growth far better than alternatives.
  - **Constant trend:** **R² = 0.959**.
  - **Single September 2022 shift:** **R² = 0.993**.
- **Pace of slowdown:** Along the curved trend, implied annualized growth slowed from **+98.3%/yr** (April 2021) to **+47.7%/yr** (January 2024) and **+9.0%/yr** at the November 2026 curve endpoint. Actual November 2026 year-over-year daily growth was **+20.8%**.

![UPI Volume Growth Deceleration](reports/figures/05_upi_growth_deceleration.png)

---

## Day 4 — Short Research Note & Next Step

- **1-page faculty summary:** **[reports/research_memo.pdf](reports/research_memo.pdf)** (and editable **[reports/research_memo.md](reports/research_memo.md)**) covering motive, data steps, key findings, and two side-by-side charts.
- **Next step:** Build a simulated user-level A/B test in Python and R anchored to the real NPCI average payment size (INR 1,260).
- **Experiment goal:** Test whether small cashback nudges or Credit on UPI prompts raise repeat merchant transactions, using randomization balance checks, sample size calculations, and baseline-controlled A/B test differences.

---

## Day 5 — A/B Test Setup & Randomization Check

- **Simulated experiment anchored to real NPCI data:** Created 15,000 simulated active UPI users tracked for 10 weeks (4 weeks before, 4 weeks during, 2 weeks after; 150,000 compressed rows) calibrated to the real November 2026 NPCI average payment size (~INR 1,260; realized pre-test average: **INR 1,258**).
- **Random split & balance check:** Split users into **4,933 Control**, **4,975 Cashback**, and **5,092 Credit on UPI** (random split check **p = 0.257**). All four pre-test metrics are balanced within the **0.10** limit (**max standardized difference = 0.058**), and pre-test weekly trends move in parallel (**p = 0.468** and **p = 0.955**).
- **Sample size savings:** Pre-test and test-period transactions correlate strongly (**r = 0.72**), so adjusting for each user's baseline history cuts required sample size by **51.4%**.
- **Smallest lift we can detect (5,000 users/group, 80% power):** **1.8% lift** with baseline control vs. **2.6% lift** for a simple A/B test.

![UPI A/B Test Setup and Pre-Test Group Balance](reports/figures/06_ab_setup_and_balance.png)

---

## Day 6 — A/B Test Results & Retention

- **Active 4-week lifts (baseline-controlled, verified in Python and R to `< 1e-9`):** **Cashback Nudge** lifted total transactions by **+6.4%** (95% CI: +5.2% to +7.6%, p < 0.001; simple A/B: +5.1%) with no clear gain in high-value spend (+1.9%, p = 0.252). **Credit on UPI** lifted high-value spend (`> INR 2,000`) by **+30.9%** (95% CI: +27.5% to +34.4%, p < 0.001; simple A/B: +30.1%) and total transactions by **+2.1%** (p < 0.001).
- **What stuck after offers stopped (Weeks 5–6):** Cashback's transaction lift dropped to **+2.0%** (**31% kept**, p = 0.006), while Credit on UPI kept **+22.1%** high-value spend (**71% kept**, p < 0.001).
- **User group differences:** Cashback worked strongest on multi-app users (**+8.4%** vs. **+5.4%** for single-app users); Credit on UPI lifted high-value spend strongly in both groups (**+28.6%** multi-app vs. **+32.2%** single-app).
- **Illustrative unit cost (stylized assumptions in `DECISIONS.md`):** At INR 5 per rewarded small payment, Cashback costs roughly **INR 50 per extra transaction** over 4 weeks (INR 43 over 6 weeks) with no fee revenue below INR 2,000; Credit on UPI stays **self-funding** (+INR 18.90/user net in Weeks 1–4) under a modest 0.40% yield on incremental `> INR 2,000` spend.

![UPI A/B Test Results and Post-Promo Retention](reports/figures/07_ab_results_and_retention.png)

---

## Day 7 — User Feature Preference Study

- **Simulated choice survey (9,600 tasks):** Built a simulated choice survey of **1,200 Indian UPI users** (8 tasks each) choosing between two challenger apps or staying on their current app, and matched Python and R estimates to within **`< 1e-13`**.
- **What matters most when switching (sums to 100%):** Payment reliability **39.0%**, cashback rate **27.3%**, instant Credit on UPI **21.1%**, and 1-tap checkout speed **12.6%**.
- **Cashback avoided per upgrade:** Cutting failures from 1.0% to 0.2% equals **1.35% cashback** (3.0% to 0.2%: **2.86%**), adding instant Credit on UPI equals **1.55%**, and adding 1-tap speed equals **0.93%**.
- **Predicted share switching vs. staying:** **Bundle A (Cashback Only, 2%)** wins **32.7%**, **Bundle B (Reliability + Speed, 0% cashback)** wins **36.7%**, and **Bundle C (Balanced Offer, 1% + Credit + 0.2% failures)** wins **74.8%** (2.3x more than pure cashback at half the subsidy).

![UPI User Feature Preferences and Challenger Switch Share](reports/figures/08_upi_feature_preferences.png)

---

## Reproduction

Run these commands from the repository root to recreate the processed datasets and all 8 charts:

```bash
# Day 1 (Python)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/python/01_ingest_and_eda.py

# Day 2 (R)
Rscript scripts/r/01_r_parity_validation.R
Rscript scripts/r/02_hhi_concentration.R

# Day 3 (Python + R verification)
python scripts/python/02_deceleration_and_breaks.py
Rscript scripts/r/03_deceleration_parity.R

# Day 5 (Simulated A/B setup, sample size & balance check)
python scripts/python/03_simulate_and_validate_ab.py

# Day 6 (A/B results, retention & R verification)
python scripts/python/04_analyze_ab_results.py
Rscript scripts/r/04_ab_results_parity.R

# Day 7 (Simulated feature preference study & R verification)
python scripts/python/05_conjoint_preference_study.py
Rscript scripts/r/05_conjoint_parity.R
```

Processed outputs are saved in `data/processed/`, and charts are exported to `reports/figures/` (300 DPI).

---

## Project Notes

- **[DECISIONS.md](DECISIONS.md)** — Full technical log covering calendar-day normalization, partial December 2026 exclusion, app name cleaning, Python–R verification checks, and statistical methodology.
- **[AGENTS.md](AGENTS.md)** — Repository chart design rules and the plain-language standard for professor-facing outputs.
