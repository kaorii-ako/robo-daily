import copy
import re
from datetime import date, datetime

import pytest
import yaml
from sqlalchemy import select, update
from sqlalchemy.exc import DatabaseError

from conftest import client, hidden
from rw import daily, events, experts, groups, web
from rw.accounts import now, stamp
from rw.config import ROOT, settings
from rw.db import Audit, Day, Event, ExpertView, Fact, Published, Snapshot, StatusCheck, session
from rw.facts import attach

DAY = date(2026, 12, 23)
FOLDER = ROOT / "fixtures/chip-law"
PAGE, STORY = f"/days/{DAY}", "/events/us-chip-export-bill"
MARKET = [
    ("px.^GSPC", "S&P 500", "index", "7318.07", "2026-12-22"), ("mv.^GSPC", "S&P 500 เปลี่ยนแปลงจากวันทำการก่อน", "move", "-0.4230", "2026-12-22"),
    ("px.^NDX", "Nasdaq-100", "index", "27528.26", "2026-12-22"), ("mv.^NDX", "Nasdaq-100 เปลี่ยนแปลงจากวันทำการก่อน", "move", "-1.3251", "2026-12-22"),
    ("px.^SET.BK", "SET Index", "index", "1451.74", "2026-12-21"), ("mv.^SET.BK", "SET Index เปลี่ยนแปลงจากวันทำการก่อน", "move", "0.7306", "2026-12-21"),
    ("mv.SMH", "ธีมเซมิคอนดักเตอร์ (SMH) เปลี่ยนแปลงจากวันทำการก่อน", "move", "-4.7389", "2026-12-22"), ("mv.NVDA", "NVIDIA เปลี่ยนแปลงจากวันทำการก่อน", "move", "-4.6027", "2026-12-22"),
    ("mv.GDX", "ธีมเหมืองทอง (GDX) เปลี่ยนแปลงจากวันทำการก่อน", "move", "0.5500", "2026-12-22"),
]
PRICES = {
    "px.^GSPC": ("official_close", "7349.16", "-31.09"), "px.^NDX": ("official_close", "27897.92", "-369.66"), "px.^SET.BK": ("official_close", "1441.21", "10.53"), "ust.10y": ("official_close", "4.99", "0.03"),
    "px.BZ=F": ("settlement", "90.61", "3.29"), "px.GC=F": ("settlement", "3635.90", "-28.60"), "px.THB=X": ("reference", "34.17", "-0.02"),
}
VIEW = {"firm": "Morgan Stanley", "unit": "U.S. Equity Strategy", "author": "Mike Wilson", "node": "theme_semiconductors", "stance": "positive", "horizon": "3-12m", "summary_th": "กลุ่มชิปเริ่มน่าสนใจขึ้น",
        "published_at": "2026-12-14", "title": "ทดสอบ", "source_name": "Morgan Stanley", "source_url": "https://www.morganstanley.com/insights/podcasts/thoughts-on-the-market/fed-rate-hike-2027-shift-equities-mike-wilson"}


def add_fact(db, saved, ref, key, label, unit, value, period, kind="observed", value_type="number", linked=True, **extra):
    if key in PRICES:
        extra = dict(zip(("price_type", "previous", "change"), PRICES[key])) | {"price_time": f"{period}T16:00:00-05:00"} | extra
    fact = Fact(snapshot_id=saved.id, ref=ref, key=key, label=label, unit=unit, value=value, period=period, kind=kind, value_type=value_type, source_name="ทดสอบ", source_url="https://example.com/a", **extra)
    db.add(fact)
    db.flush()
    if linked:
        attach(db, fact, DAY)
    return fact


def content(**changes):
    return copy.deepcopy(yaml.safe_load((FOLDER / "event.yaml").read_text(encoding="utf-8"))) | changes


def save_event(db, made):
    files = {s["file"]: (FOLDER / s["file"]).read_text(encoding="utf-8") for s in made["sources"].values() if s.get("file")}
    rows = [row | {"source": source} for fund, source in made["holdings"].items() for row in groups.read_holdings(fund)]
    event, _ = events.save(db, made, files, rows, DAY)
    db.add(StatusCheck(event_id=event.id, checked_at=stamp(now()), same=True))
    db.commit()
    return event


@pytest.fixture
def market(people):
    with session() as db:
        saved = Snapshot(edition_date=DAY, started_at=datetime(2026, 12, 23, 5), finished_at=datetime(2026, 12, 23, 5, 1), gaps=[])
        db.add(saved)
        db.flush()
        for ref, row in enumerate(MARKET, 1):
            add_fact(db, saved, ref, *row)
        add_fact(db, saved, 90, "cal.1", "กำหนดการ: ผลประชุม กนง. (ไทย)", "", "2026-12-23", "2026-12-23", value_type="date")
        db.commit()


@pytest.fixture
def site(market):
    with session() as db:
        save_event(db, content())


def built(db):
    return web.build_day(db, DAY)


def change(key, **values):
    with session() as db:
        fact = db.scalar(select(Fact).where(Fact.key == key, Fact.snapshot_id.is_not(None)))
        for name, value in values.items():
            setattr(fact, name, value)
        db.commit()


def reword(**words):
    with session() as db:
        event = db.scalar(select(Event))
        event.details_json = event.details_json | {"daily": event.details_json["daily"] | words}
        db.commit()


def problems():
    with session() as db:
        return " ".join(built(db)["problems"])


def plain(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", re.sub(r'<a class="cite".*?</a>', "", html, flags=re.S)))


def test_page_order_dates_and_working_links(site):
    reviewer = client("ผู้ตรวจ")
    page = reviewer.get("/").text
    article = page[page.index("<article") : page.index("</article>")]
    heads = re.findall(r"<h2>(.*?)</h2>", article)
    assert heads == ["สรุปใน 3 บรรทัด", "ตลาดเมื่อคืน", "ข่าวสำคัญ", "กลุ่มที่ขึ้นและลง", "สิ่งที่ต้องติดตาม (เวลาไทย)"]
    assert len(re.findall(r"<li>", article[: article.index("ตลาดเมื่อคืน")])) == 3
    rows = re.findall(r'<th scope="row">(.*?)</tr>', article, re.S)
    assert len(rows) == 3 and all("ธ.ค." in row for row in rows) and "ตัวเลขมาจากคนละวัน" in article
    assert "ฉบับร่าง" in page and "การลงทุนมีความเสี่ยง" in page and "ยังไม่ระบุเวลา" in article
    for link in set(re.findall(r'href="(/(?:events|days|groups|experts|preview|import)[^"]*)"', page)):
        assert reviewer.get(link).status_code == 200, link


def test_the_full_warning_keeps_its_conditions(site):
    with session() as db:
        shown = plain(built(db)["body"])
        event = db.scalar(select(Event))
        link = next(link for chain, link in events.current_links(db, event) if link.to_node == "theme_chip_equipment" and chain.horizon == "3-12m")
        for text in (link.mechanism_th, link.counter_reason_th, link.disproved_by_th):
            assert all(part.strip() in shown for part in re.split(r"\{\{.*?\}\}", text)), text
    assert "หากกฎหมายมีผลบังคับใช้" in shown


def test_rows_without_a_usable_figure_are_hidden_and_reported(site):
    change("px.^SET.BK", status="conflict")
    change("mv.^NDX", period="2026-12-10")
    with session() as db:
        made = built(db)
        names = dict(made["hidden"])
    assert names["SET Index"] == "แหล่งข้อมูลไม่ตรงกัน" and names["Nasdaq-100"] == "ข้อมูลเก่าเกินไป" and names["น้ำมันเบรนท์"] == "ไม่มีแหล่งข้อมูลที่ใช้ได้"
    assert "SET Index" not in made["body"] and "ทุกแถวเป็นข้อมูลของวันที่ 22 ธ.ค. 2569" in made["body"] and "S&amp;P 500" in made["single"][0].replace("&", "&amp;")


def test_a_number_without_a_source_never_reaches_the_page(site):
    with session() as db:
        saved = db.scalar(select(Snapshot))
        add_fact(db, saved, 50, "px.GC=F", "ทองคำฟิวเจอร์ส", "usd", "3607.30", "2026-12-22", linked=False)
        add_fact(db, saved, 51, "mv.GC=F", "ทองคำฟิวเจอร์ส เปลี่ยนแปลงจากวันทำการก่อน", "move", "-0.79", "2026-12-22", linked=False)
        db.commit()
        assert "3,607.30" not in built(db)["body"]
    reword(line="ยอดขายจากจีนลดลงร้อยละ 40")
    with session() as db:
        assert "40" in built(db)["left_out"][0][1] and "ร้อยละ 40" not in built(db)["body"]


@pytest.mark.parametrize("words, code", [
    ({"line": "ดัชนี Nasdaq ปิดลบ"}, "เขียนชื่อดัชนีไม่ครบ"),
    ({"line": "ผู้ลงทุนควรขายกองทุนชิป"}, "E301"),
    ({"what": "ร่างนี้มีผลบังคับใช้แล้ว"}, "E103"),
    ({"why": "กลุ่มชิปจะร่วงแน่นอน"}, "E302"),
])
def test_a_story_with_bad_wording_is_left_out(site, words, code):
    with session() as db:
        assert built(db)["events"] and not built(db)["problems"]
    reword(**words)
    with session() as db:
        made = built(db)
        assert not made["events"] and code in made["left_out"][0][1] and next(iter(words.values())) not in made["body"]
    page = client("ผู้ตรวจ").get(STORY)
    assert code in page.text and "content_hash" not in hidden(page)


def test_a_number_under_the_wrong_index_name_is_blocked(site):
    change("px.^NDX", label="Nasdaq Composite")
    assert "เป็นของ Nasdaq Composite แต่ข้อความเขียนว่า Nasdaq-100" in problems()


@pytest.mark.parametrize("first, second, said", [("-0.42", "-1.33", "ปิดลบ"), ("0.42", "1.33", "ปิดบวก"), ("0.42", "-1.33", "ปิดคละกัน"), ("0", "0", "ปิดทรงตัว")])
def test_headline_matches_the_market(market, first, second, said):
    change("mv.^GSPC", value=first)
    change("mv.^NDX", value=second)
    with session() as db:
        made = built(db)
    assert f"หุ้นสหรัฐฯ {said}" in made["body"] and not made["problems"]


def test_quiet_day_still_makes_a_page(market):
    with session() as db:
        made = built(db)
    assert not made["problems"] and not made["events"] and "ข่าวสำคัญ</h2>" not in made["body"] and "ยังไม่มีข่าวใหญ่ที่ผ่านการตรวจ" in made["body"]


def test_long_days_drop_the_lowest_story_and_keep_warnings_whole(site):
    with session() as db:
        for slug, score in (("second", {"exposure": 1, "persistence": 1, "scope": 0.5, "source_quality": 1}), ("third", {"exposure": 1, "persistence": 0.5, "scope": 0.5, "source_quality": 1}), ("small", {"exposure": 0.5, "persistence": 0.5, "scope": 0, "source_quality": 1})):
            save_event(db, content(slug=slug, title_th=f"เหตุการณ์ทดสอบ {slug}", score=score))
        made = built(db)
        assert [e.slug for e in made["events"]] == ["us-chip-export-bill"] and made["size"] <= settings()["daily"]["max_characters"] <= 3500 and not made["problems"]
        left = dict(made["left_out"])
        assert "ตัวอักษร" in left["เหตุการณ์ทดสอบ second"] and "ตัวอักษร" in left["เหตุการณ์ทดสอบ third"] and left["เหตุการณ์ทดสอบ small"] == "คะแนนไม่ถึงเกณฑ์"


def test_approval_needs_every_story_and_a_full_read(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    page = reviewer.get(PAGE)
    assert "E701" in page.text and "อ่านทุกบรรทัดก่อนอนุมัติ" in page.text and "content_hash" not in hidden(page)
    assert "ยังไม่มีสรุปข่าวที่ผ่านการอนุมัติ" in viewer.get("/").text and viewer.get(PAGE).status_code == 404
    assert reviewer.post(f"{STORY}/approve", data=hidden(reviewer.get(STORY)) | {"read": ""}).status_code == 409
    assert reviewer.post(f"{STORY}/approve", data=hidden(reviewer.get(STORY))).status_code == 303
    sent = hidden(reviewer.get(PAGE))
    assert viewer.post(f"{PAGE}/approve", data=sent).status_code == 403
    assert reviewer.post(f"{PAGE}/approve", data=sent | {"read": ""}).status_code == 409
    assert reviewer.post(f"{PAGE}/approve", data=sent).status_code == 303
    seen = viewer.get("/")
    assert "ทดสอบการอนุมัติ ใช้ภายในเท่านั้น" in seen.text and "สำหรับผู้ตรวจ" not in seen.text and viewer.get(STORY).status_code == 200
    with session() as db:
        assert db.scalar(select(Day)).event_ids == [1] and db.scalar(select(Audit).where(Audit.action == "day_approved"))
        db.scalar(select(Event)).title_th = "หัวข้อที่แก้แล้ว"
        db.commit()
    assert viewer.get(PAGE).status_code == 200 and "หัวข้อที่แก้แล้ว" not in viewer.get("/").text


def test_robowealth_view_needs_a_writer_and_goes_back_to_draft(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    reviewer.post(f"{STORY}/approve", data=hidden(reviewer.get(STORY)))
    reviewer.post(f"{PAGE}/approve", data=hidden(reviewer.get(PAGE)))
    assert viewer.get(PAGE).status_code == 200
    token = {"csrf": hidden(reviewer.get(PAGE))["csrf"]}
    assert reviewer.post(f"{PAGE}/view", data=token | {"view": "รอดูกฎลูก", "by": ""}).status_code == 400
    assert viewer.post(f"{PAGE}/view", data=token | {"view": "รอดูกฎลูก", "by": "ทีมทดสอบ"}).status_code == 403
    assert reviewer.post(f"{PAGE}/view", data=token | {"view": "รอดูกฎลูก", "by": "ทีมทดสอบ"}).status_code == 303
    assert "โดย ทีมทดสอบ" not in viewer.get(PAGE).text
    draft = reviewer.get(PAGE).text
    assert "โดย ทีมทดสอบ" in draft and "ฉบับร่าง" in draft and "ผู้อ่านยังเห็นรุ่นที่ 1" in draft
    reviewer.post(f"{PAGE}/view", data=token | {"view": "ควรซื้อกองทุนนี้", "by": "ทีมทดสอบ"})
    assert "E301" in problems()


@pytest.mark.parametrize("wrong, code", [
    ({"published_at": ""}, "E401"), ({"unit": ""}, "E401"), ({"firm": ""}, "E401"), ({"horizon": ""}, "E401"), ({"unit": "Global Research"}, "E401"), ({"published_at": "2099-01-01"}, "E401"),
    ({"source_url": "https://unknown.example/x"}, "E401"), ({"summary_th": "แนะนำซื้อหุ้นชิป"}, "E301"), ({"summary_th": "หุ้นชิปจะขึ้นร้อยละ 20"}, "E101"),
])
def test_expert_views_with_missing_or_wrong_details_are_refused(home, wrong, code):
    with session() as db, pytest.raises(experts.Refused, match=code):
        experts.add(db, VIEW | wrong, "ทดสอบ")


def test_a_correction_is_a_new_version_with_a_dated_note(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    reviewer.post(f"{STORY}/approve", data=hidden(reviewer.get(STORY)))
    reviewer.post(f"{PAGE}/approve", data=hidden(reviewer.get(PAGE)))
    first = viewer.get(PAGE).text
    assert "7,318.07" in first and "มีข้อมูลใหม่หลังเผยแพร่" not in first
    change("px.^GSPC", value="7318.09", change="-31.07")
    waiting = viewer.get(PAGE).text
    assert "7,318.07" in waiting and "7,318.09" not in waiting and "มีข้อมูลใหม่หลังเผยแพร่" in waiting
    draft = reviewer.get(PAGE)
    assert "S&amp;P 500 (22 ธ.ค. 2569) เดิม 7,318.07 แก้เป็น 7,318.09" in draft.text
    assert reviewer.post(f"{PAGE}/approve", data=hidden(draft)).status_code == 303
    second = viewer.get("/").text
    assert "7,318.09" in second and "แก้ไขเมื่อ" in second and "เดิม 7,318.07 แก้เป็น 7,318.09" in second
    kept = reviewer.get("/published/2")
    assert "7,318.07" in kept.text and "รุ่นเก่า รุ่นที่ 1" in kept.text and viewer.get("/published/2").status_code == 403
    with session() as db:
        assert [(p.item_type, p.version, p.supersedes_id) for p in db.scalars(select(Published).order_by(Published.id))] == [("event", 1, None), ("day", 1, None), ("day", 2, 2)]
        with pytest.raises(DatabaseError):
            db.execute(update(Published).where(Published.id == 2).values(title_th="x"))
        db.rollback()


@pytest.mark.parametrize("wrong, said", [
    ({"price_type": "delayed"}, "ยังไม่มีราคาปิดทางการหรือราคาชำระ (settlement)"), ({"price_type": "live"}, "ยังไม่มีราคาปิดทางการหรือราคาชำระ (settlement)"),
    ({"value": "7318.17"}, "ราคาปิดก่อนหน้าบวกส่วนต่างไม่เท่ากับราคาปิด"), ({"previous": None}, "ราคาปิดก่อนหน้าบวกส่วนต่างไม่เท่ากับราคาปิด"),
])
def test_only_final_prices_that_add_up_are_shown(site, wrong, said):
    with session() as db:
        assert "7,318.07" in built(db)["body"]
    change("px.^GSPC", **wrong)
    with session() as db:
        made = built(db)
        assert dict(made["hidden"])["S&P 500"] == said and "7,318" not in made["body"]


def test_only_the_firms_own_pages_reach_readers(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    press = VIEW | {"firm": "Bank of America", "unit": "BofA Global Research", "author": "Vivek Arya", "stance": "cautious", "horizon": "0-3m", "source_name": "Business Insider", "source_url": "https://www.businessinsider.com/top-chip-stock-picks-to-buy-marvl-snps-mu-avgo-2026-12"}
    with session() as db:
        first, second = experts.add(db, VIEW, "ทดสอบ")[0].id, experts.add(db, press, "ทดสอบ")[0].id
        assert db.get(ExpertView, first).cleared_by == experts.RULE and db.get(ExpertView, second).retail_status == "team_only"
        body = built(db)["body"]
    assert viewer.get("/experts").status_code == 403
    page = reviewer.get(PAGE).text
    assert "ผู้อ่านไม่เห็นเพราะอ้างจากข่าวเท่านั้น" in page[page.index("เฉพาะทีมงาน</h2>"):]
    token = hidden(reviewer.get("/experts"))
    assert reviewer.post(f"/experts/{second}/clear", data=token).status_code == 409
    assert "Morgan Stanley มองบวกต่อ ชิป" in body and "14 ธ.ค. 2569" in body and "U.S. Equity Strategy" in body and "Bank of America" not in body
    assert experts.HELD_BACK in body and experts.NONE_FOUND not in body and "ไม่ใช่มุมมองของ Robowealth" in body
    reviewer.post(f"/experts/{first}/withdraw", data=token)
    with session() as db:
        assert "มุมมองผู้เชี่ยวชาญ" not in built(db)["body"]
        experts.add(db, VIEW, "ทดสอบ")
        experts.add(db, VIEW | {"summary_th": "กลุ่มชิปเริ่มน่าสนใจขึ้นมาก"}, "ทดสอบ")
        assert db.get(ExpertView, first).retail_status == "team_only" and "มุมมองผู้เชี่ยวชาญ" not in built(db)["body"]


def test_a_forecast_says_what_it_measures_and_until_when(home):
    price = {"measure": "price_gain", "forecast": "23", "forecast_period": "ธ.ค. 2570"}
    with session() as db:
        for missing in ({"measure": ""}, {"measure": "guess"}, {"forecast_period": ""}):
            with pytest.raises(experts.Refused, match="E401"):
                experts.add(db, VIEW | price | missing, "ทดสอบ")
        first = experts.add(db, VIEW | price, "ทดสอบ")[0]
        same, total = ExpertView(node=first.node, **price), ExpertView(node=first.node, **price | {"measure": "total_return"})
        assert experts.comparable(first, same) and not experts.comparable(first, total)


def test_old_repeated_and_opposing_views(home):
    with session() as db:
        old = experts.add(db, VIEW | {"published_at": "2026-09-01"}, "ทดสอบ")[0]
        assert experts.featured(db, {"theme_semiconductors"}, DAY, cleared=False) is None
        old.still_current = True
        assert experts.featured(db, {"theme_semiconductors"}, DAY, cleared=False)["note"] == experts.NONE_FOUND
        assert experts.featured(db, {"theme_gold"}, DAY, cleared=False) is None
        experts.add(db, VIEW, "ทดสอบ")
        shown = experts.featured(db, {"theme_semiconductors"}, DAY, cleared=False)
        assert [v["date"] for v in shown["views"]] == ["14 ธ.ค. 2569"]
        other = VIEW | {"firm": "Bank of America", "unit": "BofA Global Research", "stance": "cautious", "source_name": "Business Insider", "source_url": "https://www.businessinsider.com/a"}
        experts.add(db, other | {"horizon": "0-3m"}, "ทดสอบ")
        assert experts.featured(db, {"theme_semiconductors"}, DAY, cleared=False)["note"] == experts.OTHER_PERIOD
        experts.add(db, other, "ทดสอบ")
        assert experts.featured(db, {"theme_semiconductors"}, DAY, cleared=False)["note"] is None


def test_group_page_follows_its_events(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    path = "/groups/theme_chip_equipment"
    page = reviewer.get(path)
    assert "E701" in page.text and "การเปลี่ยนแปลงที่ผ่านมา" in page.text and "รายชื่อกองทุนของ Robowealth</a>" not in page.text
    assert viewer.get(path).status_code == 404 and "ยังไม่มีหน้ากลุ่ม" in viewer.get("/groups").text and reviewer.get("/groups/nothing").status_code == 404
    reviewer.post(f"{STORY}/approve", data=hidden(reviewer.get(STORY)))
    assert reviewer.post(f"{path}/approve", data=hidden(reviewer.get(path))).status_code == 303
    assert "หากกฎหมายมีผลบังคับใช้" in viewer.get(path).text and "theme_chip_equipment" in viewer.get("/groups").text
    assert viewer.get("/groups/theme_semiconductors").status_code == 404


@pytest.mark.pages
def test_the_fullest_page_prints_on_one_sheet_and_fits_a_phone(site, tmp_path):
    from playwright.sync_api import Error, sync_playwright

    limit, reviewer = settings()["daily"]["max_characters"], client("ผู้ตรวจ")
    more = [("ust.10y", "อัตราผลตอบแทนพันธบัตรรัฐบาลสหรัฐฯ อายุ 10 ปี", "pct", "5.02"), ("calc.ust.10y_change", "พันธบัตรเปลี่ยนแปลง", "points", "0.03"), ("px.BZ=F", "น้ำมันดิบเบรนท์", "usd", "93.90"), ("mv.BZ=F", "น้ำมันเปลี่ยนแปลง", "move", "3.63"),
            ("px.GC=F", "ทองคำฟิวเจอร์ส", "usd", "3607.30"), ("mv.GC=F", "ทองคำเปลี่ยนแปลง", "move", "-0.79"), ("px.THB=X", "บาทต่อดอลลาร์", "thb", "34.15"), ("mv.THB=X", "บาทเปลี่ยนแปลง", "move", "-0.19"),
            *((f"mv.{s}", f"ธีม {s} เปลี่ยนแปลง", "move", v) for s, v in (("AIQ", "-1.60"), ("COPX", "-1.02"), ("CIBR", "-0.90")))]
    with session() as db:
        saved = db.scalar(select(Snapshot))
        for ref, row in enumerate(more, 20):
            add_fact(db, saved, ref, *row, "2026-12-22")
        for ref, name in enumerate(("GDP ไตรมาสที่สาม ประมาณการครั้งสุดท้าย (สหรัฐฯ)", "รายได้และการใช้จ่ายส่วนบุคคล รวมเงินเฟ้อ PCE (สหรัฐฯ)"), 91):
            add_fact(db, saved, ref, f"cal.{ref}", f"กำหนดการ: {name}", "", "2026-12-23 20:30", "2026-12-23", value_type="date")
        view = experts.add(db, VIEW | {"summary_th": "กลุ่มชิปเริ่มน่าสนใจขึ้น หลังจากระวังมาตั้งแต่เดือนมิถุนายน เพราะการปรับประมาณการกำไรเริ่มทรงตัว"}, "ทดสอบ")[0]
        experts.set_cleared(db, view, {"name": "ผู้ตรวจ"}, True)
        room = limit - built(db)["size"] - 40
    words = ("ทีมจัดการลงทุนมองว่าเรื่องนี้ต้องรอดูรายละเอียดของกฎที่จะออกตามมา " * 20)[:room]
    assert reviewer.post(f"{PAGE}/view", data={"csrf": hidden(reviewer.get(PAGE))["csrf"], "view": words, "by": "ทีมทดสอบ"}).status_code == 303
    with session() as db:
        made = built(db)
    assert limit - 100 < made["size"] <= limit and not made["problems"]
    saved_page = tmp_path / "day.html"
    saved_page.write_text(reviewer.get(PAGE).text.replace('="/static/', f'="file://{ROOT}/static/'), encoding="utf-8")
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        for attempt in range(3):
            page = browser.new_page(viewport={"width": 390, "height": 900})
            try:
                page.goto(f"file://{saved_page}", timeout=6000)
                break
            except Error:
                page.close()
        assert page.evaluate("document.fonts.ready.then(() => document.fonts.check('16px \"IBM Plex Sans Thai Looped\"', 'ก'))")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.evaluate("[...document.querySelectorAll('.market')].every(t => t.scrollWidth <= t.parentElement.clientWidth - 32)")
        assert len(re.findall(rb"/Type\s*/Page\b", page.pdf(prefer_css_page_size=True, print_background=True))) == 1
        assert page.evaluate("getComputedStyle(document.querySelector('.internal')).display") != "none"
        browser.close()
