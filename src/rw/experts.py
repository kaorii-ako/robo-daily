import re
from datetime import date, timedelta
from urllib.parse import urlparse

from sqlalchemy import select

from rw import checks, verify
from rw.accounts import now, record, stamp
from rw.config import load, settings, today
from rw.db import MEASURES, ExpertView, Source
from rw.facts import source_for, thai_date
from rw.groups import group, groups
from rw.sources.csv_import import read

HORIZON = {"0-3m": "ไม่เกิน 3 เดือน", "3-12m": "3 ถึง 12 เดือน", "1-3y": "1 ถึง 3 ปี", "3-5y": "3 ถึง 5 ปี", "10y": "10 ปี"}
STANCE = {"positive": "มองบวก", "neutral": "มองเป็นกลาง", "cautious": "มองอย่างระวัง"}
FIELDS = ("firm", "unit", "author", "node", "stance", "horizon", "summary_th", "published_at", "measure", "forecast", "forecast_period")
RULE = "กฎต้นแบบภายใน: หน้าสาธารณะของบริษัทเอง"
MEASURE = {"price_level": "ระดับดัชนี", "price_gain": "ราคาเพิ่มขึ้น ไม่รวมปันผล", "total_return": "ผลตอบแทนรวมปันผล", "growth": "อัตราเติบโต"}
NEEDED = {"firm": "บริษัท", "unit": "หน่วยงานที่แน่ชัด", "published_at": "วันที่", "horizon": "ช่วงเวลา", "summary_th": "สรุปของเรา", "source_url": "ลิงก์", "title": "ชื่อเรื่อง"}
NONE_FOUND = "ยังไม่พบมุมมองที่ต่างออกไปจากแหล่งที่ตรวจ"
HELD_BACK = "มีมุมมองที่ต่างออกไป แต่ยังไม่ได้รับอนุญาตให้แสดงในหน้านี้"
OTHER_PERIOD = "มุมมองทั้งคู่พูดถึงคนละช่วงเวลา จึงยังไม่นับว่าขัดแย้งกัน"


class Refused(LookupError):
    pass


def page_owner(url):
    place = urlparse(url)
    where = (place.hostname or "").removeprefix("www.") + place.path
    found = [(len(site), firm, unit) for firm, units in load("firms").items() for unit, sites in units.items() for site in sites if where == site or where.startswith(site + "/")]
    return max(found)[1:] if found else None


def problems(row):
    found = [f"E401: มุมมองนี้ไม่มี{name}" for key, name in NEEDED.items() if not (row.get(key) or "").strip()]
    if found:
        return found
    if row["unit"] not in load("firms").get(row["firm"], {}):
        found.append(f"E401: ไม่รู้จักหน่วยงาน {row['unit']} ของ {row['firm']}")
    try:
        if date.fromisoformat(row["published_at"]) > today():
            found.append("E401: วันที่ของมุมมองอยู่ในอนาคต")
    except ValueError:
        found.append("E401: วันที่ต้องเป็นรูปแบบ ปี-เดือน-วัน")
    if row.get("forecast") and (row.get("measure") not in MEASURES or not row.get("forecast_period") or not re.fullmatch(r"-?[\d,.]+", row["forecast"])):
        found.append("E401: ตัวเลขคาดการณ์ต้องระบุว่าวัดอะไร และถึงเมื่อใด")
    if row["horizon"] not in HORIZON or row["stance"] not in STANCE or row["node"] not in groups():
        found.append("E401: ช่วงเวลา ทิศทาง หรือกลุ่มไม่ถูกต้อง")
    owner = page_owner(row["source_url"])
    if owner and owner != (row["firm"], row["unit"]):
        found.append(f"E401: ลิงก์เป็นของ {owner[1]} ไม่ใช่ {row['unit']}")
    if not row["source_url"].startswith("https://") or not owner and verify.tier(row["source_url"]) != "news":
        found.append("E401: ลิงก์ต้องเป็นหน้าของบริษัทเอง หรือข่าวจากแหล่งที่เชื่อถือได้")
    if len(row["summary_th"]) > 300:
        found.append("E401: สรุปต้องไม่เกิน 300 ตัวอักษร")
    found += [f"E101: สรุปมีตัวเลขที่ไม่มีแหล่งอ้างอิง “{n}”" for n in checks.stray_numbers(row["summary_th"])]
    return found + [f"E301: สรุปมีถ้อยคำชี้นำ “{p}”" for p in checks.advice(row["summary_th"])]


def add(db, row, actor):
    row = {key: (value or "").strip() for key, value in row.items() if key}
    found = problems(row)
    if found:
        raise Refused("; ".join(found))
    same = [getattr(ExpertView, key) == row[key] for key in ("firm", "unit", "node", "horizon", "published_at")]
    view = db.scalar(select(ExpertView).where(*same)) or ExpertView()
    source = source_for(db, row["source_name"] or row["firm"], row["source_url"], stamp(now()), None, title=row["title"])
    values = {key: row.get(key) or None for key in FIELDS} | {"source_id": source.id, "still_current": row.get("still_current") in ("1", "yes", "on")}
    if view.id and all(getattr(view, key) == value for key, value in values.items()):
        apply_rule(db, view)
        db.commit()
        return view, False
    for key, value in values.items():
        setattr(view, key, value)
    if view.cleared_by is None or view.retail_status == "cleared":
        view.retail_status, view.cleared_by, view.cleared_at = "team_only", None, None
    db.add(view)
    db.flush()
    apply_rule(db, view)
    record(db, actor, "expert_view_saved", firm=row["firm"], unit=row["unit"], node=row["node"], published_at=row["published_at"])
    db.commit()
    return view, True


def apply_rule(db, view):
    if settings()["experts"]["show_own_pages"] and view.cleared_by is None and (view.author or view.firm) and original(db, view):
        view.retail_status, view.cleared_by, view.cleared_at = "cleared", RULE, stamp(now())
        record(db, "system", "expert_view_shown_by_rule", view=view.id, firm=view.firm, unit=view.unit)


def load_file(db):
    saved, refused = 0, []
    for line, row in enumerate(read("expert_views.csv"), 2):
        try:
            saved += add(db, row, "system")[1]
        except Refused as error:
            refused.append(f"แถว {line}: {error}")
    return saved, refused


def as_row(db, view):
    source = db.get(Source, view.source_id)
    return {key: getattr(view, key) for key in FIELDS} | {"source_url": source.url, "title": source.title or source.publisher}


def original(db, view):
    return page_owner(db.get(Source, view.source_id).url) == (view.firm, view.unit)


def set_cleared(db, view, user, cleared):
    if cleared and (not original(db, view) or problems(as_row(db, view))):
        raise Refused("E401: เปิดให้ผู้อ่านทั่วไปได้เฉพาะมุมมองที่ตรวจกับหน้าของบริษัทเองแล้ว")
    view.retail_status, view.cleared_by, view.cleared_at = ("cleared" if cleared else "team_only", user["name"], stamp(now()))
    record(db, user["name"], "expert_view_cleared" if cleared else "expert_view_withdrawn", view=view.id, firm=view.firm, unit=view.unit)
    db.commit()


def current(db, day, cleared=True):
    newest = {}
    for view in db.scalars(select(ExpertView).where(ExpertView.published_at <= str(day)).order_by(ExpertView.published_at.desc(), ExpertView.id.desc())):
        newest.setdefault((view.firm, view.unit, view.node, view.horizon), view)
    limit = str(day - timedelta(days=settings()["experts"]["hide_after_days"]))
    return [v for v in newest.values() if (v.retail_status == "cleared" or not cleared) and (v.published_at >= limit or v.still_current)]


def why_hidden(db, view, day):
    if not original(db, view):
        return "อ้างจากข่าวเท่านั้น ยังไม่ได้อ่านหน้าของบริษัทเอง"
    if view.retail_status != "cleared":
        return f"{view.cleared_by} ถอนไว้" if view.cleared_by else "ยังไม่มีผู้ตรวจเปิดให้"
    old = str(day - timedelta(days=settings()["experts"]["hide_after_days"]))
    return None if view.published_at >= old or view.still_current else f"เก่ากว่า {settings()['experts']['hide_after_days']} วัน และบริษัทไม่ได้ยืนยันว่ายังเป็นมุมมองปัจจุบัน"


def team_only(db, nodes, day):
    return [describe(db, v) | {"why": why} for v in db.scalars(select(ExpertView).where(ExpertView.node.in_(nodes), ExpertView.published_at <= str(day)).order_by(ExpertView.published_at.desc())) if (why := why_hidden(db, v, day))]


def comparable(a, b):
    return bool(a.forecast and b.forecast) and (a.node, a.measure, a.forecast_period) == (b.node, b.measure, b.forecast_period)


def pair(view, others):
    different = [v for v in others if v.node == view.node and v.stance != view.stance and (v.firm, v.unit) != (view.firm, view.unit)]
    return max(different, key=lambda v: (v.horizon == view.horizon, v.published_at), default=None)


def missing(first, everything):
    return HELD_BACK if pair(first, everything) else NONE_FOUND


def featured(db, nodes, day, cleared=True):
    views = current(db, day, cleared)
    fresh = str(day - timedelta(days=settings()["experts"]["new_days"]))
    usable = [v for v in views if v.node in nodes or v.published_at >= fresh]
    if not usable:
        return None
    first = max(usable, key=lambda v: (v.node in nodes, v.published_at))
    second = pair(first, views)
    note = missing(first, current(db, day, cleared=False)) if second is None else None if second.horizon == first.horizon else OTHER_PERIOD
    return {"views": [describe(db, v) for v in (first, second) if v], "note": note}


def for_group(db, node, day, cleared=True):
    views = [v for v in current(db, day, cleared) if v.node == node]
    if not views:
        return None
    stances = {v.stance for v in views}
    clash = any(a.horizon == b.horizon and a.stance != b.stance for a in views for b in views)
    note = None if clash else OTHER_PERIOD if len(stances) > 1 else missing(views[0], current(db, day, cleared=False))
    return {"views": [describe(db, v) for v in sorted(views, key=lambda v: (list(HORIZON).index(v.horizon), v.published_at))], "note": note}


def describe(db, view):
    source = db.get(Source, view.source_id)
    before = db.scalar(select(ExpertView).where(*(getattr(ExpertView, k) == getattr(view, k) for k in ("firm", "unit", "node", "horizon")), ExpertView.published_at < view.published_at).order_by(ExpertView.published_at.desc()))
    return {
        "id": view.id, "name": view.author or view.unit, "firm": view.firm, "unit": view.unit, "date": thai_date(date.fromisoformat(view.published_at)), "horizon": HORIZON[view.horizon],
        "stance": STANCE[view.stance], "group": group(view.node)["name_th"], "summary": view.summary_th, "url": source.url, "title": source.title, "press": None if original(db, view) else source.publisher,
        "changed": STANCE[before.stance] if before and before.stance != view.stance else None, "cleared_by": view.cleared_by, "cleared": view.retail_status == "cleared", "problems": problems(as_row(db, view)), "why": why_hidden(db, view, today()),
        "forecast": f"{MEASURE[view.measure]} {view.forecast} {view.forecast_period}" if view.forecast else None,
    }
