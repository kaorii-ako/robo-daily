from datetime import datetime, timezone

import pytest

from rw.db import Fact


def fact(ref, value="5.02", unit="pct", kind="observed", value_type="number", **extra):
    published = datetime(2026, 12, 22, tzinfo=timezone.utc) if kind == "reported" else None
    return Fact(ref=ref, key=f"k{ref}", label=f"รายการ {ref}", kind=kind, value=value, unit=unit, value_type=value_type,
                period="2026-12-21", source_name="ทดสอบ", source_url="https://example.com", published_at=published, **extra)


@pytest.fixture
def facts():
    quote = "นักวิเคราะห์ระบุว่า แนะนำซื้อ หุ้นตัวนี้"
    return {1: fact(1), 2: fact(2, "-1.5", "move"), 3: fact(3, quote, "", "reported", "text")}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    return tmp_path
