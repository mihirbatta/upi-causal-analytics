#!/usr/bin/env python3
"""Day 1: Multi-year NPCI UPI ingestion, calendar normalization, seasonal trends, and Charts 1-2."""

from __future__ import annotations

import calendar
import datetime as dt
import sys
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import openpyxl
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
RAW_DIR = REPO_ROOT / "data" / "raw"
OUT_CSV = REPO_ROOT / "data" / "processed" / "upi_monthly_clean.csv"
FIG_DIR = REPO_ROOT / "reports" / "figures"
POLICY_DATE = pd.Timestamp("2022-09-01")


def _norm_header(value: Any) -> str:
    return "" if value is None else " ".join(str(value).strip().lower().replace(".", "").split())


def _parse_month(value: Any) -> pd.Timestamp | None:
    if value is None:
        return None
    if isinstance(value, (dt.datetime, dt.date)):
        return pd.Timestamp(year=value.year, month=value.month, day=1)
    text = " ".join(str(value).strip().split())
    if not text or any(tok in text.lower() for tok in ("total", "fy ", "financial year", "ytd", "grand")):
        return None
    for fmt in ("%B-%Y", "%b-%Y", "%B %Y", "%b %Y", "%Y-%m", "%Y-%m-%d", "%b-%y", "%B-%y"):
        try:
            parsed = dt.datetime.strptime(text, fmt)
            return pd.Timestamp(year=parsed.year, month=parsed.month, day=1)
        except ValueError:
            continue
    try:
        ts = pd.to_datetime(text)
        return pd.Timestamp(year=ts.year, month=ts.month, day=1) if pd.notna(ts) else None
    except (ValueError, TypeError):
        return None


def _parse_number(value: Any) -> float:
    if value is None:
        return np.nan
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace(",", "").strip()
    return np.nan if not text or text in ("-", "—", "NA", "N/A", "null") else float(text)


def parse_single_workbook(xlsx_path: Path) -> pd.DataFrame:
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    target_ws, header_row_idx, headers = None, None, []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=20, values_only=True), start=1):
            normed = [_norm_header(c) for c in row]
            if any("month" in h for h in normed) and any("volume" in h for h in normed):
                target_ws, header_row_idx, headers = ws, r_idx, normed
                break
        if target_ws is not None:
            break
    if target_ws is None or header_row_idx is None:
        raise ValueError(f"No valid header row in {xlsx_path.name}")

    col_map: dict[str, int] = {}
    for c_idx, h in enumerate(headers):
        if not h:
            continue
        is_daily = ("avg" in h) or ("daily" in h)
        if "month" in h and "month" not in col_map:
            col_map["month"] = c_idx
        elif "bank" in h and "banks_live" not in col_map:
            col_map["banks_live"] = c_idx
        elif "volume" in h and not is_daily and "volume_mn" not in col_map:
            col_map["volume_mn"] = c_idx
        elif "volume" in h and is_daily and "npci_avg_daily_volume_mn" not in col_map:
            col_map["npci_avg_daily_volume_mn"] = c_idx
        elif "value" in h and not is_daily and "value_cr" not in col_map:
            col_map["value_cr"] = c_idx
        elif "value" in h and is_daily and "npci_avg_daily_value_cr" not in col_map:
            col_map["npci_avg_daily_value_cr"] = c_idx

    missing = {"month", "volume_mn", "value_cr"} - set(col_map)
    if missing:
        raise ValueError(f"Missing columns {sorted(missing)} in {xlsx_path.name}")

    records = []
    for row in target_ws.iter_rows(min_row=header_row_idx + 1, values_only=True):
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue
        month_ts = _parse_month(row[col_map["month"]])
        if month_ts is None:
            continue
        records.append({
            "date": month_ts,
            "month_label": " ".join(str(row[col_map["month"]]).strip().split()),
            "banks_live": _parse_number(row[col_map["banks_live"]]) if "banks_live" in col_map else np.nan,
            "volume_mn": _parse_number(row[col_map["volume_mn"]]),
            "npci_avg_daily_volume_mn": _parse_number(row[col_map["npci_avg_daily_volume_mn"]]) if "npci_avg_daily_volume_mn" in col_map else np.nan,
            "value_cr": _parse_number(row[col_map["value_cr"]]),
            "npci_avg_daily_value_cr": _parse_number(row[col_map["npci_avg_daily_value_cr"]]) if "npci_avg_daily_value_cr" in col_map else np.nan,
            "source_file": xlsx_path.name,
        })
    if not records:
        raise ValueError(f"No monthly rows parsed from {xlsx_path.name}")
    return pd.DataFrame(records)


def ingest_all_workbooks(raw_dir: Path) -> pd.DataFrame:
    xlsx_files = sorted(p for p in raw_dir.glob("*.xlsx") if not p.name.startswith("~$"))
    if not xlsx_files:
        raise FileNotFoundError(f"No .xlsx files found in {raw_dir}")
    combined = pd.concat([parse_single_workbook(p) for p in xlsx_files], ignore_index=True)
    combined["_has_npci_dv"] = combined["npci_avg_daily_volume_mn"].notna().astype(int)
    return (
        combined.sort_values(["date", "_has_npci_dv", "source_file"])
        .drop_duplicates(subset=["date"], keep="last")
        .drop(columns=["_has_npci_dv"])
        .sort_values("date")
        .reset_index(drop=True)
    )


def engineer_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    out = df.copy()
    out["year"] = out["date"].dt.year
    out["cal_month"] = out["date"].dt.month
    out["days_in_month"] = [calendar.monthrange(y, m)[1] for y, m in zip(out["year"], out["cal_month"])]
    out["daily_volume_cal_mn"] = out["volume_mn"] / out["days_in_month"]
    out["daily_value_cal_cr"] = out["value_cr"] / out["days_in_month"]

    has_npci_dv = out["npci_avg_daily_volume_mn"].notna() & (out["npci_avg_daily_volume_mn"] > 0)
    out["implied_days"] = np.where(has_npci_dv, out["volume_mn"] / out["npci_avg_daily_volume_mn"], out["days_in_month"].astype(float))
    out["is_partial_month"] = out["implied_days"] < (out["days_in_month"] - 0.5)
    out["effective_days"] = np.where(out["is_partial_month"], np.round(out["implied_days"]), out["days_in_month"]).astype(int)
    out["daily_volume_mn"] = out["volume_mn"] / out["effective_days"]
    out["daily_value_cr"] = out["value_cr"] / out["effective_days"]
    out["avg_ticket_inr"] = (out["value_cr"] * 10.0) / out["volume_mn"]
    out["log_daily_volume"] = np.log(out["daily_volume_mn"])
    out["log_avg_ticket_inr"] = np.log(out["avg_ticket_inr"])
    out["date_str"] = out["date"].dt.strftime("%Y-%m-%d")

    cols = [
        "date_str", "month_label", "year", "cal_month", "days_in_month", "implied_days",
        "effective_days", "is_partial_month", "banks_live", "volume_mn",
        "npci_avg_daily_volume_mn", "daily_volume_cal_mn", "daily_volume_mn",
        "value_cr", "npci_avg_daily_value_cr", "daily_value_cal_cr", "daily_value_cr",
        "avg_ticket_inr", "log_daily_volume", "log_avg_ticket_inr", "source_file",
    ]
    return out, out[cols].rename(columns={"date_str": "date"})


def fit_seasonal_trend(reg_df: pd.DataFrame, dep_var: str) -> dict[str, Any]:
    data = reg_df.copy()
    data["t_months"] = ((data["year"] - data["year"].iloc[0]) * 12 + (data["cal_month"] - data["cal_month"].iloc[0])).astype(float)
    fml = f"{dep_var} ~ t_months + C(cal_month)"
    model = smf.ols(fml, data=data).fit(cov_type="HC3")
    # Quiet serial-correlation robustness check (Newey-West, maxlags=3)
    hac = smf.ols(fml, data=data).fit(cov_type="HAC", cov_kwds={"maxlags": 3})
    assert float(hac.pvalues["t_months"]) < 0.001, f"HAC check failed for {dep_var}"
    b1 = float(model.params["t_months"])
    fe_mean = float((model.fittedvalues - b1 * data["t_months"]).mean())
    return {
        "smooth_trend": np.exp(fe_mean + b1 * data["t_months"].to_numpy()),
        "b1": b1,
        "p1": float(model.pvalues["t_months"]),
        "hac_p1": float(hac.pvalues["t_months"]),
        "ann_pct": (np.exp(12.0 * b1) - 1.0) * 100.0,
        "r2": float(model.rsquared),
        "n_obs": int(model.nobs),
    }


def _plot_base(
    ax: plt.Axes, dates: pd.Series, y_actual: np.ndarray, y_trend: np.ndarray,
    y_low: float, y_high: float, y_vline_top: float, tp_date: pd.Timestamp, tp_val: float, accent: str,
) -> pd.Timestamp:
    ax.plot([tp_date, tp_date], [y_low, y_vline_top], color=COLOR_GRAY, linestyle=":", linewidth=1.2, zorder=1)
    ax.fill_between(dates, y_low, y_actual, color=accent, alpha=0.06, linewidth=0, zorder=2)
    ax.plot(dates, y_trend, color=COLOR_GRAY, linestyle="--", linewidth=2.0, zorder=3)
    ax.plot(dates, y_actual, color=accent, linewidth=3.6, solid_capstyle="round", zorder=4)
    ax.plot(dates.iloc[-1], y_actual[-1], marker="o", markersize=9.2, markerfacecolor=accent, markeredgecolor=COLOR_PAPER, markeredgewidth=2.2, linestyle="None", zorder=5)
    ax.plot(tp_date, tp_val, marker="o", markersize=9.5, markerfacecolor=accent, markeredgecolor=COLOR_PAPER, markeredgewidth=2.4, linestyle="None", zorder=6)
    ax.set_ylim(y_low, y_high)
    span_days = (dates.iloc[-1] - dates.iloc[0]).days
    ax.set_xlim(dates.iloc[0] - pd.Timedelta(days=int(span_days * 0.025)), dates.iloc[-1] + pd.Timedelta(days=int(span_days * 0.020)))
    format_fy_ticks(ax, dates)
    return dates.iloc[-1] + pd.Timedelta(days=56)


def plot_volume_growth(reg_df: pd.DataFrame, res: dict[str, Any], partial_note: str, out_path: Path) -> None:
    dates = reg_df["date"]
    y_actual, y_trend = reg_df["daily_volume_mn"].to_numpy(), res["smooth_trend"]
    start_val, end_val = float(y_actual[0]), float(y_actual[-1])
    tp_idx = int(reg_df.index[reg_df["date"] == POLICY_DATE][0])
    tp_date, tp_val = dates.iloc[tp_idx], float(y_actual[tp_idx])
    y_low, y_high = 0.0, 1200.0

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)
    x_lbl = _plot_base(ax, dates, y_actual, y_trend, y_low, y_high, 1040.0, tp_date, tp_val, COLOR_COBALT)
    ax.set_yticks([0, 400, 800, 1200])
    ax.set_yticklabels(["0", "400M", "800M", "1,200M"])

    y_act_lbl, y_trd_lbl = separate_labels([end_val, float(y_trend[-1])], 200.0, 80.0, 1140.0)
    ax.text(x_lbl, y_act_lbl + 28, f"{end_val:.1f}M/day", ha="left", va="center", fontsize=13.0, fontweight=BOLD_WEIGHT, color=COLOR_COBALT, clip_on=False)
    ax.text(x_lbl, y_act_lbl - 46, "Actual daily volume", ha="left", va="center", fontsize=8.6, color=COLOR_INK_SECONDARY, clip_on=False)
    ax.text(x_lbl, y_trd_lbl, f"Seasonal trend\n+{res['ann_pct']:.1f}%/yr", ha="left", va="center", fontsize=8.6, color=COLOR_INK_SECONDARY, linespacing=1.28, clip_on=False)

    above_800 = reg_df[reg_df["daily_volume_mn"] >= 800.0]
    ann_x = tp_date + pd.Timedelta(days=34)
    ax.text(ann_x, 1035, "Sep 2022 · UPI Lite & RuPay Credit", ha="left", va="top", fontsize=8.8, fontweight=BOLD_WEIGHT, color=COLOR_COBALT)
    ax.text(ann_x, 970, f"{tp_val:.1f}M/day · crossed 800M by {above_800['date'].iloc[0].strftime('%b %Y')}", ha="left", va="top", fontsize=8.4, color=COLOR_INK_SECONDARY)

    claim = f"UPI volume grew {end_val / start_val:.1f}× to {end_val:.1f}M txns/day"
    subtitle = "Real NPCI data · Daily transactions vs. seasonal trend, Apr 2021–Nov 2026"
    meta_line = f"68 complete months (calendar-day normalized; {partial_note}) · Seasonal trend: +{res['ann_pct']:.1f}%/yr ({fmt_p(res['p1'])}, R² = {res['r2']:.3f})"
    takeaway = f"Daily volume rose {end_val / start_val:.1f}× since Apr 2021, with recent months easing below the constant-rate curve."
    apply_single_panel_chrome(fig, ax, claim, subtitle, meta_line, takeaway, COLOR_COBALT)
    save_figure(fig, out_path)


def plot_ticket_compression(reg_df: pd.DataFrame, res: dict[str, Any], partial_note: str, out_path: Path) -> None:
    dates = reg_df["date"]
    y_actual, y_trend = reg_df["avg_ticket_inr"].to_numpy(), res["smooth_trend"]
    start_val, end_val = float(y_actual[0]), float(y_actual[-1])
    total_pct = (end_val / start_val - 1.0) * 100.0
    trough_idx = int(np.argmin(y_actual))
    tp_idx = int(reg_df.index[reg_df["date"] == POLICY_DATE][0])
    tp_date, tp_val = dates.iloc[tp_idx], float(y_actual[tp_idx])
    y_low, y_high = 1100.0, 2050.0

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)
    x_lbl = _plot_base(ax, dates, y_actual, y_trend, y_low, y_high, 1980.0, tp_date, tp_val, COLOR_VERMILION)
    ax.set_yticks([1200, 1600, 2000])
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"₹{v:,.0f}"))

    y_act_lbl, y_trd_lbl = separate_labels([end_val, float(y_trend[-1])], 160.0, 1150.0, 1980.0)
    ax.text(x_lbl, y_act_lbl + 22, f"₹{end_val:,.0f}", ha="left", va="center", fontsize=13.0, fontweight=BOLD_WEIGHT, color=COLOR_VERMILION, clip_on=False)
    ax.text(x_lbl, y_act_lbl - 38, "Avg. payment size", ha="left", va="center", fontsize=8.6, color=COLOR_INK_SECONDARY, clip_on=False)
    ax.text(x_lbl, y_trd_lbl, f"Seasonal trend\n{res['ann_pct']:+.1f}%/yr", ha="left", va="center", fontsize=8.6, color=COLOR_INK_SECONDARY, linespacing=1.28, clip_on=False)

    ann_x = tp_date + pd.Timedelta(days=34)
    ax.text(ann_x, 1975, "Sep 2022 · UPI Lite launch", ha="left", va="top", fontsize=8.8, fontweight=BOLD_WEIGHT, color=COLOR_VERMILION)
    ax.text(ann_x, 1922, f"₹{tp_val:,.0f} → ₹{float(y_actual[trough_idx]):,.0f} low in {dates.iloc[trough_idx].strftime('%b %Y')}", ha="left", va="top", fontsize=8.4, color=COLOR_INK_SECONDARY)

    claim = f"Average UPI payment fell {abs(total_pct):.0f}% to ₹{end_val:,.0f}"
    subtitle = "Real NPCI data · Average value per transaction vs. seasonal trend, Apr 2021–Nov 2026"
    meta_line = f"68 complete months ({partial_note}) · Change: ₹{start_val:,.0f} → ₹{end_val:,.0f} ({total_pct:+.1f}%) · Trend: {res['ann_pct']:+.1f}%/yr ({fmt_p(res['p1'])}, R² = {res['r2']:.3f})"
    takeaway = f"Steady everyday retail payments drove a tight {res['ann_pct']:+.1f}%/yr decline in average ticket size (R² = {res['r2']:.3f})."
    apply_single_panel_chrome(fig, ax, claim, subtitle, meta_line, takeaway, COLOR_VERMILION)
    save_figure(fig, out_path)


def main() -> None:
    df, csv_df = engineer_features(ingest_all_workbooks(RAW_DIR))
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    csv_df.to_csv(OUT_CSV, index=False)

    partial = df[df["is_partial_month"]]
    complete = df[~df["is_partial_month"]].copy().reset_index(drop=True)
    partial_note = (
        f"partial {partial.iloc[0]['date'].strftime('%b %Y')} {int(partial.iloc[0]['effective_days'])}/{int(partial.iloc[0]['days_in_month'])}d excluded"
        if not partial.empty else "no partial months"
    )

    vol_res = fit_seasonal_trend(complete, "log_daily_volume")
    tkt_res = fit_seasonal_trend(complete, "log_avg_ticket_inr")
    plot_volume_growth(complete, vol_res, partial_note, FIG_DIR / "01_upi_volume_growth.png")
    plot_ticket_compression(complete, tkt_res, partial_note, FIG_DIR / "02_upi_ticket_compression.png")

    nov = complete.iloc[-1]
    print(f"Day 1 complete: {len(complete)} complete months | Vol {nov['daily_volume_mn']:.2f}M/d (+{vol_res['ann_pct']:.1f}%/yr) | Tkt ₹{nov['avg_ticket_inr']:,.2f} ({tkt_res['ann_pct']:+.1f}%/yr)")


if __name__ == "__main__":
    main()
