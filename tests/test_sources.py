import pytest

from rw import extract, facts, snapshot
from rw.db import Article, session
from rw.extract import Claim, Figure, Reading
from rw.sources.base import Observation, Result, SourceUnavailable

DAY = "2026-12-22"
RATE = "kept its policy rate at 1.00 percent on Wednesday"


def fig(number, evidence=RATE, **changes):
    values = {"label": "ดอกเบี้ย", "scale": "one", "unit": "percent", "measure": "other", "direction": "not_a_change"}
    return Figure(number=number, evidence=evidence, **(values | changes))


def broken(until):
    raise SourceUnavailable("เครือข่ายล่ม")


def working(until):
    return Result(
        observations=[Observation("ust.10y", "ผลตอบแทน", "5.02", "pct", "2026-12-21", "treasury", "https://example.com")],
        articles=[{"source": "cnbc_top", "url": "https://example.com/a", "headline": "Yields rise", "published_at": f"{DAY}T01:00:00+00:00"}],
    )


def test_failed_source_leaves_a_gap(home):
    content = snapshot.collect(DAY, {"good": working, "bad": broken})
    assert content["sources"] == {"good": "ok", "bad": "failed"}
    assert any("เครือข่ายล่ม" in gap for gap in content["gaps"])
    assert facts.store(DAY)[0] == 1


def test_saved_run_replays_the_same_facts(home):
    snapshot.collect(DAY, {"good": working})
    facts.store(DAY)
    facts.store(DAY)
    with session() as db:
        assert len(facts.edition_facts(db, DAY)[1]) == 1


def test_article_text_is_never_saved(home, monkeypatch):
    secret = "ข้อความเต็มของบทความที่ห้ามเก็บ " * 20 + "yields rose to 5.02 percent as traders waited for inflation data"
    reading = Reading(
        claims=[Claim(statement="Yields rose to 5.02 percent.", evidence="yields rose to 5.02 percent as traders waited for inflation data")],
        figures=[fig("5.02", "yields rose to 5.02 percent as traders waited")],
    )
    monkeypatch.setattr(extract, "article_text", lambda url: secret)
    monkeypatch.setattr(extract, "choose", lambda articles: [(articles[0], "bonds")])
    monkeypatch.setattr(extract.llm, "ask_local", lambda *a: (reading, "m"))
    snapshot.collect(DAY, {"good": working})
    rows, _ = extract.run(DAY)
    facts.store(DAY)
    assert len(rows) == 2
    assert not hasattr(Article, "body")
    for path in home.rglob("*"):
        if path.is_file():
            assert "ห้ามเก็บ".encode() not in path.read_bytes()


def test_invented_facts_are_dropped():
    body = "The central bank kept its policy rate at 1.00 percent on Wednesday, in line with forecasts."
    reading = Reading(
        claims=[
            Claim(statement="The bank kept rates at 1.00 percent.", evidence="kept its policy rate at 1.00 percent on Wednesday"),
            Claim(statement="The bank cut rates.", evidence="the bank unexpectedly cut its policy rate on Wednesday"),
            Claim(statement="The rate is 2.50 percent.", evidence="kept its policy rate at 1.00 percent on Wednesday"),
        ],
        figures=[
            fig("1.00"),
            fig("7.00"),
        ],
    )
    claims, figures = extract.verify(reading, body)
    assert [c.statement for c in claims] == ["The bank kept rates at 1.00 percent."]
    assert [f.number for f in figures] == ["1.00"]


def test_related_story_card_is_not_mistaken_for_the_article(monkeypatch):
    long = "<p>" + "เนื้อหาข่าวจริงเกี่ยวกับตลาดหุ้นและค่าเงินบาทในวันนี้ " * 6 + "</p>"
    page = f"<article><p>ข่าวที่เกี่ยวข้อง</p></article><div>{long}</div>"
    monkeypatch.setattr(extract, "get", lambda url: type("Reply", (), {"text": page}))
    assert "เนื้อหาข่าวจริง" in extract.article_text("https://example.com")


def test_figures_keep_direction_unit_and_scale():
    body = "Oil fell 0.10% on Tuesday. Turnover reached THB 22.88 billion in the morning."
    fall = fig("0.10%", "Oil fell 0.10% on Tuesday", measure="change", direction="down")
    turnover = fig("22.88", "Turnover reached THB 22.88 billion", unit="thai_baht", scale="billion")
    no_direction = fig("0.10", "Oil fell 0.10% on Tuesday", measure="change")
    wrong_unit = fig("0.10", "Oil fell 0.10% on Tuesday", unit="thai_baht")
    _, figures = extract.verify(Reading(claims=[], figures=[fall, turnover, no_direction, wrong_unit]), body)
    shown = [facts.show(*extract.value_and_unit(f)) for f in figures]
    assert shown == ["−0.10%", "22.9 พันล้านบาท"]


def test_every_market_topic_gets_a_turn():
    lines = ["Gold slips", "Oil dips", "Palm oil rises", "Gold falls again", "Gold hits low", "SET Index edges up", "BTS extends train hours"]
    chosen = extract.choose([{"headline": h, "url": h} for h in lines])
    assert [a["headline"] for a, _ in chosen] == ["SET Index edges up", "Oil dips", "Gold slips", "Gold falls again"]


@pytest.mark.parametrize("quote,number,changes", [
    ("Spot gold was down 0.1% at $3,613.85 per ounce", "3,613.85", {"measure": "change", "direction": "down"}),
    ("a further decline in bond yields to 1.2% in 2027", "1.2", {"measure": "change", "direction": "down"}),
    ("Brent crude futures fell 12 cents, or 0.1%", "0.1", {"measure": "change", "direction": "up"}),
    ("turnover of THB 22.88 billion", "22.88", {"unit": "thai_baht"}),
    ("shares fell 12.8% on Tuesday", "2.8", {"measure": "change", "direction": "down"}),
])
def test_misread_figures_are_dropped(quote, number, changes):
    assert extract.verify(Reading(claims=[], figures=[fig(number, quote, **changes)]), quote)[1] == []
