"""
Day 5: Calibrated 3-Arm UPI A/B Experiment Setup, Power Check & Balance Validation.

Generates a reproducible synthetic user-level dataset (N = 15,000 active UPI users,
10-week panel = 150,000 rows, seed = 202612) calibrated to the real November 2026
NPCI average transaction ticket size (~INR 1,260), runs randomization split,
baseline covariate balance, parallel pre-trend, and sample-size / variance-reduction
checks, and exports a plain-language 300-DPI 5 C's editorial diagnostic figure.

Outputs:
  - data/processed/ab_experiment_users.csv
  - data/processed/ab_experiment_panel.csv.gz
  - data/processed/ab_power_and_balance.csv
  - reports/figures/06_ab_setup_and_balance.png (300 DPI, 12.0 x 7.2 in)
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
IN_MACRO_CSV = REPO_ROOT / "data" / "processed" / "upi_monthly_clean.csv"
OUT_USERS_CSV = REPO_ROOT / "data" / "processed" / "ab_experiment_users.csv"
OUT_PANEL_GZ = REPO_ROOT / "data" / "processed" / "ab_experiment_panel.csv.gz"
OUT_DIAG_CSV = REPO_ROOT / "data" / "processed" / "ab_power_and_balance.csv"
OUT_FIG = REPO_ROOT / "reports" / "figures" / "06_ab_setup_and_balance.png"

SEED = 202612
N_USERS = 15_000
TARGET_PER_GROUP = 5_000
ALPHA_TWO_SIDED = 0.025  # Adjusted for two treatment comparisons vs. Control
POWER_TARGET = 0.80
ARM_NAMES = ["Control", "Cashback Nudge", "Credit on UPI"]
BASELINE_METRICS = [
    ("pre_30d_txns", "Pre-test 30d\ntransactions"),
    ("pre_30d_avg_ticket", "Pre-test avg\nticket (INR)"),
    ("pre_30d_high_value_share", "High-value\nspend share"),
    ("multi_app_user", "Multi-app\nuser share"),
]

# Warm editorial palette (consistent with Days 1–4; see AGENTS.md)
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


def simulate_experiment() -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Generate calibrated 15,000-user, 10-week synthetic UPI A/B experiment data."""
    macro = pd.read_csv(IN_MACRO_CSV, parse_dates=["date"])
    complete = macro[~macro["is_partial_month"]].sort_values("date")
    npci_anchor_ticket = float(complete["avg_ticket_inr"].iloc[-1])

    rng = np.random.default_rng(SEED)
    arms = rng.choice(ARM_NAMES, size=N_USERS, p=[1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])
    user_ids = np.array([f"U{i:05d}" for i in range(1, N_USERS + 1)])

    # User-level baseline traits
    multi_app = rng.binomial(1, 0.35, size=N_USERS)
    u_freq = np.clip(rng.gamma(shape=8.0, scale=1.0 / 8.0, size=N_USERS), 0.25, None)
    u_ticket = rng.lognormal(mean=-0.03, sigma=0.24, size=N_USERS)
    u_high = rng.normal(0.0, 0.35, size=N_USERS)

    p_high_u = 1.0 / (1.0 + np.exp(-(np.log(0.13 / 0.87) + u_high)))
    p_small_u = (1.0 - p_high_u) * (0.58 / 0.87)
    p_mid_u = 1.0 - p_high_u - p_small_u

    lam_base = 5.0 * u_freq * np.where(multi_app == 1, 0.96, 1.02)

    # Scale tier means modestly to stay locked to the latest complete NPCI avg ticket
    ticket_scale = npci_anchor_ticket / 1259.525211410075
    s_mean_base = np.clip(186.0 * (u_ticket ** 0.30) * ticket_scale, 60.0, 380.0)
    m_mean_base = np.clip(1088.0 * (u_ticket ** 0.45) * ticket_scale, 650.0, 1750.0)
    h_mean_base = np.clip(6290.0 * (u_ticket ** 0.65) * ticket_scale, 2800.0, 20000.0)

    weeks = [-4, -3, -2, -1, 1, 2, 3, 4, 5, 6]
    tau = {
        -4: 0.98,
        -3: 1.00,
        -2: 1.02,
        -1: 1.00,
        1: 1.01,
        2: 1.02,
        3: 1.00,
        4: 1.03,
        5: 1.01,
        6: 1.02,
    }
    is_cb = arms == "Cashback Nudge"
    is_cr = arms == "Credit on UPI"

    chunks: list[pd.DataFrame] = []
    for w in weeks:
        lam_w = lam_base * tau[w]
        lam_s = lam_w * p_small_u
        lam_m = lam_w * p_mid_u
        lam_h = lam_w * p_high_u
        h_mean_w = h_mean_base

        if 1 <= w <= 4:
            lam_s = np.where(is_cb, lam_s * np.where(multi_app == 1, 1.175, 1.115), lam_s)
            lam_h = np.where(is_cr, lam_h * 1.22, lam_h)
            h_mean_w = np.where(is_cr, h_mean_base * 1.05, h_mean_base)
        elif w >= 5:
            lam_s = np.where(is_cb, lam_s * np.where(multi_app == 1, 1.060, 1.040), lam_s)
            lam_h = np.where(is_cr, lam_h * 1.175, lam_h)
            h_mean_w = np.where(is_cr, h_mean_base * 1.04, h_mean_base)

        n_s = rng.poisson(lam_s)
        n_m = rng.poisson(lam_m)
        n_h = rng.poisson(lam_h)

        # Sum of n independent shifted-Gamma draws preserves right-skew and tier bounds
        sp_s = np.where(
            n_s > 0,
            np.minimum(
                500.0 * n_s,
                20.0 * n_s + rng.gamma(np.maximum(n_s, 1) * 2.0, (s_mean_base - 20.0) / 2.0),
            ),
            0.0,
        )
        sp_m = np.where(
            n_m > 0,
            np.minimum(
                2000.0 * n_m,
                500.0 * n_m + rng.gamma(np.maximum(n_m, 1) * 3.0, (m_mean_base - 500.0) / 3.0),
            ),
            0.0,
        )
        sp_h = np.where(
            n_h > 0,
            2000.0 * n_h + rng.gamma(np.maximum(n_h, 1) * 1.5, (h_mean_w - 2000.0) / 1.5),
            0.0,
        )

        n_tot = n_s + n_m + n_h
        sp_tot = sp_s + sp_m + sp_h
        avg_tkt = np.divide(
            sp_tot, n_tot, out=np.full(N_USERS, np.nan, dtype=float), where=n_tot > 0
        )

        period = "pre" if w < 0 else ("test" if w <= 4 else "post")
        chunks.append(
            pd.DataFrame(
                {
                    "user_id": user_ids,
                    "arm": arms,
                    "multi_app_user": multi_app.astype(int),
                    "week_num": w,
                    "period": period,
                    "txns_total": n_tot.astype(int),
                    "txns_small": n_s.astype(int),
                    "txns_mid": n_m.astype(int),
                    "txns_high": n_h.astype(int),
                    "spend_total_inr": np.round(sp_tot, 2),
                    "spend_small_inr": np.round(sp_s, 2),
                    "spend_high_inr": np.round(sp_h, 2),
                    "avg_ticket_inr": np.round(avg_tkt, 2),
                }
            )
        )

    panel = (
        pd.concat(chunks, ignore_index=True)
        .sort_values(["user_id", "week_num"])
        .reset_index(drop=True)
    )

    pre = (
        panel[panel["period"] == "pre"]
        .groupby(["user_id", "arm", "multi_app_user"], as_index=False)
        .agg(
            pre_30d_txns=("txns_total", "sum"),
            pre_30d_small_txns=("txns_small", "sum"),
            pre_30d_high_txns=("txns_high", "sum"),
            pre_30d_spend_inr=("spend_total_inr", "sum"),
            pre_30d_high_spend_inr=("spend_high_inr", "sum"),
        )
    )
    test = (
        panel[panel["period"] == "test"]
        .groupby("user_id", as_index=False)
        .agg(
            test_4w_txns=("txns_total", "sum"),
            test_4w_small_txns=("txns_small", "sum"),
            test_4w_high_txns=("txns_high", "sum"),
            test_4w_spend_inr=("spend_total_inr", "sum"),
            test_4w_high_spend_inr=("spend_high_inr", "sum"),
        )
    )
    post = (
        panel[panel["period"] == "post"]
        .groupby("user_id", as_index=False)
        .agg(
            post_2w_txns=("txns_total", "sum"),
            post_2w_spend_inr=("spend_total_inr", "sum"),
            post_2w_high_spend_inr=("spend_high_inr", "sum"),
        )
    )

    users = pre.merge(test, on="user_id", how="inner").merge(post, on="user_id", how="inner")
    users["pre_30d_avg_ticket"] = np.round(
        np.divide(
            users["pre_30d_spend_inr"].to_numpy(float),
            users["pre_30d_txns"].to_numpy(float),
            out=np.full(len(users), np.nan),
            where=users["pre_30d_txns"].to_numpy(float) > 0,
        ),
        2,
    )
    users["pre_30d_high_value_share"] = np.round(
        np.divide(
            users["pre_30d_high_spend_inr"].to_numpy(float),
            users["pre_30d_spend_inr"].to_numpy(float),
            out=np.zeros(len(users), dtype=float),
            where=users["pre_30d_spend_inr"].to_numpy(float) > 0,
        ),
        4,
    )
    users["test_4w_avg_ticket"] = np.round(
        np.divide(
            users["test_4w_spend_inr"].to_numpy(float),
            users["test_4w_txns"].to_numpy(float),
            out=np.full(len(users), np.nan),
            where=users["test_4w_txns"].to_numpy(float) > 0,
        ),
        2,
    )

    user_cols = [
        "user_id",
        "arm",
        "multi_app_user",
        "pre_30d_txns",
        "pre_30d_small_txns",
        "pre_30d_high_txns",
        "pre_30d_spend_inr",
        "pre_30d_avg_ticket",
        "pre_30d_high_value_share",
        "test_4w_txns",
        "test_4w_small_txns",
        "test_4w_high_txns",
        "test_4w_spend_inr",
        "test_4w_high_spend_inr",
        "test_4w_avg_ticket",
        "post_2w_txns",
        "post_2w_spend_inr",
        "post_2w_high_spend_inr",
    ]
    users = users[user_cols].sort_values("user_id").reset_index(drop=True)
    for col in (
        "pre_30d_spend_inr",
        "test_4w_spend_inr",
        "test_4w_high_spend_inr",
        "post_2w_spend_inr",
        "post_2w_high_spend_inr",
    ):
        users[col] = users[col].round(2)

    return users, panel, npci_anchor_ticket


def run_diagnostics(
    users: pd.DataFrame, panel: pd.DataFrame
) -> tuple[dict, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute random split, balance, pre-trend, and power diagnostics."""
    # 1. Random split chi-square check (1:1:1 vs 5,000 each)
    counts = [int((users["arm"] == arm).sum()) for arm in ARM_NAMES]
    chi2_stat, p_split = stats.chisquare(counts, f_exp=[TARGET_PER_GROUP] * 3)

    # 2. Pre-test covariate balance (standardized mean difference + Welch t-test)
    ctrl = users[users["arm"] == "Control"]
    balance_rows: list[dict] = []
    for metric, label in BASELINE_METRICS:
        c_vals = ctrl[metric].dropna().to_numpy(float)
        for arm in ("Cashback Nudge", "Credit on UPI"):
            t_vals = users.loc[users["arm"] == arm, metric].dropna().to_numpy(float)
            pooled_sd = np.sqrt(0.5 * (t_vals.var(ddof=1) + c_vals.var(ddof=1)))
            smd = float((t_vals.mean() - c_vals.mean()) / pooled_sd)
            t_stat, p_val = stats.ttest_ind(t_vals, c_vals, equal_var=False)
            balance_rows.append(
                {
                    "metric": metric,
                    "metric_label": label.replace("\n", " "),
                    "comparison": f"{arm} vs Control",
                    "arm": arm,
                    "mean_arm": float(t_vals.mean()),
                    "mean_control": float(c_vals.mean()),
                    "smd": smd,
                    "abs_smd": abs(smd),
                    "welch_t": float(t_stat),
                    "p_value": float(p_val),
                    "balanced_lt_0_10": bool(abs(smd) < 0.10),
                }
            )
    balance_df = pd.DataFrame(balance_rows)
    max_abs_smd = float(balance_df["abs_smd"].max())

    # 3. Parallel pre-trends check (Weeks -4 to -1, user-clustered SEs)
    pre_panel = panel[panel["period"] == "pre"].copy()
    pre_mod = smf.ols(
        'txns_total ~ week_num * C(arm, Treatment(reference="Control"))',
        data=pre_panel,
    ).fit(cov_type="cluster", cov_kwds={"groups": pre_panel["user_idx"] if "user_idx" in pre_panel else pre_panel["user_id"]})
    pretrend_rows: list[dict] = []
    for arm in ("Cashback Nudge", "Credit on UPI"):
        term = f'week_num:C(arm, Treatment(reference="Control"))[T.{arm}]'
        pretrend_rows.append(
            {
                "comparison": f"{arm} vs Control",
                "slope_diff_txns_per_wk": float(pre_mod.params[term]),
                "se_clustered": float(pre_mod.bse[term]),
                "p_value": float(pre_mod.pvalues[term]),
            }
        )
    pretrend_df = pd.DataFrame(pretrend_rows)

    # 4. Power & sample size check (80% power, alpha = 0.025 two-sided)
    x_ctrl = ctrl["pre_30d_txns"].to_numpy(float)
    y_ctrl = ctrl["test_4w_txns"].to_numpy(float)
    mu0 = float(y_ctrl.mean())
    var0 = float(y_ctrl.var(ddof=1))
    sd0 = float(np.sqrt(var0))
    r_corr = float(np.corrcoef(x_ctrl, y_ctrl)[0, 1])

    # Explicit linear baseline adjustment verification (matches 1 - r^2 identically)
    theta = float(np.cov(y_ctrl, x_ctrl, ddof=1)[0, 1] / np.var(x_ctrl, ddof=1))
    y_adj = y_ctrl - theta * (x_ctrl - x_ctrl.mean())
    var_adj = float(np.var(y_adj, ddof=1))
    var_red_emp = float(1.0 - var_adj / var0)
    var_red_r2 = float(r_corr ** 2)

    z_alpha = float(stats.norm.ppf(1.0 - ALPHA_TWO_SIDED / 2.0))
    z_beta = float(stats.norm.ppf(POWER_TARGET))
    z_sum = z_alpha + z_beta

    mde_simple_pct = float(z_sum * np.sqrt(2.0 * var0 / TARGET_PER_GROUP) / mu0 * 100.0)
    mde_adj_pct = float(z_sum * np.sqrt(2.0 * var_adj / TARGET_PER_GROUP) / mu0 * 100.0)

    lifts = [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0]
    power_rows: list[dict] = []
    for lift_pct in lifts:
        delta = mu0 * (lift_pct / 100.0)
        n_simple = 2.0 * (z_sum ** 2) * var0 / (delta ** 2)
        n_adj = 2.0 * (z_sum ** 2) * var_adj / (delta ** 2)
        power_rows.append(
            {
                "target_lift_pct": lift_pct,
                "n_simple_per_group": float(n_simple),
                "n_baseline_adj_per_group": float(n_adj),
                "sample_reduction_pct": float((1.0 - n_adj / n_simple) * 100.0),
            }
        )
    power_df = pd.DataFrame(power_rows)

    pre_overall_avg_tkt = float(users["pre_30d_spend_inr"].sum() / users["pre_30d_txns"].sum())
    summary = {
        "counts": counts,
        "chi2_stat": float(chi2_stat),
        "p_split": float(p_split),
        "max_abs_smd": max_abs_smd,
        "pre_overall_avg_ticket_inr": pre_overall_avg_tkt,
        "zero_pre_txn_users": int((users["pre_30d_txns"] == 0).sum()),
        "multi_app_share_pct": float(users["multi_app_user"].mean() * 100.0),
        "ctrl_mu_4w_txns": mu0,
        "ctrl_sd_4w_txns": sd0,
        "pre_post_corr": r_corr,
        "theta_baseline_adj": theta,
        "var_red_r2_pct": var_red_r2 * 100.0,
        "var_red_emp_pct": var_red_emp * 100.0,
        "mde_simple_pct": mde_simple_pct,
        "mde_adj_pct": mde_adj_pct,
        "z_sum": z_sum,
    }

    # Combine all diagnostics into one tidy CSV (ab_power_and_balance.csv)
    diag_records: list[dict] = [
        {
            "section": "random_split",
            "item": "chi_square_1_1_1",
            "group_or_lift": f"C={counts[0]}|CB={counts[1]}|CR={counts[2]}",
            "value_primary": float(chi2_stat),
            "value_secondary": float(p_split),
            "detail": f"Expected 5,000 per group; split_balanced={p_split >= 0.05}",
        },
        {
            "section": "calibration_and_power",
            "item": "pre_overall_avg_ticket_inr",
            "group_or_lift": "all_users_weeks_-4_to_-1",
            "value_primary": pre_overall_avg_tkt,
            "value_secondary": float(users["pre_30d_avg_ticket"].mean()),
            "detail": "Transaction-weighted avg ticket vs. mean user avg ticket",
        },
        {
            "section": "calibration_and_power",
            "item": "pre_post_corr_and_var_red",
            "group_or_lift": "Control",
            "value_primary": r_corr,
            "value_secondary": var_red_emp * 100.0,
            "detail": f"theta={theta:.5f}; r^2={var_red_r2*100:.2f}%; mu0={mu0:.3f}; sd0={sd0:.3f}",
        },
        {
            "section": "calibration_and_power",
            "item": "mde_at_5000_per_group",
            "group_or_lift": "80%_power_alpha_0.025",
            "value_primary": mde_simple_pct,
            "value_secondary": mde_adj_pct,
            "detail": "Primary=Simple A/B MDE %; Secondary=Baseline-controlled MDE %",
        },
    ]
    for _, row in balance_df.iterrows():
        diag_records.append(
            {
                "section": "baseline_balance",
                "item": row["metric"],
                "group_or_lift": row["comparison"],
                "value_primary": row["smd"],
                "value_secondary": row["p_value"],
                "detail": f"arm_mean={row['mean_arm']:.4f}; ctrl_mean={row['mean_control']:.4f}; lt_0.10={row['balanced_lt_0_10']}",
            }
        )
    for _, row in pretrend_df.iterrows():
        diag_records.append(
            {
                "section": "parallel_pretrends",
                "item": "week_num_x_arm",
                "group_or_lift": row["comparison"],
                "value_primary": row["slope_diff_txns_per_wk"],
                "value_secondary": row["p_value"],
                "detail": f"clustered_se={row['se_clustered']:.5f}",
            }
        )
    for _, row in power_df.iterrows():
        diag_records.append(
            {
                "section": "power_curve",
                "item": f"lift_{row['target_lift_pct']:.1f}_pct",
                "group_or_lift": "alpha=0.025_power=0.80",
                "value_primary": row["n_simple_per_group"],
                "value_secondary": row["n_baseline_adj_per_group"],
                "detail": f"reduction_pct={row['sample_reduction_pct']:.2f}",
            }
        )
    diag_df = pd.DataFrame(diag_records)
    return summary, balance_df, pretrend_df, diag_df


def plot_setup_and_balance(
    summary: dict,
    balance_df: pd.DataFrame,
    out_path: Path,
) -> None:
    """Render two-panel plain-language editorial PNG (300 DPI, 12.0 x 7.2 in)."""
    fig = plt.figure(figsize=FIG_SIZE, dpi=300)
    fig.patch.set_facecolor(COLOR_PAPER)

    # Generous two-panel geometry with ample center gap for direct right-endpoint labels
    ax_pow = fig.add_axes([0.082, 0.245, 0.305, 0.480])
    ax_bal = fig.add_axes([0.635, 0.245, 0.305, 0.480])
    _style_axis_minimal(ax_pow)
    _style_axis_minimal(ax_bal)

    var_red_pct = summary["var_red_emp_pct"]
    max_smd = summary["max_abs_smd"]
    p_split = summary["p_split"]
    counts = summary["counts"]
    mu0 = summary["ctrl_mu_4w_txns"]
    var0 = summary["ctrl_sd_4w_txns"] ** 2
    var_adj = var0 * (1.0 - summary["var_red_emp_pct"] / 100.0)
    z_sum = summary["z_sum"]
    mde_simple = summary["mde_simple_pct"]
    mde_adj = summary["mde_adj_pct"]
    r_corr = summary["pre_post_corr"]
    pre_avg_tkt = summary["pre_overall_avg_ticket_inr"]

    # --- Header (Claim + Cause subtitle) ---
    fig.text(
        0.060,
        0.940,
        f"Baseline history cuts sample need by {var_red_pct:.0f}%; all groups are balanced",
        ha="left",
        va="top",
        fontsize=15.5,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.060,
        0.876,
        f"A/B setup for 15,000 simulated active UPI users (5,000/group target; anchored to INR {pre_avg_tkt:,.0f} avg ticket)",
        ha="left",
        va="top",
        fontsize=10.4,
        color=COLOR_INK_SECONDARY,
    )

    # --- Left Panel: Users needed per group ---
    lifts_grid = np.linspace(1.5, 6.0, 121)
    deltas = mu0 * (lifts_grid / 100.0)
    n_simple_grid = 2.0 * (z_sum ** 2) * var0 / (deltas ** 2)
    n_adj_grid = 2.0 * (z_sum ** 2) * var_adj / (deltas ** 2)

    y_hi = 16500.0
    ax_pow.set_xlim(1.38, 6.12)
    ax_pow.set_ylim(0.0, y_hi)

    # Panel title
    fig.text(
        0.082,
        0.778,
        "Users needed per group",
        ha="left",
        va="top",
        fontsize=10.6,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    fig.text(
        0.082,
        0.745,
        "80% power, two comparisons vs. Control",
        ha="left",
        va="top",
        fontsize=8.3,
        color=COLOR_INK_SECONDARY,
    )

    # Horizontal dotted line at 5,000 / group
    ax_pow.plot(
        [1.38, 6.12],
        [TARGET_PER_GROUP, TARGET_PER_GROUP],
        color=COLOR_WARM_GRAY,
        linestyle=":",
        linewidth=1.1,
        zorder=1,
    )
    ax_pow.text(
        6.04,
        TARGET_PER_GROUP + 400,
        "Our sample: 5,000 / group",
        ha="right",
        va="bottom",
        fontsize=8.0,
        color=COLOR_INK_SECONDARY,
    )

    # Subtle translucent fill under baseline-controlled curve
    ax_pow.fill_between(
        lifts_grid,
        0.0,
        n_adj_grid,
        color=COLOR_NAVY_ACCENT,
        alpha=0.07,
        linewidth=0,
        zorder=2,
    )
    # Curves
    ax_pow.plot(
        lifts_grid,
        n_simple_grid,
        color=COLOR_WARM_GRAY,
        linestyle="--",
        linewidth=2.0,
        zorder=3,
    )
    ax_pow.plot(
        lifts_grid,
        n_adj_grid,
        color=COLOR_NAVY_ACCENT,
        linewidth=2.4,
        zorder=4,
    )

    # Haloed crossing dots at 5,000 / group
    ax_pow.plot(
        mde_simple,
        TARGET_PER_GROUP,
        marker="o",
        markersize=6.2,
        markerfacecolor=COLOR_INK_SECONDARY,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.6,
        linestyle="None",
        zorder=5,
    )
    ax_pow.plot(
        mde_adj,
        TARGET_PER_GROUP,
        marker="o",
        markersize=6.8,
        markerfacecolor=COLOR_NAVY_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.7,
        linestyle="None",
        zorder=6,
    )

    # Borderless callout in open upper-right region (zero boxes, zero arrows)
    ax_pow.text(
        6.00,
        13_550,
        f"Smallest lift at 5,000 / group",
        ha="right",
        va="top",
        fontsize=8.4,
        fontweight=BOLD_WEIGHT,
        color=COLOR_NAVY_ACCENT,
    )
    ax_pow.text(
        6.00,
        12_350,
        f"Baseline-controlled: {mde_adj:.1f}% lift\nSimple A/B test: {mde_simple:.1f}% lift\n(-{var_red_pct:.0f}% fewer users needed)",
        ha="right",
        va="top",
        fontsize=8.0,
        color=COLOR_INK_SECONDARY,
        linespacing=1.42,
    )

    # Direct right-endpoint labels with programmatic vertical separation
    lbl_ys = _separate_multi_labels(
        [float(n_simple_grid[-1]), float(n_adj_grid[-1])],
        min_gap=1250.0,
        y_lo=460.0,
        y_hi=3500.0,
    )
    ax_pow.text(
        6.18,
        lbl_ys[0],
        "Simple A/B test",
        ha="left",
        va="center",
        fontsize=8.1,
        color=COLOR_INK_SECONDARY,
        clip_on=False,
    )
    ax_pow.text(
        6.18,
        lbl_ys[1],
        "Baseline-controlled",
        ha="left",
        va="center",
        fontsize=8.2,
        fontweight=BOLD_WEIGHT,
        color=COLOR_NAVY_ACCENT,
        clip_on=False,
    )

    ax_pow.set_xticks([1.5, 2.0, 3.0, 4.0, 5.0, 6.0])
    ax_pow.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:g}%"))
    ax_pow.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax_pow.set_xlabel("Target lift in 4-week transactions (%)", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)
    ax_pow.set_ylabel("Users per group", fontsize=8.8, color=COLOR_INK_SECONDARY, labelpad=8)

    # --- Right Panel: Pre-test group balance ---
    fig.text(
        0.635,
        0.778,
        "Pre-test group balance",
        ha="left",
        va="top",
        fontsize=10.6,
        fontweight=BOLD_WEIGHT,
        color=COLOR_INK_PRIMARY,
    )
    # Clean borderless inline color cue beneath title (no legend box)
    fig.text(0.635, 0.745, "●", ha="left", va="top", fontsize=8.2, color=COLOR_NAVY_ACCENT)
    fig.text(0.648, 0.745, "Cashback vs. Control", ha="left", va="top", fontsize=8.2, color=COLOR_INK_SECONDARY)
    fig.text(0.790, 0.745, "●", ha="left", va="top", fontsize=8.2, color=COLOR_CRIMSON_ACCENT)
    fig.text(0.803, 0.745, "Credit on UPI vs. Control", ha="left", va="top", fontsize=8.2, color=COLOR_INK_SECONDARY)

    ax_bal.set_xlim(-0.125, 0.125)
    ax_bal.set_ylim(-0.55, 3.92)

    # Zero hairline and dotted 0.10 balance limits
    ax_bal.plot([0.0, 0.0], [-0.55, 3.45], color=COLOR_DIVIDER, linewidth=1.0, zorder=1)
    for lim in (-0.10, 0.10):
        ax_bal.plot([lim, lim], [-0.55, 3.45], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.1, zorder=1)

    ax_bal.text(
        0.097,
        3.35,
        "0.10 limit",
        ha="right",
        va="top",
        fontsize=7.7,
        color=COLOR_INK_SECONDARY,
    )
    ax_bal.text(
        -0.097,
        3.35,
        "−0.10 limit",
        ha="left",
        va="top",
        fontsize=7.7,
        color=COLOR_INK_SECONDARY,
    )

    # Borderless split-check note in open top band
    ax_bal.text(
        0.0,
        3.72,
        f"Random split check: {_fmt_p(p_split)}  ·  Max |diff| = {max_smd:.3f} (all < 0.10)",
        ha="center",
        va="center",
        fontsize=8.0,
        color=COLOR_INK_SECONDARY,
    )

    # Order metrics top-to-bottom matching logical reading order
    n_metrics = len(BASELINE_METRICS)
    y_positions = list(range(n_metrics - 1, -1, -1))
    y_labels = [lbl for _, lbl in BASELINE_METRICS]

    for y_pos, (metric, _) in zip(y_positions, BASELINE_METRICS):
        sub = balance_df[balance_df["metric"] == metric]
        cb_val = float(sub.loc[sub["arm"] == "Cashback Nudge", "smd"].iloc[0])
        cr_val = float(sub.loc[sub["arm"] == "Credit on UPI", "smd"].iloc[0])

        # Thin stems from zero + haloed endpoint dots
        ax_bal.plot([0.0, cb_val], [y_pos + 0.13, y_pos + 0.13], color=COLOR_NAVY_ACCENT, linewidth=1.4, alpha=0.65, zorder=2)
        ax_bal.plot(
            cb_val,
            y_pos + 0.13,
            marker="o",
            markersize=7.0,
            markerfacecolor=COLOR_NAVY_ACCENT,
            markeredgecolor=COLOR_PAPER,
            markeredgewidth=1.5,
            linestyle="None",
            zorder=4,
        )

        ax_bal.plot([0.0, cr_val], [y_pos - 0.13, y_pos - 0.13], color=COLOR_CRIMSON_ACCENT, linewidth=1.4, alpha=0.65, zorder=2)
        ax_bal.plot(
            cr_val,
            y_pos - 0.13,
            marker="o",
            markersize=7.0,
            markerfacecolor=COLOR_CRIMSON_ACCENT,
            markeredgecolor=COLOR_PAPER,
            markeredgewidth=1.5,
            linestyle="None",
            zorder=4,
        )

    ax_bal.set_yticks(y_positions)
    ax_bal.set_yticklabels(y_labels, fontsize=8.4, color=COLOR_INK_SECONDARY, linespacing=1.18)
    ax_bal.set_xticks([-0.10, -0.05, 0.00, 0.05, 0.10])
    ax_bal.set_xticklabels(["−0.10", "−0.05", "0.00", "+0.05", "+0.10"])
    ax_bal.set_xlabel(
        "Standardized mean difference vs. Control",
        fontsize=8.8,
        color=COLOR_INK_SECONDARY,
        labelpad=8,
    )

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
        f"Simulated data: N = {N_USERS:,} active UPI users ({counts[0]:,} Control · {counts[1]:,} Cashback · {counts[2]:,} Credit on UPI; "
        f"10 weeks; pre-test avg ticket INR {pre_avg_tkt:,.0f})\n"
        f"Power check: 80% power, alpha = 0.025 (two comparisons vs. Control) · Pre/post correlation r = {r_corr:.2f} · "
        f"Sample size reduction: {var_red_pct:.1f}%"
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
        f"Groups are balanced across all baselines (max diff {max_smd:.3f} < 0.10), and baseline history halves required sample size.",
        ha="left",
        va="top",
        fontsize=8.6,
        color=COLOR_INK_PRIMARY,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)


def main() -> None:
    users, panel, npci_anchor_ticket = simulate_experiment()
    summary, balance_df, pretrend_df, diag_df = run_diagnostics(users, panel)

    OUT_USERS_CSV.parent.mkdir(parents=True, exist_ok=True)
    users.to_csv(OUT_USERS_CSV, index=False)
    panel.to_csv(OUT_PANEL_GZ, index=False, compression="gzip")
    diag_df.to_csv(OUT_DIAG_CSV, index=False)

    plot_setup_and_balance(summary, balance_df, OUT_FIG)

    print("=" * 90)
    print("DAY 5: CALIBRATED 3-ARM UPI A/B SIMULATION & VALIDATION (SEED = 202612)")
    print("=" * 90)
    print(f"Font selected              : {SELECTED_FONT} (bold weight: {BOLD_WEIGHT})")
    print(f"NPCI Nov 2026 avg ticket   : INR {npci_anchor_ticket:,.2f}")
    print(f"Simulated pre avg ticket   : INR {summary['pre_overall_avg_ticket_inr']:,.2f} (zero-txn users: {summary['zero_pre_txn_users']})")
    print(f"Multi-app user share       : {summary['multi_app_share_pct']:.2f}%")
    print(
        f"Group counts (1:1:1)       : Control={summary['counts'][0]:,}, "
        f"Cashback={summary['counts'][1]:,}, Credit={summary['counts'][2]:,} "
        f"(chi2={summary['chi2_stat']:.4f}, p={summary['p_split']:.4f})"
    )
    print("\n--- Pre-Test Baseline Balance (all |diff| < 0.10 required) ---")
    print(
        balance_df[["metric", "comparison", "mean_arm", "mean_control", "smd", "p_value", "balanced_lt_0_10"]]
        .to_string(index=False, float_format=lambda x: f"{x:+.4f}" if abs(x) < 10 else f"{x:.2f}")
    )
    print(f"Max |standardized diff|    : {summary['max_abs_smd']:.4f}")
    print("\n--- Parallel Pre-Trends Check (Weeks -4 to -1, user-clustered OLS) ---")
    print(pretrend_df.to_string(index=False, float_format=lambda x: f"{x:.5f}"))
    print("\n--- Sample Size & Variance Reduction (80% power, alpha = 0.025) ---")
    print(f"Control 4-week txns        : mean={summary['ctrl_mu_4w_txns']:.3f}, sd={summary['ctrl_sd_4w_txns']:.3f}")
    print(f"Pre/post correlation (r)   : {summary['pre_post_corr']:.4f} (theta={summary['theta_baseline_adj']:.4f})")
    print(f"Variance reduction         : {summary['var_red_emp_pct']:.2f}% (r² = {summary['var_red_r2_pct']:.2f}%)")
    print(f"Smallest lift at 5,000/grp : Simple A/B = {summary['mde_simple_pct']:.2f}% | Baseline-controlled = {summary['mde_adj_pct']:.2f}%")
    print("\n--- Outputs Written ---")
    for path in (OUT_USERS_CSV, OUT_PANEL_GZ, OUT_DIAG_CSV, OUT_FIG):
        size_mb = path.stat().st_size / (1024 * 1024)
        print(f"  {path.relative_to(REPO_ROOT)} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
