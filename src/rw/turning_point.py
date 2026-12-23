from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Settings:
    window: int = 15
    peak_lookback: int = 120
    min_days_down: int = 10
    min_drawdown: float = 0.08
    min_drop_in_sigmas: float = 1.5
    sigma_days_cap: int = 20
    slowing_days: int = 3
    turned_days: int = 3
    max_days_to_flat: float = 10.0
    memory_days: int = 20
    sigma_window: int = 60
    min_history: int = 60


def derivatives(close, window):
    y = np.log(np.asarray(close, dtype=float))
    if len(y) < window:
        raise ValueError("not enough prices")
    if not np.isfinite(y).all():
        raise ValueError("prices must be positive and complete")
    t = np.arange(-window + 1, 1, dtype=float)
    weights = np.linalg.pinv(np.column_stack([np.ones(window), t, t**2]))
    views = np.lib.stride_tricks.sliding_window_view(y, window)
    slope = np.full(len(y), np.nan)
    curvature = np.full(len(y), np.nan)
    slope[window - 1 :] = views @ weights[1]
    curvature[window - 1 :] = 2 * (views @ weights[2])
    return slope, curvature


def analyse(close, settings=Settings()):
    s = settings
    close = np.asarray(close, dtype=float)
    slope, curvature = derivatives(close, s.window)
    returns = np.diff(np.log(close), prepend=np.log(close[0]))
    rows = []
    last_fall = None
    low_after_signal = None
    for i in range(len(close)):
        row = {
            "state": "not_enough_data",
            "days_down": 0,
            "drawdown": 0.0,
            "slope": slope[i],
            "curvature": curvature[i],
            "days_to_flat": None,
        }
        rows.append(row)
        if i < max(s.window + s.slowing_days, s.min_history, s.sigma_window):
            continue
        start = max(0, i - s.peak_lookback + 1)
        segment = close[start : i + 1]
        peak = start + len(segment) - 1 - int(np.argmax(segment[::-1]))
        days_down = i - peak
        drawdown = close[i] / close[peak] - 1
        sigma = returns[i - s.sigma_window + 1 : i + 1].std(ddof=1)
        needed = max(s.min_drawdown, s.min_drop_in_sigmas * sigma * np.sqrt(min(max(days_down, 1), s.sigma_days_cap)))
        real_fall = days_down >= s.min_days_down and -drawdown >= needed
        if real_fall:
            last_fall = i
        recent_fall = last_fall is not None and i - last_fall <= s.memory_days
        row.update(days_down=days_down, drawdown=drawdown)
        recent = slope[i - s.slowing_days : i + 1]
        to_flat = -slope[i] / curvature[i] if slope[i] < 0 < curvature[i] else None
        slowing = (
            real_fall
            and to_flat is not None
            and to_flat <= s.max_days_to_flat
            and bool(np.all(np.diff(recent) > 0))
        )
        turned = recent_fall and bool(np.all(slope[i - s.turned_days + 1 : i + 1] > 0))
        if low_after_signal is not None and close[i] < low_after_signal * (1 - sigma):
            row["state"] = "signal_failed"
            low_after_signal = None
        elif turned:
            row["state"] = "turned_up"
        elif slowing:
            row["state"] = "slowing"
            row["days_to_flat"] = float(to_flat)
            if low_after_signal is None:
                low_after_signal = close[peak : i + 1].min()
        elif real_fall and slope[i] < 0:
            row["state"] = "falling"
        elif real_fall:
            row["state"] = "flat_or_unclear"
        else:
            row["state"] = "no_fall"
        if not recent_fall:
            low_after_signal = None
    return rows


def new_events(rows, state="slowing", cooldown=20):
    events = []
    for i in range(1, len(rows)):
        if rows[i]["state"] == state and rows[i - 1]["state"] != state:
            if not events or i - events[-1] > cooldown:
                events.append(i)
    return events
