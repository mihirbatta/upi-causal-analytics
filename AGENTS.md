# AGENTS.md — Repository Standards, 5 C's & Editorial Aesthetic Protocol

This repository houses a reproducible Python and R causal analytics workflow for NPCI UPI transaction data. Every script, notebook, and figure produced in this repository must follow the combined **5 C's** and **Editorial Aesthetic Psychology** standards below.

---

## 1. Permanent 5 C's Visualization Standard

Every figure generated in Python (`matplotlib`) or R (`ggplot2`) and exported to `reports/figures/` must satisfy all five principles:

1. **Clear**
   - Strip chartjunk: remove top, right, and left plot spines; retain only a thin bottom spine (`#C8CFD6`) (keep a hairline `#D8DEE4` left spine only if needed for visual clarity).
   - Remove all gridlines (`ax.grid(False)` / `panel.grid = element_blank()`).
   - Remove legend boxes entirely (`ax.legend().remove()` / `theme(legend.position = "none")`).
   - Label lines directly at their right endpoint with adequate horizontal padding and programmatic vertical separation — **zero leader lines** and zero collisions or clipping.
   - Plot only data supporting one single message per chart; avoid dual-axis clutter or secondary series unrelated to the claim.

2. **Color**
   - Use **light warm gray (`#C8CFD6`)** for comparison baselines, fitted trendlines, dotted event hairlines, and thin bottom spines.
   - Use **one restrained editorial accent color** per figure for the focal series, subtle translucent area fill (`alpha=0.07`), catalyst dot, and footer `Takeaway` tag:
     - `#1B3B6F` (deep editorial navy) for growth, scale, or volume focal series.
     - `#A63A2B` (muted terracotta crimson) for compression, decline, or risk focal series.
   - Never use rainbow palettes, harsh pure black (`#000000`), or competing accent hues within a single figure.

3. **Claim**
   - Use a **bold, top-left headline title** stating the data-backed conclusion with exact computed numbers (generated programmatically from data/model outputs), never a generic descriptive label such as `"Monthly UPI Volume Over Time"`.

4. **Cause**
   - Add a concise **top-left regular subtitle** directly beneath the headline framing the analytical window and context.
   - Mark key structural shifts or policy catalysts (e.g., Sep 2022) with a **vertical dotted hairline (`#C8CFD6`, `linewidth=1.0`)**, a focal dot ringed in the paper background (`#FAF9F6`, `markeredgewidth=2.0`), and **borderless annotation text** aligned beside the hairline — no rectangular callout boxes and no floating curved or diagonal arrows.

5. **Context and Recommendation**
   - Close with a **borderless editorial footer block** separated from the chart canvas by a single crisp horizontal hairline (`#D8DEE4`):
     - Exact sample window (and any excluded partial/incomplete months)
     - Calendar-day normalization (`days_in_month`) and unit definitions
     - HC3 heteroskedasticity-robust slope, standard error, z-statistic, exact p-value, and model fit (`R²`)
   - Conclude with a crisp **1-line takeaway** anchored by a small bold accent-colored tag (e.g., `Takeaway` in the chart's accent hue) followed by deep charcoal (`#1C242B`) body text.

---

## 2. Editorial Aesthetic Psychology Standards

### Warm Editorial Palette
Never render sterile clinical pure-white (`#FFFFFF`) canvases or harsh pure-black (`#000000`) ink:

| Role | Hex | Usage |
| :--- | :--- | :--- |
| Paper background | `#FAF9F6` | Figure canvas, axes background, catalyst dot halo ring |
| Primary ink | `#1C242B` | Claim headline title and Takeaway body text |
| Secondary ink | `#5B6570` | Subtitle, axis labels, ticks, trend endpoint label, footer metadata |
| Warm gray | `#C8CFD6` | Trend/baseline dashed line, vertical dotted event hairline, bottom spine |
| Divider hairline | `#D8DEE4` | Single horizontal rule separating chart canvas from footer block |
| Volume accent | `#1B3B6F` | Deep editorial navy (focal line, `alpha=0.07` fill, markers, tag) |
| Ticket accent | `#A63A2B` | Muted terracotta crimson (focal line, `alpha=0.07` fill, markers, tag) |

### Typography & Font Selection
- **Font priority:** Programmatically check installed VM fonts for full glyph support of the Indian Rupee symbol `₹` (`U+20B9`) and statistical symbols (`×`, `÷`, `β`, `₁`, `²`, `–`) in both Regular and Bold/SemiBold faces. Prefer a clean modern humanist, geometric, or neo-grotesque sans-serif (`Noto Sans`, `IBM Plex Sans`, `Inter`, `Roboto`, `Liberation Sans`, `FreeSans`) before falling back to `DejaVu Sans`.
- **Hierarchy & line spacing:**
  - Claim title: **15.5 pt** bold/semibold (`#1C242B`)
  - Cause subtitle: **10.5 pt** regular (`#5B6570`)
  - Axis tick labels: **9.0 pt** regular (`#5B6570`)
  - Footer metadata (`Sample` / `Model`): **8.5 pt** regular (`#5B6570`, generous line spacing)
  - Takeaway: **8.5–8.8 pt** with bold accent `Takeaway` tag + regular `#1C242B` text

### Intentional Geometry, Negative Space & Zero Chart Boxes
- **Zero chart boxes:** Do not draw rectangular border boxes around callout notes, legend entries, or the footer block.
- **Zero arrows or leader lines:** Policy catalysts use a vertical dotted hairline + haloed dot + aligned borderless text; right-endpoint labels use programmatic vertical separation (`_separate_endpoint_labels`) with zero connector/leader lines.
- **Subtle grounding fill:** Place a translucent area fill beneath the focal series (`alpha=0.07` in the chart's accent hue) to anchor the curve visually without adding visual noise.
- **Identical layout proportions & 300 DPI export:** Export all figures at **`12.0 × 7.2 in`, `300 DPI` (`3600 × 2160 px`)** as PNGs in `reports/figures/` with identical margins (`left=0.105, right=0.800, top=0.775, bottom=0.240`) and generous outer breathing room. Visually inspect every rendered PNG before finalizing.

---

## 3. Data Integrity & Statistical Reproducibility

- **`data/raw/` is immutable:** Never modify, overwrite, or re-save raw NPCI Excel files placed in `data/raw/`.
- **Cleaned outputs:** Write harmonized, typed datasets strictly to `data/processed/` (e.g., `data/processed/upi_monthly_clean.csv`).
- **Calendar-day normalization:** Always normalize monthly transaction volumes and values by the exact number of calendar days in each month (`calendar.monthrange(year, month)[1]`).
- **Partial-month detection:** Check implied elapsed days (`volume_mn / npci_avg_daily_volume_mn`). Flag incomplete month-to-date (MTD) rows with `is_partial_month = True` (`implied_days < days_in_month - 0.5`), retain them in the cleaned CSV for auditability, and exclude them from trend regressions so partial totals or early-month salary/EMI ticket bias do not distort inference.
- **Robust inference:** Estimate log-linear OLS time trends with calendar-month seasonality controls (`C(cal_month)`) and **HC3 heteroskedasticity-robust standard errors** (`cov_type="HC3"` in `statsmodels`; `vcovHC(..., type = "HC3")` in R `sandwich`).

---

## 4. Professor Facing Minimalism & Plain Language Rule

Starting on Day 4 and for all future branches, professor-facing summaries, `README.md` sections, research notes, and chart labels must follow strict plain-language minimalism:

- **Write for a busy faculty reader:** Use short bullet points, plain English, and 30-second scannability.
- **No unnecessary jargon in professor-facing text:** Keep econometric jargon, regulatory circular codes, and advanced causal acronyms out of summaries, `README.md`, and chart labels — specifically exclude `HC3`, `AIC`, `BIC`, `CR2`, `CR3`, `DOJ/FTC`, `P2PM`, `CLIF/CLIB`, `SRM`, `CUPED`, `DiD`, `Love Plot`, and `DGP` from professor-facing text.
- **Use simple core concepts:** Stick to concepts an undergraduate can explain in 15 seconds: trend growth, curved slowing trend, R squared (`R²`), p-value, market share, HHI, randomization balance, sample size, and A/B test difference.
- **Keep technical logs out of sight:** Store detailed validation checks (robust standard error specifications, information criteria, schema mappings, and cross-language parity diagnostics) inside scripts and `DECISIONS.md`.
