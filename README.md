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

## Reproduction

From the repository root, create the Python virtual environment, install pinned dependencies, and run the Day 1 and Day 2 pipelines:

```bash
# Day 1 (Python)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/python/01_ingest_and_eda.py

# Day 2 (R)
Rscript scripts/r/01_r_parity_validation.R
Rscript scripts/r/02_hhi_concentration.R
```

Outputs are written to `data/processed/` (`upi_monthly_clean.csv`, `upi_app_shares_monthly.csv`, `upi_hhi_monthly.csv`) and `reports/figures/` (`300 DPI`).

---

## Methodology & Standards

- **[DECISIONS.md](DECISIONS.md)** — Documents exact data-engineering and econometric choices, including **calendar-day normalization** (`days_in_month`, eliminating spurious dips in 28-day February and 30-day November), **exclusion of partial month-to-date `December-2026`** (`16/31` elapsed days and early-month salary/EMI ticket-size bias), `C(cal_month)` seasonality controls, HC3 robust SEs, Day 2 R parity, app-name standardization, coverage checks, volume-weighted rolling 3-month shares, and DOJ/FTC HHI thresholds (`2,500` in 2010 vs. `1,800` in 2023).
- **[AGENTS.md](AGENTS.md)** — Defines the permanent **5 C's + Editorial Aesthetic** visualization protocol governing all Python and R figures exported to `reports/figures/`.
