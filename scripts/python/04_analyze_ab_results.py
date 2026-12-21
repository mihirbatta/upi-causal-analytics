#!/usr/bin/env python3
"""Day 6: 3-arm UPI A/B results, post-promo retention, unit economics, and Chart 7."""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.lines as mlines
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_style import (
    BOLD_WEIGHT,
    COLOR_CRIMSON,
    COLOR_DIVIDER,
    COLOR_INK_PRIMARY,
    COLOR_INK_SECONDARY,
    COLOR_NAVY,
    COLOR_PAPER,
    COLOR_WARM_GRAY,
    FIG_SIZE,
    add_header_and_footer,
    save_figure,
    separate_labels,
    style_axis,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
IN_USERS_CSV = REPO_ROOT / "data" / "processed" / "ab_experiment_users.csv"
IN_PANEL_GZ = REPO_ROOT / "data" / "processed" / "ab_experiment_panel.csv.gz"
OUT_SUMMARY_CSV = REPO_ROOT / "data" / "processed" / "ab_results_summary.csv"
OUT_WEEKLY_CSV = REPO_ROOT / "data" / "processed" / "ab_weekly_trends.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "07_ab_results_and_retention.png"

TREATMENT_ARMS = ["Cashback Nudge", "Credit on UPI"]
COVARIATES = ["pre_30d_txns", "pre_30d_avg_ticket", "pre_30d_high_value_share", "multi_app_user"]
OUTCOME_SPECS = [
    ("test_4w_txns", "Weeks 1-4", "Total merchant transactions", None),
    ("test_4w_high_spend_inr", "Weeks 1-4", "High-value spend (> INR 2,000)", None),
    ("post_2w_txns", "Weeks 5-6", "Total merchant transactions", "test_4w_txns"),
    ("post_2w_high_spend_inr", "Weeks 5-6", "High-value spend (> INR 2,000)", "test_4w_high_spend_inr"),
]
CASHBACK_COST_PER_SMALL_TXN_INR = 5.00
CREDIT_PROMPT_COST_PER_USER_INR = 2.00
CREDIT_NET_YIELD_RATE = 0.004
Z_95 = float(stats.norm.ppf(0.975))


def _fit_arm_effects(
    df: pd.DataFrame, outcome_col: str, period: str, label: str, method: str,
    covars: list[str], section: str = "overall", subgroup: str = "All users",
) -> list[dict]:
    rhs = 'C(arm, Treatment(reference="Control"))' + ((" + " + " + ".join(covars)) if covars else "")
    mod = smf.ols(f"{outcome_col} ~ {rhs}", data=df).fit(cov_type="HC3")
    ctrl_mean = float(df.loc[df["arm"] == "Control", outcome_col].mean())
    rows = []
    for arm in TREATMENT_ARMS:
        term = f'C(arm, Treatment(reference="Control"))[T.{arm}]'
        est, se = float(mod.params[term]), float(mod.bse[term])
        ci_low, ci_high = est - Z_95 * se, est + Z_95 * se
        rows.append({
            "section": section, "subgroup": subgroup, "period": period, "outcome": outcome_col,
            "outcome_label": label, "method": method, "arm": arm, "control_mean": ctrl_mean,
            "estimate": est, "se_hc3": se, "ci_low": ci_low, "ci_high": ci_high,
            "lift_pct": (est / ctrl_mean) * 100.0, "ci_low_pct": (ci_low / ctrl_mean) * 100.0,
            "ci_high_pct": (ci_high / ctrl_mean) * 100.0, "p_value": float(mod.pvalues[term]),
            "r_squared": float(mod.rsquared), "retention_ratio_pct": np.nan, "notes": "",
        })
    return rows


def compute_all_results(users: pd.DataFrame, panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    rows: list[dict] = []
    for col, period, lbl, _ in OUTCOME_SPECS:
        rows.extend(_fit_arm_effects(users, col, period, lbl, "simple", []))
        rows.extend(_fit_arm_effects(users, col, period, lbl, "baseline_controlled", COVARIATES))

    overall = pd.DataFrame(rows)
    for idx, row in overall.iterrows():
        match = [s for s in OUTCOME_SPECS if s[0] == row["outcome"] and s[3] is not None]
        if match:
            ref = float(overall.loc[(overall["outcome"] == match[0][3]) & (overall["method"] == row["method"]) & (overall["arm"] == row["arm"]), "lift_pct"].iloc[0])
            if abs(ref) > 1e-6:
                rows[idx]["retention_ratio_pct"] = float((row["lift_pct"] / ref) * 100.0)

    sub_covars = COVARIATES[:3]
    for sub_val, sub_lbl in ((1, "Multi-app users"), (0, "Single-app users")):
        sub_df = users[users["multi_app_user"] == sub_val]
        for col, period, lbl in (("test_4w_txns", "Weeks 1-4", "Total merchant transactions"), ("test_4w_high_spend_inr", "Weeks 1-4", "High-value spend (> INR 2,000)")):
            rows.extend(_fit_arm_effects(sub_df, col, period, lbl, "baseline_controlled", sub_covars, "subgroup", sub_lbl))

    summary_df = pd.DataFrame(rows)
    get_adj = lambda oc, arm, c="estimate": float(summary_df.loc[(summary_df["section"] == "overall") & (summary_df["method"] == "baseline_controlled") & (summary_df["outcome"] == oc) & (summary_df["arm"] == arm), c].iloc[0])

    cb_small = float(users.loc[users["arm"] == "Cashback Nudge", "test_4w_small_txns"].mean())
    cb_cost = CASHBACK_COST_PER_SMALL_TXN_INR * cb_small
    cb_inc4 = get_adj("test_4w_txns", "Cashback Nudge")
    cb_inc6 = cb_inc4 + get_adj("post_2w_txns", "Cashback Nudge")
    cr_inc4 = get_adj("test_4w_txns", "Credit on UPI")
    cr_hv4 = get_adj("test_4w_high_spend_inr", "Credit on UPI")
    cr_hv6 = cr_hv4 + get_adj("post_2w_high_spend_inr", "Credit on UPI")

    ue_rows = [
        {"section": "unit_economics", "subgroup": "All users", "period": "Weeks 1-4", "outcome": "cost_per_incremental_txn_inr", "outcome_label": "Stylized cost per extra txn (INR)", "method": "stylized_assumption", "arm": "Cashback Nudge", "control_mean": np.nan, "estimate": cb_cost / cb_inc4, "se_hc3": np.nan, "ci_low": np.nan, "ci_high": np.nan, "lift_pct": np.nan, "ci_low_pct": np.nan, "ci_high_pct": np.nan, "p_value": np.nan, "r_squared": np.nan, "retention_ratio_pct": np.nan, "notes": f"INR {CASHBACK_COST_PER_SMALL_TXN_INR:.2f} x {cb_small:.2f} small txns = INR {cb_cost:.2f}/user; +{cb_inc4:.2f} extra txns; 6w cost/txn=INR {cb_cost / cb_inc6:.2f}; net_4w=INR {-cb_cost:.2f}/user"},
        {"section": "unit_economics", "subgroup": "All users", "period": "Weeks 1-4", "outcome": "cost_per_incremental_txn_inr", "outcome_label": "Stylized cost per extra txn (INR)", "method": "stylized_assumption", "arm": "Credit on UPI", "control_mean": np.nan, "estimate": CREDIT_PROMPT_COST_PER_USER_INR / cr_inc4, "se_hc3": np.nan, "ci_low": np.nan, "ci_high": np.nan, "lift_pct": np.nan, "ci_low_pct": np.nan, "ci_high_pct": np.nan, "p_value": np.nan, "r_squared": np.nan, "retention_ratio_pct": np.nan, "notes": f"INR {CREDIT_PROMPT_COST_PER_USER_INR:.2f}/user ops cost; +{cr_inc4:.2f} extra txns; 0.40% yield on +INR {cr_hv4:,.0f} = INR {cr_hv4 * CREDIT_NET_YIELD_RATE:.2f}; net_4w=+INR {cr_hv4 * CREDIT_NET_YIELD_RATE - CREDIT_PROMPT_COST_PER_USER_INR:.2f}/user; net_6w=+INR {cr_hv6 * CREDIT_NET_YIELD_RATE - CREDIT_PROMPT_COST_PER_USER_INR:.2f}/user"},
    ]
    summary_df = pd.concat([summary_df, pd.DataFrame(ue_rows)], ignore_index=True)

    panel_u = panel.merge(users[["user_id", *sub_covars]], on="user_id", how="inner")
    weekly_rows = []
    for w in (-4, -3, -2, -1, 1, 2, 3, 4, 5, 6):
        dw = panel_u[panel_u["week_num"] == w]
        period = str(dw["period"].iloc[0])
        for col in ("txns_total", "spend_high_inr"):
            cm = float(dw.loc[dw["arm"] == "Control", col].mean())
            ms = smf.ols(f'{col} ~ C(arm, Treatment(reference="Control"))', data=dw).fit(cov_type="HC3")
            ma = smf.ols(f'{col} ~ C(arm, Treatment(reference="Control")) + ' + " + ".join(COVARIATES), data=dw).fit(cov_type="HC3")
            for arm in TREATMENT_ARMS:
                term = f'C(arm, Treatment(reference="Control"))[T.{arm}]'
                se_e, ss = float(ms.params[term]), float(ms.bse[term])
                ae, sa = float(ma.params[term]), float(ma.bse[term])
                weekly_rows.append({
                    "week_num": w, "period": period, "outcome": col, "arm": arm, "control_mean": cm,
                    "simple_lift_pct": se_e / cm * 100.0, "simple_ci_low_pct": (se_e - Z_95 * ss) / cm * 100.0, "simple_ci_high_pct": (se_e + Z_95 * ss) / cm * 100.0,
                    "adj_lift_pct": ae / cm * 100.0, "adj_ci_low_pct": (ae - Z_95 * sa) / cm * 100.0, "adj_ci_high_pct": (ae + Z_95 * sa) / cm * 100.0,
                    "adj_p_value": float(ma.pvalues[term]),
                })

    meta = {
        "cb_txns_4w_pct": get_adj("test_4w_txns", "Cashback Nudge", "lift_pct"),
        "cb_txns_post_pct": get_adj("post_2w_txns", "Cashback Nudge", "lift_pct"),
        "cb_txns_kept_pct": get_adj("post_2w_txns", "Cashback Nudge", "retention_ratio_pct"),
        "cr_hv_4w_pct": get_adj("test_4w_high_spend_inr", "Credit on UPI", "lift_pct"),
        "cr_hv_post_pct": get_adj("post_2w_high_spend_inr", "Credit on UPI", "lift_pct"),
        "cr_hv_kept_pct": get_adj("post_2w_high_spend_inr", "Credit on UPI", "retention_ratio_pct"),
        "cb_multi_pct": float(summary_df.loc[(summary_df["section"] == "subgroup") & (summary_df["subgroup"] == "Multi-app users") & (summary_df["outcome"] == "test_4w_txns") & (summary_df["arm"] == "Cashback Nudge"), "lift_pct"].iloc[0]),
        "cb_single_pct": float(summary_df.loc[(summary_df["section"] == "subgroup") & (summary_df["subgroup"] == "Single-app users") & (summary_df["outcome"] == "test_4w_txns") & (summary_df["arm"] == "Cashback Nudge"), "lift_pct"].iloc[0]),
        "cb_cpi_4w": cb_cost / cb_inc4,
        "cr_net_4w": cr_hv4 * CREDIT_NET_YIELD_RATE - CREDIT_PROMPT_COST_PER_USER_INR,
    }
    return summary_df, pd.DataFrame(weekly_rows), meta


def plot_results_and_retention(summary_df: pd.DataFrame, weekly_df: pd.DataFrame, meta: dict, out_path: Path) -> None:
    fig = plt.figure(figsize=FIG_SIZE, dpi=300)
    ax_lift = fig.add_axes([0.122, 0.245, 0.312, 0.475])
    ax_wk = fig.add_axes([0.518, 0.245, 0.287, 0.475])
    style_axis(ax_lift)
    style_axis(ax_wk)

    fig.text(0.122, 0.778, "4-week lift vs. Control (%)", ha="left", va="top", fontsize=10.6, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.122, 0.745, "●", ha="left", va="top", fontsize=8.0, color=COLOR_NAVY)
    fig.text(0.135, 0.745, "Cashback", ha="left", va="top", fontsize=8.1, color=COLOR_INK_SECONDARY)
    fig.text(0.205, 0.745, "●", ha="left", va="top", fontsize=8.0, color=COLOR_CRIMSON)
    fig.text(0.218, 0.745, "Credit on UPI", ha="left", va="top", fontsize=8.1, color=COLOR_INK_SECONDARY)
    fig.add_artist(mlines.Line2D([0.308, 0.324], [0.7375, 0.7375], transform=fig.transFigure, color=COLOR_WARM_GRAY, linewidth=5.0, solid_capstyle="round", clip_on=False))
    fig.text(0.330, 0.745, "Simple A/B 95% CI", ha="left", va="top", fontsize=8.0, color=COLOR_INK_SECONDARY)

    ax_lift.set_xlim(-6.5, 43.5)
    ax_lift.set_ylim(-0.52, 1.52)
    ax_lift.plot([0.0, 0.0], [-0.52, 1.52], color=COLOR_DIVIDER, linewidth=1.0, zorder=1)
    for col_name, y_center in (("test_4w_txns", 1.0), ("test_4w_high_spend_inr", 0.0)):
        for arm, y_off, col in (("Cashback Nudge", 0.16, COLOR_NAVY), ("Credit on UPI", -0.16, COLOR_CRIMSON)):
            y = y_center + y_off
            rs = summary_df.loc[(summary_df["section"] == "overall") & (summary_df["method"] == "simple") & (summary_df["outcome"] == col_name) & (summary_df["arm"] == arm)].iloc[0]
            ra = summary_df.loc[(summary_df["section"] == "overall") & (summary_df["method"] == "baseline_controlled") & (summary_df["outcome"] == col_name) & (summary_df["arm"] == arm)].iloc[0]
            ax_lift.plot([float(rs["ci_low_pct"]), float(rs["ci_high_pct"])], [y, y], color=COLOR_WARM_GRAY, linewidth=5.2, solid_capstyle="round", zorder=2)
            ax_lift.plot(float(rs["lift_pct"]), y, marker="|", markersize=7.5, markeredgewidth=1.4, color=COLOR_INK_SECONDARY, linestyle="None", zorder=3)
            ax_lift.plot([float(ra["ci_low_pct"]), float(ra["ci_high_pct"])], [y, y], color=col, linewidth=2.2, solid_capstyle="round", zorder=4)
            ax_lift.plot(float(ra["lift_pct"]), y, marker="o", markersize=7.2, markerfacecolor=col, markeredgecolor=COLOR_PAPER, markeredgewidth=1.5, linestyle="None", zorder=5)
            ax_lift.text(max(float(rs["ci_high_pct"]), float(ra["ci_high_pct"])) + 1.15, y, f"{float(ra['lift_pct']):+.1f}%", ha="left", va="center", fontsize=8.3, fontweight=BOLD_WEIGHT, color=col)
    ax_lift.set_yticks([1.0, 0.0])
    ax_lift.set_yticklabels(["Total\ntransactions", "High-value spend\n(> INR 2,000)"], fontsize=8.4, color=COLOR_INK_SECONDARY, linespacing=1.18)
    ax_lift.set_xticks([0, 10, 20, 30, 40])
    ax_lift.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_lift.set_xlabel("Lift vs. Control (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    fig.text(0.518, 0.778, "Weekly lift over Control (%)", ha="left", va="top", fontsize=10.6, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.518, 0.745, "Baseline-controlled lift on each offer's main goal", ha="left", va="top", fontsize=8.2, color=COLOR_INK_SECONDARY)
    xs = np.arange(10, dtype=float)
    y_cb = weekly_df.loc[(weekly_df["outcome"] == "txns_total") & (weekly_df["arm"] == "Cashback Nudge"), "adj_lift_pct"].to_numpy(float)
    y_cr = weekly_df.loc[(weekly_df["outcome"] == "spend_high_inr") & (weekly_df["arm"] == "Credit on UPI"), "adj_lift_pct"].to_numpy(float)
    ax_wk.set_xlim(-0.35, 9.40)
    ax_wk.set_ylim(-7.5, 45.5)
    ax_wk.plot([-0.35, 9.40], [0.0, 0.0], color=COLOR_DIVIDER, linewidth=1.0, zorder=1)
    for x_sep in (3.5, 7.5):
        ax_wk.plot([x_sep, x_sep], [-7.5, 43.0], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)
    for xp, txt in ((1.5, "Pre-test"), (5.5, "Active test"), (8.45, "After")):
        ax_wk.text(xp, 42.6, txt, ha="center", va="bottom", fontsize=7.9, color=COLOR_INK_SECONDARY)
    ax_wk.fill_between(xs[4:], 0.0, y_cr[4:], color=COLOR_CRIMSON, alpha=0.06, linewidth=0, zorder=2)
    ax_wk.fill_between(xs[4:], 0.0, y_cb[4:], color=COLOR_NAVY, alpha=0.06, linewidth=0, zorder=2)
    ax_wk.plot(xs, y_cr, color=COLOR_CRIMSON, linewidth=2.1, marker="o", markersize=3.8, zorder=4)
    ax_wk.plot(xs, y_cb, color=COLOR_NAVY, linewidth=2.1, marker="o", markersize=3.8, zorder=5)
    ax_wk.plot(xs[-1], y_cr[-1], marker="o", markersize=6.8, markerfacecolor=COLOR_CRIMSON, markeredgecolor=COLOR_PAPER, markeredgewidth=1.6, linestyle="None", zorder=6)
    ax_wk.plot(xs[-1], y_cb[-1], marker="o", markersize=6.8, markerfacecolor=COLOR_NAVY, markeredgecolor=COLOR_PAPER, markeredgewidth=1.6, linestyle="None", zorder=6)
    lbl_ys = separate_labels([float(y_cr[-1]), float(y_cb[-1])], 11.0, 0.0, 36.0)
    ax_wk.text(9.36, lbl_ys[0], f"Credit (> INR 2k spend)\nW5–6: {meta['cr_hv_post_pct']:+.1f}% ({meta['cr_hv_kept_pct']:.0f}% kept)", ha="left", va="center", fontsize=8.0, fontweight=BOLD_WEIGHT, color=COLOR_CRIMSON, linespacing=1.28, clip_on=False)
    ax_wk.text(9.36, lbl_ys[1], f"Cashback (total txns)\nW5–6: {meta['cb_txns_post_pct']:+.1f}% ({meta['cb_txns_kept_pct']:.0f}% kept)", ha="left", va="center", fontsize=8.0, fontweight=BOLD_WEIGHT, color=COLOR_NAVY, linespacing=1.28, clip_on=False)
    ax_wk.set_xticks(xs)
    ax_wk.set_xticklabels(["-4", "-3", "-2", "-1", "1", "2", "3", "4", "5", "6"], fontsize=8.4)
    ax_wk.set_yticks([0, 10, 20, 30, 40])
    ax_wk.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_wk.set_xlabel("Experiment week", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    claim = f"Cashback lifts volume (+{meta['cb_txns_4w_pct']:.1f}%) then fades; Credit lifts high-value spend (+{meta['cr_hv_4w_pct']:.1f}%)"
    subtitle = "Simulated 3-arm UPI A/B results (N = 15,000; Weeks 1–4 active test, Weeks 5–6 after offers stop)"
    metadata = (
        "Simulated data: N = 15,000 active UPI users (Weeks 1–4 active test, Weeks 5–6 after offers stop; 95% confidence intervals)\n"
        f"Subgroups & unit cost: Cashback lifts multi-app users more (+{meta['cb_multi_pct']:.1f}% vs. +{meta['cb_single_pct']:.1f}% single-app) at ~INR {meta['cb_cpi_4w']:.0f}/extra txn; Credit stays self-funding"
    )
    takeaway = f"Cashback drives a short-term volume spike that fades ({meta['cb_txns_kept_pct']:.0f}% kept), while Credit on UPI builds stickier high-value spend ({meta['cr_hv_kept_pct']:.0f}% kept)."
    add_header_and_footer(fig, claim, subtitle, metadata, takeaway, COLOR_NAVY, claim_size=15.0)
    save_figure(fig, out_path)


def main() -> None:
    summary_df, weekly_df, meta = compute_all_results(pd.read_csv(IN_USERS_CSV), pd.read_csv(IN_PANEL_GZ))
    OUT_SUMMARY_CSV.parent.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(OUT_SUMMARY_CSV, index=False)
    weekly_df.to_csv(OUT_WEEKLY_CSV, index=False)
    plot_results_and_retention(summary_df, weekly_df, meta, OUT_FIG)
    print(f"Day 6 complete: Cashback txns +{meta['cb_txns_4w_pct']:.2f}% ({meta['cb_txns_kept_pct']:.1f}% kept) | Credit HV +{meta['cr_hv_4w_pct']:.2f}% ({meta['cr_hv_kept_pct']:.1f}% kept) | net_4w Credit=+INR {meta['cr_net_4w']:.2f}/user")


if __name__ == "__main__":
    main()
