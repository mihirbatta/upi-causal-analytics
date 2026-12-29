"""
Day 7: Simulated UPI Feature Preference Study (Conjoint / Choice Model) & Chart 8.

Builds a reproducible simulated choice survey (seed = 202612) of N = 1,200 Indian UPI
users x 8 choice tasks = 9,600 tasks (28,800 alternative rows), choosing between two
challenger UPI app offers or staying on their current app. Fits the choice model via
exact analytic-gradient / analytic-Hessian maximum likelihood (Newton-CG), computes
relative feature importance (summing to 100%), cashback equivalent values with delta-
method 95% CIs, and predicted challenger switch shares for Bundles A, B, and C.

Outputs:
  - data/processed/conjoint_survey_choices.csv.gz
  - data/processed/conjoint_results_summary.csv
  - reports/figures/08_upi_feature_preferences.png (300 DPI, 12.0 x 7.2 in)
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
from fontTools.ttLib import TTFont
from scipy import stats
from scipy.optimize import minimize

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_SURVEY_GZ = REPO_ROOT / "data" / "processed" / "conjoint_survey_choices.csv.gz"
OUT_SUMMARY_CSV = REPO_ROOT / "data" / "processed" / "conjoint_results_summary.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "08_upi_feature_preferences.png"

SEED = 202612
N_USERS = 1200
N_TASKS = 8
M_TASKS = N_USERS * N_TASKS

PARAM_NAMES = [
    "cashback_pct",
    "rel_standard",
    "rel_very_low",
    "credit_upi",
    "speed_1tap",
    "stay_current",
]
PARAM_LABELS = [
    "Cashback rate (per 1% on small payments)",
    "Standard reliability (1.0% vs. 3.0% failures)",
    "Very low failures (0.2% vs. 3.0% failures)",
    "Instant pre-approved Credit on UPI",
    "Instant 1-tap checkout (< 2 sec vs. 5 sec)",
    "Stay with current app (status quo)",
]
# True calibration weights (reliability ~39%, cashback ~27%, Credit ~21%, speed ~13%)
BETA_TRUE = np.array([0.63, 0.95, 1.80, 0.94, 0.60, 2.90], dtype=float)
REL_LABELS = {
    0: "High failures (3.0%)",
    1: "Standard (1.0%)",
    2: "Very low failures (0.2%)",
}

# Warm editorial palette (consistent with Days 1–6; see AGENTS.md)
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


def simulate_survey() -> tuple[pd.DataFrame, np.ndarray, np.ndarray, np.ndarray]:
    """Generate 1,200 users x 8 tasks = 9,600 simulated 3-alternative choice tasks."""
    rng = np.random.default_rng(SEED)

    cb1 = rng.choice([0, 1, 2], size=M_TASKS)
    rel1 = rng.choice([0, 1, 2], size=M_TASKS)
    cr1 = rng.binomial(1, 0.5, size=M_TASKS)
    sp1 = rng.binomial(1, 0.5, size=M_TASKS)

    cb2 = rng.choice([0, 1, 2], size=M_TASKS)
    rel2 = rng.choice([0, 1, 2], size=M_TASKS)
    cr2 = rng.binomial(1, 0.5, size=M_TASKS)
    sp2 = rng.binomial(1, 0.5, size=M_TASKS)

    # Ensure the two challenger offers never duplicate identically within a task
    dup = (cb1 == cb2) & (rel1 == rel2) & (cr1 == cr2) & (sp1 == sp2)
    while dup.any():
        k = int(dup.sum())
        cb2[dup] = rng.choice([0, 1, 2], size=k)
        rel2[dup] = rng.choice([0, 1, 2], size=k)
        cr2[dup] = rng.binomial(1, 0.5, size=k)
        sp2[dup] = rng.binomial(1, 0.5, size=k)
        dup = (cb1 == cb2) & (rel1 == rel2) & (cr1 == cr2) & (sp1 == sp2)

    X = np.zeros((M_TASKS, 3, 6), dtype=float)
    X[:, 0, 0] = cb1
    X[:, 0, 1] = (rel1 == 1).astype(float)
    X[:, 0, 2] = (rel1 == 2).astype(float)
    X[:, 0, 3] = cr1
    X[:, 0, 4] = sp1

    X[:, 1, 0] = cb2
    X[:, 1, 1] = (rel2 == 1).astype(float)
    X[:, 1, 2] = (rel2 == 2).astype(float)
    X[:, 1, 3] = cr2
    X[:, 1, 4] = sp2

    X[:, 2, 5] = 1.0  # Stay with current app

    # Gumbel(0, 1) random utility choice
    V = np.einsum("mjk,k->mj", X, BETA_TRUE)
    U = V + rng.gumbel(size=(M_TASKS, 3))
    chosen_idx = np.argmax(U, axis=1)
    Y = np.zeros((M_TASKS, 3), dtype=float)
    Y[np.arange(M_TASKS), chosen_idx] = 1.0

    resp_id = np.repeat(np.arange(1, N_USERS + 1), N_TASKS)
    task_in_user = np.tile(np.arange(1, N_TASKS + 1), N_USERS)
    task_id = np.arange(1, M_TASKS + 1)

    rows = []
    alt_labels = {1: "Challenger A", 2: "Challenger B", 3: "Current App"}
    for alt_j in range(3):
        if alt_j == 0:
            cb_a, rel_a, cr_a, sp_a, stay_a = cb1, rel1, cr1, sp1, np.zeros(M_TASKS, dtype=int)
            rel_txt = [REL_LABELS[int(v)] for v in rel1]
        elif alt_j == 1:
            cb_a, rel_a, cr_a, sp_a, stay_a = cb2, rel2, cr2, sp2, np.zeros(M_TASKS, dtype=int)
            rel_txt = [REL_LABELS[int(v)] for v in rel2]
        else:
            cb_a = np.zeros(M_TASKS, dtype=int)
            rel_a = np.zeros(M_TASKS, dtype=int)
            cr_a = np.zeros(M_TASKS, dtype=int)
            sp_a = np.zeros(M_TASKS, dtype=int)
            stay_a = np.ones(M_TASKS, dtype=int)
            rel_txt = ["Current App"] * M_TASKS

        rows.append(
            pd.DataFrame(
                {
                    "respondent_id": resp_id,
                    "task_in_user": task_in_user,
                    "task_id": task_id,
                    "alt_id": alt_j + 1,
                    "alt_label": alt_labels[alt_j + 1],
                    "cashback_pct": cb_a.astype(int),
                    "reliability_label": rel_txt,
                    "rel_standard": (rel_a == 1).astype(int) if alt_j < 2 else 0,
                    "rel_very_low": (rel_a == 2).astype(int) if alt_j < 2 else 0,
                    "credit_upi": cr_a.astype(int),
                    "speed_1tap": sp_a.astype(int),
                    "stay_current": stay_a.astype(int),
                    "chosen": Y[:, alt_j].astype(int),
                }
            )
        )

    survey_df = (
        pd.concat(rows, ignore_index=True)
        .sort_values(["task_id", "alt_id"])
        .reset_index(drop=True)
    )
    return survey_df, X, Y, Y.mean(axis=0)


def fit_choice_model(X: np.ndarray, Y: np.ndarray) -> tuple[pd.DataFrame, dict]:
    """Fit conditional logit via Newton-CG with exact analytic gradient and Hessian."""

    def nll_and_grad(b: np.ndarray) -> tuple[float, np.ndarray]:
        v = np.einsum("mjk,k->mj", X, b)
        v_max = v.max(axis=1, keepdims=True)
        ev = np.exp(v - v_max)
        denom = ev.sum(axis=1, keepdims=True)
        p = ev / denom
        nll = -np.sum(Y * (v - v_max - np.log(denom)))
        grad = np.einsum("mj,mjk->k", p - Y, X)
        return float(nll), grad

    def hessian(b: np.ndarray) -> np.ndarray:
        v = np.einsum("mjk,k->mj", X, b)
        v_max = v.max(axis=1, keepdims=True)
        ev = np.exp(v - v_max)
        p = ev / ev.sum(axis=1, keepdims=True)
        x_bar = np.einsum("mj,mjk->mk", p, X)
        return np.einsum("mj,mjk,mjl->kl", p, X, X) - np.einsum("mk,ml->kl", x_bar, x_bar)

    res = minimize(
        nll_and_grad,
        np.zeros(X.shape[2], dtype=float),
        jac=True,
        method="Newton-CG",
        hess=hessian,
        options={"xtol": 1e-12, "maxiter": 100},
    )
    if not res.success:
        raise RuntimeError(f"Choice model optimization failed: {res.message}")

    b_hat = res.x
    H = hessian(b_hat)
    cov_hat = np.linalg.inv(H)
    se_hat = np.sqrt(np.diag(cov_hat))
    ll = -float(res.fun)
    ll_null = -float(M_TASKS * np.log(3.0))
    pseudo_r2 = 1.0 - (ll / ll_null)

    records: list[dict] = []

    # 1. Model feature weights
    for idx, (name, lbl) in enumerate(zip(PARAM_NAMES, PARAM_LABELS)):
        est = float(b_hat[idx])
        se = float(se_hat[idx])
        z_stat = est / se
        p_val = float(2.0 * stats.norm.sf(abs(z_stat)))
        records.append(
            {
                "section": "model_weights",
                "item": name,
                "label": lbl,
                "estimate": est,
                "std_error": se,
                "ci_low": est - Z_95 * se,
                "ci_high": est + Z_95 * se,
                "p_value": p_val,
                "notes": f"z={z_stat:.2f}; true={BETA_TRUE[idx]:.2f}",
            }
        )

    # 2. Relative feature importance (spans across attribute levels, sums to 100%)
    span_items = [
        ("reliability", "Payment reliability (3.0% to 0.2% failures)", float(b_hat[2])),
        ("cashback", "Cashback rate (0% to 2% small payments)", float(2.0 * b_hat[0])),
        ("credit_upi", "Credit on UPI (none to instant)", float(b_hat[3])),
        ("speed_1tap", "Checkout speed (5s to <2s 1-tap)", float(b_hat[4])),
    ]
    total_span = sum(val for _, _, val in span_items)
    imp_map: dict[str, float] = {}
    for key, lbl, span in span_items:
        pct = (span / total_span) * 100.0
        imp_map[key] = pct
        records.append(
            {
                "section": "feature_importance",
                "item": key,
                "label": lbl,
                "estimate": pct,
                "std_error": np.nan,
                "ci_low": np.nan,
                "ci_high": np.nan,
                "p_value": np.nan,
                "notes": f"raw_span={span:.6f}; sum=100.00%",
            }
        )

    # 3. Cashback equivalent values (% cashback avoided) with delta-method 95% CIs
    def _cb_eq(num_vec: np.ndarray, key: str, lbl: str) -> float:
        num = float(num_vec @ b_hat)
        den = float(b_hat[0])
        ratio = num / den
        grad = num_vec / den
        grad[0] -= num / (den ** 2)
        se = float(np.sqrt(grad @ cov_hat @ grad))
        records.append(
            {
                "section": "cashback_equivalent",
                "item": key,
                "label": lbl,
                "estimate": ratio,
                "std_error": se,
                "ci_low": ratio - Z_95 * se,
                "ci_high": ratio + Z_95 * se,
                "p_value": np.nan,
                "notes": "Cashback % equivalent via delta method",
            }
        )
        return ratio

    cb_eq_high_vlow = _cb_eq(
        np.array([0.0, 0.0, 1.0, 0.0, 0.0, 0.0]),
        "failures_3_0_to_0_2",
        "Cutting failures: 3.0% -> 0.2%",
    )
    cb_eq_std_vlow = _cb_eq(
        np.array([0.0, -1.0, 1.0, 0.0, 0.0, 0.0]),
        "failures_1_0_to_0_2",
        "Cutting failures: 1.0% -> 0.2%",
    )
    cb_eq_credit = _cb_eq(
        np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0]),
        "credit_upi",
        "Adding instant Credit on UPI",
    )
    cb_eq_speed = _cb_eq(
        np.array([0.0, 0.0, 0.0, 0.0, 1.0, 0.0]),
        "speed_1tap",
        "Adding instant 1-tap checkout (< 2 sec)",
    )

    # 4. Predicted challenger switch share vs. staying on user's current app
    bundles = [
        ("bundle_a", "Bundle A (Cashback Only)", np.array([2.0, 1.0, 0.0, 0.0, 0.0, 0.0])),
        ("bundle_b", "Bundle B (Reliability + Speed)", np.array([0.0, 0.0, 1.0, 0.0, 1.0, 0.0])),
        ("bundle_c", "Bundle C (Balanced Challenger)", np.array([1.0, 0.0, 1.0, 1.0, 1.0, 0.0])),
    ]
    stay_vec = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
    share_map: dict[str, float] = {}
    for key, lbl, x_b in bundles:
        diff_vec = x_b - stay_vec
        eta = float(diff_vec @ b_hat)
        prob = 1.0 / (1.0 + np.exp(-eta))
        grad_p = prob * (1.0 - prob) * diff_vec
        se_p = float(np.sqrt(grad_p @ cov_hat @ grad_p))
        share_pct = prob * 100.0
        share_map[key] = share_pct
        records.append(
            {
                "section": "bundle_shares",
                "item": key,
                "label": lbl,
                "estimate": share_pct,
                "std_error": se_p * 100.0,
                "ci_low": (prob - Z_95 * se_p) * 100.0,
                "ci_high": (prob + Z_95 * se_p) * 100.0,
                "p_value": np.nan,
                "notes": "Predicted % switching vs. staying with current app (delta-method 95% CI)",
            }
        )

    summary_df = pd.DataFrame(records)
    meta = {
        "log_lik": ll,
        "log_lik_null": ll_null,
        "pseudo_r2": pseudo_r2,
        "imp": imp_map,
        "cb_eq_high_vlow": cb_eq_high_vlow,
        "cb_eq_std_vlow": cb_eq_std_vlow,
        "cb_eq_credit": cb_eq_credit,
        "cb_eq_speed": cb_eq_speed,
        "shares": share_map,
        "b_hat": b_hat,
        "se_hat": se_hat,
        "nit": int(res.nit),
    }
    return summary_df, meta


def plot_feature_preferences(meta: dict, out_path: Path) -> None:
    """Render two-panel plain-language editorial PNG (300 DPI, 12.0 x 7.2 in)."""
    fig = plt.figure(figsize=FIG_SIZE, dpi=300)
    fig.patch.set_facecolor(COLOR_PAPER)

    ax_imp = fig.add_axes([0.165, 0.270, 0.285, 0.435])
    ax_bun = fig.add_axes([0.560, 0.270, 0.375, 0.435])
    _style_axis_minimal(ax_imp)
    _style_axis_minimal(ax_bun)

    imp_rel = meta["imp"]["reliability"]
    imp_cb = meta["imp"]["cashback"]
    imp_cr = meta["imp"]["credit_upi"]
    imp_sp = meta["imp"]["speed_1tap"]

    share_a = meta["shares"]["bundle_a"]
    share_b = meta["shares"]["bundle_b"]
    share_c = meta["shares"]["bundle_c"]
    ratio_ca = share_c / share_a

    # --- Header (Claim + Cause subtitle) ---
    fig.text(
        0.060,
        0.940,
        f"Reliability leads app choice ({imp_rel:.0f}%); a balanced offer beats cashback {ratio_ca:.1f}x",
        ha="left",
        va="top",
        fontsize=15.2,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.060,
        0.876,
        "Simulated choice survey of 1,200 Indian UPI users (9,600 tasks choosing challenger apps vs. current app)",
        ha="left",
        va="top",
        fontsize=10.4,
        color=COLOR_INK_SECONDARY,
    )

    # --- Left Panel: Relative feature importance (%) ---
    fig.text(
        0.165,
        0.778,
        "What matters most when switching apps (%)",
        ha="left",
        va="top",
        fontsize=10.4,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.165,
        0.744,
        "Relative importance across 4 app features (sums to 100%)",
        ha="left",
        va="top",
        fontsize=8.1,
        color=COLOR_INK_SECONDARY,
    )

    feat_labels = [
        "Payment reliability\n(3.0% to 0.2% failures)",
        "Cashback rate\n(0% to 2% small pay)",
        "Credit on UPI\n(none to instant)",
        "Checkout speed\n(5s to <2s 1-tap)",
    ]
    feat_vals = [imp_rel, imp_cb, imp_cr, imp_sp]
    feat_cols = [COLOR_NAVY_ACCENT, COLOR_CRIMSON_ACCENT, COLOR_WARM_GRAY, COLOR_WARM_GRAY]
    txt_cols = [COLOR_NAVY_ACCENT, COLOR_CRIMSON_ACCENT, COLOR_INK_SECONDARY, COLOR_INK_SECONDARY]
    txt_weights = [BOLD_WEIGHT, BOLD_WEIGHT, "normal", "normal"]

    y_pos = np.array([3, 2, 1, 0], dtype=float)
    ax_imp.barh(y_pos, feat_vals, height=0.52, color=feat_cols, edgecolor="none", zorder=3)
    for y, val, tcol, tw in zip(y_pos, feat_vals, txt_cols, txt_weights):
        ax_imp.text(
            val + 1.0,
            y,
            f"{val:.1f}%",
            ha="left",
            va="center",
            fontsize=8.8,
            fontweight=tw,
            color=tcol,
        )

    ax_imp.set_xlim(0.0, 48.0)
    ax_imp.set_ylim(-0.55, 3.55)
    ax_imp.set_yticks(y_pos)
    ax_imp.set_yticklabels(feat_labels, fontsize=8.3, color=COLOR_INK_SECONDARY, linespacing=1.18)
    ax_imp.set_xticks([0, 10, 20, 30, 40])
    ax_imp.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_imp.set_xlabel("Decision weight (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    # --- Right Panel: Predicted share choosing a challenger offer (%) ---
    fig.text(
        0.560,
        0.778,
        "Predicted share choosing a challenger offer (%)",
        ha="left",
        va="top",
        fontsize=10.4,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.560,
        0.744,
        "Share switching vs. staying on user's current app",
        ha="left",
        va="top",
        fontsize=8.1,
        color=COLOR_INK_SECONDARY,
    )

    xs = np.array([0.0, 1.0, 2.0])
    bun_vals = [share_a, share_b, share_c]
    bun_cols = [COLOR_WARM_GRAY, COLOR_CRIMSON_ACCENT, COLOR_NAVY_ACCENT]
    bun_tcols = [COLOR_INK_SECONDARY, COLOR_CRIMSON_ACCENT, COLOR_NAVY_ACCENT]
    bun_weights = ["normal", BOLD_WEIGHT, BOLD_WEIGHT]
    bun_labels = [
        "Bundle A\nCashback Only\n(2% cashback)",
        "Bundle B\nReliability + Speed\n(0% cashback)",
        "Bundle C\nBalanced Offer\n(1% + Credit + 0.2%)",
    ]

    ax_bun.plot([-0.55, 2.55], [50.0, 50.0], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)
    ax_bun.text(-0.48, 52.0, "50% mark", ha="left", va="bottom", fontsize=7.9, color=COLOR_INK_SECONDARY)

    ax_bun.bar(xs, bun_vals, width=0.48, color=bun_cols, edgecolor="none", zorder=3)
    for x, val, tcol, tw in zip(xs, bun_vals, bun_tcols, bun_weights):
        ax_bun.text(
            x,
            val + 2.2,
            f"{val:.1f}%",
            ha="center",
            va="bottom",
            fontsize=9.2,
            fontweight=tw,
            color=tcol,
        )

    ax_bun.set_xlim(-0.55, 2.55)
    ax_bun.set_ylim(0.0, 88.0)
    ax_bun.set_xticks(xs)
    ax_bun.set_xticklabels(bun_labels, fontsize=8.0, color=COLOR_INK_SECONDARY, linespacing=1.22)
    ax_bun.set_yticks([0, 25, 50, 75])
    ax_bun.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_bun.set_ylabel("Switch share (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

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
        f"Simulated survey: N = {N_USERS:,} Indian UPI users × {N_TASKS} choice tasks ({M_TASKS:,} tasks; 2 challenger apps vs. current app; all weights p < 0.001)\n"
        f"Cashback avoided: cutting failures 1.0% to 0.2% equals {meta['cb_eq_std_vlow']:.2f}% cashback; "
        f"Credit on UPI equals {meta['cb_eq_credit']:.2f}%; 1-tap speed equals {meta['cb_eq_speed']:.2f}%"
    )
    fig.text(
        0.060,
        0.136,
        metadata,
        ha="left",
        va="top",
        fontsize=8.35,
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
        f"Cutting payment failures and adding Credit on UPI wins {ratio_ca:.1f}x more switchers than pure 2% cashback at half the subsidy.",
        ha="left",
        va="top",
        fontsize=8.6,
        color=COLOR_INK_PRIMARY,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)


def main() -> None:
    survey_df, X, Y, shares_obs = simulate_survey()
    summary_df, meta = fit_choice_model(X, Y)

    OUT_SURVEY_GZ.parent.mkdir(parents=True, exist_ok=True)
    survey_df.to_csv(OUT_SURVEY_GZ, index=False, compression="gzip")
    summary_df.to_csv(OUT_SUMMARY_CSV, index=False)
    plot_feature_preferences(meta, OUT_FIG)

    print("=" * 92)
    print("DAY 7: SIMULATED UPI FEATURE PREFERENCE STUDY (SEED = 202612)")
    print("=" * 92)
    print(f"Font selected      : {SELECTED_FONT} (bold weight: {BOLD_WEIGHT})")
    print(f"Survey size        : {N_USERS:,} users x {N_TASKS} tasks = {M_TASKS:,} tasks ({len(survey_df):,} rows)")
    print(
        f"Observed choice %  : Challenger A={shares_obs[0]*100:.2f}%, "
        f"Challenger B={shares_obs[1]*100:.2f}%, Current App={shares_obs[2]*100:.2f}%"
    )
    print(
        f"Fit (MLE Newton-CG): iterations={meta['nit']} | log_lik={meta['log_lik']:.2f} | "
        f"null_ll={meta['log_lik_null']:.2f} | pseudo_R2={meta['pseudo_r2']:.4f}"
    )

    print("\n--- Feature Weights ---")
    mw = summary_df[summary_df["section"] == "model_weights"]
    print(mw[["item", "estimate", "std_error", "ci_low", "ci_high", "p_value"]].to_string(index=False, float_format=lambda x: f"{x:.5f}"))

    print("\n--- Relative Feature Importance (%) ---")
    fi = summary_df[summary_df["section"] == "feature_importance"]
    for _, r in fi.iterrows():
        print(f"  {r['label']:46s}: {r['estimate']:6.2f}%")
    print(f"  {'SUM':46s}: {fi['estimate'].sum():6.2f}%")

    print("\n--- Cashback Equivalent Value (% cashback avoided) ---")
    ce = summary_df[summary_df["section"] == "cashback_equivalent"]
    for _, r in ce.iterrows():
        print(f"  {r['label']:40s}: {r['estimate']:.2f}%  [95% CI: {r['ci_low']:.2f}%, {r['ci_high']:.2f}%]")

    print("\n--- Predicted Challenger Switch Share vs. Current App ---")
    bs = summary_df[summary_df["section"] == "bundle_shares"]
    for _, r in bs.iterrows():
        print(f"  {r['label']:34s}: {r['estimate']:.2f}%  [95% CI: {r['ci_low']:.2f}%, {r['ci_high']:.2f}%]")

    print("\n--- Outputs Written ---")
    for path in (OUT_SURVEY_GZ, OUT_SUMMARY_CSV, OUT_FIG):
        size_kb = path.stat().st_size / 1024
        print(f"  {path.relative_to(REPO_ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
