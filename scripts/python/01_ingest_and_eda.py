#!/usr/bin/env python3
"""Multi-year NPCI UPI ingestion, HC3 seasonal log-linear OLS, and 5 C's figures.

Follows repository standards defined in AGENTS.md and DECISIONS.md:
- Raw workbooks in data/raw/ are immutable and never modified.
- All top-level *.xlsx files in data/raw/ are ingested, sanitized (Indian commas
  and stray tabs), merged chronologically, and deduplicated by month.
- Monthly totals are normalized by exact calendar days (calendar.monthrange).
- Partial MTD months are detected via implied elapsed days, retained in
  data/processed/upi_monthly_clean.csv with is_partial_month=True, and excluded
  from trend regressions.
- Regressions estimate log-linear time trends with calendar-month seasonality
  controls C(cal_month) and MacKinnon-White HC3 robust standard errors.
- Both figures follow the 5 C's standard and export at 300 DPI to reports/figures/.
"""

from __future__ import annotations

import calendar
import datetime as dt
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
import openpyxl
import pandas as pd
import statsmodels.formula.api as smf
from fontTools.ttLib import TTFont

# Repository paths
REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw"
OUT_CSV = REPO_ROOT / "data" / "processed" / "upi_monthly_clean.csv"
FIG_DIR = REPO_ROOT / "reports" / "figures"

# Warm editorial palette (see AGENTS.md)
COLOR_PAPER = "#FAF9F6"
COLOR_INK_PRIMARY = "#1C242B"
COLOR_INK_SECONDARY = "#5B6570"
COLOR_WARM_GRAY = "#C8CFD6"
COLOR_DIVIDER = "#D8DEE4"
COLOR_NAVY_ACCENT = "#1B3B6F"
COLOR_CRIMSON_ACCENT = "#A63A2B"

# Turning point for multi-year causal annotation: Sep 2022 RBI/NPCI launches
POLICY_DATE = pd.Timestamp("2022-09-01")

# Shared editorial canvas proportions (identical across all exported figures)
FIG_SIZE = (12.0, 7.2)
AX_MARGINS = dict(left=0.105, right=0.800, top=0.775, bottom=0.240)

REQUIRED_GLYPHS = ("₹", "×", "÷", "β", "₁", "²", "–")
FONT_PRIORITY = (
    "Noto Sans",
    "IBM Plex Sans",
    "Inter",
    "Roboto",
    "Liberation Sans",
    "FreeSans",
    "DejaVu Sans",
)


def select_editorial_font() -> tuple[str, int | str, list[str]]:
    """Select the highest-priority installed sans-serif covering U+20B9 and stats glyphs."""
    by_family: dict[str, list[tuple[int, str, str]]] = {}
    for entry in fm.fontManager.ttflist:
        if entry.style == "normal":
            try:
                weight_int = int(entry.weight)
            except (TypeError, ValueError):
                weight_int = 700 if str(entry.weight).lower() == "bold" else 400
            by_family.setdefault(entry.name, []).append((weight_int, entry.fname, entry.name))

    notes: list[str] = []
    for candidate in FONT_PRIORITY:
        faces = by_family.get(candidate)
        if not faces:
            notes.append(f"{candidate}: not installed")
            continue

        regular_ok = False
        bold_weight: int | None = None
        missing_detail: set[str] = set()

        for weight_int, path, _ in sorted(faces, key=lambda x: x[0]):
            try:
                tt = TTFont(path, fontNumber=0)
                cmap = tt.getBestCmap() or {}
            except Exception:
                continue
            missing = [ch for ch in REQUIRED_GLYPHS if ord(ch) not in cmap]
            if missing:
                missing_detail.update(missing)
                continue
            if 350 <= weight_int <= 450:
                regular_ok = True
            elif weight_int >= 600 and bold_weight is None:
                bold_weight = weight_int

        if regular_ok and bold_weight is not None:
            resolved_bold: int | str = bold_weight if bold_weight < 700 else "bold"
            notes.append(f"{candidate}: SELECTED (regular + weight {bold_weight}, all glyphs verified)")
            return candidate, resolved_bold, notes

        if missing_detail:
            missing_str = "".join(sorted(missing_detail))
            notes.append(f"{candidate}: skipped (missing glyphs: {missing_str})")
        else:
            notes.append(f"{candidate}: skipped (missing regular or bold face)")

    notes.append("Fallback: DejaVu Sans")
    return "DejaVu Sans", "bold", notes


SELECTED_FONT, BOLD_WEIGHT, FONT_SELECTION_NOTES = select_editorial_font()

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": [SELECTED_FONT, "DejaVu Sans"],
        "axes.unicode_minus": False,
        "savefig.dpi": 300,
    }
)


def _norm_header(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().replace(".", "").split())


def _parse_month(value: Any) -> pd.Timestamp | None:
    if value is None:
        return None
    if isinstance(value, (dt.datetime, dt.date)):
        return pd.Timestamp(year=value.year, month=value.month, day=1)

    text = " ".join(str(value).strip().split())
    if not text:
        return None
    lower = text.lower()
    if any(tok in lower for tok in ("total", "fy ", "financial year", "ytd", "grand")):
        return None

    for fmt in ("%B-%Y", "%b-%Y", "%B %Y", "%b %Y", "%Y-%m", "%Y-%m-%d", "%b-%y", "%B-%y"):
        try:
            parsed = dt.datetime.strptime(text, fmt)
            return pd.Timestamp(year=parsed.year, month=parsed.month, day=1)
        except ValueError:
            continue

    try:
        parsed_ts = pd.to_datetime(text)
        if pd.notna(parsed_ts):
            return pd.Timestamp(year=parsed_ts.year, month=parsed_ts.month, day=1)
    except (ValueError, TypeError):
        return None
    return None


def _parse_number(value: Any) -> float:
    """Strip Indian/Western commas, tabs, and whitespace before converting to float."""
    if value is None:
        return np.nan
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace(",", "").strip()
    if not text or text in ("-", "—", "NA", "N/A", "null"):
        return np.nan
    return float(text)


def parse_single_workbook(xlsx_path: Path) -> pd.DataFrame:
    """Dynamically detect header row (handles merged banners) and parse monthly rows."""
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    target_ws = None
    header_row_idx = None
    headers: list[str] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=20, values_only=True), start=1):
            normed = [_norm_header(c) for c in row]
            has_month = any("month" in h for h in normed)
            has_volume = any("volume" in h for h in normed)
            if has_month and has_volume:
                target_ws = ws
                header_row_idx = r_idx
                headers = normed
                break
        if target_ws is not None:
            break

    if target_ws is None or header_row_idx is None:
        raise ValueError(f"No header row containing 'Month' and 'Volume' in {xlsx_path.name}")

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

    required = {"month", "volume_mn", "value_cr"}
    missing = required - set(col_map)
    if missing:
        raise ValueError(f"Missing required columns {sorted(missing)} in {xlsx_path.name}: {headers}")

    records: list[dict[str, Any]] = []
    for row in target_ws.iter_rows(min_row=header_row_idx + 1, values_only=True):
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue
        month_ts = _parse_month(row[col_map["month"]])
        if month_ts is None:
            continue
        rec: dict[str, Any] = {
            "date": month_ts,
            "month_label": " ".join(str(row[col_map["month"]]).strip().split()),
            "banks_live": _parse_number(row[col_map["banks_live"]]) if "banks_live" in col_map else np.nan,
            "volume_mn": _parse_number(row[col_map["volume_mn"]]),
            "npci_avg_daily_volume_mn": (
                _parse_number(row[col_map["npci_avg_daily_volume_mn"]])
                if "npci_avg_daily_volume_mn" in col_map
                else np.nan
            ),
            "value_cr": _parse_number(row[col_map["value_cr"]]),
            "npci_avg_daily_value_cr": (
                _parse_number(row[col_map["npci_avg_daily_value_cr"]])
                if "npci_avg_daily_value_cr" in col_map
                else np.nan
            ),
            "source_file": xlsx_path.name,
        }
        records.append(rec)

    df = pd.DataFrame(records)
    if df.empty:
        raise ValueError(f"No monthly data rows parsed from {xlsx_path.name}")
    return df


def ingest_all_workbooks(raw_dir: Path) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Ingest and combine all top-level *.xlsx files in data/raw/ and deduplicate by month."""
    xlsx_files = sorted(p for p in raw_dir.glob("*.xlsx") if not p.name.startswith("~$"))
    if not xlsx_files:
        raise FileNotFoundError(f"No .xlsx files found in {raw_dir}")

    frames: list[pd.DataFrame] = []
    manifest: list[dict[str, Any]] = []
    for path in xlsx_files:
        part = parse_single_workbook(path)
        manifest.append(
            {
                "file": path.name,
                "rows": len(part),
                "start": part["date"].min().strftime("%b %Y"),
                "end": part["date"].max().strftime("%b %Y"),
                "has_daily_cols": bool(part["npci_avg_daily_volume_mn"].notna().any()),
            }
        )
        frames.append(part)

    combined = pd.concat(frames, ignore_index=True)
    raw_count = len(combined)

    # Prefer rows that contain NPCI-reported daily average columns on date ties,
    # otherwise retain the latest sorted source file.
    combined["_has_npci_dv"] = combined["npci_avg_daily_volume_mn"].notna().astype(int)
    combined = (
        combined.sort_values(["date", "_has_npci_dv", "source_file"])
        .drop_duplicates(subset=["date"], keep="last")
        .drop(columns=["_has_npci_dv"])
        .sort_values("date")
        .reset_index(drop=True)
    )
    dupes_removed = raw_count - len(combined)

    expected = pd.date_range(combined["date"].min(), combined["date"].max(), freq="MS")
    missing_months = sorted(set(expected) - set(combined["date"]))

    print("=" * 84)
    print("1. RAW WORKBOOK INGESTION & DEDUPLICATION")
    print("=" * 84)
    for item in manifest:
        daily_flag = "yes" if item["has_daily_cols"] else "no"
        print(
            f"  {item['file']:<24} | rows={item['rows']:>2} | "
            f"{item['start']} – {item['end']} | NPCI daily cols: {daily_flag}"
        )
    print(f"\nCombined rows before dedup : {raw_count}")
    print(f"Duplicate months removed   : {dupes_removed}")
    print(f"Unique monthly rows        : {len(combined)}")
    print(f"Missing months in span     : {len(missing_months)}" + (f" ({missing_months})" if missing_months else ""))
    print()

    if missing_months:
        print(f"WARNING: Missing months detected: {[m.strftime('%Y-%m') for m in missing_months]}")

    return combined, manifest


def engineer_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Normalize monthly totals by calendar days, flag partial MTD rows, compute ticket size."""
    out = df.copy()
    out["year"] = out["date"].dt.year
    out["cal_month"] = out["date"].dt.month
    out["days_in_month"] = [
        calendar.monthrange(y, m)[1] for y, m in zip(out["year"], out["cal_month"])
    ]

    # Exact calendar-day normalization
    out["daily_volume_cal_mn"] = out["volume_mn"] / out["days_in_month"]
    out["daily_value_cal_cr"] = out["value_cr"] / out["days_in_month"]

    # Detect partial month-to-date rows using NPCI-reported average daily volume
    has_npci_dv = out["npci_avg_daily_volume_mn"].notna() & (out["npci_avg_daily_volume_mn"] > 0)
    out["implied_days"] = np.where(
        has_npci_dv,
        out["volume_mn"] / out["npci_avg_daily_volume_mn"],
        out["days_in_month"].astype(float),
    )
    out["is_partial_month"] = out["implied_days"] < (out["days_in_month"] - 0.5)
    out["effective_days"] = np.where(
        out["is_partial_month"],
        np.round(out["implied_days"]),
        out["days_in_month"],
    ).astype(int)

    # Equals exact volume / days_in_month for complete months; elapsed-day rate for partial MTD
    out["daily_volume_mn"] = out["volume_mn"] / out["effective_days"]
    out["daily_value_cr"] = out["value_cr"] / out["effective_days"]

    # 1 Crore INR = 10^7 INR; 1 Million txns = 10^6 txns => (Cr / Mn) * 10 = INR / txn
    out["avg_ticket_inr"] = (out["value_cr"] * 10.0) / out["volume_mn"]
    out["log_daily_volume"] = np.log(out["daily_volume_mn"])
    out["log_avg_ticket_inr"] = np.log(out["avg_ticket_inr"])

    out["date_str"] = out["date"].dt.strftime("%Y-%m-%d")
    cols = [
        "date_str",
        "month_label",
        "year",
        "cal_month",
        "days_in_month",
        "implied_days",
        "effective_days",
        "is_partial_month",
        "banks_live",
        "volume_mn",
        "npci_avg_daily_volume_mn",
        "daily_volume_cal_mn",
        "daily_volume_mn",
        "value_cr",
        "npci_avg_daily_value_cr",
        "daily_value_cal_cr",
        "daily_value_cr",
        "avg_ticket_inr",
        "log_daily_volume",
        "log_avg_ticket_inr",
        "source_file",
    ]
    return out, out[cols].rename(columns={"date_str": "date"})


def fit_seasonal_hc3_ols(reg_df: pd.DataFrame, dep_var: str) -> dict[str, Any]:
    """Fit log-linear OLS ~ t_months + C(cal_month) with HC3 robust standard errors."""
    data = reg_df.copy()
    data["t_months"] = (
        (data["year"] - data["year"].iloc[0]) * 12
        + (data["cal_month"] - data["cal_month"].iloc[0])
    ).astype(float)

    formula = f"{dep_var} ~ t_months + C(cal_month)"
    model = smf.ols(formula=formula, data=data).fit(cov_type="HC3")

    b0 = float(model.params["Intercept"])
    se0 = float(model.bse["Intercept"])
    z0 = float(model.tvalues["Intercept"])
    p0 = float(model.pvalues["Intercept"])
    ci0 = model.conf_int().loc["Intercept"]

    b1 = float(model.params["t_months"])
    se1 = float(model.bse["t_months"])
    z1 = float(model.tvalues["t_months"])
    p1 = float(model.pvalues["t_months"])
    ci1 = model.conf_int().loc["t_months"]

    # Smooth seasonally-averaged trend curve isolating the exact t_months compound slope
    fe_mean = float((model.fittedvalues - b1 * data["t_months"]).mean())
    smooth_trend = np.exp(fe_mean + b1 * data["t_months"].to_numpy())

    return {
        "formula": formula,
        "model": model,
        "smooth_trend": smooth_trend,
        "b0": b0,
        "se0": se0,
        "z0": z0,
        "p0": p0,
        "ci0": (float(ci0[0]), float(ci0[1])),
        "b1": b1,
        "se1": se1,
        "z1": z1,
        "p1": p1,
        "ci1": (float(ci1[0]), float(ci1[1])),
        "mom_pct": (np.exp(b1) - 1.0) * 100.0,
        "ann_pct": (np.exp(12.0 * b1) - 1.0) * 100.0,
        "r2": float(model.rsquared),
        "adj_r2": float(model.rsquared_adj),
        "n_obs": int(model.nobs),
    }


def _fmt_p(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def _separate_endpoint_labels(
    y_actual: float,
    y_trend: float,
    y_min: float,
    y_max: float,
    min_frac: float = 0.16,
) -> tuple[float, float, bool]:
    """Ensure direct right-endpoint labels never collide vertically."""
    span = y_max - y_min
    min_gap = span * min_frac
    if abs(y_actual - y_trend) >= min_gap:
        return y_actual, y_trend, False

    mid = 0.5 * (y_actual + y_trend)
    half = 0.5 * min_gap
    if y_actual >= y_trend:
        return mid + half, mid - half, True
    return mid - half, mid + half, True


def _apply_editorial_chrome(
    fig: plt.Figure,
    ax: plt.Axes,
    claim_title: str,
    subtitle: str,
    metadata_block: str,
    takeaway_body: str,
    accent_color: str,
) -> None:
    """Apply unified 5 C's + warm editorial framing (zero chart boxes, hairline footer)."""
    fig.patch.set_facecolor(COLOR_PAPER)
    ax.set_facecolor(COLOR_PAPER)
    fig.subplots_adjust(**AX_MARGINS)

    # Clear: remove top, right, and left spines; retain only thin warm-gray bottom spine
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(COLOR_WARM_GRAY)
    ax.spines["bottom"].set_linewidth(0.9)

    ax.tick_params(
        axis="y",
        length=0,
        pad=9,
        labelsize=9.0,
        colors=COLOR_INK_SECONDARY,
    )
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
    leg = ax.get_legend()
    if leg is not None:
        leg.remove()

    # Claim headline + Cause subtitle (top-left, warm ink hierarchy)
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
        fontweight="normal",
        color=COLOR_INK_SECONDARY,
    )

    # Single crisp horizontal divider separating canvas from borderless footer
    divider = mlines.Line2D(
        [0.060, 0.940],
        [0.155, 0.155],
        transform=fig.transFigure,
        color=COLOR_DIVIDER,
        linewidth=0.9,
        clip_on=False,
    )
    fig.add_artist(divider)

    # Sample & Model metadata (generous line spacing, warm slate)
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

    # Takeaway anchored by small bold accent tag (measured dynamically for clean gap)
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
        fontweight="normal",
        color=COLOR_INK_PRIMARY,
    )


def _format_fy_ticks(ax: plt.Axes, dates: pd.Series) -> None:
    """Place clean non-overlapping ticks at each April FY start plus the final month."""
    fy_ticks = [d for d in dates if d.month == 4]
    if dates.iloc[-1] not in fy_ticks:
        if (dates.iloc[-1] - fy_ticks[-1]).days >= 90:
            fy_ticks.append(dates.iloc[-1])
        else:
            fy_ticks[-1] = dates.iloc[-1]
    ax.set_xticks(fy_ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))


def plot_volume_growth(
    reg_df: pd.DataFrame,
    vol_res: dict[str, Any],
    partial_note: str,
    out_path: Path,
) -> None:
    """Figure 1: Multi-year daily UPI transaction volume growth (accent: #1B3B6F)."""
    dates = reg_df["date"]
    y_actual = reg_df["daily_volume_mn"].to_numpy()
    y_trend = vol_res["smooth_trend"]

    start_val = float(y_actual[0])
    end_val = float(y_actual[-1])
    vol_multiple = end_val / start_val

    # Turning point: Sep 2022 RBI/NPCI UPI Lite & RuPay Credit-on-UPI launch
    tp_rows = reg_df.index[reg_df["date"] == POLICY_DATE]
    tp_idx = int(tp_rows[0]) if len(tp_rows) else len(reg_df) // 4
    tp_date = dates.iloc[tp_idx]
    tp_val = float(y_actual[tp_idx])

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)

    y_low = 0.0
    y_high = np.ceil((max(y_actual.max(), y_trend.max()) + 80.0) / 100.0) * 100.0
    y_vline_top = y_high * 0.87

    # Subtle vertical dotted catalyst hairline (zero arrows, zero boxes)
    ax.plot(
        [tp_date, tp_date],
        [y_low, y_vline_top],
        color=COLOR_WARM_GRAY,
        linestyle=":",
        linewidth=1.0,
        zorder=1,
    )
    # Translucent area fill grounding the focal series
    ax.fill_between(
        dates,
        y_low,
        y_actual,
        color=COLOR_NAVY_ACCENT,
        alpha=0.07,
        linewidth=0,
        zorder=2,
    )
    # Warm-gray baseline trend and focal volume line
    ax.plot(dates, y_trend, color=COLOR_WARM_GRAY, linestyle="--", linewidth=1.8, zorder=3)
    ax.plot(dates, y_actual, color=COLOR_NAVY_ACCENT, linewidth=2.4, zorder=4)

    # Final-month dot and catalyst haloed dot
    ax.plot(
        dates.iloc[-1],
        end_val,
        marker="o",
        markersize=6.5,
        markerfacecolor=COLOR_NAVY_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.6,
        linestyle="None",
        zorder=5,
    )
    ax.plot(
        tp_date,
        tp_val,
        marker="o",
        markersize=8.5,
        markerfacecolor=COLOR_NAVY_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=2.0,
        linestyle="None",
        zorder=6,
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

    # Direct right-endpoint labels with zero leader lines
    x_label_pos = dates.iloc[-1] + pd.Timedelta(days=52)
    y_act_lbl, y_trd_lbl, _ = _separate_endpoint_labels(
        end_val, float(y_trend[-1]), y_low, y_high, min_frac=0.13
    )
    ax.text(
        x_label_pos,
        y_act_lbl,
        f"Actual daily volume\n{end_val:.1f}M/day",
        ha="left",
        va="center",
        fontsize=9.0,
        fontweight=BOLD_WEIGHT,
        color=COLOR_NAVY_ACCENT,
        linespacing=1.28,
        clip_on=False,
    )
    ax.text(
        x_label_pos,
        y_trd_lbl,
        f"HC3 seasonal trend\n+{vol_res['ann_pct']:.1f}%/yr",
        ha="left",
        va="center",
        fontsize=8.5,
        color=COLOR_INK_SECONDARY,
        linespacing=1.28,
        clip_on=False,
    )

    # Borderless catalyst annotation aligned directly beside the vertical dotted hairline
    above_800 = reg_df[reg_df["daily_volume_mn"] >= 800.0]
    milestone_txt = (
        f"crossed 800M/day by {above_800['date'].iloc[0].strftime('%b %Y')}"
        if not above_800.empty
        else f"reached {end_val:.1f}M/day by {dates.iloc[-1].strftime('%b %Y')}"
    )
    ann_x = tp_date + pd.Timedelta(days=34)
    ax.text(
        ann_x,
        y_high * 0.865,
        "Sep 2022 · UPI Lite & RuPay Credit",
        ha="left",
        va="top",
        fontsize=8.8,
        fontweight=BOLD_WEIGHT,
        color=COLOR_NAVY_ACCENT,
    )
    ax.text(
        ann_x,
        y_high * 0.818,
        f"Policy catalyst ({tp_val:.1f}M/day); P2M scale\n{milestone_txt}",
        ha="left",
        va="top",
        fontsize=8.3,
        color=COLOR_INK_SECONDARY,
        linespacing=1.38,
    )

    start_lbl = dates.iloc[0].strftime("%b %Y")
    end_lbl = dates.iloc[-1].strftime("%b %Y")
    claim = (
        f"UPI daily volume grew {vol_multiple:.1f}× (+{vol_res['ann_pct']:.1f}%/yr), "
        f"reaching {end_val:.1f}M/day"
    )
    subtitle = (
        f"Calendar-normalized daily transactions vs. seasonally-adjusted HC3 log-linear trend, "
        f"{start_lbl}–{end_lbl}"
    )
    metadata = (
        f"Sample: {start_lbl}–{end_lbl} (n = {vol_res['n_obs']} complete months; FY22–FY27)  ·  "
        f"Norm: Volume ÷ days_in_month  ·  {partial_note}\n"
        f"Model: log(daily_volume_mn) ~ t_months + C(cal_month)  ·  "
        f"β₁ = {vol_res['b1']:+.5f}/mo (HC3 SE = {vol_res['se1']:.5f}, z = {vol_res['z1']:.2f}, "
        f"{_fmt_p(vol_res['p1'])}, R² = {vol_res['r2']:.3f})"
    )
    takeaway = (
        f"Daily volume compounded +{vol_res['ann_pct']:.1f}%/yr with late-period maturation below the "
        f"constant-rate curve; test quadratic deceleration next."
    )

    _apply_editorial_chrome(
        fig, ax, claim, subtitle, metadata, takeaway, COLOR_NAVY_ACCENT
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)


def plot_ticket_compression(
    reg_df: pd.DataFrame,
    tkt_res: dict[str, Any],
    partial_note: str,
    out_path: Path,
) -> None:
    """Figure 2: Multi-year average UPI ticket size compression in INR (accent: #A63A2B)."""
    dates = reg_df["date"]
    y_actual = reg_df["avg_ticket_inr"].to_numpy()
    y_trend = tkt_res["smooth_trend"]

    start_val = float(y_actual[0])
    end_val = float(y_actual[-1])
    total_pct = (end_val / start_val - 1.0) * 100.0

    trough_idx = int(np.argmin(y_actual))
    trough_date = dates.iloc[trough_idx]
    trough_val = float(y_actual[trough_idx])

    # Turning point: Sep 2022 RBI/NPCI UPI Lite launch
    tp_rows = reg_df.index[reg_df["date"] == POLICY_DATE]
    tp_idx = int(tp_rows[0]) if len(tp_rows) else len(reg_df) // 4
    tp_date = dates.iloc[tp_idx]
    tp_val = float(y_actual[tp_idx])

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=300)

    y_low = np.floor((min(y_actual.min(), y_trend.min()) - 60.0) / 100.0) * 100.0
    y_high = np.ceil((max(y_actual.max(), y_trend.max()) + 70.0) / 100.0) * 100.0
    y_span = y_high - y_low
    y_vline_top = y_high - y_span * 0.08

    # Subtle vertical dotted catalyst hairline (zero arrows, zero boxes)
    ax.plot(
        [tp_date, tp_date],
        [y_low, y_vline_top],
        color=COLOR_WARM_GRAY,
        linestyle=":",
        linewidth=1.0,
        zorder=1,
    )
    # Translucent area fill grounding the focal series
    ax.fill_between(
        dates,
        y_low,
        y_actual,
        color=COLOR_CRIMSON_ACCENT,
        alpha=0.07,
        linewidth=0,
        zorder=2,
    )
    # Warm-gray baseline trend and focal ticket-size line
    ax.plot(dates, y_trend, color=COLOR_WARM_GRAY, linestyle="--", linewidth=1.8, zorder=3)
    ax.plot(dates, y_actual, color=COLOR_CRIMSON_ACCENT, linewidth=2.4, zorder=4)

    # Final-month dot and catalyst haloed dot
    ax.plot(
        dates.iloc[-1],
        end_val,
        marker="o",
        markersize=6.5,
        markerfacecolor=COLOR_CRIMSON_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=1.6,
        linestyle="None",
        zorder=5,
    )
    ax.plot(
        tp_date,
        tp_val,
        marker="o",
        markersize=8.5,
        markerfacecolor=COLOR_CRIMSON_ACCENT,
        markeredgecolor=COLOR_PAPER,
        markeredgewidth=2.0,
        linestyle="None",
        zorder=6,
    )

    ax.set_ylim(y_low, y_high)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"₹{v:,.0f}"))
    ax.set_ylabel(
        "Average ticket size (INR / transaction)",
        fontsize=9.3,
        color=COLOR_INK_SECONDARY,
        labelpad=10,
    )

    span_days = (dates.iloc[-1] - dates.iloc[0]).days
    pad_left = pd.Timedelta(days=int(span_days * 0.025))
    pad_right = pd.Timedelta(days=int(span_days * 0.020))
    ax.set_xlim(dates.iloc[0] - pad_left, dates.iloc[-1] + pad_right)
    _format_fy_ticks(ax, dates)

    # Direct right-endpoint labels with programmatic separation and zero leader lines
    x_label_pos = dates.iloc[-1] + pd.Timedelta(days=52)
    y_act_lbl, y_trd_lbl, _ = _separate_endpoint_labels(
        end_val, float(y_trend[-1]), y_low, y_high, min_frac=0.13
    )
    ax.text(
        x_label_pos,
        y_act_lbl,
        f"Avg. ticket size\n₹{end_val:,.0f}",
        ha="left",
        va="center",
        fontsize=9.0,
        fontweight=BOLD_WEIGHT,
        color=COLOR_CRIMSON_ACCENT,
        linespacing=1.28,
        clip_on=False,
    )
    ax.text(
        x_label_pos,
        y_trd_lbl,
        f"HC3 seasonal trend\n{tkt_res['ann_pct']:+.1f}%/yr",
        ha="left",
        va="center",
        fontsize=8.5,
        color=COLOR_INK_SECONDARY,
        linespacing=1.28,
        clip_on=False,
    )

    # Borderless catalyst annotation aligned directly beside the vertical dotted hairline
    ann_x = tp_date + pd.Timedelta(days=34)
    ax.text(
        ann_x,
        y_vline_top - y_span * 0.005,
        "Sep 2022 · UPI Lite launch",
        ha="left",
        va="top",
        fontsize=8.8,
        fontweight=BOLD_WEIGHT,
        color=COLOR_CRIMSON_ACCENT,
    )
    ax.text(
        ann_x,
        y_vline_top - y_span * 0.052,
        f"Small-value P2M rails (₹{tp_val:,.0f}) drove\n"
        f"compression to ₹{trough_val:,.0f} trough in {trough_date.strftime('%b %Y')}",
        ha="left",
        va="top",
        fontsize=8.3,
        color=COLOR_INK_SECONDARY,
        linespacing=1.38,
    )

    start_lbl = dates.iloc[0].strftime("%b %Y")
    end_lbl = dates.iloc[-1].strftime("%b %Y")
    claim = (
        f"UPI avg. ticket fell {abs(total_pct):.1f}% ({tkt_res['ann_pct']:+.1f}%/yr) "
        f"from ₹{start_val:,.0f} to ₹{end_val:,.0f}"
    )
    subtitle = (
        f"Implied INR per transaction (Value in Cr × 10 ÷ Volume in Mn) vs. seasonally-adjusted HC3 trend, "
        f"{start_lbl}–{end_lbl}"
    )
    metadata = (
        f"Sample: {start_lbl}–{end_lbl} (n = {tkt_res['n_obs']} complete months; FY22–FY27)  ·  "
        f"Ticket = Value (Cr) × 10 ÷ Volume (Mn)  ·  {partial_note}\n"
        f"Model: log(avg_ticket_inr) ~ t_months + C(cal_month)  ·  "
        f"β₁ = {tkt_res['b1']:+.5f}/mo (HC3 SE = {tkt_res['se1']:.5f}, z = {tkt_res['z1']:.2f}, "
        f"{_fmt_p(tkt_res['p1'])}, R² = {tkt_res['r2']:.3f})"
    )
    takeaway = (
        f"Seasonality controls isolate a tight {tkt_res['ann_pct']:+.1f}%/yr decline "
        f"(R² = {tkt_res['r2']:.3f}), confirming deep retail P2M penetration."
    )

    _apply_editorial_chrome(
        fig, ax, claim, subtitle, metadata, takeaway, COLOR_CRIMSON_ACCENT
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)


def print_focused_hc3_summary(label: str, res: dict[str, Any]) -> None:
    """Print concise HC3 regression summary highlighting Intercept and t_months."""
    print(f"--- {label} ---")
    print(f"Formula       : {res['formula']} (11 calendar-month controls; ref: Jan)")
    print(f"Observations  : {res['n_obs']} | Covariance: HC3 | R²: {res['r2']:.4f} | Adj. R²: {res['adj_r2']:.4f}")
    print(
        f"{'Term':<12} {'Coef':>10} {'HC3 SE':>10} {'z':>8} {'p-value':>12} "
        f"{'95% CI Low':>12} {'95% CI High':>12}"
    )
    print("-" * 82)
    print(
        f"{'Intercept':<12} {res['b0']:>10.5f} {res['se0']:>10.5f} {res['z0']:>8.2f} "
        f"{res['p0']:>12.3e} {res['ci0'][0]:>12.5f} {res['ci0'][1]:>12.5f}"
    )
    print(
        f"{'t_months':<12} {res['b1']:>10.6f} {res['se1']:>10.6f} {res['z1']:>8.2f} "
        f"{res['p1']:>12.3e} {res['ci1'][0]:>12.6f} {res['ci1'][1]:>12.6f}"
    )
    print(
        f"Derived rate  : MoM = {res['mom_pct']:+.2f}% | Annualized = {res['ann_pct']:+.2f}% | "
        f"Trend p = {_fmt_p(res['p1'])}\n"
    )


def print_latest_month_stats(df: pd.DataFrame) -> None:
    """Print stats for latest complete month (with MoM & YoY) and partial MTD month."""
    print("=" * 84)
    print("5. LATEST MONTH STATISTICS")
    print("=" * 84)

    complete = df[~df["is_partial_month"]].copy().reset_index(drop=True)
    latest_comp = complete.iloc[-1]
    prev_comp = complete.iloc[-2] if len(complete) >= 2 else None
    yoy_date = latest_comp["date"] - pd.DateOffset(years=1)
    yoy_match = complete[complete["date"] == yoy_date]
    yoy_comp = yoy_match.iloc[0] if not yoy_match.empty else None

    print(
        f"Latest COMPLETE month: {latest_comp['month_label']} "
        f"({int(latest_comp['days_in_month'])} calendar days)"
    )
    vol_mom = (latest_comp["volume_mn"] / prev_comp["volume_mn"] - 1.0) * 100.0 if prev_comp is not None else np.nan
    dv_mom = (latest_comp["daily_volume_mn"] / prev_comp["daily_volume_mn"] - 1.0) * 100.0 if prev_comp is not None else np.nan
    val_mom = (latest_comp["value_cr"] / prev_comp["value_cr"] - 1.0) * 100.0 if prev_comp is not None else np.nan
    dval_mom = (latest_comp["daily_value_cr"] / prev_comp["daily_value_cr"] - 1.0) * 100.0 if prev_comp is not None else np.nan
    tkt_mom = (latest_comp["avg_ticket_inr"] / prev_comp["avg_ticket_inr"] - 1.0) * 100.0 if prev_comp is not None else np.nan

    dv_yoy = (latest_comp["daily_volume_mn"] / yoy_comp["daily_volume_mn"] - 1.0) * 100.0 if yoy_comp is not None else np.nan
    dval_yoy = (latest_comp["daily_value_cr"] / yoy_comp["daily_value_cr"] - 1.0) * 100.0 if yoy_comp is not None else np.nan
    tkt_yoy = (latest_comp["avg_ticket_inr"] / yoy_comp["avg_ticket_inr"] - 1.0) * 100.0 if yoy_comp is not None else np.nan

    print(f"  Total Volume (Mn)          : {latest_comp['volume_mn']:,.2f} ({vol_mom:+.2f}% MoM)")
    print(
        f"  Avg Daily Volume (Mn/day)  : {latest_comp['daily_volume_mn']:,.2f} "
        f"({dv_mom:+.2f}% MoM | {dv_yoy:+.2f}% YoY vs {yoy_comp['month_label']})"
    )
    print(f"  Total Value (INR Cr)       : {latest_comp['value_cr']:,.2f} ({val_mom:+.2f}% MoM)")
    print(
        f"  Avg Daily Value (Cr/day)   : {latest_comp['daily_value_cr']:,.2f} "
        f"({dval_mom:+.2f}% MoM | {dval_yoy:+.2f}% YoY)"
    )
    print(
        f"  Average Ticket Size (INR)  : ₹{latest_comp['avg_ticket_inr']:,.2f} "
        f"({tkt_mom:+.2f}% MoM | {tkt_yoy:+.2f}% YoY)"
    )

    latest_raw = df.iloc[-1]
    if bool(latest_raw["is_partial_month"]):
        dv_vs_comp = (latest_raw["daily_volume_mn"] / latest_comp["daily_volume_mn"] - 1.0) * 100.0
        dval_vs_comp = (latest_raw["daily_value_cr"] / latest_comp["daily_value_cr"] - 1.0) * 100.0
        tkt_vs_comp = (latest_raw["avg_ticket_inr"] / latest_comp["avg_ticket_inr"] - 1.0) * 100.0
        print(
            f"\nLatest RAW (PARTIAL MTD) month: {latest_raw['month_label']} "
            f"(~{int(latest_raw['effective_days'])}/{int(latest_raw['days_in_month'])} elapsed days; "
            f"excluded from OLS regressions)"
        )
        print(f"  Cumulative MTD Volume (Mn) : {latest_raw['volume_mn']:,.2f}")
        print(
            f"  MTD Daily Volume (Mn/day)  : {latest_raw['daily_volume_mn']:,.2f} "
            f"(NPCI: {latest_raw['npci_avg_daily_volume_mn']:,.4f}; {dv_vs_comp:+.2f}% vs {latest_comp['month_label']})"
        )
        print(
            f"  Naive Vol / {int(latest_raw['days_in_month'])} Cal Days    : "
            f"{latest_raw['daily_volume_cal_mn']:,.2f} [DO NOT USE — partial month!]"
        )
        print(f"  Cumulative MTD Value (Cr)  : {latest_raw['value_cr']:,.2f}")
        print(
            f"  MTD Daily Value (Cr/day)   : {latest_raw['daily_value_cr']:,.2f} "
            f"(NPCI: {latest_raw['npci_avg_daily_value_cr']:,.4f}; {dval_vs_comp:+.2f}% vs {latest_comp['month_label']})"
        )
        print(
            f"  MTD Avg Ticket Size (INR)  : ₹{latest_raw['avg_ticket_inr']:,.2f} "
            f"({tkt_vs_comp:+.2f}% vs {latest_comp['month_label']}; early-month salary/EMI bias)"
        )


def main() -> None:
    raw_df, _ = ingest_all_workbooks(RAW_DIR)
    df, csv_df = engineer_features(raw_df)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    csv_df.to_csv(OUT_CSV, index=False)

    partial_rows = df[df["is_partial_month"]]
    complete_rows = df[~df["is_partial_month"]].copy().reset_index(drop=True)

    print("=" * 84)
    print("2. PANEL COVERAGE & PARTIAL-MONTH DIAGNOSTIC")
    print("=" * 84)
    print(f"Full date range       : {df['date'].iloc[0].strftime('%b %Y')} – {df['date'].iloc[-1].strftime('%b %Y')} ({len(df)} total rows)")
    print(
        f"Complete full months  : {len(complete_rows)} "
        f"({complete_rows['date'].iloc[0].strftime('%b %Y')} – {complete_rows['date'].iloc[-1].strftime('%b %Y')})"
    )
    if not partial_rows.empty:
        for _, row in partial_rows.iterrows():
            print(
                f"FLAGGED PARTIAL MONTH : {row['month_label']} — "
                f"implied {row['implied_days']:.2f} / {int(row['days_in_month'])} elapsed days "
                f"(naive /{int(row['days_in_month'])} = {row['daily_volume_cal_mn']:.2f}M/day vs "
                f"NPCI {row['npci_avg_daily_volume_mn']:.2f}M/day). Retained in CSV, excluded from OLS."
            )
        p0 = partial_rows.iloc[0]
        partial_note = (
            f"Excluded partial {p0['date'].strftime('%b %Y')} MTD "
            f"({int(p0['effective_days'])}/{int(p0['days_in_month'])}d)."
        )
    else:
        partial_note = "No partial months detected."
    print(f"Saved cleaned CSV     : {OUT_CSV}\n")

    print("=" * 84)
    print("3. CALENDAR-DAY NORMALIZATION CHECK (SELECTED SHORT MONTHS)")
    print("=" * 84)
    for label in ("February-2025", "February-2026", "November-2025", "November-2026"):
        hits = complete_rows.index[complete_rows["month_label"] == label]
        if len(hits) and hits[0] > 0:
            cur = complete_rows.iloc[hits[0]]
            prev = complete_rows.iloc[hits[0] - 1]
            raw_mom = (cur["volume_mn"] / prev["volume_mn"] - 1.0) * 100.0
            day_mom = (cur["daily_volume_mn"] / prev["daily_volume_mn"] - 1.0) * 100.0
            print(
                f"  {cur['month_label']:<14} ({int(cur['days_in_month'])}d vs {prev['month_label']} {int(prev['days_in_month'])}d): "
                f"raw MoM {raw_mom:+.2f}%  ->  daily MoM {day_mom:+.2f}%"
            )
    print()

    # HC3 Log-Linear OLS with Calendar-Month Seasonality Controls
    vol_res = fit_seasonal_hc3_ols(complete_rows, "log_daily_volume")
    tkt_res = fit_seasonal_hc3_ols(complete_rows, "log_avg_ticket_inr")

    print("=" * 84)
    print("4. HC3 LOG-LINEAR OLS REGRESSIONS WITH SEASONALITY CONTROLS")
    print("=" * 84)
    print_focused_hc3_summary("Model A: Daily Volume (log_daily_volume)", vol_res)
    print_focused_hc3_summary("Model B: Average Ticket Size (log_avg_ticket_inr)", tkt_res)

    print_latest_month_stats(df)

    # Export 300-DPI 5 C's figures
    fig1_path = FIG_DIR / "01_upi_volume_growth.png"
    fig2_path = FIG_DIR / "02_upi_ticket_compression.png"
    plot_volume_growth(complete_rows, vol_res, partial_note, fig1_path)
    plot_ticket_compression(complete_rows, tkt_res, partial_note, fig2_path)

    print("\n" + "=" * 84)
    print("6. GENERATED FIGURES (300 DPI · EDITORIAL 5 C'S)")
    print("=" * 84)
    print(f"Selected font : {SELECTED_FONT} (bold weight: {BOLD_WEIGHT})")
    for note in FONT_SELECTION_NOTES:
        print(f"  - {note}")
    print(f"Outputs:")
    print(f"  - {fig1_path}")
    print(f"  - {fig2_path}")


if __name__ == "__main__":
    main()
