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

from rw import accounts, brief, charts, checks, event_page, events, recheck, snapshot, verify
from rw.cite import MOMENTS, Citations
from rw.config import ROOT, settings, today
from rw.db import Briefing, Event, NeedsMigration, PricePoint, Story, Text, session
from rw.facts import PLACEHOLDER, EditionLocked, store, by_ref, display, edition_facts, show, thai_date, thai_period
from rw.write.story import SECTIONS

app = FastAPI(title="Robowealth briefing", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings()["hosts"])
pages = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())
USER = ContextVar("user", default=None)
pages.globals["user"] = USER.get
COOKIE = "rw_session"
REVIEWERS = ("reviewer", "admin")
HEADERS = {
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
}


STATUS_NAMES = {"confirmed": "ยืนยันแล้ว", "single_source": "แหล่งเดียว", "conflict": "ข้อมูลขัดแย้ง", "unverified": "ยังไม่ยืนยัน"}
NOTE_NAMES = {"warning": "บรีฟเตือนไว้", "arithmetic": "บรีฟคำนวณเอง", "not_found": "บรีฟหาไม่พบ", "unclear_period": "ช่วงเวลาไม่ชัด"}
SECTION_NAMES = {
    "intro": "ภาพรวม", "moved": "สิ่งที่ขยับตลาด", "regional": "ตลาดภูมิภาค", "thailand": "ไทย", "macro": "เศรษฐกิจและธนาคารกลาง", "themes": "กลุ่มธุรกิจและธีม",
    "names": "หุ้นรายตัว", "commodities": "สินค้าโภคภัณฑ์ ค่าเงิน และคริปโต", "credit": "ตราสารหนี้", "flows": "กระแสเงินทุน", "calendar": "ปฏิทิน", "ideas": "ไอเดียการลงทุน", "think": "ประเด็นชวนคิด", "unknown": "ไม่รู้จักหัวข้อ",
}
MAX_BRIEF = 1_000_000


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
    if user["role"] not in REVIEWERS and not (path in ("/", "/logout") or request.method == "GET" and path.startswith("/events/")):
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
        latest = db.scalar(select(Event.slug).order_by(Event.first_seen.desc(), Event.id.desc()))
    return RedirectResponse(f"/events/{latest}" if latest else f"/preview/{today()}", 303)


def opened_event(db, slug):
    found = db.scalar(select(Event).where(Event.slug == slug))
    if found is None:
        raise HTTPException(404, "ไม่พบเหตุการณ์นี้")
    return found


def event_body(db, item, audience):
    return pages.get_template("event_body.html").render(event_page.build(db, item, audience, today()))


def event_hash(db, item):
    return event_page.digest([event_body(db, item, audience) for audience in ("retail", "institutional")])


@app.get("/events/{slug}")
def show_event(slug: str, audience: Literal["retail", "institutional"] = "retail"):
    with session() as db:
        item = opened_event(db, slug)
        content_hash = event_hash(db, item)
        approval = None if recheck.changed(db, item) else event_page.approval(db, item, content_hash)
        reviewer = USER.get()["role"] in REVIEWERS
        if approval is None and not reviewer:
            raise HTTPException(404, "ยังไม่มีเนื้อหาที่ผ่านการอนุมัติ")
        problems = events.check(db, item, today()) + recheck.problems(db, item) if reviewer else []
        return simple(
            "event.html", title=item.title_th, slug=slug, audience=audience, body=Markup(event_body(db, item, audience)), draft=approval is None, problems=problems,
            approval=approval, reviewer=reviewer, content_hash=content_hash, checked=event_page.bangkok(recheck.checked_at(db, item)), blocked=item.details_json["blocked"] if reviewer else [], version=item.version,
        )


@app.post("/events/{slug}/approve")
async def approve(slug: str, request: Request):
    sent = await form(request)
    with session() as db:
        item = opened_event(db, slug)
        if events.check(db, item, today()) or recheck.problems(db, item):
            raise HTTPException(409, "ยังไม่ผ่านการตรวจ จึงอนุมัติไม่ได้")
        content_hash = event_hash(db, item)
        if not hmac.compare_digest(sent.get("content_hash", "").encode(), content_hash.encode()):
            raise HTTPException(409, "เนื้อหาเปลี่ยนไปหลังจากที่เปิดหน้านี้ กรุณาอ่านใหม่ก่อนอนุมัติ")
        event_page.approve(db, item, USER.get(), content_hash)
    return RedirectResponse(f"/events/{slug}", 303)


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
    return PLACEHOLDER.sub(lambda m: display(facts[int(m[1])], bool(m[2])) if int(m[1]) in facts else "", text)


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
