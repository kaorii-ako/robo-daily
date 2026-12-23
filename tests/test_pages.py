import socket
import threading
import time
from datetime import date, datetime

import pytest
import uvicorn

from conftest import SECRET
from rw import brief, events
from rw.config import ROOT, today
from rw.db import Briefing, Fact, Snapshot, Story, Text, session
from rw.facts import attach
from rw.write.briefing import HEADINGS

DAY = date(2026, 12, 22)
EVENT = "/events/us-chip-export-bill"
LONG = "อัตราผลตอบแทนพันธบัตรอยู่ที่ {{fact:1}} หลังตลาดประเมินทิศทางดอกเบี้ยใหม่ ผู้ลงทุนจึงติดตามค่าเงินบาทอย่างใกล้ชิด"


def block(text=LONG, kind="fact"):
    return {"kind": kind, "text": text, "fact_ids": [1]}


@pytest.fixture
def site(people):
    with session() as db:
        saved = Snapshot(edition_date=DAY, started_at=datetime(2026, 12, 22, 5), finished_at=datetime(2026, 12, 22, 5, 1), gaps=["ทดสอบ"])
        db.add(saved)
        db.flush()
        yields = Fact(snapshot_id=saved.id, ref=1, key="ust.10y", label="ผลตอบแทน", kind="observed", value_type="number", value="5.02",
                    unit="pct", period="2026-12-21", source_name="ทดสอบ", source_url="https://example.com/" + "a" * 160)
        db.add(yields)
        db.flush()
        attach(db, yields, DAY)
        story = Story(snapshot_id=saved.id, rank=1, kind="theme", question="ทำไม", tickers=["UST10Y"])
        db.add(story)
        db.flush()
        table = {"headers": ["รายการ", "ค่าล่าสุด", "ช่วงเวลา"], "rows": [["ผลตอบแทน", "{{fact:1}}", "ปิดล่าสุด"]]}
        db.add(Text(story_id=story.id, audience="retail", headline="<b>พาดหัว</b> ทดสอบ", excerpt=LONG, word_count=150, model="t",
                    body={"sections": {"what_happened": [block()]}, "table": table}, view=[]))
        sections = [{"heading": h, "blocks": [block()], "table": table} for h in HEADINGS]
        db.add(Briefing(snapshot_id=saved.id, edition_date=DAY, bottom_line=[block()], market_status=[block()], sections=sections, model="t"))
        db.commit()
        events.load_folder(db, ROOT / "fixtures/chip-law", today())
    sample = (ROOT / "docs/reference/sample-briefing-2026-12-22.md").read_text(encoding="utf-8")
    brief.load_text(sample)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config("rw.web:app", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


def visit(page, url):
    from playwright.sync_api import Error

    try:
        page.goto(url)
    except Error:
        page = page.context.new_page()
        page.goto(url)
    return page


@pytest.mark.pages
def test_pages_fit_and_show_required_labels(site):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        for width in (390, 1440):
            page = browser.new_context(viewport={"width": width, "height": 900}).new_page()
            page.set_default_timeout(5000)
            page = visit(page, f"{site}/login")
            page.fill("#username", "ผู้ตรวจ")
            page.fill("#password", SECRET)
            page.press("#password", "Enter")
            page.wait_for_url(f"{site}/")
            for audience in ("retail", "institutional"):
                page = visit(page, f"{site}{EVENT}?audience={audience}")
                text = page.inner_text("body")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, audience)
                assert "หากกฎหมายมีผลบังคับใช้" in text and "{{" not in text and "การลงทุนมีความเสี่ยง" in text and "ฉบับร่าง" in text
                assert "Nasdaq-100" not in page.inner_text("article") and "มุมมองของ Robowealth" not in text
                assert page.locator("article details[open]").count() == (5 if audience == "institutional" else 0)
                page.click("article a.cite >> nth=0")
                assert page.locator("#s1").is_visible()
                page.focus("article summary")
                page.keyboard.press("Enter")
                assert page.locator("article details[open]").count() == (4 if audience == "institutional" else 1)
            for path in ("/import", f"/preview/{DAY}", f"/preview/{DAY}/check", f"/preview/{DAY}/stories/1?audience=retail"):
                page = visit(page, f"{site}{path}")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, path)
                assert page.evaluate("document.fonts.ready.then(() => document.fonts.check('16px \"IBM Plex Sans Thai Looped\"', 'ก'))")
                text = page.inner_text("body")
                assert "การลงทุนมีความเสี่ยง" in text and "ใช้ AI ช่วยเขียน" in text and "{{" not in text
                if path != "/import":
                    assert "ฉบับร่าง" in text and "รวบรวมข้อมูลเมื่อ 22 ธ.ค. 2569" in text
            assert "<b>พาดหัว</b>" in page.inner_text("h1")
            page.click("a.cite")
            assert page.url.endswith("#s1")
        browser.close()
