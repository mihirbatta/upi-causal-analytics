"""
Day 6: 3-Arm UPI A/B Test Results, Post-Promo Retention, Unit Economics & Chart 7.

Reads data/processed/ab_experiment_users.csv and data/processed/ab_experiment_panel.csv.gz,
compares Simple A/B vs. Baseline-controlled regression estimates across four business
outcomes (active Weeks 1–4 and post-promo Weeks 5–6), runs multi-app vs. single-app
subgroup checks, computes transparent stylized unit economics, and exports a clean
plain-language 300-DPI 5 C's editorial figure.

Outputs:
  - data/processed/ab_results_summary.csv
  - data/processed/ab_weekly_trends.csv
  - reports/figures/07_ab_results_and_retention.png (300 DPI, 12.0 x 7.2 in)
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.font_manager as fm
import matplotlib.lines as mlines
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from fontTools.ttLib import TTFont
from scipy import stats

REPO_ROOT = Path(__file__).resolve().parents[2]
IN_USERS_CSV = REPO_ROOT / "data" / "processed" / "ab_experiment_users.csv"
IN_PANEL_GZ = REPO_ROOT / "data" / "processed" / "ab_experiment_panel.csv.gz"
OUT_SUMMARY_CSV = REPO_ROOT / "data" / "processed" / "ab_results_summary.csv"
OUT_WEEKLY_CSV = REPO_ROOT / "data" / "processed" / "ab_weekly_trends.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "07_ab_results_and_retention.png"

TREATMENT_ARMS = ["Cashback Nudge", "Credit on UPI"]
COVARIATES = [
    "pre_30d_txns",
    "pre_30d_avg_ticket",
    "pre_30d_high_value_share",
    "multi_app_user",
]
OUTCOME_SPECS = [
    ("test_4w_txns", "Weeks 1-4", "Total merchant transactions", None),
    ("test_4w_high_spend_inr", "Weeks 1-4", "High-value spend (> INR 2,000)", None),
    ("post_2w_txns", "Weeks 5-6", "Total merchant transactions", "test_4w_txns"),
    ("post_2w_high_spend_inr", "Weeks 5-6", "High-value spend (> INR 2,000)", "test_4w_high_spend_inr"),
]

# Stylized illustrative unit-economics assumptions (documented in DECISIONS.md §12)
CASHBACK_COST_PER_SMALL_TXN_INR = 5.00
CREDIT_PROMPT_COST_PER_USER_INR = 2.00
CREDIT_NET_YIELD_RATE = 0.004  # 0.40% net yield on incremental > INR 2,000 spend

# Warm editorial palette (consistent with Days 1–5; see AGENTS.md)
COLOR_PAPER = "#FAF9F6"
COLOR_INK_PRIMARY = "#1C242B"
COLOR_INK_SECONDARY = "#5B6570"
COLOR_WARM_GRAY = "#C8CFD6"
COLOR_DIVIDER = "#D8DEE4"
COLOR_NAVY_ACCENT = "#1B3B6F"
COLOR_CRIMSON_ACCENT = "#A63A2B"

FIG_SIZE = (12.0, 7.2)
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

Z_95 = float(stats.norm.ppf(0.975))


def select_editorial_font() -> tuple[str, int | str]:
    """Select highest-priority installed sans-serif covering U+20B9 and stats glyphs."""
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
    """Iteratively separate vertical endpoint labels without leader lines."""
    n = len(ys)
    order = np.argsort(ys)
    adj = np.array([ys[i] for i in order], dtype=float)
    for _ in range(50):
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


def _style_axis_minimal(ax: plt.Axes) -> None:
    ax.set_facecolor(COLOR_PAPER)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(COLOR_WARM_GRAY)
    ax.spines["bottom"].set_linewidth(0.9)
    ax.tick_params(axis="y", length=0, pad=8, labelsize=8.6, colors=COLOR_INK_SECONDARY)
    ax.tick_params(
        axis="x",
        length=3.5,
        width=0.8,
        pad=5,
        color=COLOR_WARM_GRAY,
        labelcolor=COLOR_INK_SECONDARY,
        labelsize=8.6,
    )
    ax.grid(False)


def _fit_arm_effects(
    df: pd.DataFrame,
    outcome_col: str,
    period_label: str,
    outcome_label: str,
    method_label: str,
    covars: list[str],
    section: str = "overall",
    subgroup: str = "All users",
) -> list[dict]:
    rhs = 'C(arm, Treatment(reference="Control"))'
    if covars:
        rhs = f"{rhs} + " + " + ".join(covars)
    mod = smf.ols(f"{outcome_col} ~ {rhs}", data=df).fit(cov_type="HC3")
    ctrl_mean = float(df.loc[df["arm"] == "Control", outcome_col].mean())

    rows: list[dict] = []
    for arm in TREATMENT_ARMS:
        term = f'C(arm, Treatment(reference="Control"))[T.{arm}]'
        est = float(mod.params[term])
        se = float(mod.bse[term])
        ci_low = est - Z_95 * se
        ci_high = est + Z_95 * se
        lift_pct = (est / ctrl_mean) * 100.0
        ci_low_pct = (ci_low / ctrl_mean) * 100.0
        ci_high_pct = (ci_high / ctrl_mean) * 100.0
        rows.append(
            {
                "section": section,
                "subgroup": subgroup,
                "period": period_label,
                "outcome": outcome_col,
                "outcome_label": outcome_label,
                "method": method_label,
                "arm": arm,
                "control_mean": ctrl_mean,
                "estimate": est,
                "se_hc3": se,
                "ci_low": ci_low,
                "ci_high": ci_high,
                "lift_pct": lift_pct,
                "ci_low_pct": ci_low_pct,
                "ci_high_pct": ci_high_pct,
                "p_value": float(mod.pvalues[term]),
                "r_squared": float(mod.rsquared),
                "retention_ratio_pct": np.nan,
                "notes": "",
            }
        )
    return rows


def compute_all_results(
    users: pd.DataFrame, panel: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Run main lifts, post-promo retention, subgroups, unit economics, and weekly trends."""
    summary_rows: list[dict] = []

    # 1. Overall Simple A/B and Baseline-controlled estimates (Weeks 1-4 & Weeks 5-6)
    for outcome_col, period_label, outcome_label, _ in OUTCOME_SPECS:
        summary_rows.extend(
            _fit_arm_effects(
                users, outcome_col, period_label, outcome_label, "simple", [], "overall", "All users"
            )
        )
        summary_rows.extend(
            _fit_arm_effects(
                users,
                outcome_col,
                period_label,
                outcome_label,
                "baseline_controlled",
                COVARIATES,
                "overall",
                "All users",
            )
        )

    # 2. Compute retention ratios (post Weeks 5-6 % lift / active Weeks 1-4 % lift)
    overall_df = pd.DataFrame(summary_rows)
    for idx, row in overall_df.iterrows():
        match = [s for s in OUTCOME_SPECS if s[0] == row["outcome"] and s[3] is not None]
        if not match:
            continue
        base_outcome = match[0][3]
        ref_lift = float(
            overall_df.loc[
                (overall_df["outcome"] == base_outcome)
                & (overall_df["method"] == row["method"])
                & (overall_df["arm"] == row["arm"]),
                "lift_pct",
            ].iloc[0]
        )
        if abs(ref_lift) > 1e-6:
            summary_rows[idx]["retention_ratio_pct"] = float((row["lift_pct"] / ref_lift) * 100.0)

    # 3. Subgroup breakdown: multi-app vs single-app users (Weeks 1-4 Baseline-controlled)
    sub_covars = ["pre_30d_txns", "pre_30d_avg_ticket", "pre_30d_high_value_share"]
    for sub_val, sub_lbl in ((1, "Multi-app users"), (0, "Single-app users")):
        sub_df = users[users["multi_app_user"] == sub_val]
        for outcome_col, period_label, outcome_label in (
            ("test_4w_txns", "Weeks 1-4", "Total merchant transactions"),
            ("test_4w_high_spend_inr", "Weeks 1-4", "High-value spend (> INR 2,000)"),
        ):
            summary_rows.extend(
                _fit_arm_effects(
                    sub_df,
                    outcome_col,
                    period_label,
                    outcome_label,
                    "baseline_controlled",
                    sub_covars,
                    "subgroup",
                    sub_lbl,
                )
            )

    summary_df = pd.DataFrame(summary_rows)

    def _get_adj(outcome: str, arm: str, col: str = "estimate") -> float:
        return float(
            summary_df.loc[
                (summary_df["section"] == "overall")
                & (summary_df["method"] == "baseline_controlled")
                & (summary_df["outcome"] == outcome)
                & (summary_df["arm"] == arm),
                col,
            ].iloc[0]
        )

    # 4. Transparent stylized unit-economics check (explicit illustrative assumptions)
    cb_mean_small_4w = float(users.loc[users["arm"] == "Cashback Nudge", "test_4w_small_txns"].mean())
    cb_cost_4w = CASHBACK_COST_PER_SMALL_TXN_INR * cb_mean_small_4w
    cb_incr_txns_4w = _get_adj("test_4w_txns", "Cashback Nudge", "estimate")
    cb_incr_txns_6w = cb_incr_txns_4w + _get_adj("post_2w_txns", "Cashback Nudge", "estimate")
    cb_cpi_4w = cb_cost_4w / cb_incr_txns_4w
    cb_cpi_6w = cb_cost_4w / cb_incr_txns_6w
    cb_net_4w = -cb_cost_4w  # Zero direct merchant fee revenue on <= INR 500 payments

    cr_cost_4w = CREDIT_PROMPT_COST_PER_USER_INR
    cr_incr_txns_4w = _get_adj("test_4w_txns", "Credit on UPI", "estimate")
    cr_incr_txns_6w = cr_incr_txns_4w + _get_adj("post_2w_txns", "Credit on UPI", "estimate")
    cr_incr_hv_4w = _get_adj("test_4w_high_spend_inr", "Credit on UPI", "estimate")
    cr_incr_hv_6w = cr_incr_hv_4w + _get_adj("post_2w_high_spend_inr", "Credit on UPI", "estimate")
    cr_rev_4w = cr_incr_hv_4w * CREDIT_NET_YIELD_RATE
    cr_rev_6w = cr_incr_hv_6w * CREDIT_NET_YIELD_RATE
    cr_cpi_4w = cr_cost_4w / cr_incr_txns_4w
    cr_cpi_6w = cr_cost_4w / cr_incr_txns_6w
    cr_net_4w = cr_rev_4w - cr_cost_4w
    cr_net_6w = cr_rev_6w - cr_cost_4w

    ue_rows = [
        {
            "section": "unit_economics",
            "subgroup": "All users",
            "period": "Weeks 1-4",
            "outcome": "cost_per_incremental_txn_inr",
            "outcome_label": "Stylized cost per extra txn (INR)",
            "method": "stylized_assumption",
            "arm": "Cashback Nudge",
            "control_mean": np.nan,
            "estimate": cb_cpi_4w,
            "se_hc3": np.nan,
            "ci_low": np.nan,
            "ci_high": np.nan,
            "lift_pct": np.nan,
            "ci_low_pct": np.nan,
            "ci_high_pct": np.nan,
            "p_value": np.nan,
            "r_squared": np.nan,
            "retention_ratio_pct": np.nan,
            "notes": f"INR {CASHBACK_COST_PER_SMALL_TXN_INR:.2f} x {cb_mean_small_4w:.2f} small txns = INR {cb_cost_4w:.2f}/user; +{cb_incr_txns_4w:.2f} extra txns; 6w cost/txn=INR {cb_cpi_6w:.2f}; net_4w=INR {cb_net_4w:.2f}/user",
        },
        {
            "section": "unit_economics",
            "subgroup": "All users",
            "period": "Weeks 1-4",
            "outcome": "cost_per_incremental_txn_inr",
            "outcome_label": "Stylized cost per extra txn (INR)",
            "method": "stylized_assumption",
            "arm": "Credit on UPI",
            "control_mean": np.nan,
            "estimate": cr_cpi_4w,
            "se_hc3": np.nan,
            "ci_low": np.nan,
            "ci_high": np.nan,
            "lift_pct": np.nan,
            "ci_low_pct": np.nan,
            "ci_high_pct": np.nan,
            "p_value": np.nan,
            "r_squared": np.nan,
            "retention_ratio_pct": np.nan,
            "notes": f"INR {CREDIT_PROMPT_COST_PER_USER_INR:.2f}/user ops cost; +{cr_incr_txns_4w:.2f} extra txns; 0.40% yield on +INR {cr_incr_hv_4w:,.0f} = INR {cr_rev_4w:.2f}; net_4w=+INR {cr_net_4w:.2f}/user; net_6w=+INR {cr_net_6w:.2f}/user",
        },
    ]
    summary_df = pd.concat([summary_df, pd.DataFrame(ue_rows)], ignore_index=True)

    # 5. Weekly dynamics table (40 rows: 10 weeks x 2 outcomes x 2 treatment arms)
    panel_u = panel.merge(
        users[["user_id", "pre_30d_txns", "pre_30d_avg_ticket", "pre_30d_high_value_share"]],
        on="user_id",
        how="inner",
    )
    weekly_rows: list[dict] = []
    weeks_ordered = [-4, -3, -2, -1, 1, 2, 3, 4, 5, 6]
    for w in weeks_ordered:
        dw = panel_u[panel_u["week_num"] == w]
        period = str(dw["period"].iloc[0])
        for outcome_col in ("txns_total", "spend_high_inr"):
            ctrl_mean = float(dw.loc[dw["arm"] == "Control", outcome_col].mean())
            ms = smf.ols(f'{outcome_col} ~ C(arm, Treatment(reference="Control"))', data=dw).fit(
                cov_type="HC3"
            )
            ma = smf.ols(
                f'{outcome_col} ~ C(arm, Treatment(reference="Control")) + pre_30d_txns + pre_30d_avg_ticket + pre_30d_high_value_share + multi_app_user',
                data=dw,
            ).fit(cov_type="HC3")
            for arm in TREATMENT_ARMS:
                term = f'C(arm, Treatment(reference="Control"))[T.{arm}]'
                s_est, s_se = float(ms.params[term]), float(ms.bse[term])
                a_est, a_se = float(ma.params[term]), float(ma.bse[term])
                weekly_rows.append(
                    {
                        "week_num": int(w),
                        "period": period,
                        "outcome": outcome_col,
                        "arm": arm,
                        "control_mean": ctrl_mean,
                        "simple_lift_pct": (s_est / ctrl_mean) * 100.0,
                        "simple_ci_low_pct": ((s_est - Z_95 * s_se) / ctrl_mean) * 100.0,
                        "simple_ci_high_pct": ((s_est + Z_95 * s_se) / ctrl_mean) * 100.0,
                        "adj_lift_pct": (a_est / ctrl_mean) * 100.0,
                        "adj_ci_low_pct": ((a_est - Z_95 * a_se) / ctrl_mean) * 100.0,
                        "adj_ci_high_pct": ((a_est + Z_95 * a_se) / ctrl_mean) * 100.0,
                        "adj_p_value": float(ma.pvalues[term]),
                    }
                )
    weekly_df = pd.DataFrame(weekly_rows)

    meta = {
        "cb_txns_4w_pct": _get_adj("test_4w_txns", "Cashback Nudge", "lift_pct"),
        "cb_txns_post_pct": _get_adj("post_2w_txns", "Cashback Nudge", "lift_pct"),
        "cb_txns_kept_pct": _get_adj("post_2w_txns", "Cashback Nudge", "retention_ratio_pct"),
        "cr_hv_4w_pct": _get_adj("test_4w_high_spend_inr", "Credit on UPI", "lift_pct"),
        "cr_hv_post_pct": _get_adj("post_2w_high_spend_inr", "Credit on UPI", "lift_pct"),
        "cr_hv_kept_pct": _get_adj("post_2w_high_spend_inr", "Credit on UPI", "retention_ratio_pct"),
        "cb_multi_pct": float(
            summary_df.loc[
                (summary_df["section"] == "subgroup")
                & (summary_df["subgroup"] == "Multi-app users")
                & (summary_df["outcome"] == "test_4w_txns")
                & (summary_df["arm"] == "Cashback Nudge"),
                "lift_pct",
            ].iloc[0]
        ),
        "cb_single_pct": float(
            summary_df.loc[
                (summary_df["section"] == "subgroup")
                & (summary_df["subgroup"] == "Single-app users")
                & (summary_df["outcome"] == "test_4w_txns")
                & (summary_df["arm"] == "Cashback Nudge"),
                "lift_pct",
            ].iloc[0]
        ),
        "cb_mean_small_4w": cb_mean_small_4w,
        "cb_cost_4w": cb_cost_4w,
        "cb_incr_txns_4w": cb_incr_txns_4w,
        "cb_incr_txns_6w": cb_incr_txns_6w,
        "cb_cpi_4w": cb_cpi_4w,
        "cb_cpi_6w": cb_cpi_6w,
        "cb_net_4w": cb_net_4w,
        "cr_cost_4w": cr_cost_4w,
        "cr_incr_txns_4w": cr_incr_txns_4w,
        "cr_incr_txns_6w": cr_incr_txns_6w,
        "cr_incr_hv_4w": cr_incr_hv_4w,
        "cr_incr_hv_6w": cr_incr_hv_6w,
        "cr_rev_4w": cr_rev_4w,
        "cr_rev_6w": cr_rev_6w,
        "cr_cpi_4w": cr_cpi_4w,
        "cr_cpi_6w": cr_cpi_6w,
        "cr_net_4w": cr_net_4w,
        "cr_net_6w": cr_net_6w,
    }
    return summary_df, weekly_df, meta


def plot_results_and_retention(
    summary_df: pd.DataFrame,
    weekly_df: pd.DataFrame,
    meta: dict,
    out_path: Path,
) -> None:
    """Render two-panel plain-language editorial PNG (300 DPI, 12.0 x 7.2 in)."""
    fig = plt.figure(figsize=FIG_SIZE, dpi=300)
    fig.patch.set_facecolor(COLOR_PAPER)

    ax_lift = fig.add_axes([0.122, 0.245, 0.312, 0.475])
    ax_wk = fig.add_axes([0.518, 0.245, 0.287, 0.475])
    _style_axis_minimal(ax_lift)
    _style_axis_minimal(ax_wk)

    # --- Header (Claim + Cause subtitle) ---
    fig.text(
        0.060,
        0.940,
        f"Cashback lifts volume (+{meta['cb_txns_4w_pct']:.1f}%) then fades; "
        f"Credit lifts high-value spend (+{meta['cr_hv_4w_pct']:.1f}%)",
        ha="left",
        va="top",
        fontsize=15.0,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.060,
        0.876,
        "Simulated 3-arm UPI A/B results (N = 15,000; Weeks 1–4 active test, Weeks 5–6 after offers stop)",
        ha="left",
        va="top",
        fontsize=10.4,
        color=COLOR_INK_SECONDARY,
    )

    # --- Left Panel: 4-week lift vs. Control (%) ---
    fig.text(
        0.122,
        0.778,
        "4-week lift vs. Control (%)",
        ha="left",
        va="top",
        fontsize=10.6,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    # Borderless inline color cue (no legend box)
    fig.text(0.122, 0.745, "●", ha="left", va="top", fontsize=8.0, color=COLOR_NAVY_ACCENT)
    fig.text(0.135, 0.745, "Cashback", ha="left", va="top", fontsize=8.1, color=COLOR_INK_SECONDARY)
    fig.text(0.205, 0.745, "●", ha="left", va="top", fontsize=8.0, color=COLOR_CRIMSON_ACCENT)
    fig.text(0.218, 0.745, "Credit on UPI", ha="left", va="top", fontsize=8.1, color=COLOR_INK_SECONDARY)
    ci_swatch = mlines.Line2D(
        [0.308, 0.324],
        [0.7375, 0.7375],
        transform=fig.transFigure,
        color=COLOR_WARM_GRAY,
        linewidth=5.0,
        solid_capstyle="round",
        clip_on=False,
    )
    fig.add_artist(ci_swatch)
    fig.text(0.330, 0.745, "Simple A/B 95% CI", ha="left", va="top", fontsize=8.0, color=COLOR_INK_SECONDARY)

    ax_lift.set_xlim(-6.5, 43.5)
    ax_lift.set_ylim(-0.52, 1.52)
    ax_lift.plot([0.0, 0.0], [-0.52, 1.52], color=COLOR_DIVIDER, linewidth=1.0, zorder=1)

    outcomes_plot = [
        ("test_4w_txns", 1.0, "Total\ntransactions"),
        ("test_4w_high_spend_inr", 0.0, "High-value spend\n(> INR 2,000)"),
    ]
    arm_style = [
        ("Cashback Nudge", +0.16, COLOR_NAVY_ACCENT),
        ("Credit on UPI", -0.16, COLOR_CRIMSON_ACCENT),
    ]

    for outcome_col, y_center, _ in outcomes_plot:
        for arm, y_off, col in arm_style:
            y = y_center + y_off
            r_s = summary_df.loc[
                (summary_df["section"] == "overall")
                & (summary_df["method"] == "simple")
                & (summary_df["outcome"] == outcome_col)
                & (summary_df["arm"] == arm)
            ].iloc[0]
            r_a = summary_df.loc[
                (summary_df["section"] == "overall")
                & (summary_df["method"] == "baseline_controlled")
                & (summary_df["outcome"] == outcome_col)
                & (summary_df["arm"] == arm)
            ].iloc[0]

            # Wide muted gray Simple A/B 95% CI behind focal bar
            ax_lift.plot(
                [float(r_s["ci_low_pct"]), float(r_s["ci_high_pct"])],
                [y, y],
                color=COLOR_WARM_GRAY,
                linewidth=5.2,
                solid_capstyle="round",
                zorder=2,
            )
            ax_lift.plot(
                float(r_s["lift_pct"]),
                y,
                marker="|",
                markersize=7.5,
                markeredgewidth=1.4,
                color=COLOR_INK_SECONDARY,
                linestyle="None",
                zorder=3,
            )

            # Tighter Baseline-controlled 95% CI on top
            ax_lift.plot(
                [float(r_a["ci_low_pct"]), float(r_a["ci_high_pct"])],
                [y, y],
                color=col,
                linewidth=2.2,
                solid_capstyle="round",
                zorder=4,
            )
            ax_lift.plot(
                float(r_a["lift_pct"]),
                y,
                marker="o",
                markersize=7.2,
                markerfacecolor=col,
                markeredgecolor=COLOR_PAPER,
                markeredgewidth=1.5,
                linestyle="None",
                zorder=5,
            )

            # Direct value label to the right of the outer CI whisker
            label_x = max(float(r_s["ci_high_pct"]), float(r_a["ci_high_pct"])) + 1.15
            ax_lift.text(
                label_x,
                y,
                f"{float(r_a['lift_pct']):+.1f}%",
                ha="left",
                va="center",
                fontsize=8.3,
                fontweight=BOLD_WEIGHT,
                color=col,
            )

    ax_lift.set_yticks([1.0, 0.0])
    ax_lift.set_yticklabels(
        ["Total\ntransactions", "High-value spend\n(> INR 2,000)"],
        fontsize=8.4,
        color=COLOR_INK_SECONDARY,
        linespacing=1.18,
    )
    ax_lift.set_xticks([0, 10, 20, 30, 40])
    ax_lift.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_lift.set_xlabel("Lift vs. Control (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    # --- Right Panel: Weekly lift over Control (%) ---
    fig.text(
        0.518,
        0.778,
        "Weekly lift over Control (%)",
        ha="left",
        va="top",
        fontsize=10.6,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.518,
        0.745,
        "Baseline-controlled lift on each offer's main goal",
        ha="left",
        va="top",
        fontsize=8.2,
        color=COLOR_INK_SECONDARY,
    )

    week_labels = ["-4", "-3", "-2", "-1", "1", "2", "3", "4", "5", "6"]
    xs = np.arange(10, dtype=float)
    y_cb = (
        weekly_df.loc[
            (weekly_df["outcome"] == "txns_total") & (weekly_df["arm"] == "Cashback Nudge"),
            "adj_lift_pct",
        ]
        .to_numpy(dtype=float)
    )
    y_cr = (
        weekly_df.loc[
            (weekly_df["outcome"] == "spend_high_inr") & (weekly_df["arm"] == "Credit on UPI"),
            "adj_lift_pct",
        ]
        .to_numpy(dtype=float)
    )

    ax_wk.set_xlim(-0.35, 9.40)
    ax_wk.set_ylim(-7.5, 45.5)

    # Horizontal zero hairline & vertical dotted phase hairlines
    ax_wk.plot([-0.35, 9.40], [0.0, 0.0], color=COLOR_DIVIDER, linewidth=1.0, zorder=1)
    for x_sep in (3.5, 7.5):
        ax_wk.plot([x_sep, x_sep], [-7.5, 43.0], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)

    ax_wk.text(1.5, 42.6, "Pre-test", ha="center", va="bottom", fontsize=7.9, color=COLOR_INK_SECONDARY)
    ax_wk.text(5.5, 42.6, "Active test", ha="center", va="bottom", fontsize=7.9, color=COLOR_INK_SECONDARY)
    ax_wk.text(8.45, 42.6, "After", ha="center", va="bottom", fontsize=7.9, color=COLOR_INK_SECONDARY)

    # Subtle translucent fill from Week 1 onward grounding each focal curve
    ax_wk.fill_between(xs[4:], 0.0, y_cr[4:], color=COLOR_CRIMSON_ACCENT, alpha=0.06, linewidth=0, zorder=2)
    ax_wk.fill_between(xs[4:], 0.0, y_cb[4:], color=COLOR_NAVY_ACCENT, alpha=0.06, linewidth=0, zorder=2)

    # Weekly trajectories
    ax_wk.plot(xs, y_cr, color=COLOR_CRIMSON_ACCENT, linewidth=2.1, marker="o", markersize=3.8, zorder=4)
    ax_wk.plot(xs, y_cb, color=COLOR_NAVY_ACCENT, linewidth=2.1, marker="o", markersize=3.8, zorder=5)

    # Haloed Week 6 endpoints
    ax_wk.plot(
        xs[-1],
        y_cr[-1],
        marker="o",
        markersize=6.8,
        markerfacecolor=COLOR_CRIMSON_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.6,
        linestyle="None",
        zorder=6,
    )
    ax_wk.plot(
        xs[-1],
        y_cb[-1],
        marker="o",
        markersize=6.8,
        markerfacecolor=COLOR_NAVY_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.6,
        linestyle="None",
        zorder=6,
    )

    # Direct right-endpoint labels with programmatic vertical separation (zero leader lines)
    lbl_ys = _separate_multi_labels(
        [float(y_cr[-1]), float(y_cb[-1])],
        min_gap=11.0,
        y_lo=0.0,
        y_hi=36.0,
    )
    ax_wk.text(
        9.36,
        lbl_ys[0],
        f"Credit (> INR 2k spend)\nW5–6: {meta['cr_hv_post_pct']:+.1f}% ({meta['cr_hv_kept_pct']:.0f}% kept)",
        ha="left",
        va="center",
        fontsize=8.0,
        fontweight=BOLD_WEIGHT,
        color=COLOR_CRIMSON_ACCENT,
        linespacing=1.28,
        clip_on=False,
    )
    ax_wk.text(
        9.36,
        lbl_ys[1],
        f"Cashback (total txns)\nW5–6: {meta['cb_txns_post_pct']:+.1f}% ({meta['cb_txns_kept_pct']:.0f}% kept)",
        ha="left",
        va="center",
        fontsize=8.0,
        fontweight=BOLD_WEIGHT,
        color=COLOR_NAVY_ACCENT,
        linespacing=1.28,
        clip_on=False,
    )

    ax_wk.set_xticks(xs)
    ax_wk.set_xticklabels(week_labels, fontsize=8.4)
    ax_wk.set_yticks([0, 10, 20, 30, 40])
    ax_wk.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_wk.set_xlabel("Experiment week", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    # --- Editorial Footer (hairline divider, zero box) ---
    divider = mlines.Line2D(
        [0.060, 0.940],
        [0.155, 0.155],
        transform=fig.transFigure,
        color=COLOR_DIVIDER,
        linewidth=0.9,
        clip_on=False,
    )
    fig.add_artist(divider)

    metadata = (
        "Simulated data: N = 15,000 active UPI users (Weeks 1–4 active test, Weeks 5–6 after offers stop; 95% confidence intervals)\n"
        f"Subgroups & unit cost: Cashback lifts multi-app users more (+{meta['cb_multi_pct']:.1f}% vs. +{meta['cb_single_pct']:.1f}% single-app) "
        f"at ~INR {meta['cb_cpi_4w']:.0f}/extra txn; Credit stays self-funding"
    )
    fig.text(
        0.060,
        0.136,
        metadata,
        ha="left",
        va="top",
        fontsize=8.4,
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
        color=COLOR_NAVY_ACCENT,
    )
    fig.canvas.draw()
    tag_bbox = tag.get_window_extent(fig.canvas.get_renderer()).transformed(
        fig.transFigure.inverted()
    )
    fig.text(
        tag_bbox.x1 + 0.011,
        0.060,
        f"Cashback drives a short-term volume spike that fades ({meta['cb_txns_kept_pct']:.0f}% kept), "
        f"while Credit on UPI builds stickier high-value spend ({meta['cr_hv_kept_pct']:.0f}% kept).",
        ha="left",
        va="top",
        fontsize=8.6,
        color=COLOR_INK_PRIMARY,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)


def main() -> None:
    users = pd.read_csv(IN_USERS_CSV)
    panel = pd.read_csv(IN_PANEL_GZ)
    summary_df, weekly_df, meta = compute_all_results(users, panel)

    OUT_SUMMARY_CSV.parent.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(OUT_SUMMARY_CSV, index=False)
    weekly_df.to_csv(OUT_WEEKLY_CSV, index=False)
    plot_results_and_retention(summary_df, weekly_df, meta, OUT_FIG)

    print("=" * 96)
    print("DAY 6: 3-ARM UPI A/B RESULTS, RETENTION & UNIT ECONOMICS (PYTHON)")
    print("=" * 96)
    print(f"Font selected: {SELECTED_FONT} (bold weight: {BOLD_WEIGHT})")
    print(f"Users: {len(users):,} | Panel rows: {len(panel):,}")

    print("\n--- Overall 4-Week & Post-Promo (Weeks 5-6) Lifts ---")
    ov = summary_df[summary_df["section"] == "overall"]
    for _, r in ov.iterrows():
        kept_str = f" | kept={r['retention_ratio_pct']:.1f}%" if pd.notna(r["retention_ratio_pct"]) else ""
        print(
            f"  {r['period']} | {r['outcome']:22s} | {r['method']:19s} | {r['arm']:14s} | "
            f"est={r['estimate']:+8.2f} (SE={r['se_hc3']:6.2f}) | "
            f"lift={r['lift_pct']:+6.2f}% [{r['ci_low_pct']:+6.2f}%, {r['ci_high_pct']:+6.2f}%] | "
            f"p={r['p_value']:.3e}{kept_str}"
        )

    print("\n--- Subgroup Breakdown (Weeks 1-4, Baseline-Controlled) ---")
    sg = summary_df[summary_df["section"] == "subgroup"]
    for _, r in sg.iterrows():
        print(
            f"  {r['subgroup']:16s} | {r['outcome']:22s} | {r['arm']:14s} | "
            f"est={r['estimate']:+8.2f} | lift={r['lift_pct']:+6.2f}% [{r['ci_low_pct']:+6.2f}%, {r['ci_high_pct']:+6.2f}%] | "
            f"p={r['p_value']:.3e}"
        )

    print("\n--- Stylized Unit Economics Check ---")
    print(
        f"  Cashback Nudge : cost_4w=INR {meta['cb_cost_4w']:.2f}/user ({meta['cb_mean_small_4w']:.2f} small txns x INR {CASHBACK_COST_PER_SMALL_TXN_INR:.2f}) | "
        f"extra_4w={meta['cb_incr_txns_4w']:.2f} txns (INR {meta['cb_cpi_4w']:.2f}/txn) | "
        f"extra_6w={meta['cb_incr_txns_6w']:.2f} txns (INR {meta['cb_cpi_6w']:.2f}/txn) | net_4w=INR {meta['cb_net_4w']:.2f}/user"
    )
    print(
        f"  Credit on UPI  : cost_4w=INR {meta['cr_cost_4w']:.2f}/user | "
        f"extra_4w={meta['cr_incr_txns_4w']:.2f} txns (INR {meta['cr_cpi_4w']:.2f}/txn) | "
        f"yield_4w=INR {meta['cr_rev_4w']:.2f} on +INR {meta['cr_incr_hv_4w']:,.2f} -> net_4w=+INR {meta['cr_net_4w']:.2f}/user | "
        f"net_6w=+INR {meta['cr_net_6w']:.2f}/user"
    )

    print("\n--- Outputs Written ---")
    for path in (OUT_SUMMARY_CSV, OUT_WEEKLY_CSV, OUT_FIG):
        size_kb = path.stat().st_size / 1024
        print(f"  {path.relative_to(REPO_ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
