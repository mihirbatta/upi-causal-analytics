# DECISIONS.md — Methodological & Data Engineering Decisions

This log records every permanent data-cleaning, normalization, and econometric modeling decision for the NPCI UPI causal analytics repository.

---

## 1. Multi-Year Raw File Ingestion & Immutability

- **Source files (`data/raw/`):** Six unmodified NPCI monthly `Product Statistics` Excel exports spanning FY 2021–22 through FY 2026–27:
  - `npci_upi_fy21_22.xlsx` (`April-2021` to `March-2022`, 12 rows)
  - `npci_upi_fy22_23.xlsx` (`April-2022` to `March-2023`, 12 rows)
  - `npci_upi_fy23_24.xlsx` (`April-2023` to `March-2024`, 12 rows)
  - `npci_upi_fy24_25.xlsx` (`April-2024` to `March-2025`, 12 rows)
  - `npci_upi_fy25_26.xlsx` (`April-2025` to `March-2026`, 12 rows)
  - `npci_upi_fy26_27.xlsx` (`April-2026` to `December-2026`, 9 rows; includes NPCI-reported daily average columns)
- **Raw immutability:** Every Excel file in `data/raw/` is kept byte-identical to its downloaded NPCI source and is never overwritten or re-saved.
- **Schema harmonization & sanitization:** `scripts/python/01_ingest_and_eda.py` dynamically matches column headers across the 4-column (`FY22–FY26`, includes `No. of Banks live on UPI`) and 5-column (`FY27`, includes `Avg. Daily Volume` and `Avg. Daily Value`) layouts, strips Indian comma grouping (e.g., `'29,52,542.05'`) and trailing tab characters (e.g., `'18,301.51\t'`), sorts chronologically, and deduplicates by month (`69` continuous months, `0` gaps). On overlapping months, rows with NPCI daily-average columns take precedence.

---

## 2. Calendar-Day Normalization (`days_in_month`)

- **Rule:** Never compare raw monthly transaction totals across months of unequal length (28, 29, 30, or 31 days). Normalize every complete month's volume and value by its exact Gregorian calendar day count via `calendar.monthrange(year, month)[1]`:
  - `daily_volume_mn = volume_mn / days_in_month`
  - `daily_value_cr = value_cr / days_in_month`
- **Empirical justification (spurious dips eliminated):** Without calendar-day normalization, shorter months generate artificial headline drops that reverse once put on a daily run-rate basis:

| Month | Calendar Days vs. Prior Month | Raw Total Volume MoM | Normalized Daily Volume MoM |
| :--- | :--- | :---: | :---: |
| February 2025 | 28d vs. Jan 2025 (31d) | -5.24% | +4.92% |
| February 2026 | 28d vs. Jan 2026 (31d) | -6.03% | +4.04% |
| November 2025 | 30d vs. Oct 2025 (31d) | -1.13% | +2.17% |
| November 2026 | 30d vs. Oct 2026 (31d) | -2.95% | +0.28% |

- **Ticket-size formula:** Average ticket size in INR is invariant to calendar days on complete months: `avg_ticket_inr = (value_cr * 10.0) / volume_mn` (since 1 Crore INR = 10⁷ INR and 1 Million transactions = 10⁶ transactions).

---

## 3. Exclusion of Partial Month-to-Date `December-2026`

- **Detection rule:** Whenever NPCI-reported `Avg. Daily Volume (In Mn.)` is present, compute implied elapsed days `implied_days = volume_mn / npci_avg_daily_volume_mn`. Flag any observation satisfying `implied_days < days_in_month - 0.5` with `is_partial_month = True`.
- **Empirical finding (`December-2026`):** `13,571.91 Mn / 848.2444 Mn/day = 16.00` implied elapsed days out of `31` calendar days (Dec 1–16 MTD snapshot).
  1. **Denominator-truncation cliff:** Blindly dividing `13,571.91` by `31` yields a bogus `437.80M/day` (-46.9% vs. November 2026), whereas the true elapsed-day run rate is `848.24M/day` (+2.96% vs. November 2026).
  2. **Early-month ticket-size composition bias:** Days 1–16 concentrate recurring high-value salary credits, rent, EMIs, and utility bill payments, inflating MTD average ticket size to `₹1,324.16` (+5.13% above full-month November 2026's `₹1,259.53`).
- **Handling:** `December-2026` is **retained** in `data/processed/upi_monthly_clean.csv` (with `is_partial_month = True`, `effective_days = 16`, and both naive and elapsed-day columns) for full auditability, but is **excluded from all OLS trend regressions and presentation charts** (`n = 68` complete months: `April-2021` through `November-2026`).

---

## 4. Log-Linear Trend Specification, Seasonality Controls & HC3 Standard Errors

- **Model specifications** (estimated on `n = 68` complete months, `April-2021` to `November-2026`):
  - `log(daily_volume_mn) ~ t_months + C(cal_month)`
  - `log(avg_ticket_inr) ~ t_months + C(cal_month)`
- **Calendar-month fixed effects (`C(cal_month)`):** Absorb recurring annual patterns (e.g., Q3 festive spending lifting average ticket size in October–November, FY-end March settlement spikes), improving ticket-model fit from `R² = 0.971` (uncontrolled) to `R² = 0.982` and ensuring the `t_months` trend slope is free from start/end-month seasonal tilt.
- **Why HC3 heteroskedasticity-robust standard errors:** Across a 5.7-year window where daily UPI volume scales 9.4× (from `88.0M/day` in Apr 2021 to `823.8M/day` in Nov 2026), residual variance is not guaranteed to be constant across time or calendar months. We use MacKinnon–White **HC3** (`cov_type="HC3"` in `statsmodels`; `vcovHC(..., type = "HC3")` in R `sandwich`), which applies leverage-adjusted finite-sample weighting $(1 - h_{ii})^{-2}$ to prevent anti-conservative standard errors.
- **Planned causal extensions:** Subsequent scripts will evaluate (a) quadratic / spline deceleration in volume growth (as late-2026 daily volume moderates slightly below the constant-rate exponential trend), (b) HAC / Newey–West standard errors to account for serial autocorrelation in monthly macro time series, and (c) structural-break / interrupted-time-series specifications around the September 2022 UPI Lite & RuPay Credit-on-UPI launches.
