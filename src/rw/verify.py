import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from rw.brief import domain, published
from rw.config import ROOT, load, settings

RANK = {"primary": 3, "news": 2, "weak": 1, "unknown": 1, "none": 0}
STEPS = ("bot.policy_rate", "fred.DFEDTARL", "fred.DFEDTARU")
PRIMARY_FEEDS = ("treasury", "fred")
ORDER = ("confirmed", "single_source", "unverified", "conflict")


def tier(url):
    host = domain(url or "")
    for name, sites in load("source_quality").items():
        if any(host == site or host.endswith("." + site) for site in sites):
            return name
    return "unknown" if host else "none"


def best(links):
    return max(links, key=lambda link: RANK[tier(link["url"])], default=None)


def claim_rows(parsed):
    counts = defaultdict(int)
    for number, claim in enumerate(parsed["claims"], 1):
        link = best(claim["links"])
        if claim["key"]:
            counts[claim["key"]] += 1
        repeat = f".{counts[claim['key']]}" if counts[claim["key"]] > 1 else ""
        yield {
            "key": f"brief.{claim['key']}{repeat}" if claim["key"] else f"brief.{claim['section']}.{number}",
            "match": claim["key"], "label": claim["label"], "kind": "briefing", "value_type": claim["value_type"], "value": claim["value"],
            "unit": claim["unit"], "previous": None, "period": claim["period"], "moment": claim["moment"], "section": claim["section"],
            "source_name": link["name"] or domain(link["url"]) if link else "บรีฟเช้า ไม่ระบุแหล่งที่มา",
            "source_url": link["url"] if link else None, "published_at": published(link["url"]) if link else None,
            "notes": claim["notes"], "rough": claim["rough"], "tier": tier(link["url"]) if link else "none",
        }


def evidence_rows():
    with open(ROOT / "imports" / "evidence.csv", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def history(points):
    series = defaultdict(list)
    for point in points:
        series[point["series"]].append((point["day"], point["value"]))
    for key, days in series.items():
        days.sort()
        for number, (day, value) in enumerate(days):
            yield key, day, value
            if key.startswith("px.") and number:
                yield "mv." + key[3:], day, (value / days[number - 1][1] - 1) * 100


def number(value):
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def agree(row, other):
    limits = settings()["tolerance"]
    mine, theirs = number(row["value"]), number(other["value"])
    if mine is None:
        return abs(theirs) <= Decimal("0.1") if theirs is not None else True
    if theirs is None:
        return abs(mine) <= Decimal("0.1")

    def step(value, rough):
        places = max(0, -value.as_tuple().exponent)
        return Decimal(1).scaleb(-places) * Decimal("0.51") * (2 if rough else 1) if places < 4 else Decimal(0)

    limit = Decimal(str(limits.get(row["unit"], 0)))
    if row["unit"] not in ("move", "pct"):
        limit *= abs(mine)
    return abs(mine - theirs) <= max(limit, step(mine, row.get("rough")), step(theirs, other.get("rough")))


def identity(source, url):
    own = {load("sources")[feed]["name"] for feed in (*PRIMARY_FEEDS, "yfinance")}
    return source if source in own else domain(url or "") or source


def gather(rows, content):
    pool = defaultdict(list)
    names = {key: spec["name"] for key, spec in load("sources").items()}

    def put(key, day, moment, **entry):
        pool[key].append(entry | {"day": day[:10], "moment": moment or "close", "id": identity(entry["source"], entry["url"])})

    seen = set()
    for key, day, value in history(content["points"]):
        feed = "treasury" if key.startswith("ust.") else "fred" if key.startswith("fred.") else "yfinance"
        seen.add((key, day))
        put(key, day, "close", value=str(round(value, 4)), source=names[feed], rank=3 if feed in PRIMARY_FEEDS else 2, url=None)
    for row in rows:
        if row["kind"] == "briefing" and row["match"] and row["tier"] != "none":
            put(row["match"], row["period"], row["moment"], value=row["value"], source=row["source_name"], rank=RANK[row["tier"]], url=row["source_url"], rough=row["rough"])
        elif row["kind"] in ("observed", "calculated") and (row["key"], row["period"][:10]) not in seen:
            put(row["key"], row["period"], row.get("moment"), value=row["value"], source=row["source_name"], rank=own_rank(row), url=row["source_url"])
    for row in evidence_rows():
        put(row["key"], row["period"], row["moment"], value=row["value"], source=row["source_name"], rank=RANK[tier(row["source_url"])], url=row["source_url"])
    return pool


def own_rank(row):
    if row["kind"] == "briefing":
        return RANK[row["tier"]]
    if row["source_name"] in {load("sources")[feed]["name"] for feed in PRIMARY_FEEDS}:
        return 3
    return 2 if row["source_name"] == load("sources")["yfinance"]["name"] else RANK[tier(row["source_url"])]


def judge(row, pool):
    key, day, moment, mine = row.get("match") or row["key"], row["period"][:10], row.get("moment") or "close", own_rank(row)
    entries = [e for e in pool.get(key, []) if e["id"] != identity(row["source_name"], row["source_url"])]
    if key in STEPS:
        latest = max((e["day"] for e in entries if e["day"] <= day), default=None)
        entries = [e | {"day": day} for e in entries if e["day"] == latest]
    same_day = [e for e in entries if e["day"] == day]
    if moment in ("midday", "afternoon"):
        closes = [e for e in same_day if e["moment"] == "close" and e["rank"] >= 2]
        if closes and all(agree(row, e) for e in closes):
            row["moment"] = moment = "close"
    same = [e for e in same_day if e["moment"] == moment]
    yes, no = {e["id"]: e for e in same if agree(row, e)}, {e["id"]: e for e in same if not agree(row, e)}
    other_times = {e["id"]: e for e in same_day if e["moment"] != moment and not agree(row, e)}
    strong_yes, strong_no = [e for e in yes.values() if e["rank"] >= 2], [e for e in no.values() if e["rank"] >= 2]
    backed = mine == 3 or any(e["rank"] == 3 for e in yes.values()) or len(strong_yes) + (mine == 2) >= 2
    if strong_no and (mine < 3 or any(e["rank"] == 3 for e in strong_no)) and not (backed and len(strong_yes) + 1 > len(strong_no)):
        status = "conflict"
    elif backed:
        status = "confirmed"
    else:
        status = "single_source" if mine == 2 or strong_yes else "unverified"
    row["status"] = status
    row["evidence"] = [
        {"source": e["source"], "url": e["url"], "value": e["value"], "moment": e["moment"], "agrees": side, "trusted": e["rank"] >= 2}
        for group, side in ((yes, "yes"), (no, "no"), (other_times, "other_time")) for e in group.values()
    ]


def run(rows, content):
    pool, known = gather(rows, content), {}
    for row in rows:
        if row["key"].startswith("calc.") or row["kind"] == "hypothetical":
            parts = [known[k]["status"] for k in row.get("input_keys", []) if k in known]
            row["status"], row["evidence"] = max(parts, key=ORDER.index, default="unverified"), []
        elif row["value_type"] == "text" and not row.get("match"):
            row["status"], row["evidence"] = "single_source" if own_rank(row) >= 2 else "unverified", []
        else:
            judge(row, pool)
        known[row["key"]] = row
    return rows


def issues(facts):
    found = []
    for fact in facts:
        if fact.kind != "briefing" or fact.key.startswith(f"brief.{fact.section}."):
            continue
        if fact.status == "conflict":
            found.append(("conflict", fact))
        elif any(e["agrees"] == "other_time" for e in fact.evidence):
            found.append(("times", fact))
    return found
