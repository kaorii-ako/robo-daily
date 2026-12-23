import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from rw.brief import domain, published
from rw.config import ROOT, load, settings
from rw.sources.csv_import import set_closes

RANK = {"primary": 3, "news": 2, "weak": 1, "unknown": 1, "none": 0}
TIERS = {"primary": 1, "news": 2, "weak": 3, "unknown": 3, "none": 3}
STEPS = ("bot.policy_rate", "fred.DFEDTARL", "fred.DFEDTARU")
PRIMARY_FEEDS = ("treasury", "fred")
ORDER = ("confirmed", "single_source", "unverified", "conflict")


def tier(url):
    host = domain(url or "")
    for name in ("primary", "news", "weak"):
        if any(under(host, site) for site in load("source_quality")[name]):
            return name
    return "unknown" if host else "none"


def under(host, site):
    return host == site or host.endswith("." + site)


def owner(url):
    host = domain(url or "")
    return next((group for group, sites in load("source_quality")["owners"].items() if any(under(host, site) for site in sites)), host)


def independent(sources):
    groups = []
    for source in sources:
        names = {n for n in (source.owner_group, source.origin) if n}
        joined = [g for g in groups if g & names]
        groups = [g for g in groups if not g & names] + [set.union(names, *joined)]
    return len(groups)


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
        rows = list(csv.DictReader(handle))
    for close in set_closes()[0]:
        same = {"period": close["date"], "moment": "close", "source_name": close["source_name"], "source_url": close["source_url"]}
        rows += [same | {"key": "px.^SET.BK", "value": close["close"]}, same | {"key": "prev.px.^SET.BK", "value": close["previous_close"]}]
    return rows


def history(points):
    series = defaultdict(list)
    for point in points:
        series[point["series"]].append((point["day"], point["value"]))
    for key, days in series.items():
        days.sort()
        for number, (day, value) in enumerate(days):
            yield key, day, value
            if key.startswith("px.") and number:
                yield "prev." + key, day, days[number - 1][1]
                yield "mv." + key[3:], day, (value / days[number - 1][1] - 1) * 100


def number(value):
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def step(value, rough):
    places = max(0, -value.as_tuple().exponent)
    return Decimal(1).scaleb(-places) * Decimal("0.51") * (2 if rough else 1) if places < 4 else Decimal(0)


def agree(row, other):
    limits = settings()["tolerance"]
    mine, theirs = number(row["value"]), number(other["value"])
    if mine is None:
        return abs(theirs) <= Decimal("0.1") if theirs is not None else True
    if theirs is None:
        return abs(mine) <= Decimal("0.1")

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
        pool[key].append(entry | {"day": day[:10], "moment": moment or "close", "id": entry.pop("origin", None) or identity(entry["source"], entry["url"])})

    seen = set()
    for key, day, value in history(content["points"]):
        feed = "treasury" if key.startswith("ust.") else "fred" if key.startswith("fred.") else "yfinance"
        seen.add((key, day))
        put(key, day, "close", value=str(round(value, 4)), source=names[feed], rank=3 if feed in PRIMARY_FEEDS else 2, url=None)
    for row in rows:
        if row["key"].startswith("px.") and row.get("previous"):
            put("prev." + row["key"], row["period"], "close", value=row["previous"], source=row["source_name"], rank=own_rank(row), url=row["source_url"])
        if row["kind"] == "briefing" and row["match"] and row["tier"] != "none":
            put(row["match"], row["period"], row["moment"], value=row["value"], source=row["source_name"], rank=RANK[row["tier"]], url=row["source_url"], rough=row["rough"])
        elif row["kind"] in ("observed", "calculated") and ((row["key"], row["period"][:10]) not in seen or row.get("price_type") and row["source_name"] != names["yfinance"]):
            put(row["key"], row["period"], row.get("moment"), value=row["value"], source=row["source_name"], rank=own_rank(row), url=row["source_url"])
    for row in content.get("observations", ()):
        if row.get("price_type"):
            source = names.get(row["source"], row["source"])
            put(row["key"], row["period"], "close", value=row["value"], source=source, rank=own_rank({"kind": "observed", "source_name": source, "source_url": row["url"]}), url=row["url"])
    for row in evidence_rows():
        put(row["key"], row["period"], row["moment"], value=row["value"], source=row["source_name"], rank=RANK[tier(row["source_url"])], url=row["source_url"], origin=row.get("origin"))
    return pool


def own_rank(row):
    if row["kind"] == "briefing":
        return RANK[row["tier"]]
    if row["source_name"] in {load("sources")[feed]["name"] for feed in PRIMARY_FEEDS}:
        return 3
    return 2 if row["source_name"] == load("sources")["yfinance"]["name"] else RANK[tier(row["source_url"])]


def balanced(previous, change, value):
    return None not in (previous, change) and abs(Decimal(previous) + Decimal(change) - Decimal(value)) <= Decimal("0.015")


def sum_check(row, content):
    if not row.get("price_type") or row["kind"] != "observed" or row["previous"] is None:
        return
    same = [o for o in content.get("observations", ()) if o["key"] == row["key"] and o["period"] == row["period"] and o.get("price_type")]
    stated = [o["change"] for o in same if o.get("change")]
    others = [str(Decimal(o["value"]) - Decimal(o["previous"])) for o in same if o["previous"] and o["price_type"] == row["price_type"] and o["url"] != row["source_url"]]
    known = ([row["change"]] if row.get("change") else []) + stated + others
    row["change"] = known[0] if known else str(Decimal(row["value"]) - Decimal(row["previous"]))
    if not known:
        row["notes"] = [*row.get("notes", []), "own_change"]
    if not balanced(row["previous"], row["change"], row["value"]):
        row["status"], row["notes"] = "conflict", [*row.get("notes", []), "sum"]


def adds_up(entry, key, day, pool):
    before = max((e for e in pool.get("prev." + key, []) if e["day"] == day), key=lambda e: e["rank"], default=None)
    move = next((e for e in pool.get("mv." + key[3:], []) if e["day"] == day and e["id"] == entry["id"] and e["moment"] == entry["moment"]), None)
    if not key.startswith("px.") or before is None or move is None:
        return True
    start, change, close = number(before["value"]), number(move["value"]), number(entry["value"])
    limit = abs(start) * (step(change, move.get("rough")) / 100 + Decimal("0.00001")) + step(close, entry.get("rough"))
    return abs(start * (1 + change / 100) - close) <= limit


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
    strong_yes, strong_no = [[e for e in side.values() if e["rank"] >= 2 and adds_up(e, key, day, pool)] for side in (yes, no)]
    official = mine == 3 or any(e["rank"] == 3 for e in yes.values())
    backed = official or len(strong_yes) + (mine == 2) >= 2
    whole = adds_up({"id": identity(row["source_name"], row["source_url"]), "moment": moment, "value": row["value"], "rough": row.get("rough")}, key, day, pool)
    if any(e["rank"] == 3 for e in no.values()) or not official and (not whole or strong_no and not (backed and len(strong_yes) + 1 > len(strong_no))):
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
            sum_check(row, content)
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
