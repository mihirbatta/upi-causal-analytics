#!/usr/bin/env python3
"""Day 5: Calibrated 3-arm UPI A/B simulation, power check, balance validation, and Chart 6."""

from __future__ import annotations

import sys
from pathlib import Path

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
    fmt_p,
    save_figure,
    separate_labels,
    style_axis,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
IN_MACRO_CSV = REPO_ROOT / "data" / "processed" / "upi_monthly_clean.csv"
OUT_USERS_CSV = REPO_ROOT / "data" / "processed" / "ab_experiment_users.csv"
OUT_PANEL_GZ = REPO_ROOT / "data" / "processed" / "ab_experiment_panel.csv.gz"
OUT_DIAG_CSV = REPO_ROOT / "data" / "processed" / "ab_power_and_balance.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "06_ab_setup_and_balance.png"

SEED, N_USERS, TARGET_PER_GROUP = 202612, 15_000, 5_000
ALPHA_TWO_SIDED, POWER_TARGET = 0.025, 0.80
ARM_NAMES = ["Control", "Cashback Nudge", "Credit on UPI"]
BASELINE_METRICS = [
    ("pre_30d_txns", "Pre-test 30d\ntransactions"),
    ("pre_30d_avg_ticket", "Pre-test avg\nticket (INR)"),
    ("pre_30d_high_value_share", "High-value\nspend share"),
    ("multi_app_user", "Multi-app\nuser share"),
]


def simulate_experiment() -> tuple[pd.DataFrame, pd.DataFrame]:
    macro = pd.read_csv(IN_MACRO_CSV, parse_dates=["date"])
    npci_anchor = float(macro[~macro["is_partial_month"]].sort_values("date")["avg_ticket_inr"].iloc[-1])

    rng = np.random.default_rng(SEED)
    arms = rng.choice(ARM_NAMES, size=N_USERS, p=[1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])
    user_ids = np.array([f"U{i:05d}" for i in range(1, N_USERS + 1)])

    multi_app = rng.binomial(1, 0.35, size=N_USERS)
    u_freq = np.clip(rng.gamma(shape=8.0, scale=1.0 / 8.0, size=N_USERS), 0.25, None)
    u_ticket = rng.lognormal(mean=-0.03, sigma=0.24, size=N_USERS)
    u_high = rng.normal(0.0, 0.35, size=N_USERS)

    p_high_u = 1.0 / (1.0 + np.exp(-(np.log(0.13 / 0.87) + u_high)))
    p_small_u = (1.0 - p_high_u) * (0.58 / 0.87)
    p_mid_u = 1.0 - p_high_u - p_small_u
    lam_base = 5.0 * u_freq * np.where(multi_app == 1, 0.96, 1.02)

    scale = npci_anchor / 1259.525211410075
    s_mean = np.clip(186.0 * (u_ticket ** 0.30) * scale, 60.0, 380.0)
    m_mean = np.clip(1088.0 * (u_ticket ** 0.45) * scale, 650.0, 1750.0)
    h_mean_base = np.clip(6290.0 * (u_ticket ** 0.65) * scale, 2800.0, 20000.0)

    tau = {-4: 0.98, -3: 1.00, -2: 1.02, -1: 1.00, 1: 1.01, 2: 1.02, 3: 1.00, 4: 1.03, 5: 1.01, 6: 1.02}
    is_cb, is_cr = arms == "Cashback Nudge", arms == "Credit on UPI"

    chunks = []
    for w, mult in tau.items():
        lam_w = lam_base * mult
        lam_s, lam_m, lam_h, h_mean_w = lam_w * p_small_u, lam_w * p_mid_u, lam_w * p_high_u, h_mean_base
        if 1 <= w <= 4:
            lam_s = np.where(is_cb, lam_s * np.where(multi_app == 1, 1.175, 1.115), lam_s)
            lam_h = np.where(is_cr, lam_h * 1.22, lam_h)
            h_mean_w = np.where(is_cr, h_mean_base * 1.05, h_mean_base)
        elif w >= 5:
            lam_s = np.where(is_cb, lam_s * np.where(multi_app == 1, 1.060, 1.040), lam_s)
            lam_h = np.where(is_cr, lam_h * 1.175, lam_h)
            h_mean_w = np.where(is_cr, h_mean_base * 1.04, h_mean_base)

        n_s, n_m, n_h = rng.poisson(lam_s), rng.poisson(lam_m), rng.poisson(lam_h)
        sp_s = np.where(n_s > 0, np.minimum(500.0 * n_s, 20.0 * n_s + rng.gamma(np.maximum(n_s, 1) * 2.0, (s_mean - 20.0) / 2.0)), 0.0)
        sp_m = np.where(n_m > 0, np.minimum(2000.0 * n_m, 500.0 * n_m + rng.gamma(np.maximum(n_m, 1) * 3.0, (m_mean - 500.0) / 3.0)), 0.0)
        sp_h = np.where(n_h > 0, 2000.0 * n_h + rng.gamma(np.maximum(n_h, 1) * 1.5, (h_mean_w - 2000.0) / 1.5), 0.0)

        n_tot, sp_tot = n_s + n_m + n_h, sp_s + sp_m + sp_h
        avg_tkt = np.divide(sp_tot, n_tot, out=np.full(N_USERS, np.nan), where=n_tot > 0)
        chunks.append(pd.DataFrame({
            "user_id": user_ids, "arm": arms, "multi_app_user": multi_app.astype(int),
            "week_num": w, "period": "pre" if w < 0 else ("test" if w <= 4 else "post"),
            "txns_total": n_tot.astype(int), "txns_small": n_s.astype(int), "txns_mid": n_m.astype(int), "txns_high": n_h.astype(int),
            "spend_total_inr": np.round(sp_tot, 2), "spend_small_inr": np.round(sp_s, 2),
            "spend_high_inr": np.round(sp_h, 2), "avg_ticket_inr": np.round(avg_tkt, 2),
        }))

    panel = pd.concat(chunks, ignore_index=True).sort_values(["user_id", "week_num"]).reset_index(drop=True)
    pre = panel[panel["period"] == "pre"].groupby(["user_id", "arm", "multi_app_user"], as_index=False).agg(
        pre_30d_txns=("txns_total", "sum"), pre_30d_small_txns=("txns_small", "sum"), pre_30d_high_txns=("txns_high", "sum"),
        pre_30d_spend_inr=("spend_total_inr", "sum"), pre_30d_high_spend_inr=("spend_high_inr", "sum"),
    )
    test = panel[panel["period"] == "test"].groupby("user_id", as_index=False).agg(
        test_4w_txns=("txns_total", "sum"), test_4w_small_txns=("txns_small", "sum"), test_4w_high_txns=("txns_high", "sum"),
        test_4w_spend_inr=("spend_total_inr", "sum"), test_4w_high_spend_inr=("spend_high_inr", "sum"),
    )
    post = panel[panel["period"] == "post"].groupby("user_id", as_index=False).agg(
        post_2w_txns=("txns_total", "sum"), post_2w_spend_inr=("spend_total_inr", "sum"), post_2w_high_spend_inr=("spend_high_inr", "sum"),
    )

    users = pre.merge(test, on="user_id").merge(post, on="user_id")
    users["pre_30d_avg_ticket"] = np.round(np.divide(users["pre_30d_spend_inr"], users["pre_30d_txns"], out=np.full(len(users), np.nan), where=users["pre_30d_txns"] > 0), 2)
    users["pre_30d_high_value_share"] = np.round(np.divide(users["pre_30d_high_spend_inr"], users["pre_30d_spend_inr"], out=np.zeros(len(users)), where=users["pre_30d_spend_inr"] > 0), 4)
    users["test_4w_avg_ticket"] = np.round(np.divide(users["test_4w_spend_inr"], users["test_4w_txns"], out=np.full(len(users), np.nan), where=users["test_4w_txns"] > 0), 2)

    cols = [
        "user_id", "arm", "multi_app_user", "pre_30d_txns", "pre_30d_small_txns", "pre_30d_high_txns",
        "pre_30d_spend_inr", "pre_30d_avg_ticket", "pre_30d_high_value_share",
        "test_4w_txns", "test_4w_small_txns", "test_4w_high_txns", "test_4w_spend_inr",
        "test_4w_high_spend_inr", "test_4w_avg_ticket", "post_2w_txns", "post_2w_spend_inr", "post_2w_high_spend_inr",
    ]
    users = users[cols].sort_values("user_id").reset_index(drop=True)
    for col in ("pre_30d_spend_inr", "test_4w_spend_inr", "test_4w_high_spend_inr", "post_2w_spend_inr", "post_2w_high_spend_inr"):
        users[col] = users[col].round(2)
    return users, panel


def run_diagnostics(users: pd.DataFrame, panel: pd.DataFrame) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    counts = [int((users["arm"] == arm).sum()) for arm in ARM_NAMES]
    chi2_stat, p_split = stats.chisquare(counts, f_exp=[TARGET_PER_GROUP] * 3)

    ctrl = users[users["arm"] == "Control"]
    balance_rows = []
    for metric, label in BASELINE_METRICS:
        c_vals = ctrl[metric].dropna().to_numpy(float)
        for arm in ("Cashback Nudge", "Credit on UPI"):
            t_vals = users.loc[users["arm"] == arm, metric].dropna().to_numpy(float)
            smd = float((t_vals.mean() - c_vals.mean()) / np.sqrt(0.5 * (t_vals.var(ddof=1) + c_vals.var(ddof=1))))
            _, p_val = stats.ttest_ind(t_vals, c_vals, equal_var=False)
            balance_rows.append({
                "metric": metric, "comparison": f"{arm} vs Control", "arm": arm,
                "mean_arm": float(t_vals.mean()), "mean_control": float(c_vals.mean()),
                "smd": smd, "abs_smd": abs(smd), "p_value": float(p_val), "balanced_lt_0_10": bool(abs(smd) < 0.10),
            })
    balance_df = pd.DataFrame(balance_rows)

    pre_panel = panel[panel["period"] == "pre"]
    pre_mod = smf.ols('txns_total ~ week_num * C(arm, Treatment(reference="Control"))', data=pre_panel).fit(
        cov_type="cluster", cov_kwds={"groups": pre_panel["user_id"]}
    )

    x_c, y_c = ctrl["pre_30d_txns"].to_numpy(float), ctrl["test_4w_txns"].to_numpy(float)
    mu0, var0 = float(y_c.mean()), float(y_c.var(ddof=1))
    r_corr = float(np.corrcoef(x_c, y_c)[0, 1])
    theta = float(np.cov(y_c, x_c, ddof=1)[0, 1] / np.var(x_c, ddof=1))
    var_adj = float(np.var(y_c - theta * (x_c - x_c.mean()), ddof=1))
    var_red = float(1.0 - var_adj / var0)
    z_sum = float(stats.norm.ppf(1.0 - ALPHA_TWO_SIDED / 2.0) + stats.norm.ppf(POWER_TARGET))

    pre_avg_tkt = float(users["pre_30d_spend_inr"].sum() / users["pre_30d_txns"].sum())
    summary = {
        "counts": counts, "p_split": float(p_split), "max_abs_smd": float(balance_df["abs_smd"].max()),
        "pre_avg_tkt": pre_avg_tkt, "mu0": mu0, "var0": var0, "var_adj": var_adj, "r_corr": r_corr,
        "var_red_pct": var_red * 100.0, "z_sum": z_sum,
        "mde_simple_pct": float(z_sum * np.sqrt(2.0 * var0 / TARGET_PER_GROUP) / mu0 * 100.0),
        "mde_adj_pct": float(z_sum * np.sqrt(2.0 * var_adj / TARGET_PER_GROUP) / mu0 * 100.0),
    }

    records = [
        {"section": "random_split", "item": "chi_square_1_1_1", "group_or_lift": f"C={counts[0]}|CB={counts[1]}|CR={counts[2]}", "value_primary": float(chi2_stat), "value_secondary": float(p_split), "detail": f"Expected 5,000 per group; split_balanced={p_split >= 0.05}"},
        {"section": "calibration_and_power", "item": "pre_overall_avg_ticket_inr", "group_or_lift": "all_users_weeks_-4_to_-1", "value_primary": pre_avg_tkt, "value_secondary": float(users["pre_30d_avg_ticket"].mean()), "detail": "Transaction-weighted avg ticket vs. mean user avg ticket"},
        {"section": "calibration_and_power", "item": "pre_post_corr_and_var_red", "group_or_lift": "Control", "value_primary": r_corr, "value_secondary": var_red * 100.0, "detail": f"theta={theta:.5f}; r^2={r_corr**2*100:.2f}%; mu0={mu0:.3f}; sd0={np.sqrt(var0):.3f}"},
        {"section": "calibration_and_power", "item": "mde_at_5000_per_group", "group_or_lift": "80%_power_alpha_0.025", "value_primary": summary["mde_simple_pct"], "value_secondary": summary["mde_adj_pct"], "detail": "Primary=Simple A/B MDE %; Secondary=Baseline-controlled MDE %"},
    ]
    for _, r in balance_df.iterrows():
        records.append({"section": "baseline_balance", "item": r["metric"], "group_or_lift": r["comparison"], "value_primary": r["smd"], "value_secondary": r["p_value"], "detail": f"arm_mean={r['mean_arm']:.4f}; ctrl_mean={r['mean_control']:.4f}; lt_0.10={r['balanced_lt_0_10']}"})
    for arm in ("Cashback Nudge", "Credit on UPI"):
        term = f'week_num:C(arm, Treatment(reference="Control"))[T.{arm}]'
        records.append({"section": "parallel_pretrends", "item": "week_num_x_arm", "group_or_lift": f"{arm} vs Control", "value_primary": float(pre_mod.params[term]), "value_secondary": float(pre_mod.pvalues[term]), "detail": f"clustered_se={float(pre_mod.bse[term]):.5f}"})
    for lift_pct in [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0]:
        delta = mu0 * (lift_pct / 100.0)
        ns = 2.0 * (z_sum ** 2) * var0 / (delta ** 2)
        na = 2.0 * (z_sum ** 2) * var_adj / (delta ** 2)
        records.append({"section": "power_curve", "item": f"lift_{lift_pct:.1f}_pct", "group_or_lift": "alpha=0.025_power=0.80", "value_primary": float(ns), "value_secondary": float(na), "detail": f"reduction_pct={(1.0 - na / ns) * 100.0:.2f}"})
    return summary, balance_df, pd.DataFrame(records)


def plot_setup_and_balance(summary: dict, balance_df: pd.DataFrame, out_path: Path) -> None:
    fig = plt.figure(figsize=FIG_SIZE, dpi=300)
    ax_pow = fig.add_axes([0.082, 0.245, 0.305, 0.480])
    ax_bal = fig.add_axes([0.635, 0.245, 0.305, 0.480])
    style_axis(ax_pow)
    style_axis(ax_bal)

    var_red, max_smd, p_split, counts = summary["var_red_pct"], summary["max_abs_smd"], summary["p_split"], summary["counts"]
    lifts = np.linspace(1.5, 6.0, 121)
    deltas = summary["mu0"] * (lifts / 100.0)
    n_simple = 2.0 * (summary["z_sum"] ** 2) * summary["var0"] / (deltas ** 2)
    n_adj = 2.0 * (summary["z_sum"] ** 2) * summary["var_adj"] / (deltas ** 2)

    fig.text(0.082, 0.778, "Users needed per group", ha="left", va="top", fontsize=10.6, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.082, 0.745, "80% power, two comparisons vs. Control", ha="left", va="top", fontsize=8.3, color=COLOR_INK_SECONDARY)
    ax_pow.plot([1.38, 6.12], [TARGET_PER_GROUP, TARGET_PER_GROUP], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)
    ax_pow.text(6.04, TARGET_PER_GROUP + 400, "Our sample: 5,000 / group", ha="right", va="bottom", fontsize=8.0, color=COLOR_INK_SECONDARY)
    ax_pow.fill_between(lifts, 0.0, n_adj, color=COLOR_NAVY, alpha=0.07, linewidth=0, zorder=2)
    ax_pow.plot(lifts, n_simple, color=COLOR_WARM_GRAY, linestyle="--", linewidth=2.0, zorder=3)
    ax_pow.plot(lifts, n_adj, color=COLOR_NAVY, linewidth=2.4, zorder=4)
    ax_pow.plot(summary["mde_simple_pct"], TARGET_PER_GROUP, marker="o", markersize=6.2, markerfacecolor=COLOR_INK_SECONDARY, markeredgecolor=COLOR_PAPER, markeredgewidth=1.6, linestyle="None", zorder=5)
    ax_pow.plot(summary["mde_adj_pct"], TARGET_PER_GROUP, marker="o", markersize=6.8, markerfacecolor=COLOR_NAVY, markeredgecolor=COLOR_PAPER, markeredgewidth=1.7, linestyle="None", zorder=6)
    ax_pow.text(6.00, 13_550, "Smallest lift at 5,000 / group", ha="right", va="top", fontsize=8.4, fontweight=BOLD_WEIGHT, color=COLOR_NAVY)
    ax_pow.text(6.00, 12_350, f"Baseline-controlled: {summary['mde_adj_pct']:.1f}% lift\nSimple A/B test: {summary['mde_simple_pct']:.1f}% lift\n(-{var_red:.0f}% fewer users needed)", ha="right", va="top", fontsize=8.0, color=COLOR_INK_SECONDARY, linespacing=1.42)

    lbl_ys = separate_labels([float(n_simple[-1]), float(n_adj[-1])], 1250.0, 460.0, 3500.0)
    ax_pow.text(6.18, lbl_ys[0], "Simple A/B test", ha="left", va="center", fontsize=8.1, color=COLOR_INK_SECONDARY, clip_on=False)
    ax_pow.text(6.18, lbl_ys[1], "Baseline-controlled", ha="left", va="center", fontsize=8.2, fontweight=BOLD_WEIGHT, color=COLOR_NAVY, clip_on=False)
    ax_pow.set_xlim(1.38, 6.12)
    ax_pow.set_ylim(0.0, 16500.0)
    ax_pow.set_xticks([1.5, 2.0, 3.0, 4.0, 5.0, 6.0])
    ax_pow.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_pow.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax_pow.set_xlabel("Target lift in 4-week transactions (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)
    ax_pow.set_ylabel("Users per group", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    fig.text(0.635, 0.778, "Pre-test group balance", ha="left", va="top", fontsize=10.6, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.635, 0.745, "●", ha="left", va="top", fontsize=8.2, color=COLOR_NAVY)
    fig.text(0.648, 0.745, "Cashback vs. Control", ha="left", va="top", fontsize=8.2, color=COLOR_INK_SECONDARY)
    fig.text(0.790, 0.745, "●", ha="left", va="top", fontsize=8.2, color=COLOR_CRIMSON)
    fig.text(0.803, 0.745, "Credit on UPI vs. Control", ha="left", va="top", fontsize=8.2, color=COLOR_INK_SECONDARY)

    ax_bal.set_xlim(-0.125, 0.125)
    ax_bal.set_ylim(-0.55, 3.92)
    ax_bal.plot([0.0, 0.0], [-0.55, 3.45], color=COLOR_DIVIDER, linewidth=1.0, zorder=1)
    for lim, ha, tx in ((-0.10, "left", "−0.10 limit"), (0.10, "right", "0.10 limit")):
        ax_bal.plot([lim, lim], [-0.55, 3.45], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)
        ax_bal.text(lim * 0.97, 3.35, tx, ha=ha, va="top", fontsize=7.7, color=COLOR_INK_SECONDARY)
    ax_bal.text(0.0, 3.72, f"Random split check: {fmt_p(p_split)}  ·  Max |diff| = {max_smd:.3f} (all < 0.10)", ha="center", va="center", fontsize=8.0, color=COLOR_INK_SECONDARY)

    y_positions = [3, 2, 1, 0]
    for y_pos, (metric, _) in zip(y_positions, BASELINE_METRICS):
        sub = balance_df[balance_df["metric"] == metric]
        for arm, off, col in (("Cashback Nudge", 0.13, COLOR_NAVY), ("Credit on UPI", -0.13, COLOR_CRIMSON)):
            val = float(sub.loc[sub["arm"] == arm, "smd"].iloc[0])
            ax_bal.plot([0.0, val], [y_pos + off, y_pos + off], color=col, linewidth=1.4, alpha=0.65, zorder=2)
            ax_bal.plot(val, y_pos + off, marker="o", markersize=7.0, markerfacecolor=col, markeredgecolor=COLOR_PAPER, markeredgewidth=1.5, linestyle="None", zorder=4)

    ax_bal.set_yticks(y_positions)
    ax_bal.set_yticklabels([lbl for _, lbl in BASELINE_METRICS], fontsize=8.4, color=COLOR_INK_SECONDARY, linespacing=1.18)
    ax_bal.set_xticks([-0.10, -0.05, 0.00, 0.05, 0.10])
    ax_bal.set_xticklabels(["−0.10", "−0.05", "0.00", "+0.05", "+0.10"])
    ax_bal.set_xlabel("Standardized mean difference vs. Control", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    claim = f"Baseline history cuts sample need by {var_red:.0f}%; all groups are balanced"
    subtitle = f"A/B setup for 15,000 simulated active UPI users (5,000/group target; anchored to INR {summary['pre_avg_tkt']:,.0f} avg ticket)"
    metadata = (
        f"Simulated data: N = {N_USERS:,} active UPI users ({counts[0]:,} Control · {counts[1]:,} Cashback · {counts[2]:,} Credit on UPI; 10 weeks; pre-test avg ticket INR {summary['pre_avg_tkt']:,.0f})\n"
        f"Power check: 80% power, alpha = 0.025 (two comparisons vs. Control) · Pre/post correlation r = {summary['r_corr']:.2f} · Sample size reduction: {var_red:.1f}%"
    )
    takeaway = f"Groups are balanced across all baselines (max diff {max_smd:.3f} < 0.10), and baseline history halves required sample size."
    add_header_and_footer(fig, claim, subtitle, metadata, takeaway, COLOR_NAVY, claim_size=15.5)
    save_figure(fig, out_path)


def main() -> None:
    users, panel = simulate_experiment()
    summary, balance_df, diag_df = run_diagnostics(users, panel)
    OUT_USERS_CSV.parent.mkdir(parents=True, exist_ok=True)
    users.to_csv(OUT_USERS_CSV, index=False)
    panel.to_csv(OUT_PANEL_GZ, index=False, compression="gzip")
    diag_df.to_csv(OUT_DIAG_CSV, index=False)
    plot_setup_and_balance(summary, balance_df, OUT_FIG)
    print(f"Day 5 complete: counts={summary['counts']} ({fmt_p(summary['p_split'])}) | max|diff|={summary['max_abs_smd']:.4f} | r={summary['r_corr']:.4f} | MDE={summary['mde_adj_pct']:.2f}% vs {summary['mde_simple_pct']:.2f}%")


if __name__ == "__main__":
    main()
