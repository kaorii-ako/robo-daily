import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import yfinance

from rw.config import data_dir, today
from rw.groups import group, groups


def folder():
    made = data_dir() / "history"
    made.mkdir(exist_ok=True)
    return made


def without_slips(closes):
    days, dropped = sorted(closes), []
    for before, day, after in zip(days, days[1:], days[2:]):
        a, b, c = closes[before], closes[day], closes[after]
        if abs(b / a - 1) > 0.25 and abs(b / c - 1) > 0.25 and abs(c / a - 1) < 0.10:
            dropped.append(day)
    return {d: p for d, p in closes.items() if d not in dropped}, dropped


def fetch(symbol):
    table = yfinance.Ticker(symbol).history(period="max", auto_adjust=True, timeout=20)
    if table.empty:
        raise LookupError(f"ไม่มีราคาย้อนหลังของ {symbol}")
    closes = {str(day.date()): float(price) for day, price in table["Close"].dropna().items() if price > 0 and day.date() < today()}
    closes, dropped = without_slips(closes)
    (folder() / f"{symbol}.json").write_text(json.dumps({"symbol": symbol, "source": "Yahoo Finance", "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"), "dropped": dropped, "closes": closes}))
    return len(closes)


def symbols():
    found = set()
    for spec in groups().values():
        found |= {spec["proxy"]["symbol"]} if spec["proxy"].get("symbol") else set(spec["holdings"]["symbols"])
        found |= {spec["benchmark"]} if spec.get("benchmark") else set()
    return sorted(found)


def update():
    def one(symbol):
        try:
            return symbol, fetch(symbol), None
        except Exception as error:
            return symbol, 0, str(error)[:120] or type(error).__name__

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, symbols()))


def read(symbol):
    path = folder() / f"{symbol}.json"
    if not path.exists():
        raise LookupError(f"ยังไม่มีราคาย้อนหลังของ {symbol} ให้รัน rw history ก่อน")
    return json.loads(path.read_text())["closes"]


def series(name, weights=None):
    proxy = group(name)["proxy"]
    if proxy.get("symbol"):
        return read(proxy["symbol"])
    if not weights:
        raise LookupError(f"{group(name)['name_th']} ต้องใช้น้ำหนักหุ้น")
    rows = {s: read(s) for s in weights}
    days, total = sorted(set.intersection(*(set(r) for r in rows.values()))), sum(weights.values())
    level, made = 100.0, {days[0]: 100.0}
    for before, day in zip(days, days[1:]):
        level *= 1 + sum(w / total * (rows[s][day] / rows[s][before] - 1) for s, w in weights.items())
        made[day] = level
    return made


def weekly(closes, until=None):
    weeks = {}
    for day, price in sorted(closes.items()):
        if until is None or day <= str(until):
            weeks[date.fromisoformat(day).isocalendar()[:2]] = (day, price)
    rows = list(weeks.values())
    last = until or today()
    if rows and date.fromisoformat(rows[-1][0]).isocalendar()[:2] == last.isocalendar()[:2] and last.weekday() < 5:
        rows.pop()
    return rows
