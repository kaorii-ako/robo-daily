from datetime import date

from sqlalchemy import select

from rw import events, experts, recheck
from rw.cite import Citations
from rw.daily import SPAN
from rw.db import Chain, ChainLink, Event, Warning
from rw.event_page import HORIZON, LEGAL, LEVEL, ORDER, approval, digest, effects, shown_warnings, thai
from rw.groups import group

STATE = {"open": "ยังเปิดอยู่", "superseded": "ถูกแทนด้วยระดับใหม่", "closed": "สิ้นสุดแล้ว"}


def touching(db, name):
    return db.scalars(select(Event).where(Event.id.in_(
        select(Chain.event_id).join(ChainLink, ChainLink.chain_id == Chain.id).join(Event, Event.id == Chain.event_id).where(ChainLink.to_node == name, Chain.version == Event.version)
    )).order_by(Event.first_seen.desc(), Event.id)).all()


def changes(db, name):
    found = []
    for item in db.scalars(select(Warning).where(Warning.node == name).order_by(Warning.event_id, Warning.horizon.desc(), Warning.version)):
        last = found[-1] if found else None
        if last and (last["key"], last["level"]) == ((item.event_id, item.horizon), LEVEL[item.level]):
            last |= {"state": STATE[item.state], "reason": item.end_reason_th}
        else:
            found.append({"key": (item.event_id, item.horizon), "level": LEVEL[item.level], "span": SPAN[item.horizon], "since": thai(item.opened_at), "state": STATE[item.state], "reason": item.end_reason_th})
    return found


def build(db, name, day, render, event_hash):
    spec, found, now, horizons, problems, stale = group(name), touching(db, name), {}, {}, [], []
    cite = Citations({n: f for e in found for n, f in events.event_facts(db, e).items()})
    for event in found:
        for (node, horizon), warning in shown_warnings(db, event, day).items():
            if node == name and ORDER.index(warning.level) > ORDER.index(now.get(horizon)):
                now[horizon] = warning.level
        for effect in effects(db, event, cite, day, only={(name, h) for h in HORIZON}):
            horizons.setdefault(effect["horizon"], []).append(effect | {"slug": event.slug, "event": event.title_th, "pending": event.outcome == "pending"})
        problems += events.check(db, event, day)
        stale += recheck.problems(db, event)
        if recheck.changed(db, event) or not approval(db, "event", event.id, event_hash(db, event)):
            problems.append(f"E701: ต้องอนุมัติเรื่องนี้ก่อน {event.title_th}")
    views, funds = experts.for_group(db, name, day), spec.get("funds") or {}
    problems += [p for v in (views or {"views": []})["views"] for p in v["problems"]]
    levels = [{"level": LEVEL[now[h]], "tone": now[h], "span": SPAN[h]} for h in HORIZON if h in now]
    body = render({
        "name": spec["name_th"], "now": levels, "horizons": [(HORIZON[h], horizons[h]) for h in HORIZON if h in horizons], "changes": changes(db, name),
        "events": [{"slug": e.slug, "title": e.title_th, "status": LEGAL[e.legal_status]} for e in found], "experts": views,
        "funds": {"url": funds["url"], "checked": thai(str(funds["checked_on"]))} if funds.get("checked_on") else None, "citations": list(cite.listing()),
    })
    return {"body": body, "problems": list(dict.fromkeys(problems)), "stale": stale, "now": levels, "events": found, "cited": [cite.facts[n] for n in cite.order], "hash": digest([name, body, *(event_hash(db, e) for e in found)])}
