# NPCI UPI Causal Analytics

## Abstract

This repository constructs a reproducible Python and R empirical research pipeline examining the structural evolution of India's Unified Payments Interface (UPI) using official monthly transaction statistics published by the National Payments Corporation of India (NPCI). By linking multi-year macro payment trends (FY 2021–22 through FY 2026–27) with subsequent causal experimentation and discrete choice modeling, the project aims to separate secular merchant-payment adoption and ticket-size compression from calendar seasonality and policy shocks. Day 1 establishes immutable raw-data ingestion, calendar-normalized panel construction, heteroskedasticity-robust log-linear trend estimates, and publication-grade visual diagnostics.

---

## Day 1 Empirical Findings (HC3 Seasonal OLS)

Estimated on **`n = 68` complete months** (`Apr 2021 – Nov 2026`) using `log(y) ~ t_months + C(cal_month)` with calendar-month fixed effects (reference: January) and MacKinnon–White **HC3** robust standard errors:

| Outcome | Window Change (`Apr '21 → Nov '26`) | `Intercept` (HC3 SE) | `t_months` β₁ (HC3 SE) | Implied Rate | R² | p-value |
| :--- | :--- | ---: | ---: | :---: | :---: | :---: |
| **Daily Volume** (`log_daily_volume`) | `88.0M → 823.8M/day` (`9.4×`) | `4.8194` (`0.0637`) | `+0.03211` (`0.00125`) | **`+47.0%/yr`** (`+3.26%/mo`) | `0.959` | `< 0.001` |
| **Avg. Ticket Size** (`log_avg_ticket_inr`) | `₹1,869 → ₹1,260` (`-32.6%`) | `7.5441` (`0.0088`) | `-0.00674` (`0.00017`) | **`-7.8%/yr`** (`-0.67%/mo`) | `0.982` | `< 0.001` |

*Note: Partial month-to-date `December-2026` (`16/31` elapsed days) is retained in `data/processed/upi_monthly_clean.csv` for auditability and excluded from all regressions and figures.*

---

## Key Figures

![UPI Daily Transaction Volume Growth](reports/figures/01_upi_volume_growth.png)

![UPI Average Ticket Size Compression](reports/figures/02_upi_ticket_compression.png)

---

## Day 2: R Regression Parity & TPAP Market Concentration Audit

- **Python vs. R HC3 parity confirmed (`n = 68` complete months, `Apr 2021 – Nov 2026`):** Re-estimating both Day 1 seasonal log-linear OLS models in R (`lm()`, `sandwich::vcovHC(..., type = "HC3")`, `lmtest::coeftest()`, `broom::tidy()`) reproduces Python `statsmodels` (`cov_type="HC3"`) across all 14 compared estimates with **`max |diff| = 4.81e-12` (`< 1e-11`, well within `1e-5`)**. *(Note: `lmtest::coeftest()` evaluates p-values on Student-t with `df = 55`, while `statsmodels` uses asymptotic normal z; test statistics match identically and both yield `p < 0.001`.)*

### 24-Month Concentration Audit (`Dec 2024 – Nov 2026`)

| Metric | Start (`Dec '24` / `Feb '25` roll-3m) | Latest (`Nov '26`) | Change | HC3 Trend / Milestone |
| :--- | ---: | ---: | ---: | :--- |
| **Monthly HHI** (`n = 24`) | `3,780.5` | **`3,157.5`** | `-623.0` (`-16.5%`) | `-26.09 pts/mo`, `p < 0.001`, `R² = 0.989` (exceeds both 2,500 & 1,800 thresholds) |
| **Monthly CR2** (`PhonePe + GPay`) | `85.62%` | **`76.99%`** | `-8.62 pp` | First fell below `80%` in **`Apr 2026`** (`79.67%`) |
| **Monthly CR3** (Top 3 Apps) | `92.59%` | **`84.91%`** | `-7.68 pp` | App-sum covers `97.5%–99.5%` of aggregate NPCI volume |
| **PhonePe** (Rolling 3m, `n = 22`) | `48.33%` | **`45.40%`** | `-2.93 pp` | `-0.105 pp/mo`, `p < 0.001`, `R² = 0.820` → **`~May 2039`** (30% cap) |
| **Google Pay** (Rolling 3m, `n = 22`) | `36.97%` | **`32.00%`** | `-4.97 pp` | `-0.264 pp/mo`, `p < 0.001`, `R² = 0.983` → **`~Jul 2027`** (30% cap) |
| **Top Challengers** (Rolling 3m) | `Paytm 6.89%` | `Paytm 8.00%` | `+1.11 pp` | Fastest gainers: `Navi` (`1.44% → 5.11%`, `+3.67 pp`), `super.money` (`0.74% → 1.66%`, `+0.92 pp`) |

![UPI TPAP Rolling 3-Month Shares vs. 30% Cap](reports/figures/03_upi_tpap_duopoly_cap.png)

![UPI Monthly App HHI Concentration](reports/figures/04_upi_hhi_concentration.png)

Run the Day 2 R parity and concentration scripts from the repository root:

```bash
Rscript scripts/r/01_r_parity_validation.R
Rscript scripts/r/02_hhi_concentration.R
```

---

## Day 3: Quadratic Maturation & Structural Break Audit

Comparing three HC3 seasonal OLS models of `log(daily_volume_mn)` on `n = 68` complete months (`Apr 2021 – Nov 2026`; `C(cal_month)` controls) confirms smooth scale maturation vastly outperforms both a constant-rate exponential trend and a single September 2022 policy break (`max |diff| = 1.65e-12` across 25 Python–R parity checks):

| Model | Key Term(s) (HC3 SE, p-value) | R² | Adj. R² | ΔAIC vs. M1 | ΔBIC vs. M1 | Implied Annualized Pace |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **M1: Baseline Log-Linear** | `t = +0.03211` (`0.00125`, `< 0.001`) | `0.9593` | `0.9505` | `0.00` | `0.00` | `+47.0%/yr` (constant) |
| **M2: Quadratic Maturation** | `t = +0.05706` (`0.00163`), `t² = -0.000372` (`0.000021`, `< 0.001`) | **`0.9976`** | **`0.9970`** | **`-190.60`** | **`-188.39`** | **`+98.3%` (`Apr '21`) → `+47.7%` (`Jan '24`) → `+9.0%` (`Nov '26`)** |
| **M3: Sep 2022 Break** | `post = +0.61704` (`0.05334`), `t×post = -0.03352` (`0.00391`, `< 0.001`) | `0.9927` | `0.9908` | `-112.81` | `-108.37` | `+103.9%` pre → `+36.4%` post |

*Note: Raw `AIC = -58.43` (M1), `-249.03` (M2), `-171.24` (M3) in `statsmodels`; Model 2 beats Model 3 by `ΔAIC = -77.80` (`ΔBIC = -80.02`). Right-boundary caveat: actual Nov 2026 YoY daily growth is `+20.8%` vs. Model 2's instantaneous endpoint derivative `+9.0%/yr`.*

![UPI Volume Growth Deceleration](reports/figures/05_upi_growth_deceleration.png)

```bash
python scripts/python/02_deceleration_and_breaks.py
Rscript scripts/r/03_deceleration_parity.R
```

---

## Day 4: Empirical Research Memo & Policy Bridge

An executive 2-page synthesis translating our verified Day 1–3 econometric findings (`n = 68` macro panel, `n = 24` TPAP HHI panel, Python–R HC3 parity `< 5e-12`) into the December 2026 NPCI policy debate and Project 1's upcoming causal A/B/n experiment (Days 7–9):

- **[reports/research_memo.md](reports/research_memo.md)** — Editable Markdown memo covering the Executive Claim, Empirical Synthesis (Figures 1–5), Dec 2026 tiered MDR (`0.4%` on P2M `> ₹2,000`, capped at `₹300`; zero MDR `≤ ₹2,000`) & Credit-on-UPI (`RuPay CC` + `CLIF/CLIB`) tension, and SRM/CUPED/DiD experimental design preview.
- **[reports/research_memo.pdf](reports/research_memo.pdf)** — Print-ready 2-page editorial PDF styled in the repository's warm `#FAF9F6` / `#1B3B6F` / `#A63A2B` palette with embedded Figures 2–5.

---

## Reproduction

From the repository root, create the Python virtual environment, install pinned dependencies, and run the Day 1–3 pipelines:

```bash
# Day 1 (Python)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/python/01_ingest_and_eda.py

# Day 2 (R)
Rscript scripts/r/01_r_parity_validation.R
Rscript scripts/r/02_hhi_concentration.R

# Day 3 (Python + R parity)
python scripts/python/02_deceleration_and_breaks.py
Rscript scripts/r/03_deceleration_parity.R
```

Outputs are written to `data/processed/` (`upi_monthly_clean.csv`, `upi_app_shares_monthly.csv`, `upi_hhi_monthly.csv`, `upi_deceleration_models.csv`) and `reports/figures/` (`300 DPI`).

---

## Methodology & Standards

- **[DECISIONS.md](DECISIONS.md)** — Documents exact data-engineering and econometric choices, including **calendar-day normalization** (`days_in_month`, eliminating spurious dips in 28-day February and 30-day November), **exclusion of partial month-to-date `December-2026`** (`16/31` elapsed days and early-month salary/EMI ticket-size bias), `C(cal_month)` seasonality controls, HC3 robust SEs, Day 2 R parity, app-name standardization, coverage checks, volume-weighted rolling 3-month shares, DOJ/FTC HHI thresholds (`2,500` in 2010 vs. `1,800` in 2023), and Day 3 quadratic maturation AIC/BIC justification.
- **[AGENTS.md](AGENTS.md)** — Defines the permanent **5 C's + Editorial Aesthetic** visualization protocol governing all Python and R figures exported to `reports/figures/`.
