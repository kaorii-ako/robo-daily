import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, or_, select

from rw import calc, snapshot, verify
from rw.config import load
from rw.db import Article, Briefing, Fact, FactInput, FactSource, Feed, PricePoint, Snapshot, Source, Story, Text, last_date, session

MONTHS = "ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย. ต.ค. พ.ย. ธ.ค.".split()
PLACEHOLDER = re.compile(r"\{\{fact:(\d+)(\|about|\|cite)?\}\}")


class EditionLocked(Exception):
    pass


def thai_date(day):
    return f"{day.day} {MONTHS[day.month - 1]} {day.year + 543}"


def thai_period(text):
    def full(match):
        return thai_date(date.fromisoformat(match[0]))

    text = re.sub(r"\d{4}-\d{2}-\d{2}", full, text)
    return re.sub(r"^(\d{4})-(\d{2})$", lambda m: f"{MONTHS[int(m[2]) - 1]} {int(m[1]) + 543}", text)


def signed(number, text):
    return ("+" if number > 0 else "−" if number < 0 else "") + text


BIG = {"usd_big": "ดอลลาร์", "thb_big": "บาท"}


def show(value, unit, value_type="number", about=False):
    if value_type == "date":
        day, _, clock = value.partition(" ")
        return thai_date(date.fromisoformat(day)) + (f" เวลา {clock} น." if clock else "")
    if value_type == "text":
        return value
    number = Decimal(value)
    size = abs(number)
    if about:
        if unit in ("pct", "move"):
            size = size if size * 4 == int(size * 4) else Decimal(calc.tidy(size, 1))
        elif size >= 1000:
            step = Decimal(10) ** (size.adjusted() - 2)
            size = Decimal(calc.tidy(size / step, 0)) * step
        elif size >= 100:
            size = Decimal(calc.tidy(size, 0))
        else:
            size = Decimal(calc.tidy(size, 1))
        digits = f"{size.normalize():,f}"
    else:
        places = 0 if unit in ("days", "bp", "baht", "dollar") else 4 if unit == "rate" and size < 1 else 2
        if unit not in ("pct", "move", "index", "rate", "thb", "usd", "days", "bp", "baht", "dollar", "points", *BIG):
            places = max(0, -number.as_tuple().exponent)
        digits = f"{Decimal(calc.tidy(size, places)):,}"
    minus = "−" if number < 0 else ""
    shapes = {
        "pct": f"{minus}{digits}%",
        "move": signed(number, f"{digits}%"),
        "share": f"{minus}{digits}%",
        "change": signed(number, f"{digits}%"),
        "points": signed(number, f"{digits} จุด"),
        "index": f"{minus}{digits}",
        "rate": digits,
        "thb": f"{minus}{digits} บาท",
        "baht": f"{minus}{digits} บาท",
        "usd": f"{minus}${digits}",
        "dollar": f"{minus}{digits} ดอลลาร์",
        "days": f"{digits} วัน",
        "bp": f"{minus}{digits} bps",
    }
    if unit in BIG:
        power, word = next((p, w) for p, w in ((12, "ล้านล้าน"), (9, "พันล้าน"), (6, "ล้าน"), (0, "")) if size >= 10**p or p == 0)
        places = 3 if power == 12 else 1
        shown = f"{minus}{Decimal(calc.tidy(size / Decimal(10**power), places)).normalize():,f} {word}{BIG[unit]}"
    else:
        shown = shapes.get(unit) or f"{minus}{digits} {unit}".strip()
    return f"ประมาณ {shown}" if about else shown


def display(fact, about=False):
    return show(fact.value, fact.unit, fact.value_type, about and fact.kind != "hypothetical")


def by_ref(facts):
    return {fact.ref: fact for fact in facts}


def fill(text, facts):
    return PLACEHOLDER.sub(lambda m: "" if m[2] == "|cite" else display(facts[int(m[1])], bool(m[2])), text)


def refs_in(text):
    return [int(m[1]) for m in PLACEHOLDER.finditer(text)]


def final(row):
    return row.get("price_type") not in ("delayed", "live")


def observed(content):
    names = {key: spec["name"] for key, spec in load("sources").items()}
    best = {}
    for row in content["observations"]:
        rank = (final(row), row["period"], verify.RANK[verify.tier(row["url"])], row["previous"] is not None)
        if row["key"] not in best or rank > best[row["key"]][0]:
            best[row["key"]] = rank, row
    for _, row in best.values():
        yield {
            "key": row["key"],
            "label": row["label"],
            "kind": row["kind"],
            "value_type": row["value_type"],
            "value": row["value"],
            "unit": row["unit"],
            "previous": row["previous"],
            "period": row["period"],
            "source_name": names.get(row["source"], row["source"]),
            "source_url": row["url"],
            "published_at": row["published_at"],
            "price_type": row.get("price_type"),
            "price_time": row.get("price_time"),
            "change": row.get("change"),
        }


def made(kind, key, label, value, unit, formula, inputs, period, url=None, source="คำนวณโดยระบบ"):
    return {
        "key": key,
        "label": label,
        "kind": kind,
        "value_type": "number",
        "value": calc.tidy(value, 4),
        "unit": unit,
        "previous": None,
        "period": period,
        "source_name": source,
        "source_url": url,
        "published_at": None,
        "formula": formula,
        "input_keys": inputs,
    }


def last_fed_decision(articles):
    days = [a["published_at"][:10] for a in articles if a["source"] == "fed" and "FOMC statement" in a["headline"]]
    return max(days, default=None)


def fed_raised(points, day):
    before = [v for d, v in points["fred.DFEDTARU"] if d <= day]
    after = [v for d, v in points["fred.DFEDTARU"] if d > day]
    return bool(before and after and after[0] > before[-1])


def priced(rows):
    prices = {row["key"]: row for row in rows if row.get("price_type")}
    for row in rows:
        base = prices.get((row.get("input_keys") or [None])[0]) if row["kind"] == "calculated" else None
        if base:
            row["price_type"], row["price_time"] = base["price_type"], base["price_time"]


def derived(rows, content):
    found = {row["key"]: row for row in rows}
    points = defaultdict(list)
    for point in content["points"]:
        points[point["series"]].append((point["day"], point["value"]))
    for series in points.values():
        series.sort()
    groups = {f"px.{s}": spec for spec in load("instruments")["groups"].values() for s in spec["items"]}

    for key, row in list(found.items()):
        if key.startswith("px.") and row["previous"]:
            yield made(
                "calculated", "mv." + key[3:], f"{row['label']} เปลี่ยนแปลงจากวันทำการก่อน",
                calc.percent_move(row["value"], row["previous"]), "move",
                "(ราคาล่าสุด ÷ ราคาก่อนหน้า − 1) × 100", [key], row["period"], row["source_url"], row["source_name"],
            )

    fed_day = last_fed_decision(content["articles"])
    if fed_day:
        yield {
            "key": "fed.day", "label": "วันที่เฟดขึ้นดอกเบี้ยครั้งล่าสุด" if fed_raised(points, fed_day) else "วันประชุมเฟดครั้งล่าสุด",
            "kind": "observed", "value_type": "date", "value": fed_day, "unit": "", "previous": None, "period": fed_day,
            "source_name": load("sources")["fed"]["name"], "source_url": next(a["url"] for a in content["articles"] if a["source"] == "fed" and a["published_at"][:10] == fed_day),
            "published_at": f"{fed_day}T00:00:00+00:00",
        }
        for key, spec in groups.items():
            base = calc.value_on(points[key], fed_day) if spec.get("since_fed") and key in found else None
            if base:
                row = found[key]
                yield made(
                    "calculated", "fed." + key[3:],
                    f"{row['label']} เปลี่ยนแปลงตั้งแต่ปิดตลาดวันประชุมเฟด {thai_date(date.fromisoformat(fed_day))}",
                    calc.percent_move(row["value"], base), "move", "(ราคาล่าสุด ÷ ราคาวันประชุมเฟด − 1) × 100",
                    [key], f"{fed_day} ถึง {row['period']}", row["source_url"], row["source_name"],
                )

    run = calc.streak([value for _, value in points["px.^GSPC"]])
    if run > 1 and max(points["px.^GSPC"])[0] == found["px.^GSPC"]["period"]:
        yield made("calculated", "calc.sp500_streak", "S&P 500 ปิดบวกติดต่อกัน", run, "days",
                   "นับจำนวนวันที่ราคาปิดสูงกว่าวันก่อน", ["px.^GSPC"], found["px.^GSPC"]["period"])

    if "ust.10y" in found and found["ust.10y"]["previous"]:
        row = found["ust.10y"]
        yield made("calculated", "calc.ust.10y_change", f"{row['label']} เปลี่ยนแปลงจากวันทำการก่อน", Decimal(row["value"]) - Decimal(row["previous"]), "points",
                   "ผลตอบแทนล่าสุด − ผลตอบแทนวันทำการก่อน", ["ust.10y"], row["period"], row["source_url"], row["source_name"])

    if {"ust.2y", "ust.10y"} <= found.keys():
        gap = (Decimal(found["ust.10y"]["value"]) - Decimal(found["ust.2y"]["value"])) * 100
        yield made("calculated", "calc.curve_2s10s", "ส่วนต่างผลตอบแทนพันธบัตรสหรัฐฯ 10 ปี ลบ 2 ปี", gap, "bp",
                   "10 ปี − 2 ปี", ["ust.10y", "ust.2y"], found["ust.10y"]["period"])

    needed = {"fred.DFEDTARL", "fred.DFEDTARU", "bot.policy_rate", "ust.10y"}
    if needed <= found.keys():
        low, high = found["fred.DFEDTARL"]["value"], found["fred.DFEDTARU"]["value"]
        cost = calc.hedge_cost(low, high, found["bot.policy_rate"]["value"])
        inputs, period = sorted(needed), found["ust.10y"]["period"]
        yield made("calculated", "calc.hedge_cost", "ต้นทุนป้องกันความเสี่ยงค่าเงินดอลลาร์ต่อปี (ประมาณการจากส่วนต่างดอกเบี้ย)",
                   cost, "pct", "ค่ากลางดอกเบี้ยเฟด − ดอกเบี้ยนโยบายไทย", inputs[:3], period)
        yield made("calculated", "calc.hedged_yield", "ผลตอบแทนพันธบัตรสหรัฐฯ 10 ปีหลังหักต้นทุนป้องกันค่าเงิน (ประมาณการ ก่อนค่าธรรมเนียมกองทุน)",
                   calc.hedged_yield(found["ust.10y"]["value"], cost), "pct",
                   "ผลตอบแทน 10 ปี − ต้นทุนป้องกันค่าเงิน", ["ust.10y", "calc.hedge_cost"], period)

    if {"px.THB=X", "ust.10y"} <= found.keys():
        rate = Decimal(calc.tidy(found["px.THB=X"]["value"], 0))
        coupon = Decimal(calc.tidy(found["ust.10y"]["value"], 0))
        baht, period = rate * 1000, "ตัวอย่างสมมติระยะหนึ่งปี"
        paths = {"strong": ("บาทแข็งขึ้น", rate * Decimal("0.95")), "weak": ("บาทอ่อนลง", rate * Decimal("1.05"))}
        inputs = ["px.THB=X", "ust.10y"]
        yield made("hypothetical", "calc.fx.start_baht", "ตัวอย่างสมมติ: เงินต้น", baht, "baht", "ปัดอัตราแลกเปลี่ยนแล้วคูณ 1,000 ดอลลาร์", inputs, period)
        yield made("hypothetical", "calc.fx.start_rate", "ตัวอย่างสมมติ: อัตราแลกเปลี่ยนขาไป (บาทต่อดอลลาร์)", rate, "rate", "ปัดอัตราแลกเปลี่ยนเป็นจำนวนเต็ม", inputs, period)
        yield made("hypothetical", "calc.fx.yield", "ตัวอย่างสมมติ: ผลตอบแทนพันธบัตรหนึ่งปี", coupon, "pct", "ปัดผลตอบแทนเป็นจำนวนเต็ม", inputs, period)
        first = calc.round_trip(baht, rate, coupon, rate)
        yield made("hypothetical", "calc.fx.dollars", "ตัวอย่างสมมติ: เงินดอลลาร์ที่แลกได้", first["dollars"], "dollar", "เงินต้น ÷ อัตราขาไป", inputs, period)
        yield made("hypothetical", "calc.fx.grown", "ตัวอย่างสมมติ: เงินดอลลาร์เมื่อครบปี", first["grown"], "dollar", "ดอลลาร์ × (1 + ผลตอบแทน)", inputs, period)
        for name, (label, out) in paths.items():
            trip = calc.round_trip(baht, rate, coupon, out)
            yield made("hypothetical", f"calc.fx.{name}_rate", f"ตัวอย่างสมมติ: อัตราแลกกลับเมื่อ{label}", out, "rate", "อัตราขาไป ± 5%", inputs, period)
            yield made("hypothetical", f"calc.fx.{name}_back", f"ตัวอย่างสมมติ: เงินบาทที่ได้คืนเมื่อ{label}", trip["back"], "baht", "ดอลลาร์เมื่อครบปี × อัตราแลกกลับ", inputs, period)
            yield made("hypothetical", f"calc.fx.{name}_gain", f"ตัวอย่างสมมติ: ผลตอบแทนเป็นเงินบาทเมื่อ{label}", trip["gain"], "move", "(เงินที่ได้คืน ÷ เงินต้น − 1) × 100", inputs, period)


def source_for(db, publisher, url, when, published=None, **extra):
    found = db.scalar(select(Source).where(Source.url == url))
    if found is None:
        found = Source(publisher=publisher, url=url, tier=verify.TIERS[verify.tier(url)], owner_group=verify.owner(url), fetched_at=str(when), published_at=str(published)[:10] if published else None, **extra)
        db.add(found)
        db.flush()
    return found


def attach(db, fact, when):
    links = {fact.source_url: (fact.source_name, 1, fact.published_at)} if fact.source_url else {}
    for item in fact.evidence or []:
        if item["url"] and item["agrees"] in ("yes", "no"):
            links.setdefault(item["url"], (item["source"], int(item["agrees"] == "yes"), None))
    for url, (publisher, supports, published) in links.items():
        db.add(FactSource(fact_id=fact.id, source_id=source_for(db, publisher, url, when, published).id, supports=supports))


def connect_inputs(db, fact, inputs):
    db.add_all(FactInput(fact_id=fact.id, input_id=n) for n in dict.fromkeys(inputs) if n != fact.id)


def unsourced(db, facts):
    wanted, seen, inputs = {f.id: f for f in facts}, {}, defaultdict(set)
    fresh = list(wanted)
    while fresh:
        seen |= {f.id: f for f in db.scalars(select(Fact).where(Fact.id.in_(fresh)))}
        for row in db.scalars(select(FactInput).where(FactInput.fact_id.in_(fresh))):
            inputs[row.fact_id].add(row.input_id)
        fresh = [n for group in inputs.values() for n in group if n not in seen]
    linked = set(db.scalars(select(FactSource.fact_id).where(FactSource.fact_id.in_(seen), FactSource.supports == 1)))

    def traced(number, path=()):
        fact = seen.get(number)
        if fact is None or number in path:
            return False
        if fact.kind in ("calculated", "hypothetical"):
            return bool(fact.formula and inputs[number]) and all(traced(n, (*path, number)) for n in inputs[number])
        return number in linked

    return {n for n in wanted if not traced(n)}


def clear_drafts(db, saved):
    stories = db.scalars(select(Story.id).where(Story.snapshot_id == saved.id)).all()
    items = [*db.scalars(select(Text).where(Text.story_id.in_(stories))), *db.scalars(select(Briefing).where(Briefing.snapshot_id == saved.id))]
    if any(item.status != "draft" for item in items):
        raise EditionLocked("ฉบับนี้ผ่านการตรวจแล้ว จึงสร้างข้อมูลทับไม่ได้")
    for item in items:
        db.delete(item)
    db.execute(delete(Story).where(Story.snapshot_id == saved.id))
    mine = select(Fact.id).where(Fact.snapshot_id == saved.id)
    db.execute(delete(FactInput).where(or_(FactInput.fact_id.in_(mine), FactInput.input_id.in_(mine))))
    db.execute(delete(FactSource).where(FactSource.fact_id.in_(mine)))
    db.execute(delete(Fact).where(Fact.snapshot_id == saved.id))


def stamp(text):
    return datetime.fromisoformat(text) if text else None


def store(edition):
    content = snapshot.read(edition, "collected.json")
    if content is None:
        raise FileNotFoundError(f"ยังไม่มีข้อมูลของวันที่ {edition}")
    reported = snapshot.read(edition, "extracted.json") or {"facts": [], "gaps": ["ยังไม่ได้อ่านข่าว จึงไม่มีข้อเท็จจริงจากข่าว"]}
    rows = list(observed(content)) + reported["facts"]
    rows += list(derived(rows, content))
    priced(rows)
    brief = snapshot.read(edition, "briefing.json")
    if brief:
        rows += list(verify.claim_rows(brief))
    verify.run(rows, content)
    refs = {row["key"]: number for number, row in enumerate(rows, 1)}
    with session() as db:
        saved = db.scalar(select(Snapshot).where(Snapshot.edition_date == date.fromisoformat(str(edition))))
        if saved:
            clear_drafts(db, saved)
        else:
            saved = Snapshot(edition_date=date.fromisoformat(str(edition)))
            db.add(saved)
        saved.started_at, saved.finished_at = stamp(content["started_at"]), stamp(content["finished_at"])
        saved.gaps = content["gaps"] + reported["gaps"]
        db.flush()
        known = {source.key: source for source in db.scalars(select(Feed))}
        for key, spec in load("sources").items():
            source = known.get(key) or Feed(key=key)
            source.name, source.licence_status, source.terms_url = spec["name"], spec["licence_status"], spec["terms_url"]
            db.add(source)
        seen = set(db.scalars(select(Article.url)))
        for article in content["articles"]:
            if article["url"] not in seen:
                seen.add(article["url"])
                db.add(Article(url=article["url"], headline=article["headline"], source_key=article["source"], published_at=stamp(article["published_at"])))
        old = {(p.series, p.day): p for p in db.scalars(select(PricePoint))}
        for point in content["points"]:
            day = date.fromisoformat(point["day"])
            entry = old.get((point["series"], day))
            if entry is None:
                entry = old[(point["series"], day)] = PricePoint(series=point["series"], day=day)
                db.add(entry)
            entry.value, entry.volume = point["value"], point["volume"]
        kept = {}
        for number, row in enumerate(rows, 1):
            fields = {k: v for k, v in row.items() if k not in ("input_keys", "compare", "match", "rough", "tier")}
            fields["published_at"] = stamp(fields.get("published_at"))
            inputs = [refs[key] for key in row.get("input_keys", []) if key in refs]
            dated = last_date(fields["period"])
            made_fact = Fact(snapshot_id=saved.id, ref=number, inputs=inputs, as_of=dated if dated[:4].isdigit() else str(edition), **fields)
            db.add(made_fact)
            db.flush()
            attach(db, made_fact, saved.finished_at)
            kept[number] = made_fact
        for made_fact in kept.values():
            connect_inputs(db, made_fact, [kept[n].id for n in made_fact.inputs])
        db.commit()
        return len(rows), saved.gaps


def edition_facts(db, edition, everything=False):
    saved = db.scalar(select(Snapshot).where(Snapshot.edition_date == date.fromisoformat(str(edition))))
    if saved is None:
        raise LookupError(f"ยังไม่มีข้อมูลของวันที่ {edition}")
    rows = list(db.scalars(select(Fact).where(Fact.snapshot_id == saved.id).order_by(Fact.ref)))
    blocked = set() if everything else unsourced(db, rows)
    return saved, [f for f in rows if f.id not in blocked]
