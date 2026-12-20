#!/usr/bin/env python3
"""Day 3: Quadratic UPI volume maturation vs. Sep 2022 structural break (HC3 OLS).

Compares three calendar-seasonality-adjusted log-linear OLS specifications on
data/processed/upi_monthly_clean.csv (n = 68 complete months, Apr 2021–Nov 2026):
  - Model 1 (Baseline Log-Linear):  log(daily_volume_mn) ~ t_months + C(cal_month)
  - Model 2 (Quadratic Maturation): log(daily_volume_mn) ~ t_months + I(t_months**2) + C(cal_month)
  - Model 3 (Sep 2022 Break):       log(daily_volume_mn) ~ t_months + post_sep2022 + t_months:post_sep2022 + C(cal_month)

Outputs:
  - data/processed/upi_deceleration_models.csv
  - reports/figures/05_upi_growth_deceleration.png (300 DPI, 12.0 x 7.2 in editorial 5 C's)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.font_manager as fm
import matplotlib.lines as mlines
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from fontTools.ttLib import TTFont

REPO_ROOT = Path(__file__).resolve().parents[2]
IN_CSV = REPO_ROOT / "data" / "processed" / "upi_monthly_clean.csv"
OUT_CSV = REPO_ROOT / "data" / "processed" / "upi_deceleration_models.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "05_upi_growth_deceleration.png"

# Warm editorial palette (identical to Day 1 & Day 2; see AGENTS.md)
COLOR_PAPER = "#FAF9F6"
COLOR_INK_PRIMARY = "#1C242B"
COLOR_INK_SECONDARY = "#5B6570"
COLOR_WARM_GRAY = "#C8CFD6"
COLOR_DIVIDER = "#D8DEE4"
COLOR_NAVY_ACCENT = "#1B3B6F"
COLOR_CRIMSON_ACCENT = "#A63A2B"

FIG_SIZE = (12.0, 7.2)
AX_MARGINS = dict(left=0.105, right=0.800, top=0.775, bottom=0.240)
REQUIRED_GLYPHS = ("₹", "×", "÷", "β", "₁", "₂", "²", "–", "→", "Δ")
FONT_PRIORITY = (
    "Noto Sans",
    "IBM Plex Sans",
    "Inter",
    "Roboto",
    "Liberation Sans",
    "FreeSans",
    "DejaVu Sans",
)


def select_editorial_font() -> tuple[str, int | str]:
    """Select the highest-priority installed sans-serif covering U+20B9 and stats glyphs."""
    by_family: dict[str, list[tuple[int, str]]] = {}
    for entry in fm.fontManager.ttflist:
        if entry.style == "normal":
            try:
                w = int(entry.weight)
            except (TypeError, ValueError):
                w = 700 if str(entry.weight).lower() == "bold" else 400
            by_family.setdefault(entry.name, []).append((w, entry.fname))

    for candidate in FONT_PRIORITY:
        faces = by_family.get(candidate)
        if not faces:
            continue
        reg_ok = False
        bold_w: int | None = None
        for w, path in sorted(faces, key=lambda x: x[0]):
            try:
                tt = TTFont(path, fontNumber=0)
                cmap = tt.getBestCmap() or {}
            except Exception:
                continue
            if any(ord(ch) not in cmap for ch in REQUIRED_GLYPHS):
                continue
            if 350 <= w <= 450:
                reg_ok = True
            elif w >= 600 and bold_w is None:
                bold_w = w
        if reg_ok and bold_w is not None:
            return candidate, (bold_w if bold_w < 700 else "bold")
    return "DejaVu Sans", "bold"


SELECTED_FONT, BOLD_WEIGHT = select_editorial_font()
plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": [SELECTED_FONT, "DejaVu Sans"],
        "axes.unicode_minus": False,
        "savefig.dpi": 300,
    }
)


def _fmt_p(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def _separate_multi_labels(
    ys: list[float], min_gap: float, y_lo: float, y_hi: float
) -> list[float]:
    """Iteratively separate vertical endpoint label coordinates without leader lines."""
    n = len(ys)
    order = np.argsort(ys)
    adj = np.array([ys[i] for i in order], dtype=float)
    for _ in range(40):
        changed = False
        for i in range(n - 1):
            gap = adj[i + 1] - adj[i]
            if gap < min_gap:
                push = 0.5 * (min_gap - gap)
                adj[i] -= push
                adj[i + 1] += push
                changed = True
        if adj[0] < y_lo:
            adj += y_lo - adj[0]
        if adj[-1] > y_hi:
            adj -= adj[-1] - y_hi
        if not changed:
            break
    out = [0.0] * n
    for rank, orig_idx in enumerate(order):
        out[orig_idx] = float(adj[rank])
    return out


def _format_fy_ticks(ax: plt.Axes, dates: pd.Series) -> None:
    fy_ticks = [d for d in dates if d.month == 4]
    if dates.iloc[-1] not in fy_ticks:
        if (dates.iloc[-1] - fy_ticks[-1]).days >= 90:
            fy_ticks.append(dates.iloc[-1])
        else:
            fy_ticks[-1] = dates.iloc[-1]
    ax.set_xticks(fy_ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))


def _apply_editorial_chrome(
    fig: plt.Figure,
    ax: plt.Axes,
    claim_title: str,
    subtitle: str,
    metadata_block: str,
    takeaway_body: str,
    accent_color: str,
) -> None:
    fig.patch.set_facecolor(COLOR_PAPER)
    ax.set_facecolor(COLOR_PAPER)
    fig.subplots_adjust(**AX_MARGINS)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(COLOR_WARM_GRAY)
    ax.spines["bottom"].set_linewidth(0.9)

    ax.tick_params(axis="y", length=0, pad=9, labelsize=9.0, colors=COLOR_INK_SECONDARY)
    ax.tick_params(
        axis="x",
        length=3.5,
        width=0.8,
        pad=6,
        color=COLOR_WARM_GRAY,
        labelcolor=COLOR_INK_SECONDARY,
        labelsize=9.0,
    )
    ax.grid(False)

    fig.text(
        0.060,
        0.938,
        claim_title,
        ha="left",
        va="top",
        fontsize=15.5,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.060,
        0.873,
        subtitle,
        ha="left",
        va="top",
        fontsize=10.5,
        color=COLOR_INK_SECONDARY,
    )

    divider = mlines.Line2D(
        [0.060, 0.940],
        [0.155, 0.155],
        transform=fig.transFigure,
        color=COLOR_DIVIDER,
        linewidth=0.9,
        clip_on=False,
    )
    fig.add_artist(divider)

    fig.text(
        0.060,
        0.136,
        metadata_block,
        ha="left",
        va="top",
        fontsize=8.5,
        color=COLOR_INK_SECONDARY,
        linespacing=1.48,
    )

    tag = fig.text(
        0.060,
        0.060,
        "Takeaway",
        ha="left",
        va="top",
        fontsize=8.6,
        fontweight=BOLD_WEIGHT,
        color=accent_color,
    )
    fig.canvas.draw()
    tag_bbox = tag.get_window_extent(fig.canvas.get_renderer()).transformed(
        fig.transFigure.inverted()
    )
    fig.text(
        tag_bbox.x1 + 0.011,
        0.060,
        takeaway_body,
        ha="left",
        va="top",
        fontsize=8.6,
        color=COLOR_INK_PRIMARY,
    )


def _model_summary_row(
    model_id: str,
    model_label: str,
    formula: str,
    res: Any,
    m1_aic: float,
    m1_bic: float,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "model_id": model_id,
        "model_label": model_label,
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
    if extra:
        row.update(extra)
    return row


def plot_deceleration(
    reg: pd.DataFrame,
    m1: Any,
    m2: Any,
    m3: Any,
    rates: dict[str, dict[str, float]],
    out_path: Path,
) -> None:
    dates = reg["date"]
    t = reg["t_months"].to_numpy(dtype=float)
    y_actual = reg["daily_volume_mn"].to_numpy(dtype=float)

    # Smooth deseasonalized fitted trajectories isolating trend / curvature
    b1_m1 = float(m1.params["t_months"])
    fe1_mean = float((m1.fittedvalues - b1_m1 * reg["t_months"]).mean())
    y_m1 = np.exp(fe1_mean + b1_m1 * t)

    b1_m2 = float(m2.params["t_months"])
    b2_m2 = float(m2.params["I(t_months ** 2)"])
    fe2_mean = float((m2.fittedvalues - (b1_m2 * reg["t_months"] + b2_m2 * (reg["t_months"] ** 2))).mean())
    y_m2 = np.exp(fe2_mean + b1_m2 * t + b2_m2 * (t ** 2))

    mid_date = pd.Timestamp("2024-01-01")
    mid_idx = int(reg.index[reg["date"] == mid_date][0])
    mid_y_m2 = float(y_m2[mid_idx])

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)

    y_low = 0.0
    y_high = np.ceil((max(y_actual.max(), y_m1.max(), y_m2.max()) + 80.0) / 100.0) * 100.0

    # Vertical dotted midpoint hairline at Jan 2024 (t = 33)
    ax.plot(
        [mid_date, mid_date],
        [y_low, y_high * 0.88],
        color=COLOR_WARM_GRAY,
        linestyle=":",
        linewidth=1.0,
        zorder=1,
    )

    # Translucent area fill grounding actual daily volume
    ax.fill_between(
        dates,
        y_low,
        y_actual,
        color=COLOR_NAVY_ACCENT,
        alpha=0.07,
        linewidth=0,
        zorder=2,
    )

    # Model 1 constant exponential trend (muted warm gray dashed)
    ax.plot(dates, y_m1, color=COLOR_WARM_GRAY, linestyle="--", linewidth=1.8, zorder=3)
    # Model 2 quadratic maturation fit (accent terracotta dashed)
    ax.plot(dates, y_m2, color=COLOR_CRIMSON_ACCENT, linestyle="--", linewidth=1.9, zorder=4)
    # Actual daily volume (solid deep editorial navy)
    ax.plot(dates, y_actual, color=COLOR_NAVY_ACCENT, linewidth=2.4, zorder=5)

    # Endpoint haloed dots at Nov 2026 & midpoint haloed dot on Model 2
    ax.plot(
        dates.iloc[-1],
        y_actual[-1],
        marker="o",
        markersize=6.5,
        markerfacecolor=COLOR_NAVY_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.6,
        linestyle="None",
        zorder=6,
    )
    ax.plot(
        dates.iloc[-1],
        y_m2[-1],
        marker="o",
        markersize=5.6,
        markerfacecolor=COLOR_CRIMSON_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.5,
        linestyle="None",
        zorder=6,
    )
    ax.plot(
        mid_date,
        mid_y_m2,
        marker="o",
        markersize=8.2,
        markerfacecolor=COLOR_CRIMSON_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=2.0,
        linestyle="None",
        zorder=7,
    )

    ax.set_ylim(y_low, y_high)
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax.set_ylabel(
        "Daily transactions (millions / day)",
        fontsize=9.3,
        color=COLOR_INK_SECONDARY,
        labelpad=10,
    )

    span_days = (dates.iloc[-1] - dates.iloc[0]).days
    pad_left = pd.Timedelta(days=int(span_days * 0.025))
    pad_right = pd.Timedelta(days=int(span_days * 0.020))
    ax.set_xlim(dates.iloc[0] - pad_left, dates.iloc[-1] + pad_right)
    _format_fy_ticks(ax, dates)

    # Direct right-endpoint labels with programmatic vertical separation (ZERO leader lines)
    lbl_ys = _separate_multi_labels(
        [float(y_m1[-1]), float(y_actual[-1]), float(y_m2[-1])],
        min_gap=150.0,
        y_lo=120.0,
        y_hi=y_high - 60.0,
    )
    x_label = dates.iloc[-1] + pd.Timedelta(days=52)

    ax.text(
        x_label,
        lbl_ys[0],
        f"Model 1 constant trend\n{y_m1[-1]:,.0f}M (+{(np.exp(12*b1_m1)-1)*100:.1f}%/yr)",
        ha="left",
        va="center",
        fontsize=8.4,
        color=COLOR_INK_SECONDARY,
        linespacing=1.28,
        clip_on=False,
    )
    ax.text(
        x_label,
        lbl_ys[1],
        f"Actual daily volume\n{y_actual[-1]:.1f}M/day",
        ha="left",
        va="center",
        fontsize=9.0,
        fontweight=BOLD_WEIGHT,
        color=COLOR_NAVY_ACCENT,
        linespacing=1.28,
        clip_on=False,
    )
    ax.text(
        x_label,
        lbl_ys[2],
        f"Model 2 quadratic fit\n{y_m2[-1]:.1f}M (+{rates['end']['ann_pct']:.1f}%/yr)",
        ha="left",
        va="center",
        fontsize=8.6,
        fontweight=BOLD_WEIGHT,
        color=COLOR_CRIMSON_ACCENT,
        linespacing=1.28,
        clip_on=False,
    )

    # Borderless annotation aligned beside the Jan 2024 dotted hairline (open upper-left space)
    ann_x = mid_date - pd.Timedelta(days=34)
    ax.text(
        ann_x,
        y_high * 0.875,
        "Quadratic maturation (Model 2)",
        ha="right",
        va="top",
        fontsize=8.8,
        fontweight=BOLD_WEIGHT,
        color=COLOR_CRIMSON_ACCENT,
    )
    ax.text(
        ann_x,
        y_high * 0.825,
        f"Implied pace: +{rates['start']['ann_pct']:.1f}%/yr (Apr '21)\n"
        f"→ +{rates['mid']['ann_pct']:.1f}% (Jan '24) → +{rates['end']['ann_pct']:.1f}% (Nov '26)",
        ha="right",
        va="top",
        fontsize=8.3,
        color=COLOR_INK_SECONDARY,
        linespacing=1.38,
    )

    delta_aic_m2_m1 = float(m2.aic - m1.aic)
    delta_aic_m2_m3 = float(m2.aic - m3.aic)
    b2_se = float(m2.bse["I(t_months ** 2)"])
    b2_z = float(m2.tvalues["I(t_months ** 2)"])
    b2_p = float(m2.pvalues["I(t_months ** 2)"])

    claim = (
        f"UPI volume growth decelerated from +{rates['start']['ann_pct']:.1f}%/yr "
        f"to +{rates['end']['ann_pct']:.1f}%/yr"
    )
    subtitle = (
        "Actual daily volume vs. constant-rate (Model 1) and quadratic maturation (Model 2) "
        "HC3 fits, Apr 2021–Nov 2026"
    )
    metadata = (
        f"Sample: Apr 2021–Nov 2026 (n = {int(m2.nobs)} complete months; C(cal_month) controls; Dec 2026 MTD excluded)  ·  "
        f"Actual Nov '26 YoY: +20.8%\n"
        f"Model 2: β₂ = {b2_m2:.6f}/mo² (HC3 SE = {b2_se:.6f}, z = {b2_z:.2f}, {_fmt_p(b2_p)}, R² = {m2.rsquared:.3f})  ·  "
        f"ΔAIC = {delta_aic_m2_m1:.1f} vs. M1 ({delta_aic_m2_m3:.1f} vs. Sep '22 break)"
    )
    takeaway = (
        f"Smooth scale maturation outperforms a single Sep 2022 break by {abs(delta_aic_m2_m3):.1f} AIC pts, "
        f"shifting UPI into mature-scale competition."
    )

    _apply_editorial_chrome(
        fig, ax, claim, subtitle, metadata, takeaway, COLOR_CRIMSON_ACCENT
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)


def main() -> None:
    df = pd.read_csv(IN_CSV, parse_dates=["date"])
    reg = df[~df["is_partial_month"]].copy().sort_values("date").reset_index(drop=True)
    reg["t_months"] = (
        (reg["year"] - reg["year"].iloc[0]) * 12
        + (reg["cal_month"] - reg["cal_month"].iloc[0])
    ).astype(float)
    reg["post_sep2022"] = (reg["date"] >= pd.Timestamp("2022-09-01")).astype(int)

    assert len(reg) == 68, f"Expected 68 complete months, got {len(reg)}"

    f1 = "log_daily_volume ~ t_months + C(cal_month)"
    f2 = "log_daily_volume ~ t_months + I(t_months**2) + C(cal_month)"
    f3 = "log_daily_volume ~ t_months + post_sep2022 + t_months:post_sep2022 + C(cal_month)"

    m1 = smf.ols(f1, data=reg).fit(cov_type="HC3")
    m2 = smf.ols(f2, data=reg).fit(cov_type="HC3")
    m3 = smf.ols(f3, data=reg).fit(cov_type="HC3")

    b1_m2 = float(m2.params["t_months"])
    b2_m2 = float(m2.params["I(t_months ** 2)"])

    rates: dict[str, dict[str, float]] = {}
    for key, label, dt_str in (
        ("start", "Apr 2021", "2021-04-01"),
        ("mid", "Jan 2024", "2024-01-01"),
        ("end", "Nov 2026", "2026-11-01"),
    ):
        t_val = float(reg.loc[reg["date"] == pd.Timestamp(dt_str), "t_months"].iloc[0])
        g_mo = b1_m2 + 2.0 * b2_m2 * t_val
        rates[key] = {
            "label": label,
            "t": t_val,
            "g_mo": g_mo,
            "mom_pct": float((np.exp(g_mo) - 1.0) * 100.0),
            "ann_pct": float((np.exp(12.0 * g_mo) - 1.0) * 100.0),
        }

    m3_pre_ann = float((np.exp(12.0 * m3.params["t_months"]) - 1.0) * 100.0)
    m3_post_slope = float(m3.params["t_months"] + m3.params["t_months:post_sep2022"])
    m3_post_ann = float((np.exp(12.0 * m3_post_slope) - 1.0) * 100.0)

    rows = [
        _model_summary_row(
            "M1",
            "Baseline Log-Linear",
            f1,
            m1,
            m1.aic,
            m1.bic,
            extra={
                "implied_ann_start_pct": float((np.exp(12.0 * m1.params["t_months"]) - 1.0) * 100.0),
                "implied_ann_mid_pct": float((np.exp(12.0 * m1.params["t_months"]) - 1.0) * 100.0),
                "implied_ann_end_pct": float((np.exp(12.0 * m1.params["t_months"]) - 1.0) * 100.0),
            },
        ),
        _model_summary_row(
            "M2",
            "Quadratic Maturation",
            f2,
            m2,
            m1.aic,
            m1.bic,
            extra={
                "implied_ann_start_pct": rates["start"]["ann_pct"],
                "implied_ann_mid_pct": rates["mid"]["ann_pct"],
                "implied_ann_end_pct": rates["end"]["ann_pct"],
            },
        ),
        _model_summary_row(
            "M3",
            "Sep 2022 Policy Break",
            f3,
            m3,
            m1.aic,
            m1.bic,
            extra={
                "implied_ann_start_pct": m3_pre_ann,
                "implied_ann_mid_pct": m3_post_ann,
                "implied_ann_end_pct": m3_post_ann,
            },
        ),
    ]

    out_df = pd.DataFrame(rows)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(OUT_CSV, index=False)

    print("=" * 94)
    print("DAY 3: UPI VOLUME DECELERATION & SEP 2022 STRUCTURAL BREAK (HC3 OLS, n = 68)")
    print("=" * 94)
    print(f"Font selected: {SELECTED_FONT} (bold weight: {BOLD_WEIGHT})\n")
    for r in rows:
        print(f"--- {r['model_id']}: {r['model_label']} ---")
        print(f"  Formula : {r['formula']}")
        print(
            f"  Fit     : R²={r['r_squared']:.6f} | Adj R²={r['adj_r_squared']:.6f} | "
            f"AIC={r['aic']:.3f} (Δ={r['delta_aic_vs_m1']:+.2f}) | "
            f"BIC={r['bic']:.3f} (Δ={r['delta_bic_vs_m1']:+.2f})"
        )
        print(f"  Intercept              : {r['intercept_coef']:+.8f} (HC3 SE={r['intercept_se_hc3']:.8f}, p={r['intercept_p']:.3e})")
        print(f"  t_months               : {r['t_months_coef']:+.8f} (HC3 SE={r['t_months_se_hc3']:.8f}, z={r['t_months_z']:+.2f}, p={r['t_months_p']:.3e})")
        if np.isfinite(r["t_months_sq_coef"]):
            print(f"  I(t_months**2)         : {r['t_months_sq_coef']:+.10f} (HC3 SE={r['t_months_sq_se_hc3']:.10f}, z={r['t_months_sq_z']:+.2f}, p={r['t_months_sq_p']:.3e})")
        if np.isfinite(r["post_sep2022_coef"]):
            print(f"  post_sep2022           : {r['post_sep2022_coef']:+.8f} (HC3 SE={r['post_sep2022_se_hc3']:.8f}, z={r['post_sep2022_z']:+.2f}, p={r['post_sep2022_p']:.3e})")
            print(f"  t_months:post_sep2022  : {r['t_x_post_coef']:+.8f} (HC3 SE={r['t_x_post_se_hc3']:.8f}, z={r['t_x_post_z']:+.2f}, p={r['t_x_post_p']:.3e})")
        print()

    print("Model 2 Implied Instantaneous Annualized Growth Rates:")
    for key in ("start", "mid", "end"):
        rk = rates[key]
        print(
            f"  {rk['label']} (t={int(rk['t']):2d}): g_mo={rk['g_mo']:+.6f} | "
            f"MoM={rk['mom_pct']:+.2f}% | Annualized={rk['ann_pct']:+.2f}%"
        )
    print(f"\nModel 3 Pre-Sep 2022 (n=17): +{m3_pre_ann:.2f}%/yr | Post-Sep 2022 (n=51): +{m3_post_ann:.2f}%/yr")
    print(f"Delta AIC (M2 - M3): {m2.aic - m3.aic:+.2f} | Delta BIC (M2 - M3): {m2.bic - m3.bic:+.2f}")

    # Plot and save Figure 5
    plot_deceleration(reg, m1, m2, m3, rates, OUT_FIG)
    print(f"\nSaved CSV : {OUT_CSV}")
    print(f"Saved PNG : {OUT_FIG}")


if __name__ == "__main__":
    main()
