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
- **Completed robustness & structural extensions:** Quadratic deceleration and the September 2022 policy-break specification are completed in **Section 10** (`scripts/python/02_deceleration_and_breaks.py`), and Newey–West (HAC) serial-correlation robustness checks across macro and app series are logged in **Section 14**.

---

## 5. Day 2 Cross-Language Python–R HC3 Parity Verification

- **Verification script:** `scripts/r/01_r_parity_validation.R` reads `data/processed/upi_monthly_clean.csv`, excludes `is_partial_month == TRUE` (`December-2026`, keeping `n = 68` complete months `Apr 2021 – Nov 2026`), sets `factor(cal_month, levels = 1:12)` (reference: January), and fits both Day 1 seasonal log-linear models using `lm()`, `sandwich::vcovHC(..., type = "HC3")`, `lmtest::coeftest()`, and `broom::tidy()`.
- **Parity result:** All 14 compared metrics (`Intercept`, `Intercept HC3 SE`, `t_months coef`, `t_months HC3 SE`, `t_months test stat`, `R²`, `Adj. R²` across both models) agree within **`4.810e-12`** (threshold `< 1e-5`):
  - Daily Volume: `t_months = +0.032108` (`HC3 SE = 0.001245`, `stat = +25.784`, `R² = 0.959338`)
  - Avg. Ticket Size: `t_months = -0.006738` (`HC3 SE = 0.000168`, `stat = -40.145`, `R² = 0.982347`)
- **Degrees-of-freedom convention (`z` vs. `t`):** `statsmodels` (`cov_type="HC3"`) reports asymptotic normal `z` p-values, whereas `lmtest::coeftest()` evaluates two-sided p-values against Student-*t*(`df = 55`). Point estimates, HC3 standard errors, and test statistics are numerically identical (`< 5e-12`), and both yield `p < 0.001` (`< 1e-30`).

---

## 6. UPI Applications Ingestion, Schema Hygiene & Name Standardization (`2024_12`–`2026_11`)

- **Source archive (`data/raw/upi_apps/`):** 24 unmodified monthly NPCI UPI Applications Excel workbooks (`2024_12.xlsx` through `2026_11.xlsx`, zero missing months).
- **Schema quirks handled dynamically in `scripts/r/02_hhi_concentration.R`:**
  - Sheet names vary across releases (`Sheet1`, `Sheet12`, `Sheet21`, `Sheet78`, `UPI Apps`); the parser always reads sheet index `1` as raw text and forward-fills merged 3-row group headers.
  - **10- vs. 12-column shift:** `2025_01`, `2025_02`, `2026_10`, and `2026_11` omit the `On-us Transactions` column pair (10 columns total; `Total` in cols 9–10), while the other 20 months include it (12 columns total; `Total` in cols 11–12). `Customer Initiated` and `Total` columns are located dynamically from header text.
  - **Mixed string/float formatting:** Indian comma-formatted strings (e.g., `'9,799.14'`, `'13,60,501.94'`) are stripped of commas prior to numeric conversion.
  - **Duplicate trailing `'Others'` row (`2025_08.xlsx`):** Row 87 (`Sr.No. 84`, `2.41 Mn`) is followed by a leftover copy-paste Row 88 (`Sr.No. 85`, `2.31 Mn`, matching July 2025's `'Others'` row). The parser retains the first `'Others'` row and drops any duplicate trailing `'Others'` row per month.
- **Explicit app-name standardization dictionary:** Trailing `#` footnotes and repeated internal spaces are stripped, and variants are mapped to canonical names (`44` apps merged >1 raw spelling variant). Key mappings:

| Canonical Name | Raw Variants Observed |
| :--- | :--- |
| `PhonePe` | `PhonePe`, `PhonePe #` |
| `Google Pay` | `Google Pay`, `Google Pay #`, `Google Pay  #`, `GooglePay #` |
| `Paytm` | `Paytm`, `Paytm #` *(also maps `Paytm Payments Bank App`, `One97 Communications` if encountered)* |
| `Slice` | `Slice #`, `Slice Small Finance Bank Apps` |
| `Navi` | `Navi`, `Navi #` |
| `super.money` | `super.money`, `super.money #` |
| `BHIM` | `BHIM`, `BHIM #` |
| `FamApp by Trio` | `FamApp by Trio`, `FamApp by Trio #` |
| `WhatsApp` | `Whatsapp`, `Whatsapp #` |
| `CRED` | `Cred`, `Cred #` |
| `Amazon Pay` | `Amazon Pay`, `Amazon Pay #` |
| `MobiKwik` | `Mobikwik`, `Mobikwik #` |
| `BharatPe` | `Bharat Pe`, `Bharat Pe #` |
| `LXME` | `LXME #`, `Lxme UPI`, `Lxme UPI #` |
| `Kredit.Pe` | `Kredit Pe`, `Kredit Pe #`, `Kredit.Pe #` |
| `Cheq` | `Cheq`, `Cheq #`, `CheQ #` |

---

## 7. App-Level Volume vs. Aggregate NPCI Coverage Check

- **Denominator choice:** Monthly app market shares (`share_pct`) use **total reported app volume** (`sum(total_vol_mn)` across all listed apps plus `'Others'`) as the denominator, ensuring shares sum strictly to `100%` within each month for valid HHI (`Σ share_pct²`).
- **Coverage vs. aggregate NPCI (`data/processed/upi_monthly_clean.csv`):**
  - Total reported app volume covers **`97.53%` (`Dec 2025`) to `99.49%` (`Aug 2026`)**, mean **`98.66%`**, jumping from `97.88%` (`Feb 2026`) to `99.34%` (`Mar 2026`) as NPCI tightened reporting coverage.
  - Customer-initiated app volume covers **`96.27%` to `98.22%`**, mean **`97.65%`**.
  - The remaining `0.5%–2.5%` gap reflects non-app / bank-backend flows, B2C/B2B/on-us settlement differences, and micro-volume apps below NPCI's disclosure cutoff.

---

## 8. Volume-Weighted Rolling 3-Month TPAP Share Formula

- To match NPCI's official 30% TPAP market-share cap definition, rolling 3-month shares are **volume-weighted** over the trailing 3 consecutive months rather than a simple unweighted average of monthly percentages:

$$\text{roll3\_share\_pct}_{i,t} = \frac{\sum_{s=t-2}^{t} \text{total\_vol\_mn}_{i,s}}{\sum_{s=t-2}^{t} \text{month\_total\_app\_vol\_mn}_{s}} \times 100$$

- Absent app-months are zero-filled before applying `zoo::rollsumr(..., k = 3)`. Across the 24 raw months (`Dec 2024 – Nov 2026`), this yields **`n = 22` complete rolling 3-month windows (`Feb 2025 – Nov 2026`)**.

---

## 9. Linear Compliance Projection Caveat

- **HC3 deconcentration projections** solve `(30 - b0) / b1` using linear OLS slopes fitted on `Feb 2025 – Nov 2026` (`n = 22` rolling 3-month windows):
  - **Google Pay:** `β₁ = -0.2635 pp/mo` (`HC3 SE = 0.0093`, `p < 0.001`, `R² = 0.983`) → implied organic crossing **`Jul 2027`** (`+7.1` mos after Nov 2026).
  - **PhonePe:** `β₁ = -0.1047 pp/mo` (`HC3 SE = 0.0123`, `p < 0.001`, `R² = 0.820`) → implied organic crossing **`May 2039`** (`+149.2` mos after Nov 2026).
  - **Monthly HHI (`n = 24`):** `β₁ = -26.09 pts/mo` (`HC3 SE = 0.53`, `p < 0.001`, `R² = 0.989`) → linear `2,500` crossing **`Jan 2029`**.
- **Caveat:** These dates are **counterfactual linear benchmarks**, not point forecasts. Long-horizon extrapolations (especially PhonePe's 12+ year projection) assume a constant monthly percentage-point decline without saturation effects, competitive cashback shocks, credit-line-on-UPI shifts, or binding NPCI onboarding restrictions. Subsequent causal modules should evaluate non-linear / logistic decay and structural breaks around cap-deadline extensions.
- **Antitrust HHI threshold note:** Our reference line at HHI = 2,500 reflects the classic 2010 DOJ/FTC Horizontal Merger Guidelines high-concentration threshold.
  The 2023 DOJ/FTC Merger Guidelines lowered this high-concentration threshold to HHI = 1,800, meaning UPI's November 2026 HHI (3,157.5) substantially exceeds both standards.

---

## 10. Day 3: Quadratic Volume Maturation vs. Sep 2022 Structural Break

- **Sample & estimator:** All three models are estimated on `n = 68` complete months (`Apr 2021 – Nov 2026`; partial `Dec 2026` MTD excluded) using calendar-month fixed effects (`C(cal_month)` / `factor(cal_month)`, ref: January) and MacKinnon–White **HC3** robust standard errors:
  - **Model 1 (Baseline Log-Linear):** `log(daily_volume_mn) ~ t_months + C(cal_month)` → `R² = 0.9593`, `Adj. R² = 0.9505`, `AIC = -58.43`, `BIC = -29.57` (Python `statsmodels` convention).
  - **Model 2 (Quadratic Maturation):** `log(daily_volume_mn) ~ t_months + I(t_months^2) + C(cal_month)` → `R² = 0.9976`, `Adj. R² = 0.9970`, `AIC = -249.03` (`ΔAIC = -190.60` vs. M1; `-77.80` vs. M3), `BIC = -217.96` (`ΔBIC = -188.39` vs. M1; `-80.02` vs. M3). Quadratic term `β₂ = -0.00037240/mo²` (`HC3 SE = 0.00002056`, `z = -18.11`, `p = 2.55e-73`).
  - **Model 3 (Sep 2022 Policy Break):** `log(daily_volume_mn) ~ t_months + post_sep2022 + t_months:post_sep2022 + C(cal_month)` (`n_pre = 17`, `n_post = 51`) → `R² = 0.9927`, `Adj. R² = 0.9908`, `AIC = -171.24` (`ΔAIC = -112.81` vs. M1), `BIC = -137.94`. Pre-Sep 2022 pace `+103.92%/yr` → Post-Sep 2022 pace `+36.39%/yr` (interaction `β = -0.033517`, `p = 1.12e-17`).
- **AIC/BIC selection justification:** Model 2 overwhelmingly dominates both Model 1 (`ΔAIC = -190.60`, `ΔBIC = -188.39`) and the single-knot Model 3 (`ΔAIC = -77.80`, `ΔBIC = -80.02`), showing UPI's slowdown is better characterized by continuous scale maturation rather than a discrete September 2022 regime jump.
- **Instantaneous derivative growth rate (Model 2):** Differentiating $\ln(V_t) = \beta_0 + \beta_1 t + \beta_2 t^2 + \gamma_{m(t)}$ yields monthly log growth $g(t) = \beta_1 + 2\beta_2 t$, annualized as $(\exp(12\,g(t)) - 1) \times 100$: **`+98.32%/yr`** (`Apr 2021`, `t = 0`) → **`+47.66%/yr`** (`Jan 2024`, `t = 33`) → **`+8.97%/yr`** (`Nov 2026`, `t = 67`).
- **Right-boundary parabolic caveat:** A global quadratic bends steeply downward near sample endpoints; actual November 2026 YoY daily volume growth is **`+20.76%`** (vs. `+8.97%/yr` instantaneous derivative). Do not extrapolate the quadratic term forward past 2027 without switching to logistic/Gompertz saturation or piecewise spline specs.
- **Python–R parity & AIC/BIC offset:** `scripts/r/03_deceleration_parity.R` matches all 25 checks (`M1–M3` intercepts, slopes, quadratic/interaction terms, HC3 SEs, `R²`, `Adj. R²`, `ΔAIC`, `ΔBIC`) within **`1.648e-12`** (`< 1e-5`). Raw R `AIC`/`BIC` differ from `statsmodels` by exactly `+2.0000` and `+ln(68) = +4.2195` because R includes residual variance `σ²` as an extra estimated parameter.

---

## 11. Day 5: Calibrated 3-Arm UPI A/B Simulation, Power & Balance Validation

- **Synthetic data disclaimer:** `data/processed/ab_experiment_users.csv` (`15,000` rows) and `data/processed/ab_experiment_panel.csv.gz` (`150,000` rows, gzipped) are **synthetic user-level data** generated for experimental methodology validation. They are **not** real user-level NPCI transaction records; baseline ticket amounts are calibrated directly to the real November 2026 NPCI aggregate average ticket size (`INR 1,259.53` in `data/processed/upi_monthly_clean.csv`).
- **Randomization & DGP (`seed = 202612`):**
  - Independent 1:1:1 assignment (`rng = np.random.default_rng(202612)`) across `Control` (`n = 4,933`), `Cashback Nudge` (`n = 4,975`), and `Credit on UPI` (`n = 5,092`).
  - **SRM check:** Chi-square goodness-of-fit against `[5000, 5000, 5000]` yields `χ² = 2.7156`, `p = 0.2572` (no sample ratio mismatch).
  - **10-week panel:** 4 pre-test weeks (`-4` to `-1`), 4 test weeks (`1` to `4`), and 2 post-test weeks (`5` to `6`), with common weekly seasonality multipliers `τ = {-4: 0.98, -3: 1.00, -2: 1.02, -1: 1.00, 1: 1.01, 2: 1.02, 3: 1.00, 4: 1.03, 5: 1.01, 6: 1.02}`.
  - **User heterogeneity & 3-tier shifted-Gamma spend DGP:** `multi_app_user ~ Bernoulli(0.35)` (`35.07%` realized), `u_freq = clip(Gamma(8, 1/8), 0.25, ∞)`, `u_ticket ~ LogNormal(-0.03, 0.24)`, `u_high ~ Normal(0, 0.35)`. Weekly Poisson counts split across small (`≤ ₹500`, shifted-Gamma mean `≈ ₹186`), mid (`₹500–₹2,000`, mean `≈ ₹1,088`), and high-value (`> ₹2,000`, mean `≈ ₹6,290`) tiers, producing a realized pre-test transaction-weighted average ticket of **`INR 1,258.10`** (`0` zero-transaction users in pre-period).
  - **Treatment effects built into DGP:**
    - `Cashback Nudge` (`≤ ₹500` payments): multiplies small-ticket arrival rate `λ_s` by `1.175` (multi-app) / `1.115` (single-app) in Weeks 1–4, partially fading to `1.060` / `1.040` in Weeks 5–6.
    - `Credit on UPI` (`> ₹2,000` purchases): multiplies high-value rate `λ_h` by `1.22` and mean high-value spend by `1.05` in Weeks 1–4, retaining steadier lift (`1.175` rate, `1.04` spend) in Weeks 5–6.
- **Power & CUPED/ANCOVA variance reduction formulas:**
  - Two-sided Bonferroni-adjusted significance level `α = 0.025` (family-wise `0.05` across 2 treatment arms vs. `Control`), power `1 - β = 0.80` (`z_α/2 + z_β = 3.0830`).
  - Simple difference-in-means sample size per arm: $n_{\text{simple}} = \frac{2(z_{\alpha/2}+z_\beta)^2 \sigma_Y^2}{\Delta^2}$, where $\Delta = \mu_0 \times \text{lift}$.
  - CUPED linear covariate adjustment using pre-test 30-day transaction count $X$: $Y_{\text{adj}} = Y - \theta(X - \bar{X})$, $\theta = \text{Cov}(Y,X)/\text{Var}(X) = 0.7334$, yielding variance reduction $1 - \text{Var}(Y_{\text{adj}})/\text{Var}(Y) = r^2 = \mathbf{51.44\%}$ (`r = 0.7172`, Control `μ₀ = 20.542`, `σ₀ = 8.650`).
  - Minimum detectable relative lift at `n = 5,000/arm`: **`2.60%`** (unadjusted) vs. **`1.81%`** (CUPED-adjusted).
- **Covariate balance (SMD Love Plot) & parallel pre-trends:**
  - Pooled-SD standardized mean difference: $\text{SMD} = \frac{\bar{X}_t - \bar{X}_c}{\sqrt{0.5(s_t^2 + s_c^2)}}$. All 8 checks satisfy $|\text{SMD}| < 0.10$ (`max |SMD| = 0.0580` on `multi_app_user`, `Credit on UPI vs. Control`). Note: because `N ≈ 5,000/arm` gives high statistical power, minor random sampling differences can show small Welch t-test p-values (e.g., `multi_app_user` `p = 0.0037`, `pre_30d_txns` Cashback `p = 0.0394`) even when standardized effect sizes are negligible (`|SMD| ≤ 0.058`).
  - Parallel pre-trends OLS (`txns_total ~ week_num * C(arm, Treatment("Control"))` on Weeks `-4` to `-1`, user-clustered SEs): Cashback interaction `+0.01444 txns/wk` (`p = 0.4677`), Credit on UPI interaction `+0.00113 txns/wk` (`p = 0.9546`).

---

## 12. Day 6: A/B Lift Estimation, Post-Promo Retention, Python–R Parity & Stylized Unit Economics

- **Estimation specifications (`n = 15,000` simulated users, `data/processed/ab_experiment_users.csv`):**
  - **Simple A/B (difference in group means):** `y ~ C(arm, Treatment(reference="Control"))` with MacKinnon–White **HC3** heteroskedasticity-robust SEs (`statsmodels` `cov_type="HC3"` / R `sandwich::vcovHC(..., type = "HC3")`).
  - **Baseline-controlled (ANCOVA):** `y ~ C(arm, Treatment(reference="Control")) + pre_30d_txns + pre_30d_avg_ticket + pre_30d_high_value_share + multi_app_user` with HC3 SEs.
  - **Confidence intervals & retention ratio:** 95% CIs computed as `est ± 1.95996 × SE_HC3`, scaled by the Control-arm mean (`lift_pct = est / ctrl_mean × 100`). Post-promo retention share in Weeks 5–6 is defined as `(post_2w_lift_pct / test_4w_lift_pct) × 100`.
- **Headline HC3 parity verification (`scripts/r/04_ab_results_parity.R`):**
  - Replicated all 4 outcomes (`test_4w_txns`, `test_4w_high_spend_inr`, `post_2w_txns`, `post_2w_high_spend_inr`) × 2 estimation methods × 2 treatment arms = **`32 / 32` checks** (`16` lift estimates + `16` HC3 robust SEs).
  - **`max |R - Python| = 2.898e-10`** (threshold `< 1e-5`, **PASS**).
- **Subgroup & weekly dynamic specs:**
  - **Subgroups (`multi_app_user = 1` vs. `0`):** Baseline-controlled OLS on `test_4w_txns` and `test_4w_high_spend_inr` controlling for `pre_30d_txns`, `pre_30d_avg_ticket`, and `pre_30d_high_value_share` (`Cashback` 4w txns: **`+8.44%`** multi-app vs. **`+5.39%`** single-app; `Credit on UPI` 4w high-value spend: **`+28.58%`** multi-app vs. **`+32.16%`** single-app).
  - **Weekly dynamics (`data/processed/ab_weekly_trends.csv`, `40` rows):** Cross-sectional Simple and Baseline-controlled HC3 OLS fitted separately per week (`Weeks -4 to -1`, `1 to 4`, `5 to 6`) for `txns_total` and `spend_high_inr`.
- **Stylized unit-economics assumptions (illustrative only, not audited TPAP P&L data):**
  - **Cashback Nudge:** Assumed **`INR 5.00`** average cashback payout per rewarded small-ticket (`≤ ₹500`) payment × mean `13.11` small transactions/user in Weeks 1–4 = **`INR 65.56/user`** 4-week cost; zero direct merchant fee revenue on `≤ ₹500` payments (`net_4w = -INR 65.56/user`). Divided by baseline-controlled incremental transactions (`+1.32` in W1–4; `+1.52` across W1–6): **`INR 49.81`/extra txn** (4-week) or **`INR 43.08`/extra txn** (6-week incl. Weeks 5–6 carryover).
  - **Credit on UPI:** Assumed **`INR 2.00/user`** checkout prompt/ops cost and **`0.40%`** illustrative net merchant/credit yield applied to baseline-controlled incremental `> ₹2,000` spend (`+INR 5,223.85/user` in W1–4 → **`INR 20.90`** yield, **`+INR 18.90/user`** net in W1–4; `+INR 7,135.40/user` across W1–6 → **`+INR 26.54/user`** net in W1–6). Cost per incremental transaction (`+0.43` in W1–4): **`INR 4.67`/extra txn**.

---

## 13. Day 7: Simulated UPI Feature Preference Study & Python–R Choice Model Parity

- **Simulated survey disclaimer:** `data/processed/conjoint_survey_choices.csv.gz` (`28,800` alternative rows across `9,600` choice tasks, gzipped to `129 KB`) is a **simulated discrete-choice survey** (`seed = 202612`, `N = 1,200` respondents × `8` choice tasks), not real user survey responses. It is calibrated to reflect realistic Indian UPI switching priorities for methodology validation.
- **Experimental design & MNL / Conditional Logit DGP:**
  - Each task presents 2 non-identical challenger offers (`Challenger A`, `Challenger B`) and 1 status-quo opt-out (`Current App`, `stay_current = 1`).
  - Four challenger attributes: `cashback_pct` (`0%, 1%, 2%`), `reliability` (`3.0%` baseline vs. `1.0%` standard vs. `0.2%` very low failures), `credit_upi` (`0/1`), and `speed_1tap` (`0/1`, `5s` vs. `< 2s`).
  - Random utility $U_{mj} = X_{mj}\beta + \varepsilon_{mj}$ with i.i.d. Gumbel(0, 1) shocks and true calibration weights $\beta_{\text{true}} = [0.63, 0.95, 1.80, 0.94, 0.60, 2.90]$ (`cashback_pct`, `rel_standard`, `rel_very_low`, `credit_upi`, `speed_1tap`, `stay_current`). Realized choices: `28.77%` Challenger A, `29.05%` Challenger B, `42.18%` Current App.
- **Estimation & fit (Python analytic MLE vs. R `survival::clogit`):**
  - Estimated via `scipy.optimize.minimize(..., method="Newton-CG")` with exact analytic gradient and exact Fisher Information Hessian (`13` iterations): log-likelihood `-8,688.33`, null log-likelihood `-10,546.68`, McFadden pseudo-R² = **`0.1762`**.
  - **Cross-language parity (`scripts/r/05_conjoint_parity.R`):** Exact conditional logit using `survival::clogit(..., strata(task_id), method = "efron")` matches all `6` coefficients and `6` standard errors (`12 / 12` checks) with **`max |R - Python| = 4.707e-14`** (threshold `< 1e-4`, **PASS**).
- **Part-worth importance spans & WTP (cashback-equivalent ratios with delta-method SEs):**
  - Relative feature importance (range normalized to `100%`): Payment reliability `β_vlow` (**`38.99%`**), Cashback rate `2 × β_cb` (**`27.26%`**), Credit on UPI `β_cr` (**`21.13%`**), Checkout speed `β_sp` (**`12.61%`**).
  - Cashback-equivalent WTP ratios: cutting failures `3.0% → 0.2%` = **`2.86%`** (`[2.63%, 3.09%]`), `1.0% → 0.2%` = **`1.35%`** (`[1.20%, 1.50%]`), Instant Credit on UPI = **`1.55%`** (`[1.40%, 1.70%]`), 1-tap speed = **`0.93%`** (`[0.80%, 1.05%]`).
- **Predicted challenger switch shares (pairwise vs. staying on Current App, $\sigma(x_b^\top \hat\beta - \hat\beta_{\text{stay}})$):**
  - Bundle A (Cashback Only: `2%`, `1.0%` fail, no credit, `5s`): **`32.72%`** (`[30.72%, 34.71%]`).
  - Bundle B (Reliability + Speed: `0%`, `0.2%` fail, no credit, `<2s`): **`36.72%`** (`[34.63%, 38.81%]`).
  - Bundle C (Balanced Challenger: `1%`, `0.2%` fail, Credit on UPI, `<2s`): **`74.81%`** (`[73.34%, 76.28%]`).

---

## 14. IIM Faculty Audit & Rectification Log

Following an adversarial economics/marketing/IS review on branch `day8_final_summary`, every identified methodological, statistical, reproducibility, and visual issue was rectified without altering any underlying regression point estimate, random seed (`202612`), or pre-refactor CSV baseline:

### A. Newey–West (HAC) Serial-Correlation Robustness Audit
Because monthly time series and overlapping rolling 3-month market shares can exhibit autocorrelation, every headline trend regression was re-tested with lag-adjusted **Newey–West (HAC)** standard errors (`statsmodels` `cov_type="HAC"` in Python; `sandwich::NeweyWest(..., prewhite = FALSE, adjust = TRUE)` in R). **Every headline `p < 0.001` result holds overwhelmingly:**

| Series & Parameter | Coefficient | HC3 SE (`p`) | Newey–West Lag | HAC SE (`stat`, `p`) | Verdict |
| :--- | ---: | :--- | :---: | :--- | :---: |
| Day 1 Daily Volume (`t_months`, Py) | `+0.032108` | `0.001245` (`1.34e-146`) | `3` | `0.001802` (`z = +17.82`, `4.82e-71`) | `p < 0.001` |
| Day 1 Avg. Ticket (`t_months`, Py) | `-0.006738` | `0.000168` (`< 1e-300`) | `3` | `0.000236` (`z = -28.55`, `2.54e-179`) | `p < 0.001` |
| Day 3 M2 Linear Term (`t_months`, Py) | `+0.057059` | `0.001632` (`6.89e-268`) | `3` | `0.001853` (`z = +30.79`, `3.27e-208`) | `p < 0.001` |
| Day 3 M2 Curvature (`t_months²`, Py) | `-0.000372` | `0.000021` (`2.55e-73`) | `3` | `0.000023` (`z = -15.94`, `3.42e-57`) | `p < 0.001` |
| Day 3 M3 Break (`t_months:post`, Py) | `-0.033517` | `0.003915` (`1.12e-17`) | `3` | `0.003667` (`z = -9.14`, `6.18e-20`) | `p < 0.001` |
| Day 2 Monthly HHI (`t_months`, R `adjust=TRUE`) | `-26.09052` | `0.53338` (`6.06e-24`) | `3` | `0.81955` (`t = -31.84`, `6.76e-20`) | `p < 0.001` |
| Day 2 PhonePe Roll-3m (`t_months`, R `adjust=TRUE`) | `-0.10467` | `0.01226` (`4.18e-08`) | `2` | `0.01618` (`t = -6.47`, `2.62e-06`) | `p < 0.001` |
| Day 2 Google Pay Roll-3m (`t_months`, R `adjust=TRUE`) | `-0.26355` | `0.00931` (`1.30e-17`) | `2` | `0.01177` (`t = -22.40`, `1.23e-15`) | `p < 0.001` |

*(Quiet assertions verifying `HAC p < 0.001` now run automatically inside `01_ingest_and_eda.py`, `02_deceleration_and_breaks.py`, and `02_hhi_concentration.R`. In Python `statsmodels` without `adjust=TRUE`, HHI / PhonePe / GPay HAC SEs are `0.78466`, `0.01542`, and `0.01122`, likewise `p < 1e-11`.)*

### B. Additional Mistakes & Subtle Gaps Caught and Fixed
1. **Chart 5 polynomial boundary overclaim & hardcoded YoY:** Rewrote Chart 5's headline to lead with verified actual YoY growth (`+20.8%` computed programmatically from Nov 2026 vs. Nov 2025, not hardcoded) and explicitly separated actual YoY growth from the quadratic curve's right-edge derivative (`+9.0%/yr`).
2. **Pre-period weekly same-week conditioning (`ab_weekly_trends.csv`):** Weeks `-4` to `-1` previously conditioned on `pre_30d_*` totals that included the outcome week itself. Replaced strictly for `w < 0` with leave-one-week-out covariates computed from the *other three* pre-test weeks (zero leakage; active `w = 1..4` and post `w = 5..6` estimates remain byte-identical).
3. **Zero-test-txn user edge case (`U12441`):** Confirmed 1 simulated user (`Credit on UPI`, `pre_30d_txns = 5`, `test_4w_txns = 0`) has `test_4w_avg_ticket = NaN` cleanly by design (no imputation distortion).
4. **Day 5 minor `multi_app_user` random gap (`SMD = +0.058`):** Confirmed well within the `0.10` balance limit and explicitly documented across `README.md` and Chart 6 that Day 6's baseline-controlled regression adjusts for `multi_app_user` directly.
5. **Real NPCI Data vs. Calibrated Simulation boundary:** Tagged every chart subtitle (`Real NPCI data` on Charts 1–5; `Calibrated simulation` on Charts 6–8), `README.md` section header, and 1-page PDF bullet unambiguously.
6. **Chart 8 head-to-head switch share framing:** Clarified on Chart 8, `README.md`, and PDF that `74.8%` (Bundle C) vs. `32.7%` (Bundle A) measures head-to-head switching against a *single current app* in the choice task, not national UPI market share.
7. **Stylized unit-economics transparency:** Confirmed all Day 6 unit-cost/yield figures (`INR 5`/rewarded small txn, `INR 2`/user prompt ops cost, `0.40%` illustrative yield) are tagged *illustrative* across `ab_results_summary.csv`, Chart 7, `README.md`, and PDF.
8. **Deterministic gzip archives (`mtime = 0`):** Passed `compression={"method": "gzip", "mtime": 0}` when writing `ab_experiment_panel.csv.gz` and `conjoint_survey_choices.csv.gz`, verified via SHA-256 rerun equality in `tests/verify_repo.py`.
9. **Stale documentation & plain-English alignment:** Updated the stale future-tense note in Section 4 above, aligned `AGENTS.md` Section 2 with the bold Swiss pure-white (`#FFFFFF`) editorial system, and replaced `"NPCI 30% TPAP cap"` on Chart 3 with `"NPCI 30% app cap"`.
