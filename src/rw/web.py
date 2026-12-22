import re
from datetime import date

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape
from sqlalchemy import select
from starlette.responses import HTMLResponse

from rw import charts
from rw.config import ROOT, settings, today
from rw.db import Briefing, PricePoint, Story, Text, session
from rw.facts import PLACEHOLDER, by_ref, display, edition_facts, refs_in, thai_date, thai_period
from rw.write.common import KINDS
from rw.write.story import SECTIONS

app = FastAPI(title="Robowealth briefing", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
pages = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())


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
            out += escape(text[last:match.start()]) + Markup('<span class="{}">{}</span>').format(tone, shown) + self.mark(int(match[1]))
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

    def listing(self):
        for ref in self.order:
            fact = self.facts[ref]
            yield {
                "label": fact.label, "kind": KINDS[fact.kind], "period": thai_period(fact.period), "name": fact.source_name,
                "url": fact.source_url if re.match(r"https?://", fact.source_url or "") else None,
                "published": thai_date(fact.published_at.date()) if fact.published_at else None,
                "formula": fact.formula, "conflict": fact.conflict_group,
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
def edition(day: date):
    with session() as db:
        saved, facts = opened(db, day)
        cite = Citations(facts)
        rows = db.execute(select(Story, Text).join(Text, Text.story_id == Story.id).where(Story.snapshot_id == saved.id, Text.audience == "retail").order_by(Story.rank))
        stories = [{"rank": s.rank, "headline": plain(t.headline, facts), "excerpt": plain(t.excerpt, facts)} for s, t in rows]
        has = db.scalar(select(Briefing.id).where(Briefing.snapshot_id == saved.id)) is not None
        return render("edition.html", saved, title="ฉบับวันนี้", draft=True, problems=[], stories=stories, has_briefing=has, cite=cite)


def plain(text, facts):
    return PLACEHOLDER.sub(lambda m: display(facts[int(m[1])], bool(m[2])) if int(m[1]) in facts else "", text)


@app.get("/preview/{day}/briefing")
def briefing(day: date):
    with session() as db:
        saved, facts = opened(db, day)
        item = db.scalar(select(Briefing).where(Briefing.snapshot_id == saved.id))
        if item is None:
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
            view_draft=text.view_origin == "ai_draft" and text.status in ("draft", "reviewed"),
            chart=chart_for(db, item.chart, facts) if item.chart else None, citations=list(cite.listing()),
        )
