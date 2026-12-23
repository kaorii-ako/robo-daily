import re
from bisect import bisect_left
from datetime import date, datetime
from statistics import median

from sqlalchemy import select

from rw import history
from rw.accounts import now, stamp
from rw.config import load, today
from rw.db import PastCase, PastReturn, PastSet, Weight
from rw.facts import source_for, thai_date
from rw.groups import group, holdings
from rw.sources.base import get

SEARCH = "https://www.federalregister.gov/api/v1/documents.json"
FILED = re.compile(r"Filed (\d{1,2}-\d{1,2}-\d{2});\s*(\d{1,2}:\d{2} [ap]m)")
SPANS = {21: "1 เดือน", 63: "3 เดือน", 126: "6 เดือน", 252: "1 ปี"}
ENOUGH = 5


def matches(spec, fetch=get):
    asked = {
        "per_page": 200, "order": "oldest", "conditions[agencies][]": spec["search"]["agency"], "conditions[type][]": "RULE", "conditions[term]": spec["search"]["term"],
        "conditions[publication_date][gte]": spec["search"]["from"], "fields[]": ["title", "publication_date", "document_number", "html_url", "action", "raw_text_url"],
    }
    answer = fetch(SEARCH, params=asked).json()
    if answer["count"] > asked["per_page"]:
        raise LookupError("ผลค้นหาเกินหนึ่งหน้า รายการจึงไม่ครบ")
    days = {}
    for row in answer["results"]:
        if not re.search(spec["title"], row["title"], re.I) or not re.search(spec["action"], row["action"] or "", re.I):
            continue
        stamped = FILED.search(fetch(row["raw_text_url"]).text)
        public = datetime.strptime(f"{stamped[1]} {stamped[2]}", "%m-%d-%y %I:%M %p") if stamped else datetime.fromisoformat(row["publication_date"] + "T23:59")
        days.setdefault(public.date(), []).append((public, row))
    return [(max(p for p, _ in rows), [r for _, r in rows]) for _, rows in sorted(days.items())]


def save(db, key, fetch=get):
    if db.scalar(select(PastSet).where(PastSet.key == key)):
        raise LookupError("กติกาและรายการของชุดนี้บันทึกไปแล้ว เปลี่ยนไม่ได้")
    spec, moment = load("past_events")[key], stamp(now())
    listed = matches(spec, fetch)
    made = PastSet(key=key, title_th=spec["title_th"], rule_json={k: spec[k] for k in ("rule_th", "search", "title", "action", "nodes", "event")}, saved_at=moment)
    db.add(made)
    db.flush()
    for public, rows in listed:
        first = rows[0]
        source = source_for(db, "Federal Register", first["html_url"], moment, first["publication_date"])
        db.add(PastCase(set_id=made.id, key=first["document_number"], name_th=" / ".join(r["title"] for r in rows), public_at=public.isoformat(), source_id=source.id))
    db.commit()
    return made


def start_after(days, public):
    moment = datetime.fromisoformat(public)
    first = bisect_left(days, str(moment.date()))
    if first < len(days) and days[first] == str(moment.date()) and moment.hour >= 16:
        first += 1
    return first


def weights_of(db, name):
    return None if group(name)["proxy"].get("symbol") else {s: h.weight for s, h in holdings(name, db.scalars(select(Weight)).all()).items()}


def calculate(db, key):
    found = db.scalar(select(PastSet).where(PastSet.key == key))
    for name in found.rule_json["nodes"]:
        node, against = history.series(name, weights_of(db, name)), group(name)["benchmark"]
        other = history.read(against)
        days = sorted(node.keys() & other.keys())
        for case in db.scalars(select(PastCase).where(PastCase.set_id == found.id, PastCase.removed_reason.is_(None))):
            first = start_after(days, case.public_at)
            for span in SPANS:
                if first + span >= len(days) or days[0] > case.public_at[:10] or db.get(PastReturn, (case.id, name, span)):
                    continue
                begin, end = days[first], days[first + span]
                db.add(PastReturn(case_id=case.id, node=name, days=span, starts_on=begin, ends_on=end, node_return=node[end] / node[begin] - 1, benchmark=against, benchmark_return=other[end] / other[begin] - 1, computed_at=stamp(now())))
    db.commit()


def apart(rows):
    count, last = 0, ""
    for row in sorted(rows, key=lambda r: r.starts_on):
        if row.starts_on >= last:
            count, last = count + 1, row.ends_on
    return count


def summary(rows):
    relative = [r.node_return - r.benchmark_return for r in rows]
    if apart(rows) < ENOUGH:
        return None
    return {"median": median(relative), "low": min(relative), "high": max(relative), "fell": sum(r < 0 for r in relative) / len(relative)}


def pct(value):
    return f"{value:+.1%}"


def shown(db, event_slug=None):
    for found in db.scalars(select(PastSet)):
        if event_slug and found.rule_json["event"] != event_slug:
            continue
        cases = db.scalars(select(PastCase).where(PastCase.set_id == found.id).order_by(PastCase.public_at)).all()
        tables = []
        for name in found.rule_json["nodes"]:
            rows = {(r.case_id, r.days): r for r in db.scalars(select(PastReturn).where(PastReturn.case_id.in_([c.id for c in cases]), PastReturn.node == name))}
            totals = []
            for span, label in SPANS.items():
                have = [r for (_, d), r in rows.items() if d == span]
                made = summary(have)
                totals.append({"span": label, "count": len(have), "apart": apart(have), **({"text": f"ค่ากลาง {pct(made['median'])} ต่ำสุด {pct(made['low'])} สูงสุด {pct(made['high'])} แย่กว่าหุ้นโลก {made['fell']:.0%}"} if made else {"text": f"แสดงเป็นตัวอย่างเท่านั้น เพราะมีช่วงที่ไม่ทับกันเพียง {apart(have)} ครั้ง"})})
            tables.append({
                "name": group(name)["name_th"], "now_weights": not group(name)["proxy"].get("symbol"), "currency": group(name)["proxy"]["currency"], "totals": totals,
                "cases": [{"name": c.name_th, "url": source.url, "public": thai_date(date.fromisoformat(c.public_at[:10])), "removed": c.removed_reason, "cells": [pct(rows[(c.id, d)].node_return - rows[(c.id, d)].benchmark_return) if (c.id, d) in rows else "ยังไม่ครบ" if c.public_at[:10] > str(today().replace(year=today().year - 2)) else "ไม่มีราคา" for d in SPANS]} for c in cases for source in [source_of(db, c)]],
            })
        yield {"title": found.title_th, "rule": found.rule_json["rule_th"], "saved_at": found.saved_at, "count": len(cases), "spans": list(SPANS.values()), "tables": tables}


def source_of(db, case):
    from rw.db import Source

    return db.get(Source, case.source_id)
