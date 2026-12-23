import re

import pytest

from rw import site, web
from rw.web import HTMLResponse


@pytest.fixture
def pages(home, monkeypatch):
    def page(body, **values):
        return lambda *_: web.simple("frozen.html", title="หน้า", item_type="day", row={"label": "ทดสอบการอนุมัติ", "by": "ผู้ตรวจ", "at": "วันนี้"}, body=web.Markup(body), **values)

    monkeypatch.setattr(web, "home", page('<a href="/groups">กลุ่ม</a>'))
    monkeypatch.setattr(web, "list_groups", page("กลุ่ม"))
    monkeypatch.setattr(web, "show_week", page("สัปดาห์"))
    return page


def test_the_public_copy_has_no_login_or_approval(pages):
    folder, made = site.build("2026-12-23")
    assert made == ["/", "/groups", "/weekly/2026-12-23"]
    for path in folder.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"<form|csrf|/review|/login|/experts|อนุมัติ", text) and "ไม่ใช่เว็บไซต์ทางการ" in text


def test_a_link_to_an_unpublished_page_stops_the_public_copy(pages, monkeypatch):
    monkeypatch.setattr(web, "home", pages('<a href="/events/draft">ร่าง</a>'))
    with pytest.raises(ValueError, match="/events/draft"):
        site.build("2026-12-23")
    monkeypatch.setattr(web, "home", lambda: HTMLResponse("x", 404))
    with pytest.raises(ValueError, match="404"):
        site.build("2026-12-23")
