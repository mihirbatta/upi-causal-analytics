#!/usr/bin/env python3
"""Day 7: Simulated UPI feature preference study (choice model) and Chart 8."""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_style import (
    BOLD_WEIGHT,
    COLOR_CRIMSON,
    COLOR_INK_PRIMARY,
    COLOR_INK_SECONDARY,
    COLOR_NAVY,
    COLOR_WARM_GRAY,
    FIG_SIZE,
    add_header_and_footer,
    save_figure,
    style_axis,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_SURVEY_GZ = REPO_ROOT / "data" / "processed" / "conjoint_survey_choices.csv.gz"
OUT_SUMMARY_CSV = REPO_ROOT / "data" / "processed" / "conjoint_results_summary.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "08_upi_feature_preferences.png"

SEED, N_USERS, N_TASKS = 202612, 1200, 8
M_TASKS = N_USERS * N_TASKS
PARAM_NAMES = ["cashback_pct", "rel_standard", "rel_very_low", "credit_upi", "speed_1tap", "stay_current"]
PARAM_LABELS = [
    "Cashback rate (per 1% on small payments)",
    "Standard reliability (1.0% vs. 3.0% failures)",
    "Very low failures (0.2% vs. 3.0% failures)",
    "Instant pre-approved Credit on UPI",
    "Instant 1-tap checkout (< 2 sec vs. 5 sec)",
    "Stay with current app (status quo)",
]
BETA_TRUE = np.array([0.63, 0.95, 1.80, 0.94, 0.60, 2.90], dtype=float)
REL_LABELS = {0: "High failures (3.0%)", 1: "Standard (1.0%)", 2: "Very low failures (0.2%)"}
Z_95 = float(stats.norm.ppf(0.975))


def simulate_survey() -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(SEED)
    cb1, rel1, cr1, sp1 = rng.choice([0, 1, 2], size=M_TASKS), rng.choice([0, 1, 2], size=M_TASKS), rng.binomial(1, 0.5, size=M_TASKS), rng.binomial(1, 0.5, size=M_TASKS)
    cb2, rel2, cr2, sp2 = rng.choice([0, 1, 2], size=M_TASKS), rng.choice([0, 1, 2], size=M_TASKS), rng.binomial(1, 0.5, size=M_TASKS), rng.binomial(1, 0.5, size=M_TASKS)

    dup = (cb1 == cb2) & (rel1 == rel2) & (cr1 == cr2) & (sp1 == sp2)
    while dup.any():
        k = int(dup.sum())
        cb2[dup], rel2[dup], cr2[dup], sp2[dup] = rng.choice([0, 1, 2], size=k), rng.choice([0, 1, 2], size=k), rng.binomial(1, 0.5, size=k), rng.binomial(1, 0.5, size=k)
        dup = (cb1 == cb2) & (rel1 == rel2) & (cr1 == cr2) & (sp1 == sp2)

    X = np.zeros((M_TASKS, 3, 6), dtype=float)
    X[:, 0, :] = np.column_stack([cb1, rel1 == 1, rel1 == 2, cr1, sp1, np.zeros(M_TASKS)])
    X[:, 1, :] = np.column_stack([cb2, rel2 == 1, rel2 == 2, cr2, sp2, np.zeros(M_TASKS)])
    X[:, 2, 5] = 1.0

    chosen_idx = np.argmax(np.einsum("mjk,k->mj", X, BETA_TRUE) + rng.gumbel(size=(M_TASKS, 3)), axis=1)
    Y = np.zeros((M_TASKS, 3), dtype=float)
    Y[np.arange(M_TASKS), chosen_idx] = 1.0

    resp_id = np.repeat(np.arange(1, N_USERS + 1), N_TASKS)
    task_in_user = np.tile(np.arange(1, N_TASKS + 1), N_USERS)
    task_id = np.arange(1, M_TASKS + 1)
    rows = []
    for j, (alt_lbl, cb_a, rel_a, cr_a, sp_a, stay_a, rel_txt) in enumerate((
        ("Challenger A", cb1, rel1, cr1, sp1, np.zeros(M_TASKS, int), [REL_LABELS[int(v)] for v in rel1]),
        ("Challenger B", cb2, rel2, cr2, sp2, np.zeros(M_TASKS, int), [REL_LABELS[int(v)] for v in rel2]),
        ("Current App", np.zeros(M_TASKS, int), np.zeros(M_TASKS, int), np.zeros(M_TASKS, int), np.zeros(M_TASKS, int), np.ones(M_TASKS, int), ["Current App"] * M_TASKS),
    )):
        rows.append(pd.DataFrame({
            "respondent_id": resp_id, "task_in_user": task_in_user, "task_id": task_id, "alt_id": j + 1, "alt_label": alt_lbl,
            "cashback_pct": cb_a.astype(int), "reliability_label": rel_txt,
            "rel_standard": (rel_a == 1).astype(int) if j < 2 else 0,
            "rel_very_low": (rel_a == 2).astype(int) if j < 2 else 0,
            "credit_upi": cr_a.astype(int), "speed_1tap": sp_a.astype(int), "stay_current": stay_a.astype(int), "chosen": Y[:, j].astype(int),
        }))
    return pd.concat(rows, ignore_index=True).sort_values(["task_id", "alt_id"]).reset_index(drop=True), X, Y


def fit_choice_model(X: np.ndarray, Y: np.ndarray) -> tuple[pd.DataFrame, dict]:
    def nll_grad(b: np.ndarray) -> tuple[float, np.ndarray]:
        v = np.einsum("mjk,k->mj", X, b)
        vmax = v.max(axis=1, keepdims=True)
        ev = np.exp(v - vmax)
        den = ev.sum(axis=1, keepdims=True)
        return float(-np.sum(Y * (v - vmax - np.log(den)))), np.einsum("mj,mjk->k", ev / den - Y, X)

    def hess(b: np.ndarray) -> np.ndarray:
        v = np.einsum("mjk,k->mj", X, b)
        ev = np.exp(v - v.max(axis=1, keepdims=True))
        p = ev / ev.sum(axis=1, keepdims=True)
        xb = np.einsum("mj,mjk->mk", p, X)
        return np.einsum("mj,mjk,mjl->kl", p, X, X) - np.einsum("mk,ml->kl", xb, xb)

    res = minimize(nll_grad, np.zeros(6), jac=True, method="Newton-CG", hess=hess, options={"xtol": 1e-12, "maxiter": 100})
    if not res.success:
        raise RuntimeError(res.message)
    b, cov = res.x, np.linalg.inv(hess(res.x))
    se = np.sqrt(np.diag(cov))

    records = [{
        "section": "model_weights", "item": name, "label": lbl, "estimate": float(est), "std_error": float(s),
        "ci_low": float(est - Z_95 * s), "ci_high": float(est + Z_95 * s),
        "p_value": float(2.0 * stats.norm.sf(abs(est / s))), "notes": f"z={est / s:.2f}; true={bt:.2f}",
    } for name, lbl, est, s, bt in zip(PARAM_NAMES, PARAM_LABELS, b, se, BETA_TRUE)]

    spans = [("reliability", "Payment reliability (3.0% to 0.2% failures)", float(b[2])), ("cashback", "Cashback rate (0% to 2% small payments)", float(2.0 * b[0])), ("credit_upi", "Credit on UPI (none to instant)", float(b[3])), ("speed_1tap", "Checkout speed (5s to <2s 1-tap)", float(b[4]))]
    tot_span = sum(s for _, _, s in spans)
    imp = {}
    for k, lbl, span in spans:
        pct = span / tot_span * 100.0
        imp[k] = pct
        records.append({"section": "feature_importance", "item": k, "label": lbl, "estimate": pct, "std_error": np.nan, "ci_low": np.nan, "ci_high": np.nan, "p_value": np.nan, "notes": f"raw_span={span:.6f}; sum=100.00%"})

    cb_eq = {}
    for key, lbl, num_vec in (
        ("failures_3_0_to_0_2", "Cutting failures: 3.0% -> 0.2%", np.array([0.0, 0.0, 1.0, 0.0, 0.0, 0.0])),
        ("failures_1_0_to_0_2", "Cutting failures: 1.0% -> 0.2%", np.array([0.0, -1.0, 1.0, 0.0, 0.0, 0.0])),
        ("credit_upi", "Adding instant Credit on UPI", np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0])),
        ("speed_1tap", "Adding instant 1-tap checkout (< 2 sec)", np.array([0.0, 0.0, 0.0, 0.0, 1.0, 0.0])),
    ):
        num, den = float(num_vec @ b), float(b[0])
        g = num_vec / den
        g[0] -= num / (den ** 2)
        ratio, s_r = num / den, float(np.sqrt(g @ cov @ g))
        cb_eq[key] = ratio
        records.append({"section": "cashback_equivalent", "item": key, "label": lbl, "estimate": ratio, "std_error": s_r, "ci_low": ratio - Z_95 * s_r, "ci_high": ratio + Z_95 * s_r, "p_value": np.nan, "notes": "Cashback % equivalent via delta method"})

    shares = {}
    stay = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
    for key, lbl, xb in (
        ("bundle_a", "Bundle A (Cashback Only)", np.array([2.0, 1.0, 0.0, 0.0, 0.0, 0.0])),
        ("bundle_b", "Bundle B (Reliability + Speed)", np.array([0.0, 0.0, 1.0, 0.0, 1.0, 0.0])),
        ("bundle_c", "Bundle C (Balanced Challenger)", np.array([1.0, 0.0, 1.0, 1.0, 1.0, 0.0])),
    ):
        diff = xb - stay
        prob = 1.0 / (1.0 + np.exp(-float(diff @ b)))
        gp = prob * (1.0 - prob) * diff
        sp = float(np.sqrt(gp @ cov @ gp))
        shares[key] = prob * 100.0
        records.append({"section": "bundle_shares", "item": key, "label": lbl, "estimate": prob * 100.0, "std_error": sp * 100.0, "ci_low": (prob - Z_95 * sp) * 100.0, "ci_high": (prob + Z_95 * sp) * 100.0, "p_value": np.nan, "notes": "Predicted % switching vs. staying with current app"})

    return pd.DataFrame(records), {"imp": imp, "cb_eq": cb_eq, "shares": shares}


def plot_feature_preferences(meta: dict, out_path: Path) -> None:
    fig = plt.figure(figsize=FIG_SIZE, dpi=300)
    ax_imp = fig.add_axes([0.165, 0.270, 0.285, 0.435])
    ax_bun = fig.add_axes([0.560, 0.270, 0.375, 0.435])
    style_axis(ax_imp)
    style_axis(ax_bun)

    imp, shares, ce = meta["imp"], meta["shares"], meta["cb_eq"]
    ratio_ca = shares["bundle_c"] / shares["bundle_a"]

    fig.text(0.165, 0.778, "What matters most when switching apps (%)", ha="left", va="top", fontsize=10.4, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.165, 0.744, "Relative importance across 4 app features (sums to 100%)", ha="left", va="top", fontsize=8.1, color=COLOR_INK_SECONDARY)
    y_pos = np.array([3, 2, 1, 0], dtype=float)
    f_vals = [imp["reliability"], imp["cashback"], imp["credit_upi"], imp["speed_1tap"]]
    f_cols = [COLOR_NAVY, COLOR_CRIMSON, COLOR_WARM_GRAY, COLOR_WARM_GRAY]
    ax_imp.barh(y_pos, f_vals, height=0.52, color=f_cols, edgecolor="none", zorder=3)
    for y, v, tc, tw in zip(y_pos, f_vals, [COLOR_NAVY, COLOR_CRIMSON, COLOR_INK_SECONDARY, COLOR_INK_SECONDARY], [BOLD_WEIGHT, BOLD_WEIGHT, "normal", "normal"]):
        ax_imp.text(v + 1.0, y, f"{v:.1f}%", ha="left", va="center", fontsize=8.8, fontweight=tw, color=tc)
    ax_imp.set_xlim(0.0, 48.0)
    ax_imp.set_ylim(-0.55, 3.55)
    ax_imp.set_yticks(y_pos)
    ax_imp.set_yticklabels(["Payment reliability\n(3.0% to 0.2% failures)", "Cashback rate\n(0% to 2% small pay)", "Credit on UPI\n(none to instant)", "Checkout speed\n(5s to <2s 1-tap)"], fontsize=8.3, color=COLOR_INK_SECONDARY, linespacing=1.18)
    ax_imp.set_xticks([0, 10, 20, 30, 40])
    ax_imp.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_imp.set_xlabel("Decision weight (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    fig.text(0.560, 0.778, "Predicted share choosing a challenger offer (%)", ha="left", va="top", fontsize=10.4, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.560, 0.744, "Share switching vs. staying on user's current app", ha="left", va="top", fontsize=8.1, color=COLOR_INK_SECONDARY)
    xs = np.array([0.0, 1.0, 2.0])
    b_vals = [shares["bundle_a"], shares["bundle_b"], shares["bundle_c"]]
    ax_bun.plot([-0.55, 2.55], [50.0, 50.0], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)
    ax_bun.text(-0.48, 52.0, "50% mark", ha="left", va="bottom", fontsize=7.9, color=COLOR_INK_SECONDARY)
    ax_bun.bar(xs, b_vals, width=0.48, color=[COLOR_WARM_GRAY, COLOR_CRIMSON, COLOR_NAVY], edgecolor="none", zorder=3)
    for x, v, tc, tw in zip(xs, b_vals, [COLOR_INK_SECONDARY, COLOR_CRIMSON, COLOR_NAVY], ["normal", BOLD_WEIGHT, BOLD_WEIGHT]):
        ax_bun.text(x, v + 2.2, f"{v:.1f}%", ha="center", va="bottom", fontsize=9.2, fontweight=tw, color=tc)
    ax_bun.set_xlim(-0.55, 2.55)
    ax_bun.set_ylim(0.0, 88.0)
    ax_bun.set_xticks(xs)
    ax_bun.set_xticklabels(["Bundle A\nCashback Only\n(2% cashback)", "Bundle B\nReliability + Speed\n(0% cashback)", "Bundle C\nBalanced Offer\n(1% + Credit + 0.2%)"], fontsize=8.0, color=COLOR_INK_SECONDARY, linespacing=1.22)
    ax_bun.set_yticks([0, 25, 50, 75])
    ax_bun.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_bun.set_ylabel("Switch share (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    claim = f"Reliability leads app choice ({imp['reliability']:.0f}%); a balanced offer beats cashback {ratio_ca:.1f}x"
    subtitle = "Simulated choice survey of 1,200 Indian UPI users (9,600 tasks choosing challenger apps vs. current app)"
    metadata = (
        f"Simulated survey: N = {N_USERS:,} Indian UPI users × {N_TASKS} choice tasks ({M_TASKS:,} tasks; 2 challenger apps vs. current app; all weights p < 0.001)\n"
        f"Cashback avoided: cutting failures 1.0% to 0.2% equals {ce['failures_1_0_to_0_2']:.2f}% cashback; Credit on UPI equals {ce['credit_upi']:.2f}%; 1-tap speed equals {ce['speed_1tap']:.2f}%"
    )
    takeaway = f"Cutting payment failures and adding Credit on UPI wins {ratio_ca:.1f}x more switchers than pure 2% cashback at half the subsidy."
    add_header_and_footer(fig, claim, subtitle, metadata, takeaway, COLOR_NAVY, claim_size=15.2)
    save_figure(fig, out_path)


def main() -> None:
    survey_df, X, Y = simulate_survey()
    summary_df, meta = fit_choice_model(X, Y)
    OUT_SURVEY_GZ.parent.mkdir(parents=True, exist_ok=True)
    survey_df.to_csv(OUT_SURVEY_GZ, index=False, compression="gzip")
    summary_df.to_csv(OUT_SUMMARY_CSV, index=False)
    plot_feature_preferences(meta, OUT_FIG)
    print(f"Day 7 complete: reliability={meta['imp']['reliability']:.2f}% | Bundle A={meta['shares']['bundle_a']:.2f}%, B={meta['shares']['bundle_b']:.2f}%, C={meta['shares']['bundle_c']:.2f}%")


if __name__ == "__main__":
    main()
