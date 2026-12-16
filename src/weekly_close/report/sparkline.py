"""Word-sized price charts: an inline SVG line for a table row.

A sparkline shows the trend and range of a series at a glance, next to the
numbers it belongs to. It is plain SVG (no script, no image file), so it
works in the desktop page, the web edition and print, and it takes its
colour from the page's ``--up`` / ``--down`` variables.
"""
from __future__ import annotations

from collections.abc import Sequence

from markupsafe import Markup, escape

WIDTH = 100
HEIGHT = 24
PAD = 2.0
MAX_POINTS = 60


def _downsample(values: Sequence[float], max_points: int = MAX_POINTS) -> list[float]:
    """Every n-th value, always keeping the first and the last."""
    values = list(values)
    if len(values) <= max_points:
        return values
    step = (len(values) - 1) / (max_points - 1)
    return [values[round(index * step)] for index in range(max_points)]


def sparkline_points(values: Sequence[float], width: int = WIDTH, height: int = HEIGHT) -> list[tuple[float, float]]:
    """SVG coordinates for ``values`` (top is the highest close)."""
    values = [float(value) for value in _downsample(values)]
    if len(values) < 2:
        return []
    low, high = min(values), max(values)
    spread = high - low or 1.0
    x_step = (width - 2 * PAD) / (len(values) - 1)
    return [
        (round(PAD + index * x_step, 1), round(height - PAD - (value - low) / spread * (height - 2 * PAD), 1))
        for index, value in enumerate(values)
    ]


def sparkline_svg(
    closes: Sequence[float] | None, label: str = "", width: int = WIDTH, height: int = HEIGHT
) -> Markup:
    """An inline SVG sparkline, or an empty string with fewer than two closes.

    ``label`` is read out by screen readers, e.g. "ABC.ST, last 6 months".
    ``width`` and ``height`` size a larger trend line, such as a stock card's.
    """
    points = sparkline_points(closes or [], width, height)
    if not points:
        return Markup("")
    first, last = float(closes[0]), float(closes[-1])
    css = "up" if last > first else "down" if last < first else "flat"
    path = " ".join(f"{x:g},{y:g}" for x, y in points)
    end_x, end_y = points[-1]
    # A larger trend line stretches to its container's width.
    stretch = ' preserveAspectRatio="none"' if (width, height) != (WIDTH, HEIGHT) else ""
    return Markup(
        f'<svg class="spark {css}" width="{width}" height="{height}" viewBox="0 0 {width} {height}"{stretch} '
        f'role="img" aria-label="{escape(label)}">'
        f'<polyline points="{path}" fill="none" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{end_x:g}" cy="{end_y:g}" r="2"/></svg>'
    )
