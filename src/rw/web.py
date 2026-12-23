import hmac
import re
from contextvars import ContextVar
from datetime import date
from typing import Literal
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from sqlalchemy import select
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import HTMLResponse

from rw import accounts, brief, charts, checks, claims, daily, event_page, events, experts, group_page, past, publish, recheck, snapshot, trend, verify, weekly
from rw.cite import MOMENTS, Citations, ranges
from rw.config import ROOT, load, settings, today
from rw.db import Briefing, Claim, Event, ExpertView, MechanismCheck, NeedsMigration, PricePoint, Published, Run, Snapshot, Stage, Story, Text, session
from rw.facts import PLACEHOLDER, EditionLocked, store, by_ref, display, edition_facts, show, thai_date, thai_period
from rw.groups import groups
from rw.write.story import SECTIONS

app = FastAPI(title="Robowealth briefing", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings()["hosts"])
pages = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())
USER = ContextVar("user", default=None)
pages.globals["user"] = USER.get
pages.filters["ranges"] = ranges
COOKIE = "rw_session"
REVIEWERS = ("reviewer", "admin")
HEADERS = {
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
}


STATUS_NAMES = {"confirmed": "ยืนยันแล้ว", "single_source": "แหล่งเดียว", "conflict": "ข้อมูลขัดแย้ง", "unverified": "ยังไม่ยืนยัน"}
NOTE_NAMES = {"warning": "บรีฟเตือนไว้", "arithmetic": "บรีฟคำนวณเอง", "not_found": "บรีฟหาไม่พบ", "unclear_period": "ช่วงเวลาไม่ชัด", "sum": "ราคาปิดก่อนหน้าบวกส่วนต่างไม่เท่ากับราคาปิด", "own_change": "ไม่มีแหล่งใดบอกส่วนต่าง จึงคำนวณจากราคาปิดสองวันเอง"}
SECTION_NAMES = {
    "intro": "ภาพรวม", "moved": "สิ่งที่ขยับตลาด", "regional": "ตลาดภูมิภาค", "thailand": "ไทย", "macro": "เศรษฐกิจและธนาคารกลาง", "themes": "กลุ่มธุรกิจและธีม",
    "names": "หุ้นรายตัว", "commodities": "สินค้าโภคภัณฑ์ ค่าเงิน และคริปโต", "credit": "ตราสารหนี้", "flows": "กระแสเงินทุน", "calendar": "ปฏิทิน", "ideas": "ไอเดียการลงทุน", "think": "ประเด็นชวนคิด", "unknown": "ไม่รู้จักหัวข้อ",
}
MAX_BRIEF = 1_000_000
RUN_STAGES = {"collect": "เก็บข่าวและราคา", "facts": "ตรวจตัวเลข", "laws": "ตรวจสถานะร่างกฎหมาย", "stories": "อ่านข่าวและร่างเรื่อง", "prices": "ราคาย้อนหลัง", "claims": "ตรวจมุมมองเดิม", "trend": "แนวโน้มราคากลุ่ม", "pages": "สร้างหน้า"}


def simple(name, status=200, **values):
    return HTMLResponse(pages.get_template(name).render(labels=settings()["labels"], day=today(), **values), status)


def stop(status, message):
    return simple("message.html", status, title="เปิดหน้านี้ไม่ได้", message=message)


@app.exception_handler(HTTPException)
def explain(request, error):
    return stop(error.status_code, error.detail)


def admit(request):
    path, origin = request.url.path, request.headers.get("origin")
    if request.method == "POST" and origin and urlparse(origin).netloc != request.headers.get("host"):
        return None, stop(403, "ส่งข้อมูลจากหน้าอื่นไม่ได้")
    if path == "/login" or path.startswith("/static/"):
        return None, None
    try:
        with session() as db:
            user = accounts.current(db, request.cookies.get(COOKIE))
    except NeedsMigration as error:
        return None, stop(503, str(error))
    if user is None:
        return None, RedirectResponse("/login", 303)
    if user["role"] not in REVIEWERS and not (path in ("/", "/logout", "/groups") or request.method == "GET" and path.startswith(("/events/", "/days/", "/groups/", "/weekly/", "/api/v1/"))):
        return None, stop(403, "บัญชีนี้ไม่มีสิทธิ์เปิดหน้านี้")
    return user, None


@app.middleware("http")
async def gate(request, call_next):
    user, refused = await run_in_threadpool(admit, request)
    USER.set(user)
    response = refused or await call_next(request)
    if not request.url.path.startswith("/static/"):
        response.headers.update(HEADERS)
    return response


async def form(request, limit=20_000):
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > limit:
            raise HTTPException(413, "ข้อมูลใหญ่เกินไป")
    sent = {key: values[0] for key, values in parse_qs(body.decode("utf-8", "replace")).items()}
    user = USER.get()
    if user and not hmac.compare_digest(sent.get("csrf", "").encode(), user["csrf"].encode()):
        raise HTTPException(403, "หน้านี้หมดอายุ กรุณาเปิดใหม่แล้วลองอีกครั้ง")
    return sent


@app.get("/login")
def login_page():
    return simple("login.html", title="เข้าสู่ระบบ", error=None)


@app.post("/login")
async def login(request: Request):
    sent = await form(request)

    def attempt():
        with session() as db:
            return accounts.login(db, sent.get("username", ""), sent.get("password", ""))

    try:
        token = await run_in_threadpool(attempt)
    except accounts.TooManyTries:
        return simple("login.html", 429, title="เข้าสู่ระบบ", error="ลองผิดหลายครั้งเกินไป กรุณารอสักครู่")
    except NeedsMigration as error:
        return stop(503, str(error))
    if token is None:
        return simple("login.html", 401, title="เข้าสู่ระบบ", error="ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")
    response = RedirectResponse("/", 303)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=settings()["session_hours"] * 3600)
    return response


@app.post("/logout")
async def logout(request: Request):
    await form(request)
    with session() as db:
        accounts.logout(db, request.cookies.get(COOKIE))
    response = RedirectResponse("/login", 303)
    response.delete_cookie(COOKIE)
    return response


@app.get("/")
def home():
    with session() as db:
        if is_reviewer():
            day = db.scalar(select(Snapshot.edition_date).order_by(Snapshot.edition_date.desc()))
            return day_page(db, day) if day else stop(200, "ยังไม่มีข้อมูล ให้รัน uv run rw collect ก่อน")
        last = db.scalar(select(Published).where(Published.item_type == "day").order_by(Published.item.desc(), Published.version.desc()))
        return frozen(db, last, "page") if last else stop(200, "ยังไม่มีสรุปข่าวที่ผ่านการอนุมัติ")


def is_reviewer():
    return USER.get()["role"] in REVIEWERS


def build_day(db, day):
    try:
        return daily.build(db, day, pages.get_template("daily_body.html").render, event_hash)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


def frozen(db, row, audience, moving=False, old=False, checked=None):
    if row is None:
        raise HTTPException(404, "ยังไม่มีเนื้อหาที่ผ่านการอนุมัติ")
    several = len(row.bodies_json) > 1
    return simple(
        "frozen.html", title=row.title_th, item_type=row.item_type, row=publish.describe(db, row), body=Markup(row.bodies_json[audience if several else "page"]), moving=moving, old=old, checked=checked,
        switch=several, audience=audience, path=f"/published/{row.id}" if old else f"/events/{row.item}",
    )


def waiting_for(db, kind, item, content_hash, facts):
    last = publish.latest(db, kind, item)
    return {"versions": publish.versions(db, kind, item), "note": publish.note(last, facts) if last and last.content_hash != content_hash else None}


@app.get("/published/{number}")
def show_version(number: int, audience: Literal["retail", "institutional"] = "retail"):
    with session() as db:
        row = db.get(Published, number)
        return frozen(db, row, audience, old=bool(row) and publish.latest(db, row.item_type, row.item).id != row.id)


def day_page(db, day):
    if not is_reviewer():
        last = publish.latest(db, "day", day)
        return frozen(db, last, "page", moving=bool(last) and bool(publish.corrections(last, build_day(db, day)["cited"])))
    built = build_day(db, day)
    approval = None if built["problems"] or built["waiting"] else event_page.approval(db, "day", daily.number(day), built["hash"])
    return simple(
        "daily.html", title="สรุปข่าวเช้านี้", body=Markup(built["body"]), draft=approval is None, problems=built["problems"] + built["waiting"] + built["stale"], approval=approval, gaps=built["snapshot"].gaps,
        built=built, limit=settings()["daily"]["max_characters"], team=experts.team_only(db, built["nodes"], day), history=waiting_for(db, "day", day, built["hash"], built["cited"]),
    )


@app.get("/days/{day}")
def show_day(day: date):
    with session() as db:
        return day_page(db, day)


def sign(db, sent, kind, item, number, title, bodies, facts, content_hash, problems, detail=None, after=None, **audit):
    if problems:
        raise HTTPException(409, "ยังไม่ผ่านการตรวจ จึงอนุมัติไม่ได้")
    if sent.get("read") != "yes":
        raise HTTPException(409, "ต้องอ่านทุกบรรทัดและยืนยันก่อนอนุมัติ")
    if not hmac.compare_digest(sent.get("content_hash", "").encode(), content_hash.encode()):
        raise HTTPException(409, "เนื้อหาเปลี่ยนไปหลังจากที่เปิดหน้านี้ กรุณาอ่านใหม่ก่อนอนุมัติ")
    last = publish.latest(db, kind, item)
    if last and last.content_hash == content_hash:
        raise HTTPException(409, "เนื้อหานี้เผยแพร่ไปแล้ว ไม่มีอะไรเปลี่ยน")
    publish.publish(db, kind, item, number, title, bodies, facts, content_hash, USER.get(), detail, **audit)
    if after:
        after()
    db.commit()


@app.post("/days/{day}/approve")
async def approve_day(day: date, request: Request):
    sent = await form(request)
    with session() as db:
        built = build_day(db, day)
        shown = daily.row(built)
        shown.snapshot_id, shown.event_ids, shown.left_out = built["snapshot"].id, [e.id for e in built["events"]], built["left_out"]
        db.add(shown)
        detail = {"events": [e.slug for e in built["events"]], "headline": built["headline"]}
        sign(db, sent, "day", day, daily.number(day), "สรุปข่าวเช้านี้", {"page": built["body"]}, built["cited"], built["hash"], built["problems"] + built["waiting"] + built["stale"], detail, day=str(day), events=shown.event_ids, left_out=shown.left_out)
    return RedirectResponse(f"/days/{day}", 303)


@app.post("/days/{day}/view")
async def write_view(day: date, request: Request):
    sent = await form(request)
    words, by = sent.get("view", "").strip(), sent.get("by", "").strip()
    if words and not by or len(words) > 600:
        raise HTTPException(400, "ต้องใส่ชื่อผู้เขียน และข้อความต้องไม่เกิน 600 ตัวอักษร")
    with session() as db:
        shown = daily.row(build_day(db, day))
        shown.view_th, shown.view_by, shown.view_at = words, by or None, accounts.stamp(accounts.now())
        db.add(shown)
        accounts.record(db, USER.get()["name"], "robowealth_view_saved", day=str(day), by=by, empty=not words)
        db.commit()
    return RedirectResponse(f"/days/{day}", 303)


def group_body(db, name):
    return group_page.build(db, name, today(), pages.get_template("group_body.html").render, event_hash)


@app.get("/groups")
def list_groups():
    rows = []
    with session() as db:
        for name, spec in groups().items():
            if not is_reviewer():
                last = publish.latest(db, "group", name)
                rows += [{"id": name, "name": spec["name_th"], "now": last.detail_json["now"], "note": ""}] if last else []
                continue
            built = group_body(db, name)
            done = not built["problems"] and event_page.approval(db, "group", 0, built["hash"])
            rows.append({"id": name, "name": spec["name_th"], "now": built["now"], "note": "" if done else "ฉบับร่าง" if built["events"] else "ยังไม่มีเหตุการณ์"})
    return simple("groups.html", title="กลุ่มที่เราติดตาม", rows=sorted(rows, key=lambda r: not r["now"]))


@app.get("/groups/{name}")
def show_group(name: str):
    if name not in groups():
        raise HTTPException(404, "ไม่พบกลุ่มนี้")
    with session() as db:
        built = group_body(db, name)
        if not is_reviewer():
            last = publish.latest(db, "group", name)
            return frozen(db, last, "page", moving=bool(last) and (bool(publish.corrections(last, built["cited"])) or any(recheck.changed(db, e) for e in built["events"])))
        approval = None if built["problems"] else event_page.approval(db, "group", 0, built["hash"])
        spec = groups()[name].get("funds") or {}
        return simple(
            "group.html", title=groups()[name]["name_th"], group=name, body=Markup(built["body"]), draft=approval is None, problems=built["problems"] + built["stale"], approval=approval, content_hash=built["hash"],
            unchecked=spec.get("url") if not spec.get("checked_on") else None, team=experts.team_only(db, {name}, today()), history=waiting_for(db, "group", name, built["hash"], built["cited"]),
        )


@app.post("/groups/{name}/approve")
async def approve_group(name: str, request: Request):
    sent = await form(request)
    if name not in groups():
        raise HTTPException(404, "ไม่พบกลุ่มนี้")
    with session() as db:
        built = group_body(db, name)
        sign(db, sent, "group", name, 0, groups()[name]["name_th"], {"page": built["body"]}, built["cited"], built["hash"], built["problems"] + built["stale"], {"now": built["now"]}, group=name)
    return RedirectResponse(f"/groups/{name}", 303)


def expert_page(error=None, status=200):
    with session() as db:
        views = [experts.describe(db, v) for v in db.scalars(select(ExpertView).order_by(ExpertView.node, ExpertView.published_at.desc()))]
    units = [(firm, unit) for firm, found in load("firms").items() for unit in found]
    return simple("experts.html", status, title="มุมมองผู้เชี่ยวชาญ", views=views, error=error, units=units, nodes=[(k, g["name_th"]) for k, g in groups().items()], stances=experts.STANCE, spans=experts.HORIZON, measures=experts.MEASURE)


@app.get("/experts")
def list_experts():
    return expert_page()


@app.post("/experts")
async def add_expert(request: Request):
    sent = await form(request)
    sent["firm"], _, sent["unit"] = sent.pop("who", "").partition("|")
    try:
        with session() as db:
            experts.add(db, sent, USER.get()["name"])
    except experts.Refused as error:
        return expert_page(str(error), 400)
    return RedirectResponse("/experts", 303)


@app.post("/experts/{number}/{action}")
async def clear_expert(number: int, action: Literal["clear", "withdraw"], request: Request):
    await form(request)
    with session() as db:
        found = db.get(ExpertView, number)
        if found is None:
            raise HTTPException(404, "ไม่พบมุมมองนี้")
        try:
            experts.set_cleared(db, found, USER.get(), action == "clear")
        except experts.Refused as error:
            return expert_page(str(error), 409)
    return RedirectResponse("/experts", 303)


def opened_event(db, slug):
    found = db.scalar(select(Event).where(Event.slug == slug))
    if found is None:
        raise HTTPException(404, "ไม่พบเหตุการณ์นี้")
    return found


def event_body(db, item, audience):
    return pages.get_template("event_body.html").render(event_page.build(db, item, audience, today()))


def event_bodies(db, item):
    return {audience: event_body(db, item, audience) for audience in ("retail", "institutional")}


def event_hash(db, item):
    return event_page.digest(event_bodies(db, item).values())


def event_facts(db, item):
    return list({f.id: f for audience in ("retail", "institutional") for f in event_page.build(db, item, audience, today())["facts"]}.values())


@app.get("/events/{slug}")
def show_event(slug: str, audience: Literal["retail", "institutional"] = "retail"):
    with session() as db:
        item = opened_event(db, slug)
        if not is_reviewer():
            last = publish.latest(db, "event", slug)
            return frozen(db, last, audience, moving=bool(last) and (bool(recheck.changed(db, item)) or bool(publish.corrections(last, event_facts(db, item)))), checked=event_page.bangkok(recheck.checked_at(db, item)))
        content_hash, facts = event_hash(db, item), event_facts(db, item)
        approval = None if recheck.changed(db, item) else event_page.approval(db, "event", item.id, content_hash)
        problems = events.check(db, item, today()) + recheck.problems(db, item)
        return simple(
            "event.html", title=item.title_th, slug=slug, audience=audience, body=Markup(event_body(db, item, audience)), draft=approval is None, problems=problems,
            approval=approval, content_hash=content_hash, checked=event_page.bangkok(recheck.checked_at(db, item)), blocked=item.details_json["blocked"], version=item.version, history=waiting_for(db, "event", slug, content_hash, facts),
        )


@app.post("/events/{slug}/approve")
async def approve(slug: str, request: Request):
    sent = await form(request)
    with session() as db:
        item = opened_event(db, slug)
        problems = events.check(db, item, today()) + recheck.problems(db, item)
        warnings = [{"group": w.node, "horizon": w.horizon, "level": w.level, "opened_at": w.opened_at, "review_by": w.review_by} for w in event_page.shown_warnings(db, item, today()).values()]
        detail = {"legal_status": item.legal_status, "outcome": item.outcome, "warnings": warnings, "groups": sorted({link.to_node for _, link in events.current_links(db, item)})}
        sign(db, sent, "event", slug, item.id, item.title_th, event_bodies(db, item), event_facts(db, item), event_hash(db, item), problems, detail, after=lambda: claims.record(db, item, USER.get(), event_hash(db, item)), slug=item.slug, event_version=item.version)
    return RedirectResponse(f"/events/{slug}", 303)


def build_week(db, day):
    return weekly.build(db, day, pages.get_template("weekly_body.html").render, event_hash)


@app.get("/weekly/{day}")
def show_week(day: date):
    with session() as db:
        last = publish.latest(db, "week", weekly.code(day))
        if not is_reviewer():
            return frozen(db, last, "page")
        built = build_week(db, day)
        problems = built["problems"] + built["waiting"] + built["stale"]
        approval = None if problems else event_page.approval(db, "week", weekly.number(day), built["hash"])
        return simple("weekly.html", title="สรุปประจำสัปดาห์", body=Markup(built["body"]), draft=approval is None, problems=problems, approval=approval, built=built, history=waiting_for(db, "week", weekly.code(day), built["hash"], built["cited"]))


@app.post("/weekly/{day}/approve")
async def approve_week(day: date, request: Request):
    sent = await form(request)
    with session() as db:
        built = build_week(db, day)
        detail = {"day": str(day), "events": [e.slug for e in built["events"]], "moves": built["moves"]}
        sign(db, sent, "week", weekly.code(day), weekly.number(day), "สรุปประจำสัปดาห์", {"page": built["body"]}, built["cited"], built["hash"], built["problems"] + built["waiting"] + built["stale"], detail, day=str(day))
    return RedirectResponse(f"/weekly/{day}", 303)


@app.get("/review")
def review():
    with session() as db:
        day = db.scalar(select(Snapshot.edition_date).order_by(Snapshot.edition_date.desc()))
        if day is None:
            return stop(200, "ยังไม่มีข้อมูล ให้รัน uv run rw collect ก่อน")
        built, week = build_day(db, day), build_week(db, day)
        items = [{"name": e.title_th, "url": f"/events/{e.slug}", "done": bool(event_page.approval(db, "event", e.id, event_hash(db, e))), "problems": events.check(db, e, today()) + recheck.problems(db, e)} for e in built["events"]]
        items.append({"name": "สรุปข่าวเช้านี้", "url": f"/days/{day}", "done": bool(event_page.approval(db, "day", daily.number(day), built["hash"])), "problems": built["problems"] + built["waiting"]})
        items.append({"name": "สรุปประจำสัปดาห์", "url": f"/weekly/{day}", "done": bool(event_page.approval(db, "week", weekly.number(day), week["hash"])), "problems": week["problems"] + week["waiting"]})
        runs = [{"id": r.id, "state": {"running": "กำลังทำงาน", "done": "ครบ", "short": "ทำได้บางส่วน", "failed": "ไม่สำเร็จ"}[r.state], "problems": r.problems, "stages": sorted(({"name": RUN_STAGES.get(s.name, s.name), "state": s.state, "seconds": s.seconds, "model": s.model, "at": s.started_at} for s in db.scalars(select(Stage).where(Stage.run_id == r.id))), key=lambda s: s["at"])} for r in db.scalars(select(Run).order_by(Run.started_at.desc()).limit(3))]
        told = (snapshot.read(day, "stories.json") or {}).get("stories", [])
        return simple("review.html", title="งานของผู้ตรวจ", items=items, runs=runs, told=told, past=list(past.shown(db)), trend=trend.shown(db))


@app.get("/review/record")
def record_page():
    with session() as db:
        return simple("record.html", title="ผลของมุมมองที่ผ่านมา", **claims.shown(db))


@app.post("/review/record/{number}")
async def record_mechanism(number: int, request: Request):
    sent = await form(request)
    if sent.get("happened") not in ("yes", "no", "unclear"):
        raise HTTPException(400, "ต้องเลือกว่ากลไกเกิดขึ้นหรือไม่")
    with session() as db:
        if db.get(Claim, number) is None:
            raise HTTPException(404, "ไม่พบรายการนี้")
        db.add(MechanismCheck(claim_id=number, happened=sent["happened"], note_th=sent.get("note", "").strip()[:500], checked_by=USER.get()["name"], checked_at=accounts.stamp(accounts.now())))
        accounts.record(db, USER.get()["name"], "mechanism_checked", claim=number, happened=sent["happened"])
        db.commit()
    return RedirectResponse("/review/record", 303)


def newest(db, kind):
    found = {}
    for row in db.scalars(select(Published).where(Published.item_type == kind).order_by(Published.version)):
        found[row.item] = row
    return list(found.values())


def envelope(db, row):
    return {"id": row.item, "title": row.title_th, "version": row.version, "approved_at": row.published_at, "approval_label": publish.describe(db, row)["label"], "correction_note": row.note_th, "as_of": max((f["period"] for f in row.facts_json if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f["period"])), default=None), "sources": [{"name": n, "url": u} for n, u in dict.fromkeys((f["source_name"], f["source_url"]) for f in row.facts_json if f["source_url"])]}


@app.get("/api/v1/events")
def api_events():
    with session() as db:
        return [envelope(db, r) | {"groups": r.detail_json.get("groups", []), "legal_status": r.detail_json.get("legal_status"), "warnings": r.detail_json.get("warnings", []), "facts": [{k: f[k] for k in ("label", "shown", "period", "source_url", "caveat")} for f in r.facts_json]} for r in newest(db, "event")]


@app.get("/api/v1/groups/{name}")
def api_group(name: str):
    with session() as db:
        row = publish.latest(db, "group", name)
        if row is None:
            raise HTTPException(404, "ยังไม่มีหน้ากลุ่มที่ผ่านการอนุมัติ")
        return envelope(db, row) | {"now": row.detail_json.get("now", [])}


@app.get("/api/v1/warnings")
def api_warnings():
    with session() as db:
        return [envelope(db, r) | {"event": r.item, "warning": w} for r in newest(db, "event") for w in r.detail_json.get("warnings", [])]


def render(name, saved, **values):
    as_of = saved.finished_at
    html = pages.get_template(name).render(
        day=saved.edition_date, thai_day=thai_date(saved.edition_date), labels=settings()["labels"], gaps=saved.gaps,
        as_of=f"{thai_date(as_of.date())} เวลา {as_of:%H:%M} น.", **values,
    )
    return HTMLResponse(html)


def opened(db, day, everything=False):
    try:
        saved, rows = edition_facts(db, day, everything)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return saved, by_ref(rows)


@app.get("/preview/{day}")
def edition(day: date):
    with session() as db:
        saved, facts = opened(db, day)
        cite = Citations(facts)
        rows = db.execute(select(Story, Text).join(Text, Text.story_id == Story.id).where(Story.snapshot_id == saved.id, Text.audience == "retail").order_by(Story.rank))
        stories = [{"rank": s.rank, "headline": plain(t.headline, facts), "excerpt": plain(t.excerpt, facts)} for s, t in rows]
        has = settings()["briefing_page"] and db.scalar(select(Briefing.id).where(Briefing.snapshot_id == saved.id)) is not None
        imported = snapshot.read(day, "briefing.json") is not None
        return render("edition.html", saved, title="ฉบับวันนี้", draft=True, problems=[], stories=stories, has_briefing=has, imported=imported, cite=cite)


def plain(text, facts):
    return PLACEHOLDER.sub(lambda m: display(facts[int(m[1])], bool(m[2])) if int(m[1]) in facts and m[2] != "|cite" else "", text)


@app.get("/preview/{day}/briefing")
def briefing(day: date):
    with session() as db:
        saved, facts = opened(db, day)
        item = db.scalar(select(Briefing).where(Briefing.snapshot_id == saved.id))
        if item is None or not settings()["briefing_page"]:
            raise HTTPException(404, "ยังไม่มีบทสรุปของวันนี้")
        cite = Citations(facts)
        body = {
            "bottom_line": cite.blocks(item.bottom_line),
            "market_status": cite.blocks(item.market_status),
            "sections": [{"heading": s["heading"], "blocks": cite.blocks(s["blocks"]), "table": cite.table(s["table"])} for s in item.sections],
        }
        return render("briefing.html", saved, title="สรุปตลาดเช้า", draft=item.status != "published", problems=item.failed_checks, citations=list(cite.listing()), **body)


def chart_for(db, series, facts):
    rows = db.scalars(select(PricePoint).where(PricePoint.series == series).order_by(PricePoint.day)).all()[-130:]
    fact = next((f for f in facts.values() if f.key == series), None)
    if len(rows) < 10 or fact is None:
        return None
    return {
        "title": fact.label, "svg": Markup(charts.line([(r.day, r.value) for r in rows], title=fact.label)),
        "source": "FRED และกระทรวงการคลังสหรัฐฯ" if series.startswith("ust.") else fact.source_name,
        "period": f"{thai_date(rows[0].day)} ถึง {thai_date(rows[-1].day)}",
    }


@app.get("/preview/{day}/stories/{rank}")
def story(day: date, rank: int, audience: str = "retail"):
    with session() as db:
        saved, facts = opened(db, day)
        found = db.execute(select(Story, Text).join(Text, Text.story_id == Story.id).where(Story.snapshot_id == saved.id, Story.rank == rank, Text.audience == audience)).first()
        if found is None:
            raise HTTPException(404, "ไม่พบเรื่องนี้")
        item, text = found
        cite = Citations(facts)
        return render(
            "story.html", saved, title=plain(text.headline, facts), draft=text.status != "published", problems=text.failed_checks,
            audience=audience, rank=rank, tickers=item.tickers, words=text.word_count,
            headline=cite.text(text.headline), excerpt=cite.text(text.excerpt),
            sections=[{"heading": SECTIONS[k], "blocks": cite.blocks(text.body["sections"][k])} for k in SECTIONS if k in text.body["sections"]],
            table=cite.table(text.body["table"]), view=cite.blocks(text.view),
            disclosure=checks.disclosure(text.model, " ".join([text.headline, text.excerpt, *item.tickers, *(b["text"] for blocks in text.body["sections"].values() for b in blocks)])),
            chart=chart_for(db, item.chart, facts) if item.chart else None, citations=list(cite.listing()),
        )


def check_row(fact):
    shown = display(fact) if fact.value_type != "text" or fact.notes or len(fact.value) < 40 else ""
    return {
        "label": fact.label, "shown": shown, "status": fact.status, "status_name": STATUS_NAMES[fact.status], "period": thai_period(fact.period),
        "moment": MOMENTS.get(fact.moment, ""), "source": fact.source_name, "url": fact.source_url, "notes": [NOTE_NAMES[n] for n in fact.notes],
        "evidence": [{**e, "shown": f"{MOMENTS[e['moment']]} {show_like(fact, e['value'])}"} for e in fact.evidence],
    }


def show_like(fact, value):
    unit = fact.unit or "move"
    return show(value, unit) if re.fullmatch(r"-?[\d.]+", value) else value


@app.get("/preview/{day}/check")
def check_page(day: date):
    with session() as db:
        saved, facts = opened(db, day)
        blocked = len(opened(db, day, everything=True)[1]) - len(facts)
        parsed = snapshot.read(day, "briefing.json")
        if parsed is None:
            raise HTTPException(404, "ยังไม่ได้นำเข้าบรีฟของวันนี้")
        claims = [f for f in facts.values() if f.kind == "briefing"]
        found = verify.issues(claims)
        sections = {}
        for fact in claims:
            sections.setdefault(fact.section, []).append(check_row(fact))
        return render(
            "check.html", saved, title="ตรวจบรีฟเช้า", draft=True, problems=[], unread=len(parsed["unread"]), total=len(claims), blocked=blocked,
            counts=[(STATUS_NAMES[s], s, sum(f.status == s for f in claims)) for s in STATUS_NAMES],
            conflicts=[check_row(f) for kind, f in found if kind == "conflict"], times=[check_row(f) for kind, f in found if kind == "times"],
            sections=[(SECTION_NAMES[k], rows) for k, rows in sections.items()],
            internal=len(parsed["internal"]),
        )


@app.get("/import")
def import_page():
    return simple("import.html", title="นำเข้าบรีฟเช้า", error=None)


@app.post("/import")
async def import_brief(request: Request):
    text = (await form(request, MAX_BRIEF)).get("text", "")
    try:
        parsed = brief.load_text(text)
        store(parsed["edition"])
    except (LookupError, FileNotFoundError, EditionLocked) as error:
        return simple("import.html", 400, title="นำเข้าบรีฟเช้า", error=str(error))
    return RedirectResponse(f"/preview/{parsed['edition']}/check", 303)
