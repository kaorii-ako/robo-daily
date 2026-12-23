import re
import shutil
from datetime import datetime, timezone

import pytest

from rw.accounts import add_user
from rw.config import ROOT
from rw.db import Fact, session

SECRET = "long-enough-password"


def client(name=None):
    from fastapi.testclient import TestClient

    from rw.web import app

    made = TestClient(app, base_url="http://localhost", follow_redirects=False)
    if name:
        assert made.post("/login", data={"username": name, "password": SECRET}).status_code == 303
    return made


def hidden(page):
    return dict(re.findall(r'name="(csrf|content_hash|read)" value="([^"]+)"', page.text))


@pytest.fixture
def people(home):
    with session() as db:
        add_user(db, "ผู้ตรวจ", SECRET, "reviewer")
        add_user(db, "ผู้อ่าน", SECRET, "viewer")


def fact(ref, value="5.02", unit="pct", kind="observed", value_type="number", **extra):
    published = datetime(2026, 12, 22, tzinfo=timezone.utc) if kind == "reported" else None
    return Fact(ref=ref, key=f"k{ref}", label=f"รายการ {ref}", kind=kind, value=value, unit=unit, value_type=value_type,
                period="2026-12-21", source_name="ทดสอบ", source_url="https://example.com", published_at=published, **extra)


@pytest.fixture
def facts():
    quote = "นักวิเคราะห์ระบุว่า แนะนำซื้อ หุ้นตัวนี้"
    return {1: fact(1), 2: fact(2, "-1.5", "move"), 3: fact(3, quote, "", "reported", "text")}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    shutil.copytree(ROOT / "tests/holdings", tmp_path / "holdings")
    return tmp_path
