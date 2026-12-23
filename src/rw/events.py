import hashlib
import json
import re
from datetime import date, timedelta
from decimal import Decimal

import yaml
from sqlalchemy import delete, select

from rw import calc, checks, verify
from rw.accounts import record
from rw.config import load, settings, today
from rw.db import Chain, ChainLink, Event, EventFact, EventPart, Fact, FactSource, LinkEvidence, Source, StatusCheck, Warning, Weight
from rw.facts import connect_inputs, source_for, stamp, unsourced
from rw.groups import Blocked, exposure, group, holdings, index_weight, read_holdings
from rw.impact_rules import LEVELS, WARNINGS, Evidence, Event as Scored, Link, chain_confidence, link_confidence, warning_level

LAW = ("signed", "unsigned_law", "overridden")
FAILED = {
    "vetoed": "ประธานาธิบดีใช้สิทธิยับยั้งร่างกฎหมาย และสภายังไม่ได้ลงมติล้มการยับยั้ง",
    "died_unsigned": "ร่างกฎหมายตกไป เพราะประธานาธิบดีไม่ได้ลงนามและสภาปิดสมัยก่อนครบกำหนด",
}
KEY = re.compile(r"\{\{([a-z][\w.]*)(\|cite)?\}\}")
SCORE = {"exposure": 35, "persistence": 25, "scope": 20, "source_quality": 20}
WORDS = {"one": 1, "five": 5, "ten": 10}
HEDGES = ("อาจ", "มีโอกาส", "น่าจะ", "ยังไม่ชัด")
CERTAIN = ("แน่นอน", "จะร่วง", "ต้องลดลง", "ย่อมลดลง", "หลีกเลี่ยงไม่ได้", "การันตี", "จะขาดทุน")
AS_LAW = ("มีผลบังคับใช้แล้ว", "ลงนามแล้ว", "กฎหมายใหม่", "กฎหมายฉบับใหม่", "เป็นกฎหมายแล้ว", "ประกาศใช้แล้ว", "บังคับใช้กฎหมายแล้ว")


DAILY = ("headline", "line", "what", "why")


class Rejected(LookupError):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


def squash(text):
    return " ".join(text.split())


def tenth_day(received):
    day, counted = received, 0
    while counted < 10:
        day += timedelta(days=1)
        counted += day.weekday() != 6
    return day


def material_score(parts):
    if set(parts) != set(SCORE) or any(v not in (0, 0.5, 1) for v in parts.values()):
        raise ValueError("score parts must be 0, 0.5 or 1")
    return sum(SCORE[name] * value for name, value in parts.items())


def points(e):
    return {
        "primary": 2 * e.primary, "independent_secondary": min(e.independent_secondary, 2), "exposure_measured": int(e.exposure_measured),
        "analog": int(e.analog_cases >= 5 and e.analog_same_direction >= 0.7), "credible_contrary": -int(e.credible_contrary), "stale_key_data": -int(e.stale_key_data),
    }


def lower(level, limit, order=LEVELS):
    return order[min(order.index(level), order.index(limit))]


def capped(level, outcome):
    return level if outcome in LAW or outcome == "not_applicable" else lower(level, "medium")


def warn(scored, direction, confidence, measured, support, level):
    found = warning_level(scored, direction, confidence, measured, support)
    return lower(found, "watch", WARNINGS) if level == "index" and settings()["impact"]["index_min_effect"] is None else found


def reasons(scored, direction, confidence, measured, support, level):
    rows = [
        ("ผลเป็นลบ", direction == "negative"), ("คะแนนเหตุการณ์ถึงเกณฑ์", scored.material_score >= 50),
        ("ความมั่นใจปานกลางขึ้นไป", confidence in ("medium", "high")), ("ผลนานตั้งแต่สามเดือน", scored.persistence_months >= 3),
        ("มีแหล่งอิสระตั้งแต่สองแหล่ง", scored.independent_sources >= 2), ("ความมั่นใจสูง", confidence == "high"),
        ("ส่วนนี้ของกฎหมายใช้แล้ว", scored.in_force), ("วัดสัดส่วนผลกระทบได้", measured), ("มีเหตุการณ์อดีตหรือแนวโน้มจากบริษัทสนับสนุน", support),
    ]
    if level == "index":
        rows.append(("ทีมลงทุนกำหนดผลขั้นต่ำของดัชนีแล้ว", settings()["impact"]["index_min_effect"] is not None))
    return [{"rule": rule, "passed": bool(passed)} for rule, passed in rows]


def load_folder(db, folder, day=None):
    content = yaml.safe_load((folder / "event.yaml").read_text(encoding="utf-8"))
    files = {spec["file"]: (folder / spec["file"]).read_text(encoding="utf-8") for spec in content["sources"].values() if spec.get("file")}
    rows = [row | {"source": source} for fund, source in content["holdings"].items() for row in read_holdings(fund)]
    return save(db, content, files, rows, day or today())


def unproven(content, files):
    found = []
    for key, spec in content["facts"].items():
        if None in spec.values():
            found.append(f"E101: {key} เขียนข้อมูลไม่ครบ หรือลืมใส่เครื่องหมายคำพูด")
        if "calc" in spec:
            continue
        source = content["sources"].get(spec["source"])
        if source is None:
            found.append(f"E101: {key} อ้างแหล่งที่ไม่มีอยู่")
        elif verify.tier(source["url"]) == "primary":
            body = squash(files.get(source.get("file"), ""))
            if not spec.get("quote") and not spec.get("absent"):
                found.append(f"E101: {key} ไม่มีข้อความต้นทาง")
            if spec.get("quote") and squash(spec["quote"]) not in body:
                found.append(f"E101: {key} ไม่พบข้อความต้นทางในไฟล์ {source.get('file')}")
            if spec.get("quote") and not spec.get("reading") and not states(spec):
                found.append(f"E101: {key} ค่าไม่ตรงกับข้อความต้นทาง")
            if spec.get("absent") and (not body or spec["absent"] in body):
                found.append(f"E101: {key} ไฟล์ {source.get('file')} ขัดกับข้อเท็จจริงนี้")
    return found


def states(spec):
    quote, value = squash(spec["quote"]), str(spec["value"])
    if spec.get("type") == "text":
        return True
    if spec.get("type") == "date":
        day = date.fromisoformat(value[:10])
        return value[:10] in quote or f"{day:%B} {day.day}, {day.year}" in quote
    numbers = {Decimal(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", quote)} | {n for word, n in WORDS.items() if re.search(rf"\b{word}\b", quote)}
    return Decimal(value) in numbers


def save_sources(db, content, fetched):
    made = {}
    for key, spec in content["sources"].items():
        found = source_for(db, spec["publisher"], spec["url"], fetched, spec.get("published_at"))
        found.title, found.origin = spec["title"], spec.get("origin")
        found.owner_group = spec.get("owner") or found.owner_group
        made[key] = found
    db.flush()
    return made


def save_weights(db, rows, sources):
    for key in {row["source"] for row in rows}:
        sources[key].published_at = max(row["as_of"] for row in rows if row["source"] == key)
    for row in rows:
        found = db.scalar(select(Weight).where(Weight.fund == row["fund"], Weight.symbol == row["symbol"], Weight.as_of == row["as_of"]))
        found = found or Weight(fund=row["fund"], symbol=row["symbol"], as_of=row["as_of"])
        found.name, found.weight, found.source_id = row["name"], float(row["weight"]), sources[row["source"]].id
        db.add(found)
    db.flush()
    return db.scalars(select(Weight)).all()


def keep(db, old, key, backing, **values):
    same = next((f for f in old if f.key == key and all(getattr(f, n) == v for n, v in values.items())), None)
    if same is None:
        same = Fact(key=key, section="event", **values)
        db.add(same)
        db.flush()
        for source in backing:
            db.add(FactSource(fact_id=same.id, source_id=source.id, supports=1))
        connect_inputs(db, same, values.get("inputs", []))
    return same


def save_facts(db, content, sources, old):
    made, backing = {}, {}
    for key, spec in content["facts"].items():
        common = {"label": spec["label"], "period": str(spec["period"]), "unit": spec.get("unit", "")}
        if "calc" in spec:
            inputs = [made[k] for k in spec["inputs"]]
            top, base = (Decimal(f.value) for f in inputs)
            value = top / base * 100 if spec["calc"] == "share" else calc.percent_move(top, base)
            formula = "ค่าแรก ÷ ค่าที่สอง × 100" if spec["calc"] == "share" else "(ค่าแรก ÷ ค่าที่สอง − 1) × 100"
            backing[key] = list({s.id: s for k in spec["inputs"] for s in backing[k]}.values())
            made[key] = keep(db, old, key, backing[key], **common, kind="calculated", value_type="number", value=calc.tidy(value, 4), formula=formula,
                             inputs=[f.id for f in inputs], source_name="คำนวณโดยระบบ", status=min((f.status for f in inputs), key=("single_source", "confirmed").index))
            continue
        source = sources[spec["source"]]
        backing[key] = [source, *(sources[k] for k in spec.get("also", []))]
        settled = any(s.tier == 1 for s in backing[key]) or verify.independent([s for s in backing[key] if s.tier == 2]) >= 2
        published = stamp(f"{source.published_at}T00:00:00") if source.published_at else None
        made[key] = keep(db, old, key, backing[key], **common, kind="observed" if source.tier == 1 or spec.get("type") != "text" else "reported", value_type=spec.get("type", "number"),
                         value=str(spec["value"]), source_name=source.publisher, source_url=source.url, published_at=published,
                         status="confirmed" if settled else "single_source", notes=[spec["quote"]] if spec.get("quote") else [], caveat=spec.get("caveat"))
    return made, backing


def save_exposure(db, content, weights, facts, backing, sources, old):
    shares, apart = {symbol: float(facts[key].value) for symbol, key in content["shares"].items()}, content["shares_other_basis"]
    keys = content["shares"] | apart
    found = {}
    for name in content["groups"]:
        measured = found[name] = exposure(name, weights, shares, apart)
        if not measured["weights_as_of"]:
            raise Rejected([f"E101: ไม่พบไฟล์น้ำหนักกองทุน data/holdings/{group(name)['holdings']['fund']}.csv"])
        if measured["share"] is None:
            continue
        held = holdings(name, weights)
        source = db.get(Source, next(iter(held.values())).source_id)
        title, average = group(name)["name_th"], measured["companies"]
        rows = [(f"avg.{name}", f"น้ำหนักของบริษัทที่นำมาคิดค่าเฉลี่ย ในกลุ่ม{title}", measured["averaged"] * 100, "น้ำหนักของบริษัทที่รายงานสัดส่วนจากยอดขายรวม ÷ น้ำหนักทั้งกลุ่ม × 100", average),
                (f"china.{name}", f"ค่าเฉลี่ยสัดส่วนยอดขายจากจีน เฉพาะบริษัทที่มีข้อมูล ในกลุ่ม{title} คิดจากยอดขายรวม", measured["share"], "ผลรวมของ (น้ำหนัก × สัดส่วนยอดขายจากจีน) ÷ น้ำหนักของบริษัทที่นำมาคิดค่าเฉลี่ย", average)]
        for key, label, value, formula, companies in rows:
            inputs = [facts[keys[s]] for s in companies]
            backing[key] = [source, *(s for k in keys.values() if facts[k] in inputs for s in backing[k])]
            facts[key] = keep(db, old, key, {s.id: s for s in backing[key]}.values(), label=label, period=measured["weights_as_of"], unit="pct", kind="calculated", value_type="number",
                              value=calc.tidy(value, 2), formula=formula, inputs=[f.id for f in inputs], source_name=source.publisher, source_url=source.url, published_at=stamp(f"{source.published_at}T00:00:00"),
                              status=min((f.status for f in inputs), key=("single_source", "confirmed").index))
    return found


def gather(link, facts, backing, measured, day):
    roles = {}
    for item in link["evidence"]:
        roles.setdefault(item["role"], []).append(item["fact"])
    missing = [k for keys in roles.values() for k in keys if k not in facts]
    if missing:
        raise Rejected([f"E201: ไม่พบหลักฐาน {', '.join(missing)}"])
    counted = {s.id: s for k in roles.get("secondary", []) for s in backing[k] if s.tier == 2}
    limit = str(day - timedelta(days=settings()["impact"]["stale_days"]))
    return Evidence(
        primary=any(s.tier == 1 for k in roles.get("primary", []) for s in backing[k]), independent_secondary=verify.independent(counted.values()),
        exposure_measured=measured, credible_contrary=bool(roles.get("contrary")),
        stale_key_data=any(facts[k].as_of < limit for role in ("primary", "exposure") for k in roles.get(role, [])),
    ), [s.publisher for s in counted.values()]


def assess(content, facts, backing, exposures, weights, statuses, score, day):
    plans, blocked = [], []
    for spec in content["chains"]:
        steps = []
        for position, link in enumerate(spec["links"], 1):
            target = group(link["to"])
            try:
                if target["level"] == "index":
                    index_weight(link["from"], link["to"], weights, day)
                measured = target["level"] == "index" or exposures.get(link["to"], {}).get("measured", False)
            except Blocked as error:
                blocked.append({"code": error.code, "reason": error.reason, "node": link["to"], "horizon": spec["horizon"]})
                break
            evidence, counted = gather(link, facts, backing, measured, day)
            steps.append({"position": position, "link": link, "evidence": evidence, "counted": counted, "measured": measured, "level": target["level"]})
        levels = chain_confidence([Link(s["link"]["kind"], s["evidence"]) for s in steps])
        for step, level in zip(steps, levels):
            link, e = step["link"], step["evidence"]
            own = link_confidence(Link(link["kind"], e))
            step["own"], step["final"] = capped(own, content["outcome"]), capped(level, content["outcome"])
            used = [s for item in link["evidence"] if item["role"] != "contrary" for s in backing[item["fact"]]] + [s for k in content["lead"] for s in backing[k]]
            scored = Scored(score, content["persistence_months"], (not link.get("part") or statuses[link["part"] - 1] == "in_force"), verify.independent({s.id: s for s in used if s.tier < 3}.values()))
            args = (scored, link["direction"], step["final"], step["measured"], False, step["level"])
            step["warning"], step["reasons"] = warn(*args), reasons(*args)
            step["inputs"] = {
                "primary": e.primary, "independent_secondary": e.independent_secondary, "exposure_measured": e.exposure_measured, "analog_cases": e.analog_cases,
                "analog_same_direction": e.analog_same_direction, "credible_contrary": e.credible_contrary, "stale_key_data": e.stale_key_data,
                "points": points(e), "score": sum(points(e).values()), "before_cap": own, "capped_by_law": own != step["own"], "counted_sources": step["counted"], "independent_sources": scored.independent_sources,
            }
        plans.append({"spec": spec, "steps": steps[: len(levels)]})
    return plans, blocked


def part_state(part, content, day):
    if content["outcome"] in FAILED:
        return "failed", None
    if content["outcome"] not in LAW:
        return content["legal_status"], None
    latest = content["law_on"] + timedelta(days=part["days"])
    started = part.get("issued_on") or (latest if part["days"] == 0 else None)
    return "in_force" if started and started <= day else "signed", str(started or latest)


def save(db, content, files, rows, day):
    if content["outcome"] in LAW and not content.get("law_on"):
        raise Rejected(["E103: ต้องระบุวันที่ร่างกลายเป็นกฎหมาย"])
    if content["outcome"] == "pending" and not content.get("condition_th"):
        raise Rejected(["E303: ร่างที่ยังไม่เป็นกฎหมายต้องมีเงื่อนไข"])
    wrong = unproven(content, files)
    if wrong:
        raise Rejected(wrong)
    found = db.scalar(select(Event).where(Event.slug == content["slug"]))
    states = [part_state(p, content, day) for p in content["parts"]]
    fingerprint = json.dumps([content, rows, settings()["impact"], load("groups"), states], ensure_ascii=False, sort_keys=True, default=str)
    input_hash = hashlib.sha256(fingerprint.encode()).hexdigest()
    if found and found.input_hash == input_hash:
        return found, False
    old = db.scalars(select(Fact).join(EventFact, EventFact.fact_id == Fact.id).where(EventFact.event_id == found.id)).all() if found else []
    fetched = str(content["verified_at"])
    sources = save_sources(db, content, fetched)
    weights = save_weights(db, rows, sources)
    facts, backing = save_facts(db, content, sources, old)
    exposures = save_exposure(db, content, weights, facts, backing, sources, old)
    score = material_score(content["score"])
    statuses = [state for state, _ in states]
    plans, blocked = assess(content, facts, backing, exposures, weights, statuses, score, day)

    def put(text):
        lost = [k for k, _ in KEY.findall(text) if k not in facts]
        if lost:
            raise Rejected([f"E101: ไม่พบข้อเท็จจริง {', '.join(lost)}"])
        return KEY.sub(lambda m: f"{{{{fact:{facts[m[1]].id}{m[2] or ''}}}}}", text)

    legal = "failed" if content["outcome"] in FAILED else content["legal_status"] if content["outcome"] not in LAW else "in_force" if content["law_on"] <= day else "signed"
    event = found or Event(slug=content["slug"], version=0)
    event.title_th, event.summary_th, event.event_type = put(content["title_th"]), put(content["retail"][0]), content["event_type"]
    event.first_seen, event.verified_at, event.legal_status, event.outcome = str(content["first_seen"]), fetched, legal, content["outcome"]
    event.condition_th = content["condition_th"] if content["outcome"] == "pending" else ""
    event.received_on = str(content["received_on"]) if content.get("received_on") else None
    event.persistence_months, event.material_score, event.score_json = content["persistence_months"], score, content["score"]
    event.view_th, event.version, event.input_hash = content.get("view_th") or "", event.version + 1, input_hash
    event.details_json = {
        "retail": [put(t) for t in content["retail"]], "institutional": [put(t) for t in content["institutional"]], "watch": [put(t) for t in content["watch"]],
        "tracker": [put(t) for t in content["tracker"]], "companies": [{"name": c["name"], "basis": c["basis"], "facts": [facts[k].id for k in c["facts"]]} for c in content["companies"]],
        "price_note": [put(content["price_note"])], "prices": [facts[k].id for k in content["prices"]],
        "daily": {k: put(content["daily"][k]) for k in DAILY} | {k: [facts[f].id for f in content["daily"][k]] for k in ("proof", "watch")}, "lead": [facts[k].id for k in content["lead"]], "blocked": blocked, "law_on": str(content["law_on"]) if content.get("law_on") else None,
        "exposures": {name: {**{k: v for k, v in e.items() if k != "share"}, "facts": [facts[k].id for k in (f"avg.{name}", f"china.{name}") if k in facts], "fund": group(name)["holdings"]["fund"]} for name, e in exposures.items()},
    }
    db.add(event)
    db.flush()
    db.execute(delete(EventFact).where(EventFact.event_id == event.id))
    db.execute(delete(EventPart).where(EventPart.event_id == event.id))
    db.add_all(EventFact(event_id=event.id, fact_id=f.id) for f in facts.values())
    for number, (part, (state, starts)) in enumerate(zip(content["parts"], states), 1):
        db.add(EventPart(event_id=event.id, position=number, name_th=put(part["name_th"]), start_th=put(part["start_th"]), legal_status=state, days_after_law=part["days"], extra_days=part.get("extra", 0), starts_on=starts, fact_id=facts[part["fact"]].id))
    for item in open_warnings(db, event):
        item.ended_at = str(day)
        if content["outcome"] in FAILED:
            item.state, item.end_reason_th = "closed", FAILED[content["outcome"]]
        else:
            item.state, item.superseded_by = "superseded", event.version
    for plan in plans:
        spec = plan["spec"]
        chain = Chain(event_id=event.id, horizon=spec["horizon"], branch=spec["branch"], version=event.version, created_at=fetched)
        db.add(chain)
        db.flush()
        for step in plan["steps"]:
            link = step["link"]
            row = ChainLink(chain_id=chain.id, position=step["position"], from_node=link["from"], to_node=link["to"], direction=link["direction"], kind=link["kind"], mechanism_th=put(link["mechanism_th"]),
                            counter_reason_th=put(link["counter_reason_th"]), disproved_by_th=put(link["disproved_by_th"]), link_confidence=step["own"], chain_confidence=step["final"], inputs_json=step["inputs"])
            db.add(row)
            db.flush()
            db.add_all(LinkEvidence(link_id=row.id, fact_id=facts[i["fact"]].id, role=i["role"]) for i in link["evidence"])
            if step["warning"] != "none" and content["outcome"] not in FAILED:
                db.add(Warning(event_id=event.id, chain_id=chain.id, node=link["to"], horizon=spec["horizon"], version=event.version, level=step["warning"], reasons_json=step["reasons"],
                               opened_at=str(day), review_by=str(day + timedelta(days=settings()["impact"]["review_days"]))))
    db.flush()
    problems = check(db, event, day)
    if problems:
        db.rollback()
        raise Rejected(problems)
    record(db, "system", "event_saved", slug=event.slug, version=event.version, input_hash=input_hash)
    db.commit()
    return event, True


def current_links(db, event):
    return db.execute(select(Chain, ChainLink).join(ChainLink, ChainLink.chain_id == Chain.id).where(Chain.event_id == event.id, Chain.version == event.version).order_by(Chain.horizon.desc(), Chain.branch, ChainLink.position)).all()


def event_facts(db, event):
    return {f.id: f for f in db.scalars(select(Fact).join(EventFact, EventFact.fact_id == Fact.id).where(EventFact.event_id == event.id))}


def open_warnings(db, event):
    return db.scalars(select(Warning).where(Warning.event_id == event.id, Warning.state == "open")).all()


def unsigned(event):
    return event.outcome not in LAW and event.outcome != "not_applicable"


def text_problems(where, text, facts, bill=False):
    found = [f"E101: {where} อ้างข้อเท็จจริงที่ไม่มีอยู่ {n}" for n in checks.refs_in(text) if n not in facts]
    found += [f"E101: {where} มีตัวเลขที่ไม่มีแหล่งอ้างอิง “{n}”" for n in checks.stray_numbers(text)]
    found += [f"E101: {where} {issue}" for issue in checks.wrong_names(text, facts) + checks.wrong_direction(text, facts)]
    found += [f"E301: {where} มีถ้อยคำชี้นำ “{p}”" for p in checks.advice(text)]
    found += [f"E302: {where} พูดถึงอนาคตเหมือนแน่นอน “{p}”" for p in CERTAIN if p in text]
    return found + [f"E103: {where} เรียกร่างกฎหมายว่าเป็นกฎหมาย “{p}”" for p in AS_LAW if bill and p in text]


def check(db, event, day):
    facts, links, found = event_facts(db, event), current_links(db, event), []
    details, warnings = event.details_json, open_warnings(db, event)
    evidence = {}
    for item in db.scalars(select(LinkEvidence).where(LinkEvidence.link_id.in_([link.id for _, link in links]))):
        evidence.setdefault(item.link_id, []).append(item)
    texts = [("หัวข้อ", event.title_th), *(("เนื้อหา", t) for k in ("retail", "institutional", "watch", "tracker", "price_note") for t in details[k]), *(("สรุปรายวัน", details["daily"][k]) for k in DAILY), ("มุมมอง", event.view_th)]
    texts += [("ส่วนของกฎหมาย", t) for p in db.scalars(select(EventPart).where(EventPart.event_id == event.id)) for t in (p.name_th, p.start_th)]
    texts += [(link.to_node, t) for _, link in links for t in (link.mechanism_th, link.counter_reason_th, link.disproved_by_th)]
    for where, text in texts:
        found += text_problems(where, text, facts, unsigned(event))
    found += [f"E101: {facts[n].key} ไม่มีแหล่งอ้างอิง" for n in sorted(unsourced(db, facts.values()))]
    found += [f"E102: ข้อเท็จจริงหลัก {facts[n].key} ยังไม่ยืนยัน" for n in details["lead"] if n in facts and facts[n].status != "confirmed"]
    chains = {}
    for chain, link in links:
        chains.setdefault(chain.id, []).append(link)
        backing = evidence.get(link.id, [])
        support = [item for item in backing if item.role in ("primary", "secondary", "analog")]
        if not support or not all(t.strip() for t in (link.mechanism_th, link.counter_reason_th, link.disproved_by_th)):
            found.append(f"E201: ผลต่อ {link.to_node} ขาดหลักฐาน กลไก เหตุผลแย้ง หรือสิ่งที่จะหักล้าง")
        if support and all(facts[item.fact_id].key.startswith("px.") for item in support if item.fact_id in facts):
            found.append(f"E501: ผลต่อ {link.to_node} อ้างเพียงราคาที่เปลี่ยน")
        if link.kind != "fact" and not any(h in link.mechanism_th for h in HEDGES):
            found.append(f"E302: กลไกของ {link.to_node} ต้องบอกว่าเป็นไปได้ ไม่ใช่แน่นอน")
        if group(link.to_node)["level"] == "index":
            try:
                index_weight(link.from_node, link.to_node, db.scalars(select(Weight)).all(), day)
            except Blocked as error:
                found.append(f"{error.code}: {error.reason}")
    for steps in chains.values():
        if len(steps) > 3 or steps[0].from_node != "event" or any(a.to_node != b.from_node for a, b in zip(steps, steps[1:])):
            found.append("E204: ลำดับผลกระทบยาวเกินไปหรือไม่ต่อกัน")
        rebuilt = [Link(s.kind, Evidence(**{k: s.inputs_json[k] for k in Evidence.__dataclass_fields__})) for s in steps]
        expected = [capped(level, event.outcome) for level in chain_confidence(rebuilt)]
        if expected != [s.chain_confidence for s in steps] or [capped(link_confidence(r) or "low", event.outcome) for r in rebuilt] != [s.link_confidence for s in steps]:
            found.append("E203: ความมั่นใจที่บันทึกไม่ตรงกับที่คำนวณได้")
    for item in warnings:
        link = next((s for s in chains.get(item.chain_id, []) if s.to_node == item.node), None)
        if link is None or not item.horizon or not link.counter_reason_th.strip() or not link.disproved_by_th.strip() or (event.outcome == "pending" and not event.condition_th):
            found.append(f"E303: คำเตือนของ {item.node} ขาดช่วงเวลา เงื่อนไข เหตุผลแย้ง หรือสิ่งที่จะทำให้จบ")
    if event.outcome in FAILED and warnings:
        found.append("E303: ร่างกฎหมายไม่ผ่านแล้ว แต่ยังมีคำเตือนเปิดอยู่")
    return list(dict.fromkeys(found))


def explain(db, event):
    warnings = {(w.node, w.horizon): w.level for w in open_warnings(db, event)}
    for chain, link in current_links(db, event):
        given = {k: link.inputs_json[k] for k in Evidence.__dataclass_fields__}
        yield f"{chain.horizon} {link.from_node} -> {link.to_node} [{link.direction}, {link.kind}]"
        yield f"    Evidence({', '.join(f'{k}={v}' for k, v in given.items())})"
        yield f"    points {link.inputs_json['points']} = {link.inputs_json['score']} -> {link.inputs_json['before_cap']}; shown {link.chain_confidence}; warning {warnings.get((link.to_node, chain.horizon), 'none')}"
    for item in event.details_json["blocked"]:
        yield f"{item['horizon']} -> {item['node']} hidden, {item['code']}: {item['reason']}"


def amend(db, slug, old, new, why, day):
    event = db.scalar(select(Event).where(Event.slug == slug))
    if event is None or not old.strip() or not why.strip():
        raise LookupError("ต้องระบุเรื่อง ข้อความเดิม และเหตุผลให้ถูกต้อง")
    before, count = set(check(db, event, day)), 0

    def swap(value):
        nonlocal count
        if isinstance(value, str):
            count += value.count(old)
            return value.replace(old, new)
        if isinstance(value, list):
            return [swap(v) for v in value]
        return {k: swap(v) for k, v in value.items()} if isinstance(value, dict) else value

    texts = ("retail", "institutional", "watch", "daily")
    event.details_json = event.details_json | {k: swap(event.details_json[k]) for k in texts}
    event.title_th = swap(event.title_th)
    for _, link in current_links(db, event):
        link.mechanism_th, link.counter_reason_th, link.disproved_by_th = swap([link.mechanism_th, link.counter_reason_th, link.disproved_by_th])
    db.flush()
    added = [p for p in check(db, event, day) if p not in before]
    if not count or added:
        db.rollback()
        raise LookupError("; ".join(added) or "ไม่พบข้อความเดิม")
    record(db, "editor", "wording_amended", slug=slug, old=old, new=new, why=why)
    db.commit()
    return count
