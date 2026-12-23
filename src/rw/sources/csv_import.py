import csv
from decimal import Decimal

from rw.config import ROOT
from rw.sources.base import Observation, Result, clock


def read(name):
    path = ROOT / "imports" / name
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def checked(name, required):
    good, gaps = [], []
    for line, row in enumerate(read(name), 2):
        missing = [column for column in required if not (row.get(column) or "").strip()]
        link = row.get("source_url") or row.get("set_url") or ""
        if missing or not link.startswith("https://"):
            gaps.append(f"{name} แถว {line}: ขาด {', '.join(missing) or 'ลิงก์แหล่งข้อมูล'}")
        else:
            good.append(row)
    return good, gaps


def set_closes():
    rows, gaps = checked("set_close.csv", ["date", "close", "previous_close", "change", "source_name", "source_url"])
    wrong = [row for row in rows if Decimal(row["previous_close"]) + Decimal(row["change"]) != Decimal(row["close"])]
    return [row for row in rows if row not in wrong], gaps + [f"set_close.csv วันที่ {row['date']}: ราคาปิดก่อนหน้าบวกส่วนต่างไม่เท่ากับราคาปิด จึงไม่ใช้แถวนี้" for row in wrong]


def fetch(until):
    result = Result()
    rows, gaps = checked("economy.csv", ["key", "metric", "period", "value", "unit", "source_name", "source_url", "published_at"])
    result.gaps += gaps
    for row in rows:
        result.observations.append(
            Observation(
                key=row["key"],
                label=row["metric"],
                value=row["value"],
                unit=row["unit"],
                period=row["period"],
                source=row["source_name"],
                url=row["source_url"],
                published_at=f"{row['published_at']}T00:00:00+07:00",
                previous=row.get("previous_value") or None,
            )
        )
    rows, gaps = set_closes()
    result.gaps += gaps
    usable = [row for row in rows if row["date"] < until.date().isoformat()]
    if usable:
        row = max(usable, key=lambda r: r["date"])
        result.observations.append(Observation("px.^SET.BK", "SET Index", row["close"], "index", row["date"], row["source_name"], row["source_url"], previous=row["previous_close"], price_type="official_close", price_time=clock(row["date"], "^SET.BK"), change=row["change"]))
    rows, gaps = checked("calendar.csv", ["date", "event", "country", "source_name", "source_url"])
    result.gaps += gaps
    for number, row in enumerate(rows, 1):
        if row["date"] < until.date().isoformat():
            continue
        result.observations.append(
            Observation(
                key=f"cal.{number}",
                label=f"กำหนดการ: {row['event']} ({row['country']})",
                value=f"{row['date']} {row.get('time_bkk') or ''}".strip(),
                unit="",
                period=row["date"],
                source=row["source_name"],
                url=row["source_url"],
                value_type="date",
            )
        )
    return result
