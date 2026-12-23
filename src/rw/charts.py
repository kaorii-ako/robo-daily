from html import escape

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

