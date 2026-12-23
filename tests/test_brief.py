import re
from html import unescape

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from conftest import client, hidden
from rw import brief, checks, snapshot, verify
from rw import facts as fact_store
from rw.config import ROOT
from rw.db import Fact, FactInput, FactSource, Text, session
from rw.sources.base import Observation, Result
from rw.write import common, story
from rw.write.common import Block

DAY = "2026-12-22"
SAMPLE = (ROOT / "docs/reference/sample-briefing-2026-12-22.md").read_text(encoding="utf-8")
TABS = re.sub(r"(?m)^(\S.*?\S {4}\S.*)$", lambda m: re.sub(r" {4,}", "\t", m[1]), SAMPLE)
CLOSES = {"^GSPC": (7301.33, 7349.16), "^SPXEW": (8684.15, 8708.98), "KLAC": (152.82, 147.04), "^SET.BK": (1441.21, 1451.74)}


def market(until):
    points = [{"series": f"px.{k}", "day": d, "value": v, "volume": None} for k, pair in CLOSES.items() for d, v in zip(("2026-12-18", "2026-12-21"), pair)]
    rows = [Observation(f"px.{k}", k, str(b), "index", "2026-12-21", "yfinance", "https://finance.yahoo.com", previous=str(a)) for k, (a, b) in CLOSES.items()]
    for key, value, feed, url in (("ust.10y", "5.02", "treasury", "https://home.treasury.gov"), ("fred.DFEDTARL", "4.0", "fred", "https://fred.stlouisfed.org"),
                                  ("fred.DFEDTARU", "4.25", "fred", "https://fred.stlouisfed.org"), ("bot.policy_rate", "1.00", "ธนาคารแห่งประเทศไทย", "https://www.bot.or.th/x")):
        rows.append(Observation(key, key, value, "pct", "2026-12-21", feed, url))
    return Result(observations=rows, points=points)


@pytest.fixture(params=[SAMPLE, TABS], ids=["spaces", "tabs"])
def rows(home, request):
    snapshot.collect(DAY, {"m": market})
    brief.load_text(request.param)
    fact_store.store(DAY)
    with session() as db:
        return fact_store.edition_facts(db, DAY, everything=True)[1]


def one(rows, key):
    return next(f for f in rows if f.key == key)


def test_known_problems_are_flagged(rows):
    found = {(kind, f.key) for kind, f in verify.issues(rows)}
    assert ("conflict", "brief.mv.^SPXEW") in found
    assert ("conflict", "brief.px.^SET.BK") in found
    assert {("times", "brief.mv.KLAC"), ("times", "brief.mv.KLAC.2")} <= found
    early, late = one(rows, "brief.mv.KLAC"), one(rows, "brief.mv.KLAC.2")
    assert (early.value, early.moment, late.value, late.moment) == ("-5", "intraday", "-3.8", "close")


def test_right_figures_are_confirmed(rows):
    assert one(rows, "brief.px.^GSPC").status == "confirmed"
    assert one(rows, "brief.fred.DFEDTARU").value == "4.25"
    assert one(rows, "calc.hedged_yield").status == "confirmed"
    assert one(rows, "brief.mv.GM").status == "unverified"
    assert not [e for f in rows for e in f.evidence if "ไม่ระบุแหล่งที่มา" in e["source"]]


def test_calculated_figures_link_to_their_sources(rows):
    from rw.web import Citations

    cite = Citations({f.ref: f for f in rows})
    cite.mark(one(rows, "calc.hedged_yield").ref)
    links = {i["url"] for i in next(cite.listing())["inputs"]}
    assert links == {"https://home.treasury.gov", "https://fred.stlouisfed.org", "https://www.bot.or.th/x"}


def test_dates_are_not_mixed(rows):
    assert one(rows, "brief.mv.^N225").period == "2026-12-21"
    opening = one(rows, "brief.mv.^N225.2")
    assert (opening.period, opening.moment, opening.value) == (DAY, "open", "-0.23")
    assert one(rows, "brief.px.THB=X").period == "2026-12-18"
    assert one(rows, "brief.mv.^MXX").period == "2026-12-18"
    assert any(f.value == "265" and f.period == "2026-09-11" for f in rows)


def test_notes_survive_and_missing_is_not_zero(rows):
    assert any("arithmetic" in f.notes for f in rows) and any("warning" in f.notes for f in rows)
    mexico = [f for f in rows if f.label.startswith("Mexico") or f.value.startswith("Monday's close not found")]
    assert any("not_found" in f.notes for f in mexico)
    assert not any(f.value in ("0", "0.0") and "not_found" in f.notes for f in rows)


def test_weak_sites_never_confirm():
    row = {"key": "brief.mv.X", "match": "mv.X", "label": "x", "kind": "briefing", "value_type": "number", "value": "1.0", "unit": "move", "period": "2026-12-21",
           "moment": "close", "source_name": "a", "source_url": "https://a.substack.com/1", "tier": "weak", "rough": False}
    other = row | {"key": "brief.mv.X.2", "source_name": "b", "source_url": "https://www.kucoin.com/2"}
    unlisted = row | {"key": "brief.mv.X.3", "source_name": "c", "source_url": "https://new-site.example/3", "tier": "unknown"}
    verify.run([row, other, unlisted], {"points": []})
    assert {row["status"], other["status"], unlisted["status"]} == {"unverified"}


def test_one_publisher_twice_is_one_source():
    row = {"key": "brief.mv.X", "match": "mv.X", "label": "x", "kind": "briefing", "value_type": "number", "value": "1.0", "unit": "move", "period": "2026-12-21",
           "moment": "close", "source_name": "CNBC", "source_url": "https://www.cnbc.com/1", "tier": "news", "rough": False}
    twin = row | {"key": "brief.mv.X.2", "source_name": "CNBC live", "source_url": "https://www.cnbc.com/2"}
    verify.run([row, twin], {"points": []})
    assert row["status"] == "single_source"


def test_advice_stays_internal(rows):
    parsed = snapshot.read(DAY, "briefing.json")
    words = brief.secret_words(parsed)
    assert {"DEMO-CYBERFUND", "DEMOGOLDH", "DEMOCY-D"} <= set(words)
    section = SAMPLE[SAMPLE.index("11. Ideas for"):SAMPLE.index("12. One Thing")]
    lines = [line.strip() for line in re.split(r"\n| {4,}|\t|(?<=[.])\s", section)[1:] if len(line.strip()) > 25]
    stored = " ".join(f"{f.label} {f.value}" for f in rows)
    assert len(lines) > 8 and not [line for line in lines if line in stored]
    assert "I would split" not in stored and "target 7,700" not in stored
    assert checks.leaks("กองทุน DEMO-Cyberfund น่าสนใจ", words) and not checks.leaks("กองทุนตราสารหนี้", words)


def test_unknown_or_missing_sections_are_shown_and_kept_internal():
    text = "Morning, 22 December 2026\n🔥 3. Secret Fund Picks\nLoad up on ABC-FUND today.\n🇹🇭 1. Thailand\n    SET: 1,441.74, up 0.73%.\n"
    parsed = brief.Parser(text).run()
    assert [i["text"] for i in parsed["internal"]] == ["Load up on ABC-FUND today."]
    assert any(c["value"] == "1441.74" for c in parsed["claims"])
    reasons = " ".join(u["text"] for u in parsed["unread"])
    assert "Secret Fund Picks" in reasons and "regional" in reasons


def test_ragged_table_is_reported():
    text = "Morning, 22 December 2026\n🌏 2. Regional Radar\nRegion\tMove\tDriver\nUS\tS&P +0.66%\n"
    assert any("1. Morning" not in u["text"] and "2 ช่อง" in u["reason"] for u in brief.Parser(text).run()["unread"])


def body(text):
    return Block(kind="fact", text=text, fact_ids=[1])


def test_model_cannot_write_the_view_and_advice_never_reaches_a_page(rows, people, monkeypatch):
    assert "view" not in story.Draft.model_fields
    assert "view" not in str(Block.model_json_schema())
    prompts = []

    def fake(edition, task, prompt, system, shape, provider):
        prompts.append(prompt)
        text = [body("กองทุน DEMOGOLDH")]
        return story.Draft(headline="ก", excerpt="ข", what_happened=text, key_numbers=text, earnings=[], comparison=text, outlook=text, risks=text, table_refs=[]), "gemini-x"

    monkeypatch.setattr(common, "generate", fake)
    problems = story.write(DAY, "retail")
    assert any("DEMOGOLDH" in p for p in problems)
    assert "DEMOGOLDH" not in prompts[0] and "ideas" not in prompts[0]
    with session() as db:
        assert db.scalar(select(Text)).view == []
    reviewer = client("ผู้ตรวจ")
    feed = reviewer.get(f"/preview/{DAY}").text
    check = reviewer.get(f"/preview/{DAY}/check").text
    for word in ("DEMO-CYBERFUND", "DEMOCY-D", "Sample idea three, do not add"):
        assert word not in feed and word not in check


def test_import_form(people):
    reviewer = client("ผู้ตรวจ")
    csrf = hidden(reviewer.get("/import"))
    snapshot.collect(DAY, {"m": market})
    assert reviewer.post("/import", data={**csrf, "text": SAMPLE}, headers={"origin": "https://evil.example"}).status_code == 403
    assert reviewer.post("/import", data={**csrf, "text": " "}).status_code == 400
    done = reviewer.post("/import", data={**csrf, "text": SAMPLE})
    assert done.status_code == 303 and done.headers["location"] == f"/preview/{DAY}/check"


def test_disclosure_when_the_story_is_about_the_model_maker():
    assert "Alphabet" in checks.disclosure("gemini-3.8-flash", "Alphabet เปิดตัวโมเดลใหม่")
    assert checks.disclosure("Qwen3.5-9B-Q4_K_M", "Alphabet เปิดตัวโมเดลใหม่") is None
    assert checks.disclosure("gemini-3.8-flash", "พันธบัตรสหรัฐฯ") is None


def test_claims_without_a_source_are_blocked_from_every_page(rows, people):
    with session() as db:
        kept = fact_store.edition_facts(db, DAY)[1]
        blocked = [f for f in rows if f.id not in {k.id for k in kept}]
        assert len(blocked) > 50 and {(f.kind, f.source_url) for f in blocked} == {("briefing", None)}
        assert not fact_store.unsourced(db, kept)
        for fact in kept:
            if fact.kind in ("calculated", "hypothetical"):
                assert fact.formula and db.scalars(select(FactInput).where(FactInput.fact_id == fact.id)).all()
    shown = client("ผู้ตรวจ")
    pages = "".join(shown.get(path).text for path in (f"/preview/{DAY}", f"/preview/{DAY}/check"))
    kept_text = " ".join(f"{f.label} {f.value}" for f in kept)
    alone = [f.value for f in blocked if len(f.value) > 30 and f.value not in kept_text]
    assert len(alone) > 20 and not [v for v in alone if v in unescape(pages)]
    assert f"ซ่อน {len(blocked)} รายการ" in pages


def test_a_calculated_fact_needs_a_formula_and_sourced_inputs(home):
    with session() as db:
        base, bare = [Fact(key=k, label=k, statement=k, kind="briefing", value_type="number", value="1", unit="pct", period="2026-12-21", as_of="2026-12-21", source_name="x") for k in "ab"]
        good, wrong = [Fact(key=k, label=k, statement=k, kind="calculated", value_type="number", value="1", unit="pct", period="2026-12-21", as_of="2026-12-21", source_name="x", formula="a") for k in "cd"]
        db.add_all([base, bare, good, wrong])
        db.flush()
        db.add(FactSource(fact_id=base.id, source_id=fact_store.source_for(db, "BLS", "https://www.bls.gov/x", DAY).id, supports=1))
        fact_store.connect_inputs(db, good, [base.id])
        fact_store.connect_inputs(db, wrong, [base.id, bare.id])
        db.flush()
        assert fact_store.unsourced(db, [base, bare, good, wrong]) == {bare.id, wrong.id}
        good.formula = None
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


SET = {"key": "px.^SET.BK", "label": "SET", "kind": "observed", "value_type": "number", "unit": "index", "period": "2026-12-21", "source_name": "Yahoo Finance", "source_url": "https://finance.yahoo.com/x"}


def news(value, number, key="px.^SET.BK"):
    return SET | {"key": f"brief.{key}", "match": key, "kind": "briefing", "value": value, "unit": "index" if key.startswith("px") else "move", "moment": "close", "rough": False, "tier": "news",
                  "source_name": f"n{number}", "source_url": f"https://{('www.bangkokpost.com', 'www.nationthailand.com', 'www.kaohooninternational.com')[number]}/x"}


def test_the_exchange_beats_news_reports(monkeypatch):
    monkeypatch.setattr(verify, "evidence_rows", lambda: [])
    exchange = SET | {"value": "1451.74", "previous": "1441.21", "source_name": "SET", "source_url": "https://www.set.or.th/x"}
    verify.run([exchange, *(news("1441.74", n) for n in range(3))], {"points": []})
    assert exchange["status"] == "confirmed"


def test_previous_close_plus_change_must_equal_the_close(monkeypatch):
    monkeypatch.setattr(verify, "evidence_rows", lambda: [])
    ours, wrong = SET | {"value": "1451.74", "previous": "1441.21"}, news("1441.74", 2)
    verify.run([ours, wrong, news("0.73", 2, "mv.^SET.BK")], {"points": []})
    assert ours["status"] != "conflict" and wrong["status"] == "conflict"
    rounded = news("1441.7", 2) | {"value": "1451.7"}
    verify.run([SET | {"value": "1451.74", "previous": "1441.21"}, rounded, news("0.7", 2, "mv.^SET.BK")], {"points": []})
    assert rounded["status"] != "conflict"
    ours = SET | {"value": "1451.74", "previous": None}
    verify.run([ours, news("1441.74", 2)], {"points": []})
    assert ours["status"] == "conflict"


def test_a_hand_entered_close_that_does_not_add_up_is_refused(monkeypatch):
    from datetime import datetime

    from rw.sources import csv_import

    row = {"date": "2026-12-21", "close": "1451.74", "previous_close": "1441.21", "change": "10.53", "source_name": "SET", "source_url": "https://www.set.or.th/x"}
    for change, count in (("10.53", 1), ("0.53", 0)):
        monkeypatch.setattr(csv_import, "read", lambda name: [row | {"change": change}] if name == "set_close.csv" else [])
        found = csv_import.fetch(datetime(2026, 12, 22, 8))
        assert len(found.observations) == count and len(found.gaps) == 1 - count


def test_todays_close_is_used_when_the_daily_row_is_still_empty():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import pandas

    from rw.sources import yfinance

    zone = ZoneInfo("America/New_York")
    days = pandas.DatetimeIndex([datetime(2026, 12, d, tzinfo=zone) for d in (21, 22)])
    for hour, expected in ((16, 443.85), (12, None)):
        class Ticker:
            def get_history_metadata(self):
                return {"regularMarketTime": pandas.Timestamp(datetime(2026, 12, 22, hour, tzinfo=zone)), "regularMarketPrice": 443.85}

        last = yfinance.fill_last(pandas.DataFrame({"Close": [465.93, float("nan")]}, index=days), Ticker(), "US").Close.iloc[-1]
        assert last == expected if expected else last != last


def test_dividends_do_not_look_like_a_fall(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import pandas

    from rw.sources import yfinance

    zone = ZoneInfo("America/New_York")
    days = pandas.DatetimeIndex([datetime(2026, 12, d, tzinfo=zone) for d in (18, 21, 22)])
    seen = {}

    class Ticker:
        def __init__(self, symbol):
            pass

        def history(self, **options):
            seen.update(options)
            return pandas.DataFrame({"Close": [214.23, 214.79, 200.0], "Volume": [1, 1, 1]}, index=days)

    monkeypatch.setattr(yfinance.yfinance, "Ticker", Ticker)
    monkeypatch.setattr(yfinance, "instruments", lambda: [("RSP", "x", "us", {"market": "US", "unit": "index"})])
    row = yfinance.fetch(datetime(2026, 12, 22, 8, tzinfo=ZoneInfo("Asia/Bangkok"))).observations[0]
    assert seen["auto_adjust"] is True
    assert (row.period, row.value, row.previous) == ("2026-12-21", "214.79", "214.23")


def test_lead_must_answer_its_question(facts):
    text = [Block(kind="fact", text="อัตราผลตอบแทนอยู่ที่ {{fact:1}}", fact_ids=[1])]
    draft = story.Draft(headline="ก", excerpt="ข", what_happened=text, key_numbers=text, earnings=[], comparison=text, outlook=text, risks=text, table_refs=[])
    assert any("ยังไม่ได้ตอบคำถามหลัก" in p for p in story.problems_in(draft, "retail", facts, ["k1", "k2"]))
    assert not any("ยังไม่ได้ตอบคำถามหลัก" in p for p in story.problems_in(draft, "retail", facts, ["k1"]))

