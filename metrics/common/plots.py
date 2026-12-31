"""Metrics graphs. Blocking, so call these in a thread."""

import math
from io import BytesIO

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties, findfont, get_font
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MaxNLocator

# The graph is laid out in pixels on a 1280x720 picture and saved at twice that size
WIDTH, HEIGHT = 1280, 720
SCALE = 2
PX = 0.72  # one layout pixel in points, the unit matplotlib uses for line widths and font sizes

# Edges of the plot area, measured from the bottom left corner
PLOT_BOTTOM = 60
PLOT_RIGHT = 1230
PLOT_RIGHT_TWO_AXES = 1160  # leaves room for the numbers on the right
MIN_LEFT_MARGIN = 50

BACKGROUND = "#111111"
INK = "#f2f5fa"
TICK_FONT = 12.3

# (axis reaches at least, divide by, suffix)
SUFFIXES = ((1e12, 1e12, "T"), (1e9, 1e9, "B"), (1e6, 1e6, "M"), (1e4, 1e3, "k"))


def drawable(text: str) -> str:
    """Drop characters the font has no shape for, such as emoji, and stop "$" from starting math mode."""
    font = get_font(findfont(FontProperties()))
    kept = "".join(char for char in text if font.get_char_index(ord(char))).strip()
    return kept.replace("$", r"\$") or "Balance"


def dotted(width: float) -> tuple:
    """Dashes and gaps of equal length, at least 3 pixels long."""
    dash = max(width, 3) / width
    return (0, (dash, dash))


def new_figure() -> tuple[Figure, Axes]:
    fig = Figure(figsize=(WIDTH / 100, HEIGHT / 100), dpi=100 * SCALE, facecolor=BACKGROUND)
    FigureCanvasAgg(fig)
    return fig, fig.add_axes((0, 0, 1, 1), facecolor="none")


def style_axes(ax: Axes) -> None:
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, colors=INK, labelsize=TICK_FONT * PX)
    ax.tick_params(axis="x", pad=3 * PX)
    ax.tick_params(axis="y", pad=1.5 * PX)


def number_formatter(limit: float, gap: float) -> FuncFormatter:
    """Label a whole axis with one suffix, using just enough decimals to tell the ticks apart."""
    divisor, suffix = next(((div, suf) for reach, div, suf in SUFFIXES if limit >= reach), (1, ""))
    places = max(0, 2 - math.floor(math.log10(gap / divisor)))

    def label(value: float, position: int) -> str:
        number = round(value / divisor, places)
        if number == 0:
            return "0"
        text = f"{number:.{places}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text + suffix

    return FuncFormatter(label)


def fit_values(ax: Axes, values: np.ndarray) -> None:
    """Fit the y axis to the values with a little room above and below."""
    if not np.isfinite(values).any():
        return
    low, high = np.nanmin(values), np.nanmax(values)
    room = (high - low) / 18 or 1
    ax.set_ylim(low - room, high + room)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=10, steps=[1, 2, 5, 10]))
    ticks = ax.get_yticks()
    ax.yaxis.set_major_formatter(number_formatter(max(abs(low - room), abs(high + room)), ticks[1] - ticks[0]))


def match_ticks(ax: Axes, twin: Axes) -> None:
    """Put the right axis's numbers on the left axis's grid lines, so both share one grid."""
    low, high = ax.get_ylim()
    twin_low, twin_high = twin.get_ylim()
    ratio = (twin_high - twin_low) / (high - low)
    ticks = [twin_low + (tick - low) * ratio for tick in ax.get_yticks() if low <= tick <= high]
    twin.set_yticks(ticks)
    twin.yaxis.set_major_formatter(number_formatter(max(abs(twin_low), abs(twin_high)), ticks[1] - ticks[0]))


def fit_times(ax: Axes, times: pd.DatetimeIndex) -> None:
    """Label the x axis with dates, or with clock times when the ticks are less than a day apart."""
    ax.set_xlim(times[0], times[-1])
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(tz=times.tz, minticks=4, maxticks=9))
    start, end = ax.get_xlim()
    ticks = [tick for tick in ax.get_xticks() if start <= tick <= end]
    moments = [mdates.num2date(tick, tz=times.tz) for tick in ticks]
    show_clock = any(moment.hour or moment.minute for moment in moments)

    labels = []
    previous = None
    for moment in moments:
        if show_clock:
            text = moment.strftime("%I:%M %p" if moment.minute else "%I %p").lstrip("0")
            second_line = moment.strftime("%b %d")
        else:
            text = moment.strftime("%b %d")
            second_line = moment.strftime("%Y")
        labels.append(text if second_line == previous else f"{text}\n{second_line}")
        previous = second_line
    ax.set_xticks(ticks, labels=labels)


def place_axes(axes: list[Axes], extra_left: float, right: float, top: float) -> float:
    """Size the plot area so the left numbers fit beside it. Returns its left edge."""
    renderer = axes[0].figure.canvas.get_renderer()
    left = max(MIN_LEFT_MARGIN, axes[0].yaxis.get_tightbbox(renderer).width / SCALE + extra_left)
    for ax in axes:
        ax.set_position((left / WIDTH, PLOT_BOTTOM / HEIGHT, (right - left) / WIDTH, (top - PLOT_BOTTOM) / HEIGHT))
    return left


def add_legend(fig: Figure, lines: list[Line2D], x: float, y: float, anchor: str, font: float) -> None:
    fig.legend(
        handles=lines,
        loc=anchor,
        bbox_to_anchor=(x / WIDTH, y / HEIGHT),
        ncols=len(lines),
        frameon=False,
        labelcolor=INK,
        fontsize=(font + 0.3) * PX,
        # These are multiples of the font size
        handlelength=30 / font,
        handletextpad=6.5 / font,
        columnspacing=10 / font,
        borderpad=0,
        borderaxespad=0,
    )


def to_png(fig: Figure) -> bytes:
    buffer = BytesIO()
    fig.savefig(buffer, format="png")
    return buffer.getvalue()


def render_bank_plot(
    plot_df: pd.DataFrame,
    main_column: str,
    rolling_column: str,
    rolling_color: str = "#15FF00",
) -> bytes:
    fig, ax = new_figure()
    times = pd.DatetimeIndex(plot_df["Date"])
    values = plot_df[[main_column, rolling_column]].to_numpy(dtype=float)
    title = drawable(main_column)
    lines = [
        *ax.plot(
            times, values[:, 0], color="#5865F2", linewidth=1.8 * PX, linestyle=dotted(1.8), alpha=0.55, label=title
        ),
        *ax.plot(times, values[:, 1], color=rolling_color, linewidth=3 * PX, label=rolling_column),
    ]

    style_axes(ax)
    ax.grid(axis="y", color="#283442", linewidth=PX)
    fit_times(ax, times)
    fit_values(ax, values)

    top = 640
    left = place_axes([ax], extra_left=37, right=PLOT_RIGHT, top=top)
    middle = (top + PLOT_BOTTOM) / 2 / HEIGHT
    fig.text(12 / WIDTH, middle, title, rotation=90, ha="center", va="center", color=INK, fontsize=14 * PX)
    add_legend(fig, lines, left + 5, 681, "center left", 14)
    return to_png(fig)


def render_member_plot(
    plot_df: pd.DataFrame,
    dataset_label: str,
    rolling_column: str,
    rolling_color: str,
) -> bytes:
    return render_bank_plot(plot_df, dataset_label, rolling_column, rolling_color)


def render_performance_plot(
    plot_df: pd.DataFrame,
    dataset_label: str,
    rolling_column: str,
) -> bytes:
    return render_bank_plot(plot_df, dataset_label, rolling_column)


def find_small_metrics(values: pd.DataFrame) -> list[str]:
    """Metrics whose highest value is under a tenth of the biggest one's, which need their own axis."""
    peaks = values.max().dropna()
    biggest = max([*peaks, 0]) or 1
    return [str(key) for key, peak in peaks.items() if biggest / (peak if peak > 0 else 1) > 10]


def render_multi_metric_plot(
    df: pd.DataFrame,
    metric_keys: list[str],
    metric_map: dict[str, tuple[str, str]],
    rolling_window: int,
) -> bytes:
    """
    Render a multi-series plot with multiple metrics on the same graph.
    Uses dual y-axes when metric scales differ significantly.

    Args:
        df: DataFrame with datetime index and metric columns.
        metric_keys: List of column names to plot.
        metric_map: Dict mapping column names to (label, color) tuples.
        rolling_window: Window size for rolling average.

    Returns:
        PNG image bytes of the rendered graph.
    """
    values = df[[key for key in metric_keys if key in df.columns]].astype(float)
    small = find_small_metrics(values)
    smooth = values
    if 1 < rolling_window <= len(values):
        smooth = values.rolling(window=rolling_window, min_periods=1).mean()

    fig, ax = new_figure()
    twin = ax.twinx() if small else None
    lines = []
    for key in values.columns:
        label, color = metric_map.get(key, (key, "#5865F2"))
        target = twin if key in small else ax
        label += " (right)" if key in small else ""
        target.plot(values.index, values[key], color=color, linewidth=1.2 * PX, linestyle=dotted(1.2), alpha=0.4)
        lines += target.plot(values.index, smooth[key], color=color, linewidth=2.5 * PX, label=label)

    style_axes(ax)
    ax.grid(axis="y", color="white", alpha=0.1, linewidth=PX)
    fit_times(ax, values.index)
    fit_values(ax, values.drop(columns=small).to_numpy())
    axes, right = [ax], PLOT_RIGHT
    if twin:
        style_axes(twin)
        fit_values(twin, values[small].to_numpy())
        match_ticks(ax, twin)
        axes, right = [ax, twin], PLOT_RIGHT_TWO_AXES

    left = place_axes(axes, extra_left=11, right=right, top=623)
    add_legend(fig, lines, (left + PLOT_RIGHT) / 2, 692, "center", 12)
    return to_png(fig)
