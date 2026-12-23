from sqlalchemy import select

from rw.accounts import now, record, stamp
from rw.config import settings
from rw.db import Approval, Published, User
from rw.event_page import bangkok
from rw.facts import display, thai_period


def latest(db, kind, item):
    return db.scalar(select(Published).where(Published.item_type == kind, Published.item == str(item)).order_by(Published.version.desc()))


def versions(db, kind, item):
    return [describe(db, row) for row in db.scalars(select(Published).where(Published.item_type == kind, Published.item == str(item)).order_by(Published.version.desc()))]


def describe(db, row):
    approval = db.get(Approval, row.approval_id)
    return {"id": row.id, "version": row.version, "title": row.title_th, "by": db.get(User, approval.user_id).username, "at": bangkok(row.published_at), "label": approval.label, "note": row.note_th, "noted": bangkok(row.published_at) if row.note_th else None}


def copied(facts):
    return [{
        "id": f.id, "key": f.key, "label": f.label, "period": f.period, "value": f.value, "unit": f.unit, "value_type": f.value_type, "shown": display(f), "status": f.status, "caveat": f.caveat,
        "source_name": f.source_name, "source_url": f.source_url, "price_type": f.price_type, "price_time": f.price_time, "formula": f.formula,
    } for f in facts]


def corrections(last, facts):
    before = {(f["key"], f["period"]): f for f in last.facts_json}
    found = []
    for fact in copied(facts):
        old = before.get((fact["key"], fact["period"]))
        if old and old["shown"] != fact["shown"]:
            found.append(f"{fact['label']} ({thai_period(fact['period'])}) เดิม {old['shown']} แก้เป็น {fact['shown']}")
    return list(dict.fromkeys(found))


def note(last, facts):
    wrong = corrections(last, facts)
    if wrong:
        return "แก้ตัวเลขหรือข้อเท็จจริง: " + " / ".join(wrong)
    known = {(f["key"], f["period"]) for f in last.facts_json}
    return "เพิ่มหรือเปลี่ยนข้อมูลตามเหตุการณ์ใหม่ ข้อเท็จจริงเดิมไม่เปลี่ยน" if {(f.key, f.period) for f in facts} != known else "ปรับถ้อยคำหรือรูปแบบ ข้อเท็จจริงไม่เปลี่ยน"


def publish(db, kind, item, number, title, bodies, facts, content_hash, user, detail=None, **audit):
    moment, last = stamp(now()), latest(db, kind, item)
    approval = Approval(item_type=kind, item_id=number, user_id=user["id"], label=settings()["approval_label"], approved_at=moment, content_hash=content_hash)
    db.add(approval)
    db.flush()
    made = Published(
        item_type=kind, item=str(item), version=last.version + 1 if last else 1, title_th=title, bodies_json=bodies, facts_json=copied(facts), detail_json=detail or {}, content_hash=content_hash,
        approval_id=approval.id, published_at=moment, note_th=note(last, facts) if last else None, supersedes_id=last.id if last else None,
    )
    db.add(made)
    db.flush()
    record(db, user["name"], f"{kind}_approved", content_hash=content_hash, published=made.id, version=made.version, **audit)
    return made
