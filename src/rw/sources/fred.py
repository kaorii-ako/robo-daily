import csv
import io
from concurrent.futures import ThreadPoolExecutor

from rw.config import load
from rw.sources.base import Observation, Result, SourceUnavailable, clock, get


def series(name):
    text = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={name}").text
    return [(row[0], float(row[1])) for row in list(csv.reader(io.StringIO(text)))[1:] if row[1] not in ("", ".")]


def fetch(until):
    book, result = load("instruments")["fred"], Result()
    with ThreadPoolExecutor(5) as pool:
        jobs = {name: pool.submit(series, name) for name in [*book, "DGS10"]}
    for name, job in jobs.items():
        try:
            data = job.result()
        except Exception as error:
            result.gaps.append(f"FRED: {name} ({str(error)[:80]})")
            continue
        if name == "DGS10":
            result.points += [{"series": "ust.10y", "day": d, "value": v, "volume": None} for d, v in data[-260:] if d < until.date().isoformat()]
            continue
        spec = book[name]
        if spec.get("yoy"):
            by_day = dict(data)
            data = [(d, round((v / by_day[p] - 1) * 100, 2)) for d, v in data[-14:] if (p := f"{int(d[:4]) - 1}{d[4:]}") in by_day]
        else:
            data = [(d, v) for d, v in data if d < until.date().isoformat()]
            if "key" not in spec:
                result.points += [{"series": f"fred.{name}", "day": d, "value": v, "volume": None} for d, v in data[-120:]]
        value, previous = data[-1], data[-2]
        price = {"price_type": "official_close", "price_time": clock(value[0], spec["key"])} if "key" in spec else {}
        result.observations.append(
            Observation(
                key=spec.get("key", f"fred.{name}"),
                label=spec["label"],
                value=str(value[1]),
                unit=spec["unit"],
                period=value[0][:7] if name in ("UNRATE", "CPIAUCSL", "PCEPILFE") else value[0],
                source="fred",
                url=f"https://fred.stlouisfed.org/series/{name}",
                previous=str(previous[1]),
                **price,
            )
        )
    if not result.observations:
        raise SourceUnavailable("FRED ไม่ส่งข้อมูลกลับมา")
    return result
