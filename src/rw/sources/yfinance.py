from datetime import datetime, time, timedelta

import yfinance

from rw.config import load
from rw.sources.base import Observation, Result, SourceUnavailable, now


def instruments():
    book = load("instruments")
    for group, spec in book["groups"].items():
        for symbol, label in spec["items"].items():
            yield symbol, label, group, spec


def page(symbol):
    return f"https://finance.yahoo.com/quote/{symbol}"


def closed_sessions(history, market, until):
    history = history.dropna(subset=["Close"])
    if history.empty:
        return history
    if market == "ALWAYS":
        return history[[stamp.date() < until.date() for stamp in history.index]]
    hour, minute = map(int, load("instruments")["close_times"][market].split(":"))
    done = [datetime.combine(s.date(), time(hour, minute), s.tzinfo) + timedelta(minutes=15) <= until for s in history.index]
    return history[done]


def fill_last(history, ticker, market):
    if market == "ALWAYS" or history.empty or history.Close.iloc[-1] == history.Close.iloc[-1]:
        return history
    about = ticker.get_history_metadata()
    at = about.get("regularMarketTime")
    if hasattr(at, "date") and at.date() == history.index[-1].date() and at.time() >= time.fromisoformat(load("instruments")["close_times"][market]):
        history.loc[history.index[-1], "Close"] = about["regularMarketPrice"]
    return history


def closing(stamp, market):
    hour = load("instruments")["close_times"][market]
    return datetime.combine(stamp.date(), time.fromisoformat(hour), stamp.tzinfo).isoformat() if hasattr(stamp, "date") else f"{stamp}T{hour}:00+07:00"


def kind(market, history):
    if market == "ALWAYS":
        return {"price_type": "delayed", "price_time": now().isoformat(timespec="seconds")}
    return {"price_type": "official_close", "price_time": closing(history.index[-1], market)}


def fetch_one(symbol, market):
    ticker = yfinance.Ticker(symbol)
    history = ticker.history(period="3mo", auto_adjust=True)
    history = fill_last(history, ticker, market)
    previous = None
    if len(history) == 1:
        try:
            previous = float(ticker.info["regularMarketPreviousClose"])
        except Exception:
            previous = None
    return history, previous


def fetch(until):
    from concurrent.futures import ThreadPoolExecutor

    result, entries, last_only = Result(), list(instruments()), []
    with ThreadPoolExecutor(8) as pool:
        jobs = [(entry, pool.submit(fetch_one, entry[0], entry[3]["market"])) for entry in entries]
    for (symbol, label, _, spec), job in jobs:
        try:
            history, previous = job.result()
            history = closed_sessions(history, spec["market"], until)
            if history.empty and previous and spec["market"] == "BK":
                last_only.append((symbol, label, spec, previous))
                continue
            if history.empty:
                raise SourceUnavailable("ไม่มีราคาปิดล่าสุด")
        except Exception as error:
            result.gaps.append(f"Yahoo Finance: {label} ({str(error)[:80]})")
            continue
        days = [(stamp.date().isoformat(), float(row.Close), float(row.Volume) if row.Volume == row.Volume else None) for stamp, row in history.iterrows()]
        result.points += [{"series": f"px.{symbol}", "day": d, "value": v, "volume": q} for d, v, q in days]
        if len(days) > 1:
            previous = days[-2][1]
        as_of = days[-1][0]
        result.observations.append(
            Observation(
                key=f"px.{symbol}",
                label=label,
                value=repr(round(days[-1][1], 4)),
                unit=spec["unit"],
                period=as_of,
                source="yfinance",
                url=page(symbol),
                previous=repr(round(previous, 4)) if previous else None,
                **kind(spec["market"], history),
            )
        )
        if len(days) == 1:
            result.gaps.append(f"Yahoo Finance: {label} มีเพียงราคาล่าสุด ยังวาดกราฟไม่ได้")
    thai_days = [p["day"] for p in result.points if p["series"] == "px.PTT.BK"]
    for symbol, label, spec, previous in last_only:
        if not thai_days:
            result.gaps.append(f"Yahoo Finance: {label} ไม่ทราบวันที่ของราคาปิด")
            continue
        result.points.append({"series": f"px.{symbol}", "day": thai_days[-1], "value": previous, "volume": None})
        result.observations.append(
            Observation(f"px.{symbol}", label, repr(round(previous, 4)), spec["unit"], thai_days[-1], "yfinance", page(symbol), price_type="official_close", price_time=closing(thai_days[-1], "BK"))
        )
        result.gaps.append(f"Yahoo Finance: {label} มีเพียงราคาปิดล่าสุด ยังคำนวณการเปลี่ยนแปลงและวาดกราฟไม่ได้")
    if not result.observations:
        raise SourceUnavailable("Yahoo Finance ไม่ส่งข้อมูลกลับมา")
    return result
