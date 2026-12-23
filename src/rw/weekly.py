from datetime import date, timedelta

from sqlalchemy import select

from rw import events, history, recheck
from rw.cite import Citations
from rw.config import settings
from rw.daily import length
from rw.db import Claim, Event
from rw.event_page import HORIZON, ORDER, approval, digest, effects, thai
from rw.groups import groups

EACH = 3


def code(day):
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def number(day):
    year, week, _ = day.isocalendar()
    return year * 100 + week


def moves(day):
    found = []
    for name, spec in groups().items():
        if spec["level"] == "index" or not spec["proxy"].get("symbol"):
            continue
        try:
            rows = history.weekly(history.series(name), day)
        except LookupError:
            continue
        if len(rows) > 1 and date.fromisoformat(rows[-1][0]) >= day - timedelta(days=12):
            found.append({"node": name, "name": spec["name_th"], "symbol": spec["proxy"]["symbol"], "from": rows[-2][0], "to": rows[-1][0], "value": rows[-1][1] / rows[-2][1] - 1})
    if not found:
        return None
    last = max(m["to"] for m in found)
    found = sorted((m for m in found if m["to"] == last), key=lambda m: -m["value"])
    shown = lambda rows: [m | {"shown": f"{m['value']:+.1%}"} for m in rows]
    return {"up": shown([m for m in found if m["value"] > 0][:EACH]), "down": shown([m for m in reversed(found) if m["value"] < 0][:EACH]), "from": thai(min(m["from"] for m in found)), "to": thai(last), "total": len(found)}


def build(db, day, render, event_hash):
    first = day - timedelta(days=settings()["daily"]["story_days"])
    listed = [e for e in db.scalars(select(Event).order_by(Event.material_score.desc(), Event.id)) if str(first) <= e.first_seen <= str(day) and e.material_score >= settings()["daily"]["min_score"]]
    left_out = [[e.title_th, p[0]] for e in listed if (p := events.check(db, e, day) or (["E201: ยังบอกไม่ได้ว่ากระทบกลุ่มใด"] if not events.current_links(db, e) else []))]
    listed = [e for e in listed if events.current_links(db, e) and not events.check(db, e, day)][: settings()["daily"]["max_stories"]]
    cite = Citations({n: f for e in listed for n, f in events.event_facts(db, e).items()})
    spans = {h: [] for h in HORIZON}
    for event in listed:
        for effect in effects(db, event, cite, day, proof=False):
            spans[effect["horizon"]].append(effect | {"slug": event.slug})
    for rows in spans.values():
        rows.sort(key=lambda x: -ORDER.index(x["warning"]))
    stories = [{"title": cite.text(e.details_json["daily"]["headline"]), "what": cite.text(e.details_json["daily"]["what"]), "slug": e.slug} for e in listed]
    week = moves(day)
    body = render({"day": thai(str(day)), "stories": stories, "spans": [(HORIZON[h], rows) for h, rows in spans.items()], "moves": week, "claims": len(db.scalars(select(Claim.id)).all()), "citations": list(cite.listing())})
    problems = [] if listed else ["สัปดาห์นี้ยังไม่มีเรื่องที่ผ่านการตรวจ"]
    waiting = [f"E701: ต้องอนุมัติเรื่องนี้ก่อน {e.title_th}" for e in listed if recheck.changed(db, e) or not approval(db, "event", e.id, event_hash(db, e))]
    return {"day": day, "body": body, "hash": digest([body]), "problems": problems, "waiting": waiting, "stale": [p for e in listed for p in recheck.problems(db, e)], "left_out": left_out, "size": length(body), "cited": [cite.facts[n] for n in cite.order], "events": listed, "moves": week}
