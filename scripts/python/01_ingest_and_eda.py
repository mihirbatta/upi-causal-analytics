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
    COLOR_CRIMSON,
    COLOR_INK_SECONDARY,
    COLOR_NAVY,
    COLOR_PAPER,
    COLOR_WARM_GRAY,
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
    combined = (
        combined.sort_values(["date", "_has_npci_dv", "source_file"])
        .drop_duplicates(subset=["date"], keep="last")
        .drop(columns=["_has_npci_dv"])
        .sort_values("date")
        .reset_index(drop=True)
    )
    return combined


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
    model = smf.ols(f"{dep_var} ~ t_months + C(cal_month)", data=data).fit(cov_type="HC3")
    b1 = float(model.params["t_months"])
    fe_mean = float((model.fittedvalues - b1 * data["t_months"]).mean())
    return {
        "smooth_trend": np.exp(fe_mean + b1 * data["t_months"].to_numpy()),
        "b0": float(model.params["Intercept"]),
        "b1": b1,
        "se1": float(model.bse["t_months"]),
        "p1": float(model.pvalues["t_months"]),
        "mom_pct": (np.exp(b1) - 1.0) * 100.0,
        "ann_pct": (np.exp(12.0 * b1) - 1.0) * 100.0,
        "r2": float(model.rsquared),
        "n_obs": int(model.nobs),
    }


def _plot_series_base(
    ax: plt.Axes, dates: pd.Series, y_actual: np.ndarray, y_trend: np.ndarray,
    y_low: float, y_high: float, y_vline_top: float, tp_date: pd.Timestamp, tp_val: float, accent: str,
) -> pd.Timestamp:
    ax.plot([tp_date, tp_date], [y_low, y_vline_top], color=COLOR_WARM_GRAY, linestyle=":", linewidth=1.0, zorder=1)
    ax.fill_between(dates, y_low, y_actual, color=accent, alpha=0.07, linewidth=0, zorder=2)
    ax.plot(dates, y_trend, color=COLOR_WARM_GRAY, linestyle="--", linewidth=1.8, zorder=3)
    ax.plot(dates, y_actual, color=accent, linewidth=2.4, zorder=4)
    ax.plot(dates.iloc[-1], y_actual[-1], marker="o", markersize=6.5, markerfacecolor=accent, markeredgecolor=COLOR_PAPER, markeredgewidth=1.6, linestyle="None", zorder=5)
    ax.plot(tp_date, tp_val, marker="o", markersize=8.5, markerfacecolor=accent, markeredgecolor=COLOR_PAPER, markeredgewidth=2.0, linestyle="None", zorder=6)
    ax.set_ylim(y_low, y_high)
    span_days = (dates.iloc[-1] - dates.iloc[0]).days
    ax.set_xlim(dates.iloc[0] - pd.Timedelta(days=int(span_days * 0.025)), dates.iloc[-1] + pd.Timedelta(days=int(span_days * 0.020)))
    format_fy_ticks(ax, dates)
    return dates.iloc[-1] + pd.Timedelta(days=52)


def plot_volume_growth(reg_df: pd.DataFrame, res: dict[str, Any], partial_note: str, out_path: Path) -> None:
    dates = reg_df["date"]
    y_actual, y_trend = reg_df["daily_volume_mn"].to_numpy(), res["smooth_trend"]
    start_val, end_val = float(y_actual[0]), float(y_actual[-1])
    tp_idx = int(reg_df.index[reg_df["date"] == POLICY_DATE][0])
    tp_date, tp_val = dates.iloc[tp_idx], float(y_actual[tp_idx])
    y_low, y_high = 0.0, float(np.ceil((max(y_actual.max(), y_trend.max()) + 80.0) / 100.0) * 100.0)

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)
    x_lbl = _plot_series_base(ax, dates, y_actual, y_trend, y_low, y_high, y_high * 0.87, tp_date, tp_val, COLOR_NAVY)
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax.set_ylabel("Daily transactions (millions / day)", fontsize=9.3, color=COLOR_INK_SECONDARY, labelpad=10)

    y_act_lbl, y_trd_lbl = separate_labels([end_val, float(y_trend[-1])], (y_high - y_low) * 0.13, y_low, y_high)
    ax.text(x_lbl, y_act_lbl, f"Actual daily volume\n{end_val:.1f}M/day", ha="left", va="center", fontsize=9.0, fontweight=BOLD_WEIGHT, color=COLOR_NAVY, linespacing=1.28, clip_on=False)
    ax.text(x_lbl, y_trd_lbl, f"Seasonal trend\n+{res['ann_pct']:.1f}%/yr", ha="left", va="center", fontsize=8.5, color=COLOR_INK_SECONDARY, linespacing=1.28, clip_on=False)

    above_800 = reg_df[reg_df["daily_volume_mn"] >= 800.0]
    milestone = f"crossed 800M/day by {above_800['date'].iloc[0].strftime('%b %Y')}"
    ann_x = tp_date + pd.Timedelta(days=34)
    ax.text(ann_x, y_high * 0.865, "Sep 2022 · UPI Lite & RuPay Credit", ha="left", va="top", fontsize=8.8, fontweight=BOLD_WEIGHT, color=COLOR_NAVY)
    ax.text(ann_x, y_high * 0.818, f"Policy catalyst ({tp_val:.1f}M/day); retail scale\n{milestone}", ha="left", va="top", fontsize=8.3, color=COLOR_INK_SECONDARY, linespacing=1.38)

    start_lbl, end_lbl = dates.iloc[0].strftime("%b %Y"), dates.iloc[-1].strftime("%b %Y")
    claim = f"UPI daily volume grew {end_val / start_val:.1f}× (+{res['ann_pct']:.1f}%/yr), reaching {end_val:.1f}M/day"
    subtitle = f"Calendar-normalized daily transactions vs. seasonally adjusted trend, {start_lbl}–{end_lbl}"
    metadata = (
        f"Sample: {start_lbl}–{end_lbl} (n = {res['n_obs']} complete months; FY22–FY27)  ·  Calendar-day normalized  ·  {partial_note}\n"
        f"Trend: {res['mom_pct']:+.2f}%/mo (+{res['ann_pct']:.1f}%/yr; slope = {res['b1']:+.5f}/mo, {fmt_p(res['p1'])}, R² = {res['r2']:.3f}; adjusted for monthly seasonality)"
    )
    takeaway = f"Daily volume compounded +{res['ann_pct']:.1f}%/yr with late-period slowing below the constant-rate curve."
    apply_single_panel_chrome(fig, ax, claim, subtitle, metadata, takeaway, COLOR_NAVY)
    save_figure(fig, out_path)


def plot_ticket_compression(reg_df: pd.DataFrame, res: dict[str, Any], partial_note: str, out_path: Path) -> None:
    dates = reg_df["date"]
    y_actual, y_trend = reg_df["avg_ticket_inr"].to_numpy(), res["smooth_trend"]
    start_val, end_val = float(y_actual[0]), float(y_actual[-1])
    total_pct = (end_val / start_val - 1.0) * 100.0
    trough_idx = int(np.argmin(y_actual))
    tp_idx = int(reg_df.index[reg_df["date"] == POLICY_DATE][0])
    tp_date, tp_val = dates.iloc[tp_idx], float(y_actual[tp_idx])
    y_low = float(np.floor((min(y_actual.min(), y_trend.min()) - 60.0) / 100.0) * 100.0)
    y_high = float(np.ceil((max(y_actual.max(), y_trend.max()) + 70.0) / 100.0) * 100.0)
    y_span = y_high - y_low
    y_vline_top = y_high - y_span * 0.08

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)
    x_lbl = _plot_series_base(ax, dates, y_actual, y_trend, y_low, y_high, y_vline_top, tp_date, tp_val, COLOR_CRIMSON)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"₹{v:,.0f}"))
    ax.set_ylabel("Average ticket size (INR / transaction)", fontsize=9.3, color=COLOR_INK_SECONDARY, labelpad=10)

    y_act_lbl, y_trd_lbl = separate_labels([end_val, float(y_trend[-1])], y_span * 0.13, y_low, y_high)
    ax.text(x_lbl, y_act_lbl, f"Avg. ticket size\n₹{end_val:,.0f}", ha="left", va="center", fontsize=9.0, fontweight=BOLD_WEIGHT, color=COLOR_CRIMSON, linespacing=1.28, clip_on=False)
    ax.text(x_lbl, y_trd_lbl, f"Seasonal trend\n{res['ann_pct']:+.1f}%/yr", ha="left", va="center", fontsize=8.5, color=COLOR_INK_SECONDARY, linespacing=1.28, clip_on=False)

    ann_x = tp_date + pd.Timedelta(days=34)
    ax.text(ann_x, y_vline_top - y_span * 0.005, "Sep 2022 · UPI Lite launch", ha="left", va="top", fontsize=8.8, fontweight=BOLD_WEIGHT, color=COLOR_CRIMSON)
    ax.text(ann_x, y_vline_top - y_span * 0.052, f"Small everyday payments (₹{tp_val:,.0f}) drove\ndecline to ₹{float(y_actual[trough_idx]):,.0f} low in {dates.iloc[trough_idx].strftime('%b %Y')}", ha="left", va="top", fontsize=8.3, color=COLOR_INK_SECONDARY, linespacing=1.38)

    start_lbl, end_lbl = dates.iloc[0].strftime("%b %Y"), dates.iloc[-1].strftime("%b %Y")
    claim = f"UPI avg. ticket fell {abs(total_pct):.1f}% ({res['ann_pct']:+.1f}%/yr) from ₹{start_val:,.0f} to ₹{end_val:,.0f}"
    subtitle = f"Average payment value (INR per transaction) vs. seasonally adjusted trend, {start_lbl}–{end_lbl}"
    metadata = (
        f"Sample: {start_lbl}–{end_lbl} (n = {res['n_obs']} complete months; FY22–FY27)  ·  Ticket = Value (Cr) × 10 ÷ Volume (Mn)  ·  {partial_note}\n"
        f"Trend: {res['mom_pct']:+.2f}%/mo ({res['ann_pct']:+.1f}%/yr; slope = {res['b1']:+.5f}/mo, {fmt_p(res['p1'])}, R² = {res['r2']:.3f}; adjusted for monthly seasonality)"
    )
    takeaway = f"Seasonal controls isolate a tight {res['ann_pct']:+.1f}%/yr decline (R² = {res['r2']:.3f}), confirming deep everyday retail adoption."
    apply_single_panel_chrome(fig, ax, claim, subtitle, metadata, takeaway, COLOR_CRIMSON)
    save_figure(fig, out_path)


def main() -> None:
    df, csv_df = engineer_features(ingest_all_workbooks(RAW_DIR))
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    csv_df.to_csv(OUT_CSV, index=False)

    partial = df[df["is_partial_month"]]
    complete = df[~df["is_partial_month"]].copy().reset_index(drop=True)
    partial_note = (
        f"Excluded partial {partial.iloc[0]['date'].strftime('%b %Y')} ({int(partial.iloc[0]['effective_days'])}/{int(partial.iloc[0]['days_in_month'])}d)."
        if not partial.empty else "No partial months detected."
    )

    vol_res = fit_seasonal_trend(complete, "log_daily_volume")
    tkt_res = fit_seasonal_trend(complete, "log_avg_ticket_inr")
    plot_volume_growth(complete, vol_res, partial_note, FIG_DIR / "01_upi_volume_growth.png")
    plot_ticket_compression(complete, tkt_res, partial_note, FIG_DIR / "02_upi_ticket_compression.png")

    nov = complete.iloc[-1]
    print(f"Day 1 complete: {len(df)} rows ({len(complete)} complete months, {partial_note})")
    print(f"  Daily vol trend : {vol_res['b1']:+.5f}/mo ({vol_res['ann_pct']:+.1f}%/yr, R²={vol_res['r2']:.3f}, {fmt_p(vol_res['p1'])})")
    print(f"  Avg ticket trend: {tkt_res['b1']:+.5f}/mo ({tkt_res['ann_pct']:+.1f}%/yr, R²={tkt_res['r2']:.3f}, {fmt_p(tkt_res['p1'])})")
    print(f"  Latest complete : {nov['month_label']} — {nov['daily_volume_mn']:.2f}M/day, ₹{nov['avg_ticket_inr']:,.2f}")


if __name__ == "__main__":
    main()
