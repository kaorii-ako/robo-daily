import copy
import itertools
import re
from datetime import date, timedelta

import pytest
import yaml
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError

from rw import checks, claims, events, groups, recheck, web
from rw.cite import Citations
from rw.config import ROOT, settings
from rw.db import Chain, ChainLink, Claim, Event, EventPart, Fact, Source, StatusCheck, Warning, Weight, session
from rw.impact_rules import Evidence, Link, chain_confidence, link_confidence
from rw.verify import independent, owner

FOLDER = ROOT / "fixtures/chip-law"
DAY = date(2026, 12, 23)


@pytest.fixture
def chip(home):
    content = yaml.safe_load((FOLDER / "event.yaml").read_text(encoding="utf-8"))
    files = {s["file"]: (FOLDER / s["file"]).read_text(encoding="utf-8") for s in content["sources"].values() if s.get("file")}
    rows = [row | {"source": source} for fund, source in content["holdings"].items() for row in groups.read_holdings(fund)]
    return {"content": content, "files": files, "rows": rows}


def put(db, chip, day=DAY, **changes):
    content = copy.deepcopy(chip["content"]) | changes
    return events.save(db, content, chip["files"], chip["rows"], day)


def shown(db, event):
    return {(chain.horizon, link.to_node): link for chain, link in events.current_links(db, event)}


def refused(db, chip, code, **changes):
    with pytest.raises(events.Rejected) as error:
        put(db, chip, **changes)
    assert any(p.startswith(code) for p in error.value.problems), error.value.problems


def test_corrected_example_is_medium():
    given = Evidence(primary=True, independent_secondary=0, exposure_measured=True, credible_contrary=True)
    assert sum(events.points(given).values()) == 2
    assert link_confidence(Link("supported", given)) == "medium"


def test_shown_points_always_match_the_reference_rules():
    for values in itertools.product((True, False), range(4), (True, False), (0, 5), (0.0, 0.7), (True, False), (True, False)):
        given = Evidence(*values)
        level = link_confidence(Link("supported", given))
        if level:
            score = sum(events.points(given).values())
            assert level == ("high" if score >= 4 else "medium" if score >= 2 else "low")


def test_chip_bill_levels(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        links = shown(db, event)
        got = {key: (link.inputs_json["score"], link.chain_confidence) for key, link in links.items()}
        assert got == {
            ("3-12m", "theme_semiconductors"): (1, "low"), ("3-12m", "theme_chip_equipment"): (3, "medium"),
            ("1-3y", "theme_semiconductors"): (1, "low"), ("1-3y", "theme_chip_equipment"): (3, "medium"), ("1-3y", "theme_china_chips"): (0, "low"),
        }
        assert {(w.node, w.horizon): w.level for w in events.open_warnings(db, event)} == {
            ("theme_semiconductors", "3-12m"): "watch", ("theme_chip_equipment", "3-12m"): "caution",
            ("theme_semiconductors", "1-3y"): "watch", ("theme_chip_equipment", "1-3y"): "caution",
        }
        assert event.legal_status == "passed" and event.outcome == "pending" and event.condition_th == "หากกฎหมายมีผลบังคับใช้"


def test_exposure_needs_sixty_percent_and_never_borrows_from_the_sub_group(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        found = event.details_json["exposures"]
        assert found["theme_semiconductors"]["coverage"] == pytest.approx(0.41) and not found["theme_semiconductors"]["measured"]
        assert found["theme_chip_equipment"]["coverage"] == pytest.approx(0.21 / 0.22) and found["theme_chip_equipment"]["measured"]
        weights = db.scalars(select(Weight)).all()
        limit = settings()["impact"]["min_coverage"]
        fewer = groups.exposure("theme_chip_equipment", weights, {"KLAC": 34.5, "LRCX": 35.0})
        assert not fewer["measured"] and fewer["coverage"] < limit


def test_only_companies_in_the_average_decide_if_exposure_is_measured(home, chip):
    with session() as db:
        put(db, chip)
        split = groups.exposure("theme_chip_equipment", db.scalars(select(Weight)).all(), {"KLAC": 34.5, "LRCX": 35.0}, {"ASML"})
        assert split["averaged"] < settings()["impact"]["min_coverage"] <= split["coverage"] and not split["measured"]


def test_system_sales_are_never_averaged_with_total_sales(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        facts = {f.key: f for f in events.event_facts(db, event).values()}
        assert facts["china.theme_chip_equipment"].value == "32.17" and facts["avg.theme_chip_equipment"].value == "68.18" and "cover.theme_chip_equipment" not in facts
        assert facts["asml_share"].id not in facts["china.theme_chip_equipment"].inputs and facts["asml_share"].id not in facts["avg.theme_chip_equipment"].inputs
        assert event.details_json["exposures"]["theme_chip_equipment"]["apart"] == ["ASML"]
        for audience in ("retail", "institutional"):
            page = re.sub(r"<[^>]+>|\s+", " ", web.event_body(db, event, audience))
            assert "เป็นค่าเฉลี่ยของบริษัทที่เรามีข้อมูล" in page and "ของ กองทุน SMH" in page.replace("ของกองทุน", "ของ กองทุน") and "รวมกันไม่เกิน" not in page
            assert "ยอดขายเครื่องจักร ไม่รวมงานบริการ" in page and "รายงานโดยสื่อ ยังไม่ได้ตรวจกับเอกสารของบริษัท" in page


def test_combined_figure_lists_every_company_and_the_weights(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        facts = events.event_facts(db, event)
        cite = Citations(facts)
        cite.mark(next(n for n, f in facts.items() if f.key == "china.theme_semiconductors"))
        row = next(cite.listing())
        assert row["name"] == "VanEck" and row["published"] == "21 ธ.ค. 2569"
        assert {i["name"].split(" (")[0] for i in row["inputs"]} == {"NVIDIA", "KLA", "Lam Research", "Applied Materials"}


def test_index_link_needs_weights_after_the_last_change(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        assert [b["code"] for b in event.details_json["blocked"]] == ["E202"]
        assert not any(node.startswith("index_") for _, node in shown(db, event))
        weights = db.scalars(select(Weight)).all()
        with pytest.raises(groups.Blocked, match="E202"):
            groups.index_weight("theme_semiconductors", "index_nasdaq_composite", weights, DAY)
        fresh = [Weight(fund="QQQ", symbol=w.symbol, weight=w.weight, as_of="2026-12-22") for w in weights if w.fund == "QQQ"]
        total, day = groups.index_weight("theme_semiconductors", "index_nasdaq100", [*weights, *fresh], DAY)
        assert day == "2026-12-22" and 0.2 < total < 0.35
        with pytest.raises(groups.Blocked, match="E202"):
            groups.index_weight("theme_semiconductors", "index_nasdaq100", [*weights, *fresh], date(2027, 3, 1))


def test_index_warning_stays_at_watch_without_a_minimum_effect():
    scored = events.Scored(100, 60, True, 3)
    assert events.warn(scored, "negative", "high", True, True, "theme") == "elevated"
    assert events.warn(scored, "negative", "high", True, True, "index") == "watch"


def test_unsigned_bill_is_capped_at_medium_and_law_is_not():
    assert events.capped("high", "pending") == "medium" and events.capped("low", "pending") == "low"
    assert events.capped("high", "signed") == "high" and events.capped("high", "vetoed") == "medium"


@pytest.mark.parametrize("outcome, reason", [("vetoed", "ยับยั้ง"), ("died_unsigned", "ตกไป")])
def test_a_failed_bill_closes_every_warning_with_a_reason(home, chip, outcome, reason):
    with session() as db:
        put(db, chip)
        event, changed = put(db, chip, outcome=outcome)
        rows = db.scalars(select(Warning)).all()
        assert changed and event.version == 2 and event.legal_status == "failed" and len(rows) == 4
        assert not events.open_warnings(db, event) and all(w.state == "closed" and reason in w.end_reason_th for w in rows)


def test_a_recalculated_warning_is_superseded_not_closed(home, chip):
    with session() as db:
        put(db, chip)
        event, changed = put(db, chip, watch=["ติดตามวันลงนาม"])
        old, new = [db.scalars(select(Warning).where(Warning.version == v)).all() for v in (1, 2)]
        assert changed and {(w.state, w.superseded_by) for w in old} == {("superseded", 2)} and {w.state for w in new} == {"open"}
        assert {w.id for w in events.open_warnings(db, event)} == {w.id for w in new}
        old[0].state = "closed"
        with pytest.raises(DatabaseError):
            db.flush()
        db.rollback()


def test_status_check_is_shown_and_stops_approval_when_the_bill_moves(home, chip):
    official = {spec["file"]: chip["files"][spec["file"]] for spec in chip["content"]["sources"].values() if spec.get("check_url")}
    assert set(official) == {"billstatus.xml", "presented.json"}
    with session() as db:
        put(db, chip)
        event = db.scalar(select(Event))
        event.verified_at = "2026-12-01T00:00:00+00:00"
        assert "12 ชั่วโมง" in recheck.problems(db, event)[0]
        assert recheck.run(db, FOLDER, lambda spec: official[spec["file"]]).same and recheck.problems(db, event) == []
        moved = official | {"billstatus.xml": official["billstatus.xml"] + "Presented to President"}
        assert not recheck.run(db, FOLDER, lambda spec: moved[spec["file"]]).same
        assert any(p.startswith("E103") for p in recheck.problems(db, event))
        with pytest.raises(OSError):
            recheck.run(db, FOLDER, lambda spec: (_ for _ in ()).throw(OSError("offline")))
        assert len(db.scalars(select(StatusCheck)).all()) == 2


def test_the_page_says_pro_forma_sessions_are_disputed(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        for audience in ("retail", "institutional"):
            page = web.event_body(db, event, audience)
            assert "pro forma" in page and "ยังมีข้อโต้แย้ง" in page


def test_holdings_file_from_the_fund_site_is_read(home):
    rows = {r["symbol"]: r for r in groups.read_holdings("QQQ")}
    assert rows["NVDA"]["weight"] == 0.12 and rows["NVDA"]["as_of"] == "2026-12-18" and groups.read_holdings("NONE") == []
    path = home / "holdings/QQQ.csv"
    path.write_text("As of,12/23/2026\n\nTicker,Name,% of Net Assets,Date\nNVDA,x,10%,12/23/2026\n", encoding="utf-8")
    with pytest.raises(LookupError, match="น้ำหนักรวม"):
        groups.read_holdings("QQQ")


@pytest.mark.parametrize("outcome", ["signed", "unsigned_law"])
def test_each_part_gets_its_own_date_once_the_bill_is_law(home, chip, outcome):
    with session() as db:
        event, _ = put(db, chip, outcome=outcome, law_on=date(2027, 1, 2), day=date(2027, 1, 5))
        parts = db.scalars(select(EventPart).where(EventPart.event_id == event.id).order_by(EventPart.position)).all()
        assert [(p.legal_status, p.starts_on) for p in parts] == [
            ("in_force", "2027-01-02"), ("signed", "2027-03-03"), ("signed", "2027-04-02"), ("signed", "2027-06-01"), ("signed", "2028-01-02")]
        assert event.condition_th == "" and event.legal_status == "in_force"
        tool = shown(db, event)[("3-12m", "theme_chip_equipment")]
        assert tool.chain_confidence == "medium"


def test_parts_have_no_date_before_the_bill_is_law(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        parts = db.scalars(select(EventPart).where(EventPart.event_id == event.id)).all()
        assert len(parts) == 5 and {(p.legal_status, p.starts_on) for p in parts} == {("passed", None)}


def test_ten_day_count_skips_sundays():
    got = {day: events.tenth_day(date(2026, 12, day)) for day in (21, 22, 23, 24)}
    assert got == {21: date(2027, 1, 1), 22: date(2027, 1, 2), 23: date(2027, 1, 4), 24: date(2027, 1, 5)}


def test_same_input_saves_nothing_twice(home, chip):
    with session() as db:
        put(db, chip)
        before = [len(db.scalars(select(t)).all()) for t in (Event, Fact, Source, Chain, ChainLink, Warning)]
        event, changed = put(db, chip)
        assert not changed and event.version == 1
        assert before == [len(db.scalars(select(t)).all()) for t in (Event, Fact, Source, Chain, ChainLink, Warning)]


def test_repeated_reports_count_once():
    def source(owner, origin=None):
        return Source(owner_group=owner, origin=origin)

    assert independent([source("cnbc", "asml"), source("bloomberg", "asml")]) == 1
    assert independent([source("same"), source("same")]) == 1
    assert independent([source("a", "x"), source("b", "y"), source("b", "x")]) == 1
    assert independent([source("a"), source("b")]) == 2
    assert independent([source("a", "reuters"), source("b", "reuters")]) == 1
    assert owner("https://www.cnbc.com/x") == owner("https://www.nbcnews.com/y")


def test_blocked_event_text(home, chip):
    base = chip["content"]
    with session() as db:
        refused(db, chip, "E101", watch=["ยอดขายลดลง 12%"])
        refused(db, chip, "E101", watch=["ดู {{no_such_fact}}"])
        refused(db, chip, "E103", title_th="สหรัฐฯ มีกฎหมายใหม่คุมชิป")
        refused(db, chip, "E301", watch=["ควรขายกองทุนชิป"])
        refused(db, chip, "E301", watch=["อย่าเพิ่งตกใจ ให้เช็กพอร์ตก่อน"])
        refused(db, chip, "E302", watch=["หุ้นชิปจะร่วงแน่"])
        refused(db, chip, "E303", condition_th="")
        assert db.scalars(select(Event)).all() == []
    changed = copy.deepcopy(base["facts"])
    changed["day_tool"]["quote"] = "Not later than 30 days"
    halved = copy.deepcopy(base["facts"])
    halved["rule_chip"] |= {"quote": "shall require a license for the export", "reexport": None}
    with session() as db:
        refused(db, chip, "E101", facts=changed)
        refused(db, chip, "E101", facts=halved)
        presented = {**chip["files"], "billstatus.xml": chip["files"]["billstatus.xml"] + "Presented to President"}
        with pytest.raises(events.Rejected, match="E101"):
            events.save(db, copy.deepcopy(base), presented, chip["rows"], DAY)


def chains(base, **changes):
    altered = copy.deepcopy(base["chains"])
    altered[1]["links"][0].update(changes)
    return altered


def test_blocked_links(home, chip):
    base = chip["content"]
    with session() as db:
        refused(db, chip, "E201", chains=chains(base, counter_reason_th=" "))
        refused(db, chip, "E302", chains=chains(base, mechanism_th="ผู้ผลิตเครื่องจักรขายของให้จีนได้น้อยลง"))
        refused(db, chip, "E501", chains=chains(base, evidence=[{"fact": "px.sox_move_21", "role": "secondary"}]))
        refused(db, chip, "E102", lead=["press_hint"])
        event, _ = put(db, chip, chains=chains(base, evidence=[{"fact": "klac_growth", "role": "contrary"}]))
        assert ("3-12m", "theme_chip_equipment") not in shown(db, event)


def test_changed_confidence_and_loose_chain_are_caught(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        assert events.check(db, event, DAY) == []
        link = shown(db, event)[("3-12m", "theme_chip_equipment")]
        link.chain_confidence = "high"
        db.flush()
        assert any(p.startswith("E203") for p in events.check(db, event, DAY))
        link.chain_confidence, link.from_node = "medium", "theme_ai"
        db.flush()
        assert any(p.startswith("E204") for p in events.check(db, event, DAY))


def test_adding_a_link_never_raises_confidence():
    options = [Evidence(primary=p, independent_secondary=s, exposure_measured=x, credible_contrary=c) for p, s, x, c in itertools.product((True, False), range(3), (True, False), (True, False))]
    for first, second in itertools.product(options, options):
        levels = chain_confidence([Link("supported", first), Link("inference", second)])
        ranks = [("low", "medium", "high").index(v) for v in levels]
        assert ranks == sorted(ranks, reverse=True)


def claim(db, event, **changes):
    chain = db.scalar(select(Chain).where(Chain.event_id == event.id))
    values = {"chain_id": chain.id, "node": "theme_semiconductors", "direction": "negative", "confidence": "low", "warning_level": "watch", "text_th": "ทดสอบ", "neutral_band_json": {}, "base_rate_json": {},
              "chain_json": [{"to": "theme_semiconductors"}], "published_at": "2026-12-23", "approved_by": "ผู้ทดสอบ", "content_hash": "a"}
    db.add(Claim(**values | changes))
    db.commit()


@pytest.mark.parametrize("recursive", ["ON", "OFF"])
@pytest.mark.parametrize("change", [
    "UPDATE claim SET text_th = 'แก้' WHERE id = 1", "DELETE FROM claim WHERE id = 1",
    "INSERT OR REPLACE INTO claim SELECT * FROM claim WHERE id = 1", "REPLACE INTO claim SELECT * FROM claim WHERE id = 1",
])
def test_a_published_claim_cannot_change(home, chip, recursive, change):
    with session() as db:
        event, _ = put(db, chip)
        claim(db, event)
    with session() as db:
        db.execute(text(f"PRAGMA recursive_triggers = {recursive}"))
        with pytest.raises(DatabaseError, match="cannot change"):
            db.execute(text(change))
        db.rollback()
        assert db.scalar(select(Claim.text_th)) == "ทดสอบ"


def test_a_claim_needs_the_full_chain_and_an_approver(home, chip):
    with session() as db:
        event, _ = put(db, chip)
        for wrong in ({"chain_json": []}, {"approved_by": " "}):
            with pytest.raises(DatabaseError):
                claim(db, event, **wrong)
            db.rollback()


def test_every_connection_is_protected(home):
    for _ in range(3):
        with session() as db:
            assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1 and db.execute(text("PRAGMA recursive_triggers")).scalar() == 1


def test_group_settings():
    good = {"id": "a", "level": "theme", "name_th": "ก", "parent": None, "proxy": {"symbol": "X", "currency": "USD", "return_type": "total"}, "benchmark": None}
    assert groups.problems([good]) == [] and groups.groups()["index_set50"]["name_th"] == "SET50"
    assert groups.groups()["theme_chip_equipment"]["parent"] == "theme_semiconductors"
    for wrong in ([good, good], [good | {"parent": "b"}], [good | {"parent": "a"}], [good | {"level": "stock"}], [good | {"funds": {"url": "https://example.com"}}]):
        assert groups.problems(wrong)


def test_new_advice_phrases_and_allowed_ones():
    assert checks.advice("ควรสับเปลี่ยนไปกองทุนอื่น") and checks.advice("อย่าเพิ่งตกใจ")
    assert not checks.advice("คณะกรรมการจะประกาศผลตามกำหนด")


def weekly_prices(step, start=date(2023, 1, 6), weeks=300):
    return {str(start + timedelta(weeks=n)): 100 * (1 + step * n / 100 + (0.4 if n % 2 else 0) / 100) for n in range(weeks)}


@pytest.mark.parametrize("group_step, outcome", [(0.1, "right"), (2.0, "wrong"), (0.5, "unclear")])
def test_a_due_claim_is_marked_right_wrong_or_unclear(home, chip, monkeypatch, group_step, outcome):
    prices = {"SMH": weekly_prices(group_step), "ACWI": weekly_prices(0.5)}
    monkeypatch.setattr("rw.history.read", lambda symbol: prices[symbol])
    with session() as db:
        event, _ = put(db, chip)
        claim(db, event, benchmark="ACWI", neutral_band_json={"until": "2026-12-22", "4": 0.001, "13": 0.005})
        assert claims.check(db, date(2027, 1, 19)) == []
        due = {r.weeks: r.outcome for r in claims.check(db, date(2027, 4, 1))}
        assert due == {4: due[4], 13: outcome} and claims.check(db, date(2027, 4, 1)) == []


@pytest.mark.parametrize("until, first, last, good", [
    ("2026-12-22", "2026-12-24", "2027-03-24", True), ("2026-12-23", "2026-12-24", "2027-03-24", False), ("2026-12-22", "2026-12-23", "2027-03-24", False), ("2026-12-22", "2026-12-24", "2027-03-25", False),
])
def test_a_result_must_use_the_right_dates(until, first, last, good):
    made = Claim(id=1, published_at="2026-12-23T07:00:00+00:00", neutral_band_json={"until": until})
    if good:
        return claims.on_time(made, date(2027, 3, 24), first, last)
    with pytest.raises(claims.WrongDate, match="E601"):
        claims.on_time(made, date(2027, 3, 24), first, last)
