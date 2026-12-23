from datetime import datetime, timedelta

import yaml
from sqlalchemy import select

from rw.accounts import now, record, stamp
from rw.config import data_dir, settings, today
from rw.db import Event, StatusCheck
from rw.events import squash
from rw.sources.base import get


def fetched(spec):
    span = {"start": today() - timedelta(days=13), "end": today() + timedelta(days=1)}
    return get(spec["check_url"].format(**span)).text


def run(db, folder, fetch=fetched):
    content = yaml.safe_load((folder / "event.yaml").read_text(encoding="utf-8"))
    event = db.scalar(select(Event).where(Event.slug == content["slug"]))
    if event is None:
        raise LookupError("ต้องบันทึกเหตุการณ์นี้ก่อนจึงจะตรวจสถานะได้")
    found, saved = [], data_dir() / "status" / event.slug
    saved.mkdir(parents=True, exist_ok=True)
    for key, spec in content["sources"].items():
        if not spec.get("check_url"):
            continue
        body = squash(fetch(spec))
        (saved / spec["file"]).write_text(body, encoding="utf-8")
        for fact in (f for f in content["facts"].values() if f.get("source") == key):
            if fact.get("absent") and fact["absent"] in body or fact.get("quote") and squash(fact["quote"]) not in body:
                found.append(f"{spec['publisher']}: {fact['label']} ไม่ตรงกับข้อมูลล่าสุดแล้ว")
    check = StatusCheck(event_id=event.id, checked_at=stamp(now()), same=not found, found=found)
    db.add(check)
    record(db, "system", "status_checked", slug=event.slug, same=not found, found=found)
    db.commit()
    return check


def latest(db, event):
    return db.scalar(select(StatusCheck).where(StatusCheck.event_id == event.id).order_by(StatusCheck.id.desc()))


def checked_at(db, event):
    check = latest(db, event)
    return max(check.checked_at, event.verified_at) if check else event.verified_at


def changed(db, event):
    check = latest(db, event)
    return check.found if check and not check.same and check.checked_at > event.verified_at else []


def problems(db, event):
    if event.event_type != "law" or event.outcome != "pending":
        return []
    found = [f"E103: {line}" for line in changed(db, event)]
    hours = settings()["impact"]["status_hours"]
    if now() - datetime.fromisoformat(checked_at(db, event)) > timedelta(hours=hours):
        found.append(f"E103: ตรวจสถานะร่างครั้งล่าสุดเกิน {hours} ชั่วโมงแล้ว ให้ตรวจใหม่ก่อนอนุมัติ")
    return found
