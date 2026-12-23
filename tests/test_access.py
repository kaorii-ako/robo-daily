from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from conftest import SECRET, client, hidden
from rw import events, recheck
from rw.config import ROOT, today
from rw.accounts import now, stamp
from rw.db import Approval, Audit, Event, StatusCheck, User, session
from rw.web import app

PAGE = "/events/us-chip-export-bill"


@pytest.fixture
def site(people):
    with session() as db:
        saved, _ = events.load_folder(db, ROOT / "fixtures/chip-law", today())
        db.add(StatusCheck(event_id=saved.id, checked_at=stamp(now()), same=True))
        db.commit()


def test_nothing_opens_without_login(site):
    for path in ("/", PAGE, "/import", "/preview/2026-12-22"):
        assert client().get(path).headers["location"] == "/login"
    assert client().post(f"{PAGE}/approve").headers["location"] == "/login"


def test_viewer_waits_for_approval_and_cannot_approve(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    assert viewer.get(PAGE).status_code == 404 and viewer.get("/import").status_code == 403
    page = reviewer.get(PAGE)
    assert "ฉบับร่าง" in page.text and "E202" in page.text
    assert viewer.post(f"{PAGE}/approve", data=hidden(page)).status_code == 403
    assert reviewer.post(f"{PAGE}/approve", data=hidden(page)).status_code == 303
    seen = viewer.get(PAGE)
    assert seen.status_code == 200 and "ทดสอบการอนุมัติ ใช้ภายในเท่านั้น" in seen.text
    assert "E202" not in seen.text and "Nasdaq-100" not in seen.text and "มุมมองของ Robowealth" not in seen.text
    with session() as db:
        row = db.scalar(select(Approval))
        assert row.label == "ทดสอบการอนุมัติ ใช้ภายในเท่านั้น" and db.get(User, row.user_id).username == "ผู้ตรวจ" and row.approved_at and len(row.content_hash) == 64


def test_an_edit_goes_back_to_draft_and_readers_keep_the_frozen_page(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    old = hidden(reviewer.get(PAGE))
    reviewer.post(f"{PAGE}/approve", data=old)
    assert viewer.get(PAGE).status_code == 200
    with session() as db:
        db.scalar(select(Event)).title_th = "หัวข้อที่แก้แล้ว"
        db.commit()
    seen, draft = viewer.get(PAGE).text, reviewer.get(PAGE).text
    assert "หัวข้อที่แก้แล้ว" not in seen and "ฉบับร่าง" not in seen and "หัวข้อที่แก้แล้ว" in draft and "ฉบับร่าง" in draft
    assert reviewer.post(f"{PAGE}/approve", data=old).status_code == 409
    assert reviewer.post(f"{PAGE}/approve", data=hidden(reviewer.get(PAGE))).status_code == 303
    seen = viewer.get(PAGE).text
    assert "หัวข้อที่แก้แล้ว" in seen and "แก้ไขเมื่อ" in seen and "ข้อเท็จจริงไม่เปลี่ยน" in seen
    assert reviewer.post(f"{PAGE}/approve", data=hidden(reviewer.get(PAGE))).status_code == 409


def test_a_changed_bill_status_is_flagged_and_stops_new_approvals(site):
    viewer, reviewer = client("ผู้อ่าน"), client("ผู้ตรวจ")
    reviewer.post(f"{PAGE}/approve", data=hidden(reviewer.get(PAGE)))
    assert "ตรวจสถานะล่าสุดเมื่อ" in viewer.get(PAGE).text
    with session() as db:
        event = db.scalar(select(Event))
        db.add(StatusCheck(event_id=event.id, checked_at=stamp(now() + timedelta(seconds=5)), same=True))
        db.commit()
        assert not recheck.changed(db, event)
    assert viewer.get(PAGE).status_code == 200
    with session() as db:
        db.add(StatusCheck(event_id=1, checked_at=stamp(now() + timedelta(seconds=9)), same=False, found=["มีบันทึกว่าส่งให้ประธานาธิบดีแล้ว"]))
        db.commit()
    page, seen = reviewer.get(PAGE), viewer.get(PAGE)
    assert seen.status_code == 200 and "มีข้อมูลใหม่หลังเผยแพร่" in seen.text and "ส่งให้ประธานาธิบดีแล้ว" not in seen.text
    assert "ส่งให้ประธานาธิบดีแล้ว" in page.text and "content_hash" not in hidden(page)


def test_failed_checks_block_approval(site):
    reviewer = client("ผู้ตรวจ")
    with session() as db:
        db.scalar(select(Event)).title_th = "ควรขายกองทุนชิป"
        db.commit()
    page = reviewer.get(PAGE)
    assert "E301" in page.text and "content_hash" not in hidden(page)
    assert reviewer.post(f"{PAGE}/approve", data=hidden(page)).status_code == 409


def test_forged_forms_and_hosts_are_refused(site):
    reviewer = client("ผู้ตรวจ")
    sent = hidden(reviewer.get(PAGE))
    assert reviewer.post(f"{PAGE}/approve", data={**sent, "csrf": "x"}).status_code == 403
    assert reviewer.post(f"{PAGE}/approve", data=sent, headers={"origin": "https://evil.example"}).status_code == 403
    assert reviewer.get(PAGE, headers={"host": "evil.example"}).status_code == 400


def test_repeated_wrong_passwords_are_stopped(site):
    guest = client()
    for _ in range(5):
        assert guest.post("/login", data={"username": "ผู้ตรวจ", "password": "wrong"}).status_code == 401
    assert guest.post("/login", data={"username": "ผู้ตรวจ", "password": SECRET}).status_code == 429
    with session() as db:
        assert SECRET not in str([a.detail for a in db.scalars(select(Audit))]) and SECRET not in db.scalar(select(User.password_hash))


def test_logout_ends_the_session(site):
    reviewer = client("ผู้ตรวจ")
    token = reviewer.cookies["rw_session"]
    reviewer.post("/logout", data=hidden(reviewer.get(PAGE)))
    assert TestClient(app, base_url="http://localhost", cookies={"rw_session": token}, follow_redirects=False).get(PAGE).headers["location"] == "/login"


def test_text_from_outside_is_escaped(site):
    with session() as db:
        db.scalar(select(Event)).view_th = "<script>alert(1)</script>"
        db.commit()
    page = client("ผู้ตรวจ").get(PAGE).text
    assert "&lt;script&gt;alert(1)" in page and "มุมมองของ Robowealth" in page
