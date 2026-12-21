#!/usr/bin/env python3
"""Day 3: Quadratic UPI volume deceleration vs. Sep 2022 structural break and Chart 5."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_style import (
    BOLD_WEIGHT,
    COLOR_COBALT,
    COLOR_GRAY,
    COLOR_INK_SECONDARY,
    COLOR_PAPER,
    COLOR_VERMILION,
    FIG_SIZE,
    apply_single_panel_chrome,
    fmt_p,
    format_fy_ticks,
    save_figure,
    separate_labels,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
IN_CSV = REPO_ROOT / "data" / "processed" / "upi_monthly_clean.csv"
OUT_CSV = REPO_ROOT / "data" / "processed" / "upi_deceleration_models.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "05_upi_growth_deceleration.png"


def _summary_row(model_id: str, label: str, formula: str, res: Any, m1_aic: float, m1_bic: float, extra: dict[str, float]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "model_id": model_id,
        "model_label": label,
        "formula": formula,
        "n_obs": int(res.nobs),
        "df_resid": int(res.df_resid),
        "r_squared": float(res.rsquared),
        "adj_r_squared": float(res.rsquared_adj),
        "aic": float(res.aic),
        "bic": float(res.bic),
        "delta_aic_vs_m1": float(res.aic - m1_aic),
        "delta_bic_vs_m1": float(res.bic - m1_bic),
        "intercept_coef": float(res.params["Intercept"]),
        "intercept_se_hc3": float(res.bse["Intercept"]),
        "intercept_p": float(res.pvalues["Intercept"]),
        "t_months_coef": float(res.params["t_months"]),
        "t_months_se_hc3": float(res.bse["t_months"]),
        "t_months_z": float(res.tvalues["t_months"]),
        "t_months_p": float(res.pvalues["t_months"]),
        "t_months_sq_coef": float(res.params.get("I(t_months ** 2)", np.nan)),
        "t_months_sq_se_hc3": float(res.bse.get("I(t_months ** 2)", np.nan)),
        "t_months_sq_z": float(res.tvalues.get("I(t_months ** 2)", np.nan)),
        "t_months_sq_p": float(res.pvalues.get("I(t_months ** 2)", np.nan)),
        "post_sep2022_coef": float(res.params.get("post_sep2022", np.nan)),
        "post_sep2022_se_hc3": float(res.bse.get("post_sep2022", np.nan)),
        "post_sep2022_z": float(res.tvalues.get("post_sep2022", np.nan)),
        "post_sep2022_p": float(res.pvalues.get("post_sep2022", np.nan)),
        "t_x_post_coef": float(res.params.get("t_months:post_sep2022", np.nan)),
        "t_x_post_se_hc3": float(res.bse.get("t_months:post_sep2022", np.nan)),
        "t_x_post_z": float(res.tvalues.get("t_months:post_sep2022", np.nan)),
        "t_x_post_p": float(res.pvalues.get("t_months:post_sep2022", np.nan)),
    }
    row.update(extra)
    return row


def plot_deceleration(reg: pd.DataFrame, m1: Any, m2: Any, rates: dict[str, dict[str, float]], nov_yoy_pct: float, out_path: Path) -> None:
    dates = reg["date"]
    t = reg["t_months"].to_numpy(dtype=float)
    y_actual = reg["daily_volume_mn"].to_numpy(dtype=float)

    b1_m1 = float(m1.params["t_months"])
    y_m1 = np.exp(float((m1.fittedvalues - b1_m1 * reg["t_months"]).mean()) + b1_m1 * t)
    b1_m2, b2_m2 = float(m2.params["t_months"]), float(m2.params["I(t_months ** 2)"])
    y_m2 = np.exp(float((m2.fittedvalues - (b1_m2 * reg["t_months"] + b2_m2 * (reg["t_months"] ** 2))).mean()) + b1_m2 * t + b2_m2 * (t ** 2))

    mid_date = pd.Timestamp("2024-01-01")
    mid_y = float(y_m2[int(reg.index[reg["date"] == mid_date][0])])

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)
    ax.plot([mid_date, mid_date], [0.0, 1050.0], color=COLOR_GRAY, linestyle=":", linewidth=1.2, zorder=1)
    ax.fill_between(dates, 0.0, y_actual, color=COLOR_COBALT, alpha=0.06, linewidth=0, zorder=2)
    ax.plot(dates, y_m1, color=COLOR_GRAY, linestyle="--", linewidth=2.0, zorder=3)
    ax.plot(dates, y_m2, color=COLOR_VERMILION, linestyle="--", linewidth=2.6, zorder=4)
    ax.plot(dates, y_actual, color=COLOR_COBALT, linewidth=3.6, solid_capstyle="round", zorder=5)
    ax.plot(dates.iloc[-1], y_actual[-1], marker="o", markersize=9.2, markerfacecolor=COLOR_COBALT, markeredgecolor=COLOR_PAPER, markeredgewidth=2.2, linestyle="None", zorder=6)
    ax.plot(dates.iloc[-1], y_m2[-1], marker="o", markersize=7.8, markerfacecolor=COLOR_VERMILION, markeredgecolor=COLOR_PAPER, markeredgewidth=2.0, linestyle="None", zorder=6)
    ax.plot(mid_date, mid_y, marker="o", markersize=9.2, markerfacecolor=COLOR_VERMILION, markeredgecolor=COLOR_PAPER, markeredgewidth=2.3, linestyle="None", zorder=7)

    ax.set_ylim(0.0, 1200.0)
    ax.set_yticks([0, 400, 800, 1200])
    ax.set_yticklabels(["0", "400M", "800M", "1,200M"])
    span_days = (dates.iloc[-1] - dates.iloc[0]).days
    ax.set_xlim(dates.iloc[0] - pd.Timedelta(days=int(span_days * 0.025)), dates.iloc[-1] + pd.Timedelta(days=int(span_days * 0.020)))
    format_fy_ticks(ax, dates)

    lbl_ys = separate_labels([float(y_m1[-1]), float(y_actual[-1]), float(y_m2[-1])], 185.0, 160.0, 1135.0)
    x_lbl = dates.iloc[-1] + pd.Timedelta(days=56)
    ax.text(x_lbl, lbl_ys[0], f"Constant trend\n{y_m1[-1]:,.0f}M (+{(np.exp(12 * b1_m1) - 1) * 100:.1f}%/yr)", ha="left", va="center", fontsize=8.6, color=COLOR_INK_SECONDARY, linespacing=1.28, clip_on=False)
    ax.text(x_lbl, lbl_ys[1] + 24, f"{y_actual[-1]:.1f}M/day", ha="left", va="center", fontsize=13.0, fontweight=BOLD_WEIGHT, color=COLOR_COBALT, clip_on=False)
    ax.text(x_lbl, lbl_ys[1] - 46, "Actual daily volume", ha="left", va="center", fontsize=8.5, color=COLOR_INK_SECONDARY, clip_on=False)
    ax.text(x_lbl, lbl_ys[2], f"Curved fit ({y_m2[-1]:.0f}M)\nedge slope +{rates['end']['ann_pct']:.1f}%/yr", ha="left", va="center", fontsize=8.6, fontweight=BOLD_WEIGHT, color=COLOR_VERMILION, linespacing=1.28, clip_on=False)

    # Explicitly separate actual YoY growth from the polynomial's edge derivative
    ann_x = mid_date - pd.Timedelta(days=34)
    ax.text(ann_x, 1045, f"Curved trend (R² = {m2.rsquared:.3f})", ha="right", va="top", fontsize=9.0, fontweight=BOLD_WEIGHT, color=COLOR_VERMILION)
    ax.text(ann_x, 978, f"Actual Nov '26 YoY: +{nov_yoy_pct:.1f}%\nCurve edge slope: +{rates['end']['ann_pct']:.1f}%/yr\n(Apr '21 curve start: +{rates['start']['ann_pct']:.1f}%/yr)", ha="right", va="top", fontsize=8.4, color=COLOR_INK_SECONDARY, linespacing=1.38)

    b2_p = float(m2.pvalues["I(t_months ** 2)"])
    claim = f"UPI growth eased to +{nov_yoy_pct:.1f}% YoY at mature scale"
    subtitle = "Real NPCI data · Daily volume vs. constant and curved slowing trends, Apr 2021–Nov 2026"
    meta_line = f"68 complete months (Dec 2026 excluded) · Curved fit R² = {m2.rsquared:.3f} ({fmt_p(b2_p)}) vs. constant R² = {m1.rsquared:.3f} (seasonally adjusted)"
    takeaway = f"Smooth slowing growth fits 68 months better than a 2022 jump, with actual Nov 2026 volume still growing +{nov_yoy_pct:.1f}% YoY."
    apply_single_panel_chrome(fig, ax, claim, subtitle, meta_line, takeaway, COLOR_COBALT)
    save_figure(fig, out_path)


def main() -> None:
    df = pd.read_csv(IN_CSV, parse_dates=["date"])
    reg = df[~df["is_partial_month"]].copy().sort_values("date").reset_index(drop=True)
    reg["t_months"] = ((reg["year"] - reg["year"].iloc[0]) * 12 + (reg["cal_month"] - reg["cal_month"].iloc[0])).astype(float)
    reg["post_sep2022"] = (reg["date"] >= pd.Timestamp("2022-09-01")).astype(int)
    assert len(reg) == 68, f"Expected 68 complete months, got {len(reg)}"

    nov26 = reg.iloc[-1]
    nov25 = reg[reg["date"] == (nov26["date"] - pd.DateOffset(years=1))].iloc[0]
    nov_yoy_pct = float((nov26["daily_volume_mn"] / nov25["daily_volume_mn"] - 1.0) * 100.0)

    f1 = "log_daily_volume ~ t_months + C(cal_month)"
    f2 = "log_daily_volume ~ t_months + I(t_months**2) + C(cal_month)"
    f3 = "log_daily_volume ~ t_months + post_sep2022 + t_months:post_sep2022 + C(cal_month)"
    m1 = smf.ols(f1, data=reg).fit(cov_type="HC3")
    m2 = smf.ols(f2, data=reg).fit(cov_type="HC3")
    m3 = smf.ols(f3, data=reg).fit(cov_type="HC3")
    # Quiet serial-correlation robustness check (Newey-West, maxlags=3)
    for mod, key in ((m1, "t_months"), (m2, "I(t_months ** 2)"), (m3, "t_months:post_sep2022")):
        hac = smf.ols(mod.model.formula, data=reg).fit(cov_type="HAC", cov_kwds={"maxlags": 3})
        assert float(hac.pvalues[key]) < 0.001, f"HAC check failed for {key}"

    b1_m2, b2_m2 = float(m2.params["t_months"]), float(m2.params["I(t_months ** 2)"])
    rates = {}
    for key, dt_str in (("start", "2021-04-01"), ("mid", "2024-01-01"), ("end", "2026-11-01")):
        t_val = float(reg.loc[reg["date"] == pd.Timestamp(dt_str), "t_months"].iloc[0])
        g_mo = b1_m2 + 2.0 * b2_m2 * t_val
        rates[key] = {"ann_pct": float((np.exp(12.0 * g_mo) - 1.0) * 100.0)}

    m1_ann = float((np.exp(12.0 * m1.params["t_months"]) - 1.0) * 100.0)
    m3_pre = float((np.exp(12.0 * m3.params["t_months"]) - 1.0) * 100.0)
    m3_post = float((np.exp(12.0 * (m3.params["t_months"] + m3.params["t_months:post_sep2022"])) - 1.0) * 100.0)

    rows = [
        _summary_row("M1", "Baseline Log-Linear", f1, m1, m1.aic, m1.bic, {"implied_ann_start_pct": m1_ann, "implied_ann_mid_pct": m1_ann, "implied_ann_end_pct": m1_ann}),
        _summary_row("M2", "Quadratic Maturation", f2, m2, m1.aic, m1.bic, {"implied_ann_start_pct": rates["start"]["ann_pct"], "implied_ann_mid_pct": rates["mid"]["ann_pct"], "implied_ann_end_pct": rates["end"]["ann_pct"]}),
        _summary_row("M3", "Sep 2022 Policy Break", f3, m3, m1.aic, m1.bic, {"implied_ann_start_pct": m3_pre, "implied_ann_mid_pct": m3_post, "implied_ann_end_pct": m3_post}),
    ]
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT_CSV, index=False)
    plot_deceleration(reg, m1, m2, rates, nov_yoy_pct, OUT_FIG)
    print(f"Day 3 complete: actual Nov YoY +{nov_yoy_pct:.2f}% | M1 R²={m1.rsquared:.4f} | M2 R²={m2.rsquared:.4f} | M3 R²={m3.rsquared:.4f}")


if __name__ == "__main__":
    main()
