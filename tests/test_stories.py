from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from rw import events, llm, stories
from rw.config import load
from rw.db import Event, ModelCall, session

DAY = date(2026, 12, 23)
RUN = "2026-12-23-morning"
TOPIC = load("story_topics")["topics"]["thai_rate"]
BODY = "The Bank of Thailand voted unanimously to hold its policy rate at {rate} percent on Wednesday, saying the present stance supports a slow recovery. " + "The committee said inflation should return to target next year. " * 4


def article(source, url, headline="Bank of Thailand holds policy rate", at="2026-12-23T07:00:00+00:00"):
    return {"source": source, "url": url, "headline": headline, "published_at": at}


ONE = article("infoquest", "https://www.infoquest.co.th/a", "มติ กนง. คงดอกเบี้ยนโยบาย")
TWO = article("kaohoon", "https://www.kaohooninternational.com/b")
THREE = article("fmt", "https://www.freemalaysiatoday.com/c", "Thailand policy rate held")
DECISION, REASON = "คณะกรรมการมีมติเอกฉันท์คงอัตราดอกเบี้ยนโยบาย", "ธนาคารกลางเห็นว่าระดับปัจจุบันช่วยให้เศรษฐกิจฟื้นตัว"


def draft(**changes):
    para = lambda text, *facts: {"text": text, "facts": list(facts)}
    return {
        "title_th": "กนง. คงดอกเบี้ยนโยบายตามเดิม", "headline": "กนง. คงดอกเบี้ยนโยบายตามเดิม", "line": "กนง. มีมติคงดอกเบี้ยนโยบาย",
        "what": para("คณะกรรมการมีมติคงดอกเบี้ยนโยบายที่ {{policy_rate}}", "decision"), "why": para("ดอกเบี้ยที่ทรงตัวอาจช่วยให้ราคาตราสารหนี้ไทยไม่ผันผวนมาก", "reason"),
        "retail": [para("ดอกเบี้ยนโยบายคือดอกเบี้ยอ้างอิงของทั้งระบบ ตอนนี้อยู่ที่ {{policy_rate}}", "decision"), para("ธนาคารกลางเห็นว่าระดับนี้เหมาะกับเศรษฐกิจ", "reason")],
        "institutional": [para("มติคงดอกเบี้ยที่ {{policy_rate}}", "decision"), para("เหตุผลคือระดับปัจจุบันช่วยการฟื้นตัว", "reason"), para("ผลต่อตราสารหนี้อาจจำกัด", "reason")],
        "watch": ["รายงานการประชุมฉบับเต็ม", "ตัวเลขเงินเฟ้อเดือนถัดไป"], "persistence": "1_to_3", "persistence_reason_th": "มีผลจนถึงการประชุมครั้งถัดไป",
        "links": [{"horizon": "3-12m", "to": "asset_thai_bonds", "direction": "positive", "kind": "supported", "mechanism_th": "ดอกเบี้ยที่ทรงตัวอาจช่วยพยุงราคาตราสารหนี้ไทย", "counter_reason_th": "ผลตอบแทนพันธบัตรโลกที่สูงขึ้นอาจกดราคาได้",
                   "disproved_by_th": "ผลตอบแทนพันธบัตรไทยสูงขึ้นต่อเนื่องแม้ดอกเบี้ยนโยบายคงเดิม", "evidence": [{"fact": "reason", "role": "secondary"}]}],
    } | changes


class Reader:
    def __init__(self, rates=None, confirms=True):
        self.rates, self.confirms = rates or {}, confirms

    def __call__(self, prompt, system, shape, run_id=None, task="", version=""):
        if task == "read":
            rate = "1.25" if "at 1.25 percent" in prompt else "1.00"
            quote = f"voted unanimously to hold its policy rate at {rate} percent on Wednesday"
            return shape.model_validate({"answers": [{"field": "policy_rate", "value": rate, "quote": quote}, {"field": "decision", "value": DECISION, "quote": quote}, {"field": "reason", "value": REASON, "quote": "saying the present stance supports a slow recovery"}]}), "local"
        if task == "confirm":
            count = prompt.split("<statements>")[1].count("\n")
            quote = "saying the present stance supports a slow recovery" if self.confirms else "words that are not in the article at all"
            return shape.model_validate({"checks": [{"number": n, "quote": quote, "missing": []} for n in range(1, count + 5)]}), "local"
        return shape.model_validate({"numbers": [1, 99]}), "local"


def bodies(rates=None, writers=None):
    return lambda url: (BODY.format(rate=(rates or {}).get(url, "1.00")), (writers or {}).get(url, ""))


def tell(articles=(ONE, TWO), reader=None, text=None, answers=None):
    asked, answers = [], answers or [draft()]

    def writer(prompt, system, shape, run_id=None, task="", version=""):
        asked.append(prompt)
        return shape.model_validate(answers[min(len(asked), len(answers)) - 1]), "gemini-test"

    made = stories.tell("thai_rate", {"topic": "thai_rate", "company": None, "articles": list(articles), "added": []}, TOPIC, DAY, RUN, {}, reader or Reader(), writer, text or bodies())
    return made, asked


def test_headlines_are_grouped_once_and_the_chip_bill_is_linked():
    chip = article("cnbc_top", "https://www.cnbc.com/1", "Trump leaves open whether he will sign AI chip export control bill")
    cut = article("fmt", "https://www.freemalaysiatoday.com/2", "S&P downgrades Nvidia's credit rating")
    wrap, oil = article("infoquest", "https://www.infoquest.co.th/3", "ภาวะตลาดน้ำมัน: WTI ปิดพุ่ง หวั่นอิหร่านโจมตีเรือ"), article("brecorder", "https://www.brecorder.com/4", "Oil prices jump as Iran attacks tankers")
    talk, other = article("cnbc_world", "https://www.cnbc.com/5", "Trump says no plan for new action against Iran"), article("npr", "https://www.npr.org/6", "Bank merger creates a new lender")
    found, left, notes = stories.find([chip, cut, wrap, oil, talk, other], RUN, Reader())
    assert {k: [a["url"][-1] for a in v["articles"] + v["added"]] for k, v in found.items()} == {"chip_export": ["1"], "oil_supply": ["4", "5"], "credit_rating-nvda": ["2"]}
    assert load("story_topics")["topics"]["chip_export"]["same_event"] == "us-chip-export-bill" and [a["url"][-1] for a in left] == ["6"] and not notes


def test_a_checked_story_becomes_a_draft_that_waits(home):
    made, asked = tell()
    assert made["state"] == "draft" and made["score"] == 77.5 and made["parts"] == {"exposure": 1, "persistence": 0.5, "scope": 1, "source_quality": 0.5}
    with session() as db:
        event = db.scalar(select(Event))
        facts = {f.key: f for f in events.event_facts(db, event).values()}
        assert facts["policy_rate"].status == "confirmed" and event.slug == "thai-rate-2026-12-23" and event.outcome == "not_applicable"
        assert events.check(db, event, DAY) == []


def test_article_text_never_reaches_the_writing_model_or_the_report(home):
    made, asked = tell()
    assert "saying the present stance" not in asked[0] and "voted unanimously to hold" not in asked[0] and "Bank of Thailand holds policy rate" not in asked[0]
    assert "saying the present stance" not in str(made) and "body" not in str(made.keys())


def test_a_lead_fact_needs_two_independent_sources(home):
    assert "E102" in tell([ONE])[0]["why"] and "E102" in tell(reader=Reader(confirms=False))[0]["why"]
    same_agency = {TWO["url"]: "Reuters", THREE["url"]: "Reuters"}
    assert "E102" in tell([TWO, THREE], text=bodies(writers=same_agency))[0]["why"]
    assert tell([TWO, THREE], text=bodies(writers={TWO["url"]: "Reuters", THREE["url"]: "AFP"}))[0]["state"] == "draft"


def test_sources_that_disagree_on_a_number_stop_the_story(home):
    made, asked = tell(text=bodies({TWO["url"]: "1.25"}))
    assert made["state"] == "failed" and not asked and "แหล่งข่าวให้ตัวเลขไม่ตรงกัน" in str(made["rejected"])


@pytest.mark.parametrize("value, quote, why", [
    ("1.50", "hold its policy rate at 1.00 percent on Wednesday", "ตัวเลขไม่อยู่ในข้อความอ้างอิง"), ("1.00", "a quote the article does not contain anywhere", "ไม่พบข้อความอ้างอิงในบทความ"),
])
def test_an_answer_without_proof_in_the_article_is_rejected(value, quote, why):
    assert stories.wrong(SimpleNamespace(value=value, quote=quote), TOPIC["fields"]["policy_rate"], BODY.format(rate="1.00")) == why


def test_short_thai_years_match_full_years():
    assert stories.numbers("ปี 69 เฉลี่ย 2.0%") == stories.numbers("ปี 2569 เฉลี่ย 2.0%")


def test_a_refused_draft_is_sent_back_once_with_the_problems(home):
    bad = draft(line="ควรซื้อกองทุนตราสารหนี้")
    made, asked = tell(answers=[bad, draft()])
    assert made["state"] == "draft" and made["tries"] == 2 and "E301" in asked[1] and "E301" not in asked[0]
    made, asked = tell(answers=[bad])
    assert made["state"] == "failed" and len(asked) == 2 and "E301" in made["why"]


def test_an_effect_without_a_stated_mechanism_goes_back(home):
    link = draft()["links"][0]
    vague = draft(links=[link | {"evidence": [{"fact": "decision", "role": "secondary"}]}])
    made, asked = tell(answers=[vague, draft()])
    assert made["state"] == "draft" and made["tries"] == 2 and "E201" in asked[1]
    assert "E201" in tell(answers=[vague])[0]["why"]


def test_the_model_cannot_use_unknown_groups_or_facts():
    shape = stories.draft_shape(TOPIC, {"decision": 1})
    link = draft()["links"][0]
    for changes in ({"links": [link | {"to": "asset_gold"}]}, {"links": [link | {"evidence": [{"fact": "made_up", "role": "secondary"}]}]}):
        with pytest.raises(ValueError):
            shape.model_validate(draft(**changes))


def test_ten_requests_a_run_is_the_limit(home, monkeypatch):
    for n in range(10):
        llm.log(RUN, "x", "gemini", "m", "1", "x", 0)
    monkeypatch.setattr(llm, "secret", lambda name: "key")
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: pytest.fail("sent an eleventh request"))
    with pytest.raises(llm.WriterFailed, match="ครบ 10"):
        llm.ask_gemini("p", "s", stories.Same, RUN)
    with session() as db:
        assert len(db.scalars(select(ModelCall)).all()) == 10
