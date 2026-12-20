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

## Reproduction

From the repository root, create the Python virtual environment, install pinned dependencies, and run the Day 1 ingestion and estimation script:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/python/01_ingest_and_eda.py
```

Outputs are written to `data/processed/upi_monthly_clean.csv` and `reports/figures/` (`300 DPI`).

---

## Methodology & Standards

- **[DECISIONS.md](DECISIONS.md)** — Documents exact data-engineering and econometric choices, including **calendar-day normalization** (`days_in_month`, eliminating spurious dips in 28-day February and 30-day November), automated detection and **exclusion of partial month-to-date `December-2026`** (`16/31` elapsed days and early-month salary/EMI ticket-size bias), `C(cal_month)` seasonality controls, and HC3 robust standard errors.
- **[AGENTS.md](AGENTS.md)** — Defines the permanent **5 C's + Editorial Aesthetic** visualization protocol governing all Python and R figures exported to `reports/figures/`.
