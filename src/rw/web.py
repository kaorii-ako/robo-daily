import re
from datetime import date
from typing import Literal
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape
from sqlalchemy import select
from starlette.responses import HTMLResponse

from rw import brief, charts, checks, pages as views, snapshot, stocks, verify
from rw.config import ROOT, settings, today
from rw.db import Briefing, PricePoint, Story, Text, session
from rw.facts import PLACEHOLDER, EditionLocked, store, by_ref, display, edition_facts, refs_in, show, thai_date, thai_period
from rw.write.common import KINDS
from rw.write.story import SECTIONS

app = FastAPI(title="Robowealth briefing", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
pages = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())


MOMENTS = {"open": "ช่วงเปิดตลาด", "intraday": "ระหว่างวัน", "midday": "ช่วงกลางวัน", "afternoon": "รายงานช่วงบ่าย", "close": "ราคาปิด"}
STATUS_NAMES = {"confirmed": "ยืนยันแล้ว", "single_source": "แหล่งเดียว", "conflict": "ข้อมูลขัดแย้ง", "unverified": "ยังไม่ยืนยัน"}
NOTE_NAMES = {"warning": "บรีฟเตือนไว้", "arithmetic": "บรีฟคำนวณเอง", "not_found": "บรีฟหาไม่พบ", "unclear_period": "ช่วงเวลาไม่ชัด"}
SECTION_NAMES = {
    "intro": "ภาพรวม", "moved": "สิ่งที่ขยับตลาด", "regional": "ตลาดภูมิภาค", "thailand": "ไทย", "macro": "เศรษฐกิจและธนาคารกลาง", "themes": "กลุ่มธุรกิจและธีม",
    "names": "หุ้นรายตัว", "commodities": "สินค้าโภคภัณฑ์ ค่าเงิน และคริปโต", "credit": "ตราสารหนี้", "flows": "กระแสเงินทุน", "calendar": "ปฏิทิน", "ideas": "ไอเดียการลงทุน", "think": "ประเด็นชวนคิด", "unknown": "ไม่รู้จักหัวข้อ",
}
MAX_BRIEF = 1_000_000


class Citations:
    def __init__(self, facts):
        self.facts, self.order = facts, []

    def mark(self, ref):
        if ref not in self.facts:
            return Markup("")
        if ref not in self.order:
            self.order.append(ref)
        number = self.order.index(ref) + 1
        return Markup('<a class="cite" href="#s{0}" aria-label="แหล่งข้อมูลที่ {0}">[{0}]</a>').format(number)

    def text(self, text, extra=()):
        out, last = Markup(""), 0
        for match in PLACEHOLDER.finditer(text):
            fact = self.facts.get(int(match[1]))
            shown = display(fact, bool(match[2])) if fact else "[ไม่พบข้อเท็จจริง]"
            tone = "" if fact and fact.value_type == "text" else "num" if not fact or fact.unit != "move" else "up" if not fact.value.startswith("-") else "down"
            out += escape(text[last:match.start()]) + Markup('<span class="{}" title="{}">{}</span>').format(tone, f"ข้อมูล ณ {thai_period(fact.period)}" if fact else "", shown) + self.mark(int(match[1]))
            last = match.end()
        out += escape(text[last:])
        inline = set(refs_in(text))
        for ref in dict.fromkeys(extra):
            if ref not in inline:
                out += self.mark(ref)
        return out

    def blocks(self, items):
        return [{"kind": b["kind"], "html": self.text(b["text"], b["fact_ids"])} for b in items]

    def table(self, table):
        if not table:
            return None
        return {"headers": table["headers"], "rows": [[self.text(cell["text"], cell["fact_ids"]) if isinstance(cell, dict) else self.text(cell) for cell in row] for row in table["rows"]]}

    def roots(self, fact):
        found = {}
        for ref in fact.inputs or []:
            source = self.facts.get(ref)
            if source:
                found |= {f.ref: f for f in ([source] if source.source_url else self.roots(source))}
        return list(found.values())

    def listing(self):
        for ref in self.order:
            fact = self.facts[ref]
            yield {
                "label": fact.label, "kind": KINDS[fact.kind], "period": thai_period(fact.period), "name": fact.source_name,
                "url": fact.source_url if re.match(r"https?://", fact.source_url or "") else None,
                "published": thai_date(fact.published_at.date()) if fact.published_at else None, "moment": MOMENTS.get(fact.moment, ""),
                "formula": fact.formula, "inputs": [{"name": f.source_name, "label": f.label, "url": f.source_url} for f in self.roots(fact)], "conflict": fact.status == "conflict",
                "also": [e["source"] for e in fact.evidence if e["agrees"] == "yes" and e["trusted"] and e["source"] != fact.source_name],
            }


def render(name, saved, **values):
    as_of = saved.finished_at
    html = pages.get_template(name).render(
        day=saved.edition_date, thai_day=thai_date(saved.edition_date), labels=settings()["labels"], gaps=saved.gaps,
        as_of=f"{thai_date(as_of.date())} เวลา {as_of:%H:%M} น.", **values,
    )
    return HTMLResponse(html)


def opened(db, day):
    try:
        saved, rows = edition_facts(db, day)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return saved, by_ref(rows)


@app.get("/")
def home():
    return RedirectResponse(f"/preview/{today()}")


@app.get("/preview/{day}")
def front(day: date):
    data = snapshot.read(day, "stocks.json")
    if data is None:
        return edition(day)
    with session() as db:
        saved, facts = opened(db, day)
        lead = db.scalar(select(Text).join(Story, Text.story_id == Story.id).where(Story.snapshot_id == saved.id, Text.audience == "retail").order_by(Story.rank))
        return render("stocks.html", saved, title="หุ้นที่ควรรู้วันนี้", draft=True, problems=stock_problems(day), home=views.home(data, day), markets=views.markets(facts), bond=plain(lead.headline, facts) if lead else None)


@app.get("/preview/{day}/team")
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


def stock_data(day):
    data = snapshot.read(day, "stocks.json")
    if data is None:
        raise HTTPException(404, "ยังไม่ได้รวบรวมข้อมูลหุ้นของวันนี้")
    return data


def stock_problems(day):
    parsed = snapshot.read(day, "briefing.json")
    return views.problems(day, brief.secret_words(parsed) if parsed else []) + checks.check_view([])


@app.get("/preview/{day}/stock/{slug}")
def stock_page(day: date, slug: str, audience: Literal["retail", "institutional"] = "retail"):
    data = stock_data(day)
    symbol = next((s for s in views.names() if stocks.slug(s) == slug and s in data["stocks"]), None)
    if symbol is None:
        raise HTTPException(404, "ไม่พบหุ้นนี้")
    with session() as db:
        saved, facts = opened(db, day)
        page = views.stock(data, day, symbol, facts, audience)
        return render("stock.html", saved, title=page["headline"], draft=True, problems=stock_problems(day), s=page, audience=audience)


@app.get("/preview/{day}/theme/{key}")
def theme_page(day: date, key: str):
    data = stock_data(day)
    if key not in stocks.themes():
        raise HTTPException(404, "ไม่พบธีมนี้")
    with session() as db:
        saved, _ = opened(db, day)
        found = views.theme(data, key)
        return render("theme.html", saved, title=found["name"], draft=True, problems=[], t=found)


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
        parsed = snapshot.read(day, "briefing.json")
        if parsed is None:
            raise HTTPException(404, "ยังไม่ได้นำเข้าบรีฟของวันนี้")
        claims = [f for f in facts.values() if f.kind == "briefing"]
        found = verify.issues(claims)
        sections = {}
        for fact in claims:
            sections.setdefault(fact.section, []).append(check_row(fact))
        return render(
            "check.html", saved, title="ตรวจบรีฟเช้า", draft=True, problems=[], unread=parsed["unread"], total=len(claims),
            counts=[(STATUS_NAMES[s], s, sum(f.status == s for f in claims)) for s in STATUS_NAMES],
            conflicts=[check_row(f) for kind, f in found if kind == "conflict"], times=[check_row(f) for kind, f in found if kind == "times"],
            sections=[(SECTION_NAMES[k], rows) for k, rows in sections.items()],
            internal=[(SECTION_NAMES[i["section"]], i["text"]) for i in parsed["internal"]],
        )


@app.get("/import")
def import_page():
    return HTMLResponse(pages.get_template("import.html").render(title="นำเข้าบรีฟเช้า", labels=settings()["labels"], day=today(), error=None))


@app.post("/import")
async def import_brief(request: Request):
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "ส่งข้อมูลจากหน้าอื่นไม่ได้")
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_BRIEF:
            raise HTTPException(413, "ไฟล์ใหญ่เกินไป")
    text = parse_qs(body.decode("utf-8", "replace")).get("text", [""])[0]
    try:
        parsed = brief.load_text(text)
        store(parsed["edition"])
    except (LookupError, FileNotFoundError, EditionLocked) as error:
        page = pages.get_template("import.html").render(title="นำเข้าบรีฟเช้า", labels=settings()["labels"], day=today(), error=str(error))
        return HTMLResponse(page, 400)
    return RedirectResponse(f"/preview/{parsed['edition']}/check", 303)
