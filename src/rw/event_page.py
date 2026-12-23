import hashlib
import re
from datetime import date, datetime, timedelta

from sqlalchemy import select

from rw.accounts import now, record, stamp
from rw.cite import Citations
from rw.config import settings, tz
from rw.db import Approval, EventPart, LinkEvidence, User
from rw.events import FAILED, LAW, current_links, event_facts, open_warnings, tenth_day
from rw.facts import display, thai_date, thai_period
from rw.groups import group

HORIZON = {"3-12m": "ช่วง 3 ถึง 12 เดือนข้างหน้า", "1-3y": "ช่วง 1 ถึง 3 ปีข้างหน้า"}
LEVEL = {"watch": "ติดตาม", "caution": "ระวัง", "elevated": "เสี่ยงสูงขึ้น"}
CONFIDENCE = {"low": "ต่ำ", "medium": "ปานกลาง", "high": "สูง"}
DIRECTION = {"negative": "อาจถูกกดดัน", "positive": "อาจได้ประโยชน์", "unclear": "ทิศทางยังไม่ชัด"}
KIND = {"fact": "เกิดขึ้นแล้ว", "supported": "มีแหล่งข้อมูลรองรับ", "inference": "ข้อสรุปจากข้อเท็จจริง"}
ROLE = {"primary": "เอกสารต้นทาง", "secondary": "แหล่งข่าว", "exposure": "ตัวเลขผลกระทบ", "analog": "เหตุการณ์ในอดีต", "contrary": "หลักฐานแย้ง"}
LEGAL = {
    "proposed": "เสนอร่างแล้ว", "passed_one": "ผ่านสภาเดียว", "passed": "ผ่านทั้งสองสภา ยังไม่เป็นกฎหมาย", "signed": "เป็นกฎหมายแล้ว รอเริ่มใช้",
    "in_force": "มีผลบังคับใช้แล้ว", "failed": "ไม่ผ่านเป็นกฎหมาย", "reversed": "ถูกยกเลิก", "not_applicable": "ไม่ใช่เรื่องกฎหมาย",
}
PART = LEGAL | {"passed": "ยังไม่เริ่ม"}
OUTCOMES = [("signed", "ประธานาธิบดีลงนาม"), ("unsigned_law", "เป็นกฎหมายโดยไม่ลงนาม"), ("vetoed", "ประธานาธิบดียับยั้ง"), ("died_unsigned", "ตกไปโดยไม่ลงนาม")]
POINTS = {
    "primary": "เอกสารต้นทางรองรับกลไก", "independent_secondary": "แหล่งข่าวอิสระที่รองรับกลไก", "exposure_measured": "วัดผลกระทบของกลุ่มได้",
    "analog": "เหตุการณ์คล้ายกันในอดีต", "credible_contrary": "มีหลักฐานแย้ง", "stale_key_data": "ข้อมูลหลักเก่าเกินกำหนด",
}
HIDE_AFTER = 45
ORDER = [None, "watch", "caution", "elevated"]


def digest(parts):
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def thai(text):
    return thai_date(date.fromisoformat(text))


def shown_warnings(db, event, day):
    return {(w.node, w.horizon): w for w in open_warnings(db, event) if date.fromisoformat(w.opened_at) + timedelta(days=HIDE_AFTER) >= day}


def effects(db, event, cite, day, only=None, proof=True):
    facts, warnings = cite.facts, shown_warnings(db, event, day)
    links = current_links(db, event)
    evidence = {}
    for item in db.scalars(select(LinkEvidence).where(LinkEvidence.link_id.in_([link.id for _, link in links]))):
        evidence.setdefault(item.link_id, []).append(item)
    for chain, link in links:
        if only is not None and (link.to_node, chain.horizon) not in only:
            continue
        warning = warnings.get((link.to_node, chain.horizon))
        condition = event.condition_th + " " if event.condition_th else ""
        backing = sorted(evidence.get(link.id, []), key=lambda e: (list(ROLE).index(e.role), e.fact_id))
        yield {
            "node": link.to_node, "horizon": chain.horizon, "group": group(link.to_node)["name_th"], "origin": "ร่างกฎหมาย" if link.from_node == "event" and event.outcome not in LAW else "กฎหมาย" if link.from_node == "event" else group(link.from_node)["name_th"],
            "warning": warning.level if warning else None, "level": LEVEL[warning.level] if warning else None, "direction": link.direction, "direction_th": DIRECTION[link.direction],
            "confidence": CONFIDENCE[link.chain_confidence], "kind": KIND[link.kind], "mechanism": condition + cite.text(link.mechanism_th), "counter": cite.text(link.counter_reason_th),
            "end": cite.text(link.disproved_by_th), "review_by": thai(warning.review_by) if warning else None,
            "evidence": [{"role": ROLE[e.role], "label": facts[e.fact_id].label, "value": display(facts[e.fact_id]) if facts[e.fact_id].value_type == "number" else "", "period": thai_period(facts[e.fact_id].period),
                          "quote": re.sub(r"<[^>]+>", " ", next(iter(facts[e.fact_id].notes), "")).strip(), "mark": cite.mark(e.fact_id)} for e in backing if proof],
            "points": [(POINTS[k], v) for k, v in link.inputs_json["points"].items()], "score": link.inputs_json["score"], "capped": link.inputs_json["capped_by_law"],
            "reasons": warning.reasons_json if warning else [],
        }


def build(db, event, audience, day):
    facts, details = event_facts(db, event), event.details_json
    cite = Citations(facts)
    lead = {"title": event.title_th, "summary": [cite.text(t) for t in details[audience]]}
    links, horizons = current_links(db, event), {}
    for effect in effects(db, event, cite, day):
        horizons.setdefault(effect["horizon"], []).append(effect)
    parts = [{
        "name": cite.text(p.name_th), "start": cite.text(p.start_th, [p.fact_id]), "state": PART[p.legal_status],
        "date": (f"เริ่ม {thai(p.starts_on)}" if p.legal_status == "in_force" else f"ไม่เกิน {thai(p.starts_on)}") if p.starts_on else "",
    } for p in db.scalars(select(EventPart).where(EventPart.event_id == event.id).order_by(EventPart.position))]
    hint = next((f for f in facts.values() if f.key == "press_hint"), None)
    law = event.event_type == "law"
    return lead | {
        "audience": audience, "status": LEGAL[event.legal_status], "settled": event.outcome in LAW, "failed": FAILED.get(event.outcome),
        "horizons": [(HORIZON[k], sorted(v, key=lambda x: -ORDER.index(x["warning"]))) for k, v in horizons.items()],
        "law": law and {
            "outcomes": [{"name": name, "now": event.outcome == key} for key, name in OUTCOMES], "pending": event.outcome == "pending",
            "received": thai(event.received_on) if event.received_on else None, "tenth": thai(str(tenth_day(date.fromisoformat(event.received_on)))) if event.received_on else None,
            "notes": [cite.text(t) for t in details["tracker"]], "hint": {"label": hint.label, "mark": cite.mark(hint.id)} if hint and event.outcome == "pending" and not event.received_on else None,
            "none_mark": [cite.mark(f.id) for f in facts.values() if f.key in ("not_presented", "not_on_list")], "parts": parts,
        },
        "companies": [{"name": c["name"], "basis": c["basis"], "rows": [{"value": cite.text(f"{{{{fact:{n}}}}}"), "period": thai_period(facts[n].period)} for n in c["facts"]]} for c in details["companies"]],
        "exposures": [{
            "name": group(name)["name_th"], "measured": e["measured"], "coverage": cite.text(f"{{{{fact:{e['facts'][0]}}}}}"), "averaged": cite.text(f"{{{{fact:{e['facts'][1]}}}}}"), "share": cite.text(f"{{{{fact:{e['facts'][2]}}}}}"),
            "missing": e["missing"], "apart": e["apart"], "fund": e["fund"], "whole": not group(name)["holdings"].get("symbols"), "as_of": thai(e["weights_as_of"]),
        } for name, e in details["exposures"].items() if e["facts"]],
        "minimum": f"{settings()['impact']['min_coverage']:.0%}",
        "prices": [{"name": facts[n].label, "day": thai_period(facts[n].period), "move": cite.text(f"{{{{fact:{n}}}}}")} for n in details["prices"]],
        "price_note": cite.text(details["price_note"][0]),
        "watch": [cite.text(t) for t in details["watch"]], "view": event.view_th.strip(),
        "funds": [{"name": group(n)["name_th"], "url": spec["url"], "checked": thai(str(spec["checked_on"]))} for n in dict.fromkeys(link.to_node for _, link in links) if (spec := group(n).get("funds") or {}).get("checked_on")],
        "citations": list(cite.listing()),
    }


def bangkok(moment):
    local = datetime.fromisoformat(moment).astimezone(tz())
    return f"{thai_date(local.date())} เวลา {local:%H:%M} น."


def approval(db, kind, number, content_hash):
    row = db.execute(select(Approval, User).join(User, User.id == Approval.user_id).where(Approval.item_type == kind, Approval.item_id == number, Approval.content_hash == content_hash).order_by(Approval.id.desc())).first()
    return {"by": row[1].username, "at": bangkok(row[0].approved_at), "label": row[0].label} if row else None


def approve(db, kind, number, user, content_hash, **detail):
    db.add(Approval(item_type=kind, item_id=number, user_id=user["id"], label=settings()["approval_label"], approved_at=stamp(now()), content_hash=content_hash))
    record(db, user["name"], f"{kind}_approved", content_hash=content_hash, **detail)
    db.commit()
