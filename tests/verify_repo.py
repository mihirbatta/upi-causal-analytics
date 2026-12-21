#!/usr/bin/env python3
"""End-to-end verification suite: pipeline, baselines, gzip determinism, PNGs, PDF, cross-doc math, and jargon."""

from __future__ import annotations

import ast
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

import pandas as pd
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
PROC = REPO_ROOT / "data" / "processed"
FIGS = REPO_ROOT / "reports" / "figures"
PDF_PATH = REPO_ROOT / "reports" / "research_memo.pdf"

PIPELINE = [
    [sys.executable, "scripts/python/01_ingest_and_eda.py"],
    ["Rscript", "scripts/r/01_r_parity_validation.R"],
    ["Rscript", "scripts/r/02_hhi_concentration.R"],
    [sys.executable, "scripts/python/02_deceleration_and_breaks.py"],
    ["Rscript", "scripts/r/03_deceleration_parity.R"],
    [sys.executable, "scripts/python/03_simulate_and_validate_ab.py"],
    [sys.executable, "scripts/python/04_analyze_ab_results.py"],
    ["Rscript", "scripts/r/04_ab_results_parity.R"],
    [sys.executable, "scripts/python/05_conjoint_preference_study.py"],
    ["Rscript", "scripts/r/05_conjoint_parity.R"],
]

EXPECTED_TABLES = {
    "upi_monthly_clean.csv": (69, {"banks_live", "npci_avg_daily_volume_mn", "npci_avg_daily_value_cr"}),
    "upi_app_shares_monthly.csv": (2127, {"roll3_app_vol_mn", "roll3_total_vol_mn", "roll3_share_pct"}),
    "upi_hhi_monthly.csv": (24, set()),
    "upi_deceleration_models.csv": (3, {"t_months_sq_coef", "t_months_sq_se_hc3", "t_months_sq_z", "t_months_sq_p", "post_sep2022_coef", "post_sep2022_se_hc3", "post_sep2022_z", "post_sep2022_p", "t_x_post_coef", "t_x_post_se_hc3", "t_x_post_z", "t_x_post_p"}),
    "ab_experiment_users.csv": (15000, {"test_4w_avg_ticket"}),
    "ab_experiment_panel.csv.gz": (150000, {"avg_ticket_inr"}),
    "ab_power_and_balance.csv": (24, set()),
    "ab_results_summary.csv": (26, {"control_mean", "se_hc3", "ci_low", "ci_high", "lift_pct", "ci_low_pct", "ci_high_pct", "p_value", "r_squared", "retention_ratio_pct", "notes"}),
    "ab_weekly_trends.csv": (40, set()),
    "conjoint_survey_choices.csv.gz": (28800, set()),
    "conjoint_results_summary.csv": (17, {"std_error", "ci_low", "ci_high", "p_value"}),
}

EXPECTED_FIGS = [
    "01_upi_volume_growth.png",
    "02_upi_ticket_compression.png",
    "03_upi_tpap_duopoly_cap.png",
    "04_upi_hhi_concentration.png",
    "05_upi_growth_deceleration.png",
    "06_ab_setup_and_balance.png",
    "07_ab_results_and_retention.png",
    "08_upi_feature_preferences.png",
]

BANNED_CI = re.compile(
    r"\b(HC3|HAC|Newey|AIC|BIC|CR2|CR3|DOJ|FTC|P2PM|CLIF|CLIB|SRM|CUPED|Love Plot|DGP|Bonferroni|SMD|ATE|MNL|WTP|McFadden|conditional logit|part-worth|log-likelihood|heteroskedastic|TPAP)\b",
    re.IGNORECASE,
)
BANNED_EXACT = re.compile(r"\bDiD\b")


def _assert_close(label: str, actual: float, expected: float, tol: float = 1e-9) -> None:
    diff = abs(float(actual) - expected)
    assert diff < tol, f"{label}: got {actual:.12f}, expected {expected:.12f} (diff={diff:.3e})"


def stage_1_run_pipeline() -> None:
    for cmd in PIPELINE:
        res = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
        assert res.returncode == 0, f"FAILED: {' '.join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    print(f"[PASS] Stage 1: All {len(PIPELINE)} Python and R scripts exited with code 0.")


def stage_2_verify_data_baselines_and_determinism() -> None:
    for name, (exp_rows, allowed_nulls) in EXPECTED_TABLES.items():
        path = PROC / name
        assert path.exists(), f"Missing processed file: {name}"
        df = pd.read_csv(path)
        assert len(df) == exp_rows, f"{name}: expected {exp_rows} rows, got {len(df)}"
        unexpected = {c for c in df.columns if df[c].isna().any()} - allowed_nulls
        assert not unexpected, f"{name}: unexpected nulls in {sorted(unexpected)}"

    # Deterministic gzip header check (mtime == 0) + SHA-256 rerun equality
    for gz_name in ("ab_experiment_panel.csv.gz", "conjoint_survey_choices.csv.gz"):
        with (PROC / gz_name).open("rb") as fh:
            hdr = fh.read(8)
        mtime = struct.unpack("<I", hdr[4:8])[0]
        assert mtime == 0, f"{gz_name}: expected gzip mtime=0, got {mtime}"

    cj_gz = PROC / "conjoint_survey_choices.csv.gz"
    sha_before = hashlib.sha256(cj_gz.read_bytes()).hexdigest()
    res = subprocess.run([sys.executable, "scripts/python/05_conjoint_preference_study.py"], cwd=REPO_ROOT, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    sha_after = hashlib.sha256(cj_gz.read_bytes()).hexdigest()
    assert sha_before == sha_after, "conjoint_survey_choices.csv.gz is not byte-deterministic across reruns!"

    m = pd.read_csv(PROC / "upi_monthly_clean.csv")
    nov = m[m["month_label"] == "November-2026"].iloc[0]
    _assert_close("macro.nov_daily_vol", nov["daily_volume_mn"], 823.833333333333)
    _assert_close("macro.nov_ticket", nov["avg_ticket_inr"], 1259.525211410075)
    assert int((~m["is_partial_month"]).sum()) == 68

    h = pd.read_csv(PROC / "upi_hhi_monthly.csv")
    _assert_close("hhi.dec24", h.iloc[0]["hhi"], 3780.491642785956)
    _assert_close("hhi.nov26", h.iloc[-1]["hhi"], 3157.533096882079)
    _assert_close("hhi.nov26_top2", h.iloc[-1]["cr2_pct"], 76.992371694172)

    d = pd.read_csv(PROC / "upi_deceleration_models.csv").set_index("model_id")
    _assert_close("decel.M1_r2", d.loc["M1", "r_squared"], 0.959337702111)
    _assert_close("decel.M1_t", d.loc["M1", "t_months_coef"], 0.032108022150)
    _assert_close("decel.M2_r2", d.loc["M2", "r_squared"], 0.997606217000)
    _assert_close("decel.M2_t2", d.loc["M2", "t_months_sq_coef"], -0.000372397919)
    _assert_close("decel.M2_aic", d.loc["M2", "aic"], -249.032510457908)
    _assert_close("decel.M3_r2", d.loc["M3", "r_squared"], 0.992702490262)

    abp = pd.read_csv(PROC / "ab_power_and_balance.csv").set_index("item")
    _assert_close("abp.chi2", abp.loc["chi_square_1_1_1", "value_primary"], 2.7156)
    _assert_close("abp.p_split", abp.loc["chi_square_1_1_1", "value_secondary"], 0.257226052238)
    _assert_close("abp.pre_ticket", abp.loc["pre_overall_avg_ticket_inr", "value_primary"], 1258.100338300794)
    _assert_close("abp.corr", abp.loc["pre_post_corr_and_var_red", "value_primary"], 0.717231254506)
    _assert_close("abp.var_red", abp.loc["pre_post_corr_and_var_red", "value_secondary"], 51.442067243997)
    _assert_close("abp.mde_simple", abp.loc["mde_at_5000_per_group", "value_primary"], 2.596443665332)
    _assert_close("abp.mde_adj", abp.loc["mde_at_5000_per_group", "value_secondary"], 1.809293399694)

    abr = pd.read_csv(PROC / "ab_results_summary.csv")
    abr_bc = abr[(abr["section"] == "overall") & (abr["method"] == "baseline_controlled")].set_index(["outcome", "arm"])
    _assert_close("abr.cb_txns", abr_bc.loc[("test_4w_txns", "Cashback Nudge"), "estimate"], 1.316308565105)
    _assert_close("abr.cr_txns", abr_bc.loc[("test_4w_txns", "Credit on UPI"), "estimate"], 0.428097206037)
    _assert_close("abr.cr_hv", abr_bc.loc[("test_4w_high_spend_inr", "Credit on UPI"), "estimate"], 5223.848616234001)
    _assert_close("abr.cb_post_txns", abr_bc.loc[("post_2w_txns", "Cashback Nudge"), "estimate"], 0.205727613347)
    _assert_close("abr.cr_post_hv", abr_bc.loc[("post_2w_high_spend_inr", "Credit on UPI"), "estimate"], 1911.546898279376)

    cj = pd.read_csv(PROC / "conjoint_results_summary.csv").set_index(["section", "item"])
    for k, exp in (
        ("cashback_pct", 0.640275670042), ("rel_standard", 0.966351381098), ("rel_very_low", 1.831310544109),
        ("credit_upi", 0.992427529482), ("speed_1tap", 0.592425194007), ("stay_current", 2.968001758807),
    ):
        _assert_close(f"cj.{k}", cj.loc[("model_weights", k), "estimate"], exp)
    _assert_close("cj.imp_rel", cj.loc[("feature_importance", "reliability"), "estimate"], 38.991309821414)
    _assert_close("cj.bundle_a", cj.loc[("bundle_shares", "bundle_a"), "estimate"], 32.715101328091)
    _assert_close("cj.bundle_b", cj.loc[("bundle_shares", "bundle_b"), "estimate"], 36.719575634736)
    _assert_close("cj.bundle_c", cj.loc[("bundle_shares", "bundle_c"), "estimate"], 74.808731797056)
    print(f"[PASS] Stage 2: All {len(EXPECTED_TABLES)} CSV/CSV.GZ files valid; 30+ baselines <1e-9; gzip mtime=0 & SHA-256 deterministic.")


def stage_3_verify_figures() -> None:
    for fname in EXPECTED_FIGS:
        path = FIGS / fname
        assert path.exists(), f"Missing figure: {fname}"
        with Image.open(path) as im:
            assert im.size == (3600, 2160), f"{fname}: expected (3600, 2160), got {im.size}"
            dpi = im.info.get("dpi", (0, 0))[0]
            assert 299.0 <= dpi <= 301.0, f"{fname}: expected ~300 DPI, got {dpi}"
            corner = im.convert("RGB").getpixel((0, 0))
            assert corner == (255, 255, 255), f"{fname}: expected #FFFFFF corner, got {corner}"
    print(f"[PASS] Stage 3: All {len(EXPECTED_FIGS)} PNG figures verified at 3600x2160 (300 DPI, #FFFFFF canvas).")


def stage_4_verify_pdf() -> None:
    assert PDF_PATH.exists() and PDF_PATH.stat().st_size > 10_000, "Missing or empty research_memo.pdf"
    res = subprocess.run(
        ["gs", "-q", "-dNODISPLAY", f"--permit-file-read={PDF_PATH}", "-c", f"({PDF_PATH}) (r) file runpdfbegin pdfpagecount = quit"],
        capture_output=True, text=True, check=True,
    )
    pages = int(res.stdout.strip().splitlines()[-1])
    assert pages == 1, f"research_memo.pdf must be strictly 1 page, got {pages}"
    print(f"[PASS] Stage 4: research_memo.pdf verified strictly 1 page ({PDF_PATH.stat().st_size // 1024} KB).")


def stage_5_verify_cross_doc_numbers() -> None:
    m = pd.read_csv(PROC / "upi_monthly_clean.csv")
    comp = m[~m["is_partial_month"]]
    nov26, nov25, apr21 = comp.iloc[-1], comp[comp["month_label"] == "November-2025"].iloc[0], comp.iloc[0]
    yoy = (nov26["daily_volume_mn"] / nov25["daily_volume_mn"] - 1) * 100
    h = pd.read_csv(PROC / "upi_hhi_monthly.csv")
    d = pd.read_csv(PROC / "upi_deceleration_models.csv").set_index("model_id")
    abr = pd.read_csv(PROC / "ab_results_summary.csv")
    abr_bc = abr[(abr["section"] == "overall") & (abr["method"] == "baseline_controlled")].set_index(["outcome", "arm"])
    cj = pd.read_csv(PROC / "conjoint_results_summary.csv").set_index(["section", "item"])

    expected_tokens = [
        f"{nov26['daily_volume_mn']:.1f}M",
        f"+{yoy:.1f}% YoY",
        f"INR {nov26['avg_ticket_inr']:,.0f}",
        f"{abs((nov26['avg_ticket_inr'] / apr21['avg_ticket_inr'] - 1) * 100):.1f}%",
        f"{d.loc['M2', 'r_squared']:.3f}",
        f"{h.iloc[-1]['hhi']:,.1f}",
        f"{h.iloc[-1]['cr2_pct']:.1f}%",
        f"+{abr_bc.loc[('test_4w_txns', 'Cashback Nudge'), 'lift_pct']:.1f}%",
        f"{abr_bc.loc[('post_2w_txns', 'Cashback Nudge'), 'retention_ratio_pct']:.0f}% kept",
        f"+{abr_bc.loc[('test_4w_high_spend_inr', 'Credit on UPI'), 'lift_pct']:.1f}%",
        f"{abr_bc.loc[('post_2w_high_spend_inr', 'Credit on UPI'), 'retention_ratio_pct']:.0f}% kept",
        f"{cj.loc[('feature_importance', 'reliability'), 'estimate']:.1f}%",
        f"{cj.loc[('bundle_shares', 'bundle_a'), 'estimate']:.1f}%",
        f"{cj.loc[('bundle_shares', 'bundle_c'), 'estimate']:.1f}%",
    ]
    for doc in ("README.md", "reports/research_memo.md"):
        txt = (REPO_ROOT / doc).read_text(encoding="utf-8")
        missing = [tok for tok in expected_tokens if tok not in txt]
        assert not missing, f"{doc} missing live CSV metrics: {missing}"
    print(f"[PASS] Stage 5: Cross-document numeric consistency verified ({len(expected_tokens)} metrics × 2 docs).")


def _check_text(source: str, text: str, violations: list[str]) -> None:
    cleaned = re.sub(r"reports/figures/[0-9a-z_]+\.png", "", text)
    for m in BANNED_CI.finditer(cleaned):
        violations.append(f"{source}: '{m.group(0)}'")
    for m in BANNED_EXACT.finditer(cleaned):
        violations.append(f"{source}: '{m.group(0)}'")


def stage_6_verify_plain_english() -> None:
    violations: list[str] = []
    for doc in ("README.md", "reports/research_memo.md"):
        _check_text(doc, (REPO_ROOT / doc).read_text(encoding="utf-8"), violations)

    for py_path in sorted((REPO_ROOT / "scripts" / "python").glob("0*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("plot_"):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        s = sub.value.strip()
                        if any(ch in s for ch in (" ", "%", "·", "—", "–", "=")) or s in {"HC3", "HAC", "CR2", "CR3", "AIC", "BIC", "SRM", "CUPED", "DiD", "SMD", "DGP", "WTP", "MNL", "TPAP"}:
                            _check_text(f"{py_path.name}:{node.name}", s, violations)

    r_text = (REPO_ROOT / "scripts" / "r" / "02_hhi_concentration.R").read_text(encoding="utf-8")
    chart_block = r_text[r_text.index("# --- Figure 3"):]
    for m in re.finditer(r'"([^"]+)"', chart_block):
        s = m.group(1)
        if any(ch in s for ch in (" ", "%", "·", "→", "–")):
            _check_text("02_hhi_concentration.R:charts", s, violations)

    assert not violations, "Plain-English jargon violations found:\n  " + "\n  ".join(violations)
    print("[PASS] Stage 6: Plain-English jargon audit passed (0 violations across docs & 8 charts).")


def main() -> None:
    stage_1_run_pipeline()
    stage_2_verify_data_baselines_and_determinism()
    stage_3_verify_figures()
    stage_4_verify_pdf()
    stage_5_verify_cross_doc_numbers()
    stage_6_verify_plain_english()
    print("\nALL VERIFICATION CHECKS PASSED (6/6 stages).")


if __name__ == "__main__":
    main()
