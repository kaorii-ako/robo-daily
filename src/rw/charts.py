from datetime import date
from html import escape

import numpy as np

from rw.facts import thai_date


def line(points, unit="%", title=""):
    width, height, left, right, top, bottom = 720, 320, 56, 88, 16, 40
    values = [v for _, v in points]
    low, high = min(values), max(values)
    pad = (high - low) * 0.12 or 1
    low, high = low - pad, high + pad

    def x(i):
        return left + i * (width - left - right) / (len(points) - 1)

    def y(v):
        return top + (high - v) * (height - top - bottom) / (high - low)

    path = " ".join(f"{'M' if i == 0 else 'L'}{x(i):.1f},{y(v):.1f}" for i, (_, v) in enumerate(points))
    parts = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" font-family="inherit" font-size="13">']
    for step in range(4):
        v = low + (high - low) * (step + 0.5) / 4
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#eaebf1"/>')
        parts.append(f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end" fill="#4f5661">{v:,.1f}</text>')
    for i, anchor in ((0, "start"), (len(points) // 2, "middle"), (len(points) - 1, "end")):
        parts.append(f'<text x="{x(i):.1f}" y="{height - 8}" text-anchor="{anchor}" fill="#4f5661">{thai_date(points[i][0])}</text>')
    end_x, end_y = x(len(points) - 1), y(values[-1])
    parts.append(f'<path d="{path}" fill="none" stroke="#245bff" stroke-width="2.5" stroke-linejoin="round"/>')
    parts.append(f'<circle cx="{end_x:.1f}" cy="{end_y:.1f}" r="4.5" fill="#245bff" stroke="#fff" stroke-width="2"/>')
    parts.append(f'<text x="{end_x + 10:.1f}" y="{end_y + 5:.1f}" fill="#101e3a" font-weight="600" font-size="15">{values[-1]:,.2f}{unit}</text></svg>')
    return "".join(parts)


def spark(points):
    values = [v for _, v in points]
    low, high = min(values), max(values)
    size = (high - low) or 1
    path = " ".join(f"{'M' if i == 0 else 'L'}{i * 116 / (len(values) - 1) + 2:.1f},{34 - (v - low) / size * 30:.1f}" for i, v in enumerate(values))
    return f'<svg class="spark" viewBox="0 0 120 38" aria-hidden="true"><path d="{path}" fill="none" stroke="#245bff" stroke-width="2" stroke-linejoin="round"/></svg>'


def turning(points, peak_day, title, window=15):
    width, height, left, right, top, bottom = 720, 340, 64, 28, 34, 40
    points = points[-120:]
    values = [v for _, v in points]
    logs, days = np.log(values[-window:]), np.arange(-window + 1, 1)
    fitted = np.exp(np.polyval(np.polyfit(days, logs, 2), days))
    low, high = min(min(values), fitted.min()), max(max(values), fitted.max())
    pad = (high - low) * 0.1 or 1
    low, high = low - pad, high + pad

    def x(i):
        return left + i * (width - left - right) / (len(points) - 1)

    def y(v):
        return top + (high - v) * (height - top - bottom) / (high - low)

    def trace(pairs):
        return " ".join(f"{'M' if n == 0 else 'L'}{x(i):.1f},{y(v):.1f}" for n, (i, v) in enumerate(pairs))

    start = len(points) - window
    parts = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" font-family="inherit" font-size="13">']
    for step in range(4):
        v = low + (high - low) * (step + 0.5) / 4
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#eaebf1"/><text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end" fill="#4f5661">{v:,.0f}</text>')
    for i, anchor in ((0, "start"), (len(points) // 2, "middle"), (len(points) - 1, "end")):
        parts.append(f'<text x="{x(i):.1f}" y="{height - 10}" text-anchor="{anchor}" fill="#4f5661">{thai_date(date.fromisoformat(points[i][0]))}</text>')
    parts.append(f'<rect x="{x(start):.1f}" y="{top}" width="{x(len(points) - 1) - x(start):.1f}" height="{height - top - bottom}" fill="#eaf2ff"/>')
    parts.append(f'<path d="{trace(enumerate(values))}" fill="none" stroke="#245bff" stroke-width="2.5" stroke-linejoin="round"/>')
    parts.append(f'<path d="{trace(zip(range(start, len(points)), fitted))}" fill="none" stroke="#101e3a" stroke-width="2.5" stroke-dasharray="6 5"/>')
    peak = next((i for i, (d, _) in enumerate(points) if d == peak_day), None)
    if peak is not None:
        anchor = "start" if peak < len(points) / 2 else "end"
        parts.append(f'<circle cx="{x(peak):.1f}" cy="{y(values[peak]):.1f}" r="5" fill="#101e3a"/><text x="{x(peak):.1f}" y="{y(values[peak]) - 11:.1f}" text-anchor="{anchor}" fill="#101e3a" font-weight="600">จุดสูงสุด</text>')
    parts.append(f'<circle cx="{x(len(points) - 1):.1f}" cy="{y(values[-1]):.1f}" r="5" fill="#245bff" stroke="#fff" stroke-width="2"/></svg>')
    return "".join(parts)
