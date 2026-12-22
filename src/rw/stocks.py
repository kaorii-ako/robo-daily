import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from statistics import median

import numpy as np

from rw import snapshot
from rw.checks import advice
from rw.config import load, settings
from rw.turning_point import analyse, new_events

MARKET = "^GSPC"
CURRENCY = {"BK": "บาท", "TO": "ดอลลาร์แคนาดา", "L": "เพนซ์อังกฤษ", "T": "เยน", "AX": "ดอลลาร์ออสเตรเลีย", "JO": "เซนต์แอฟริกาใต้", "ST": "โครนาสวีเดน"}
TIPS = re.compile(r"\b(buy|sell|undervalued|overvalued|price target|target|upside|picks?|dip|retire|stocks? to)\b", re.I)


def themes():
    return {key: value for key, value in load("themes").items() if key != "checked"}


def slug(symbol):
    return re.sub(r"[^A-Za-z0-9]", "-", symbol)


def currency(symbol):
    return CURRENCY.get(symbol.rpartition(".")[2], "ดอลลาร์สหรัฐ") if "." in symbol else "ดอลลาร์สหรัฐ"


def measure(closes, volumes):
    prices = np.array([v for _, v in closes])
    rows = analyse(prices)
    last, moves = rows[-1], np.diff(prices) / prices[:-1]
    held = next((n for n, row in enumerate(reversed(rows)) if row["state"] != last["state"]), len(rows))
    usual = np.mean([v for v in volumes[-21:-1] if v] or [0])
    window = prices[-120:]
    peak = len(prices) - 1 - int(np.argmax(window[::-1]))
    return {
        "closes": closes[-130:], "last": float(prices[-1]), "day": closes[-1][0], "move": float(moves[-1] * 100),
        "unusual": float(abs(moves[-1]) / (np.std(moves[-61:-1], ddof=1) or 1)), "volume": float(volumes[-1] / usual) if usual else None,
        "state": last["state"], "held": held, "days_down": len(prices) - 1 - peak, "drawdown": float((prices[-1] / prices[peak] - 1) * 100),
        "peak_day": closes[peak][0], "peak": float(prices[peak]), "slope": float(last["slope"]), "curvature": float(last["curvature"]),
    }


def signals(series, ahead=(5, 10, 20)):
    found = {"slowing": [], "turned_up": [], "falling": [], "ordinary": []}
    for closes in series:
        prices = np.array([v for _, v in closes])
        rows = analyse(prices)
        fresh = {state: set(new_events(rows, state)) for state in ("slowing", "turned_up")}
        for i in range(int(len(prices) * 0.7), len(prices) - max(ahead)):
            result = [prices[i + n] / prices[i] - 1 for n in ahead] + [prices[i + 1 : i + 21].min() < prices[max(0, i - 119) : i + 1].min()]
            found["ordinary"].append(result)
            if rows[i]["state"] == "falling":
                found["falling"].append(result)
            for state, days in fresh.items():
                if i in days:
                    found[state].append(result)
    return {
        name: {"count": len(rows), "up": [round(100 * sum(r[n] > 0 for r in rows) / len(rows)) for n in range(len(ahead))],
               "median": round(100 * median(r[len(ahead) - 1] for r in rows), 1), "new_low": round(100 * sum(bool(r[-1]) for r in rows) / len(rows))}
        for name, rows in found.items() if rows
    }


def turned(stock):
    return stock["state"] in ("slowing", "turned_up") and stock["drawdown"] <= -8


def score(symbol, stock, publishers, noted, weight):
    best = settings()["relevance"]["weights"]
    parts = {
        "move": best["move"] * min(1, stock["unusual"] / 2),
        "volume": best["volume"] * min(1, (stock["volume"] or 0) / 2),
        "turn": best["turn"] if turned(stock) and stock["held"] <= 3 else 0,
        "news": best["news"] * min(1, publishers / 5),
        "event": best["event"] if noted else 0,
        "reach": best["reach"] * (1 if symbol.endswith(".BK") else min(1, weight / 10)),
    }
    return {name: round(value, 1) for name, value in parts.items()}


def choose(scored, homes):
    rules, used, picks = settings()["relevance"], {}, []
    for symbol, parts in sorted(scored.items(), key=lambda item: -sum(item[1].values())):
        total = sum(parts.values())
        if total < rules["minimum"] or len(picks) == rules["stories"]:
            break
        if used.get(homes[symbol], 0) < rules["per_theme"]:
            used[homes[symbol]] = used.get(homes[symbol], 0) + 1
            picks.append({"symbol": symbol, "score": round(total, 1), "parts": parts})
    return picks


def about(title, symbol, name):
    return bool(re.search(rf"\b({re.escape(symbol.split('.')[0])}|(?i:{re.escape(name.split()[0])}))\b", title))


def headlines(symbol, name, start, until):
    import yfinance

    found = []
    for item in yfinance.Ticker(symbol).get_news(count=60):
        body = item.get("content") or {}
        if not body.get("pubDate") or not body.get("canonicalUrl"):
            continue
        when = datetime.fromisoformat(body["pubDate"].replace("Z", "+00:00"))
        if start <= when <= until and about(body["title"], symbol, name) and body["canonicalUrl"]["url"].startswith("https://"):
            found.append({"at": when.isoformat(), "source": body["provider"]["displayName"], "title": body["title"][:200], "url": body["canonicalUrl"]["url"]})
    return found


def earnings(symbol):
    import yfinance

    ticker = yfinance.Ticker(symbol)
    table = ticker.quarterly_income_stmt
    rows = []
    for name, label in (("Total Revenue", "รายได้"), ("Net Income", "กำไรสุทธิ")):
        if name not in table.index:
            continue
        line = {stamp.date(): float(value) for stamp, value in table.loc[name].dropna().items()}
        if not line:
            continue
        last = max(line)
        before = next((v for d, v in line.items() if abs((last - d).days - 365) < 20), None)
        rows.append({"label": label, "period": last.isoformat(), "value": line[last], "before": before})
    return {"currency": ticker.info.get("financialCurrency") or "", "rows": rows}


def quiet(job, *args):
    try:
        return job(*args)
    except Exception:
        return None


def collect(day):
    import yfinance

    book = themes()
    homes, weights, label = {}, {}, {}
    for key, theme in book.items():
        for symbol, spec in theme["stocks"].items():
            homes.setdefault(symbol, key)
            label[symbol] = spec["name"]
            weights[symbol] = max(weights.get(symbol, 0), spec["weight"])
    wanted = sorted({*homes, *(t["etf"] for t in book.values() if t["etf"]), MARKET})
    raw = yfinance.download(wanted, period="6y", auto_adjust=True, progress=False, threads=4)
    raw = raw[raw.index.date < day]
    series, stocks, missing = {}, {}, []
    for symbol in wanted:
        frame = raw.xs(symbol, axis=1, level=1).dropna(subset=["Close"])
        closes = [[stamp.date().isoformat(), float(value)] for stamp, value in frame["Close"].items()]
        if len(closes) < 80 or (day - datetime.fromisoformat(closes[-1][0]).date()).days > 5:
            missing.append(symbol)
            continue
        series[symbol] = closes
        stocks[symbol] = measure(closes, [float(v or 0) for v in frame["Volume"].fillna(0)])
    if not stocks:
        raise LookupError("ไม่ได้รับราคาหุ้นเลย")
    until = datetime.combine(day, time(8), timezone(timedelta(hours=7)))
    members = [s for s in homes if s in stocks]
    with ThreadPoolExecutor(6) as pool:
        news = dict(zip(members, pool.map(lambda s: quiet(headlines, s, label[s], until - timedelta(days=10), until) or [], members)))
    recent = (until - timedelta(hours=36)).isoformat()
    notes = load("stock_notes").get(day, {})
    scored = {s: score(s, stocks[s], len({n["source"] for n in news[s] if n["at"] >= recent}), bool(notes.get(s, {}).get("event")), weights[s]) for s in members}
    picks = choose(scored, homes)
    with ThreadPoolExecutor(5) as pool:
        money = dict(zip([p["symbol"] for p in picks], pool.map(lambda p: quiet(earnings, p["symbol"]), picks)))
    data = {
        "stocks": stocks, "missing": [s for s in missing if s in homes], "picks": picks, "earnings": money, "backtest": signals([series[s] for s in members]),
        "news": {s: [n for n in items if not TIPS.search(n["title"]) and not advice(n["title"])][:6] for s, items in news.items()},
    }
    snapshot.write(day, "stocks.json", data)
    return data


def since(stocks, symbol, start):
    closes = stocks[symbol]["closes"]
    first = next((v for d, v in reversed(closes) if d <= start), None)
    return (closes[-1][1] / first - 1) * 100 if first else None


def split(data, symbol, etf):
    stock = data["stocks"][symbol]
    if not etf or etf not in data["stocks"] or symbol.endswith(".BK"):
        return None
    market, theme = since(data["stocks"], MARKET, stock["peak_day"]), since(data["stocks"], etf, stock["peak_day"])
    if market is None or theme is None:
        return None
    return {"market": market, "theme": theme - market, "own": stock["drawdown"] - theme}


def breadth(data, theme):
    known = {s: data["stocks"][s] for s in theme["stocks"] if s in data["stocks"]}
    ranked = sorted(known, key=lambda s: -known[s]["move"])
    states = {name: sum(1 for s in known.values() if group(s) == name) for name in ("falling", "slowing", "turned_up", "none")}
    return {"ranked": ranked, "states": states, "median": median(s["move"] for s in known.values()), "up": sum(s["move"] > 0 for s in known.values()),
            "total": len(theme["stocks"]), "missing": [s for s in theme["stocks"] if s not in known]}


def group(stock):
    if stock["state"] in ("slowing", "turned_up"):
        return stock["state"] if turned(stock) else "none"
    return "falling" if stock["state"] in ("falling", "signal_failed", "flat_or_unclear") else "none"
