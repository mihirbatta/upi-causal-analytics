"""Shared bold Swiss editorial plotting style, font resolver, and layout helpers."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.font_manager as fm
import matplotlib.lines as mlines
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from fontTools.ttLib import TTFont

COLOR_PAPER = "#FFFFFF"
COLOR_INK_PRIMARY = "#0B1220"
COLOR_INK_SECONDARY = "#475569"
COLOR_GRAY = "#CBD5E1"
COLOR_DIVIDER = "#E2E8F0"
COLOR_COBALT = "#1D4ED8"
COLOR_VERMILION = "#DC2626"

FIG_SIZE = (12.0, 7.2)
SINGLE_AX_MARGINS = dict(left=0.095, right=0.780, top=0.760, bottom=0.235)
REQUIRED_GLYPHS = ("₹", "×", "÷", "β", "₁", "₂", "²", "–", "→", "Δ")
FONT_PRIORITY = ("Noto Sans", "IBM Plex Sans", "Inter", "Roboto", "Liberation Sans", "FreeSans", "DejaVu Sans")


def select_editorial_font() -> tuple[str, int | str]:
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
        reg_ok, bold_w = False, None
        for w, path in sorted(faces, key=lambda x: x[0]):
            try:
                cmap = TTFont(path, fontNumber=0).getBestCmap() or {}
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
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": [SELECTED_FONT, "DejaVu Sans"],
    "axes.unicode_minus": False,
    "savefig.dpi": 300,
})


def fmt_p(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def separate_labels(ys: list[float], min_gap: float, y_lo: float, y_hi: float) -> list[float]:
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


def style_axis(ax: plt.Axes, y_pad: int = 10, tick_size: float = 9.0) -> None:
    ax.set_facecolor(COLOR_PAPER)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(COLOR_GRAY)
    ax.spines["bottom"].set_linewidth(1.0)
    ax.tick_params(axis="y", length=0, pad=y_pad, labelsize=tick_size, colors=COLOR_INK_SECONDARY)
    ax.tick_params(axis="x", length=3.5, width=0.9, pad=6, color=COLOR_GRAY, labelcolor=COLOR_INK_SECONDARY, labelsize=tick_size)
    ax.grid(False)


def format_fy_ticks(ax: plt.Axes, dates: pd.Series) -> None:
    fy_ticks = [d for d in dates if d.month == 4]
    if dates.iloc[-1] not in fy_ticks:
        if (dates.iloc[-1] - fy_ticks[-1]).days >= 90:
            fy_ticks.append(dates.iloc[-1])
        else:
            fy_ticks[-1] = dates.iloc[-1]
    ax.set_xticks(fy_ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))


def add_header_and_footer(
    fig: plt.Figure, claim: str, subtitle: str, meta_line: str, takeaway: str, accent_color: str,
    claim_size: float = 19.2,
) -> None:
    fig.patch.set_facecolor(COLOR_PAPER)
    fig.add_artist(mlines.Line2D(
        [0.060, 0.127], [0.960, 0.960], transform=fig.transFigure,
        color=accent_color, linewidth=4.2, solid_capstyle="butt", clip_on=False,
    ))
    fig.text(0.060, 0.933, claim, ha="left", va="top", fontsize=claim_size, fontweight=BOLD_WEIGHT, color=COLOR_INK_PRIMARY)
    fig.text(0.060, 0.858, subtitle, ha="left", va="top", fontsize=10.5, color=COLOR_INK_SECONDARY)
    fig.add_artist(mlines.Line2D(
        [0.060, 0.940], [0.145, 0.145], transform=fig.transFigure,
        color=COLOR_DIVIDER, linewidth=1.0, clip_on=False,
    ))
    fig.text(0.060, 0.119, meta_line, ha="left", va="top", fontsize=8.5, color=COLOR_INK_SECONDARY)
    tag = fig.text(0.060, 0.068, "Takeaway", ha="left", va="top", fontsize=9.0, fontweight=BOLD_WEIGHT, color=accent_color)
    fig.canvas.draw()
    tag_bbox = tag.get_window_extent(fig.canvas.get_renderer()).transformed(fig.transFigure.inverted())
    fig.text(tag_bbox.x1 + 0.011, 0.068, takeaway, ha="left", va="top", fontsize=9.0, color=COLOR_INK_PRIMARY)


def apply_single_panel_chrome(
    fig: plt.Figure, ax: plt.Axes, claim: str, subtitle: str, meta_line: str, takeaway: str, accent_color: str,
    claim_size: float = 19.2,
) -> None:
    fig.subplots_adjust(**SINGLE_AX_MARGINS)
    style_axis(ax, y_pad=10, tick_size=9.2)
    add_header_and_footer(fig, claim, subtitle, meta_line, takeaway, accent_color, claim_size=claim_size)


def save_figure(fig: plt.Figure, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, facecolor=COLOR_PAPER)
    plt.close(fig)
