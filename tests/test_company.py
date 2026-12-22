from datetime import date

import pytest
from starlette.responses import HTMLResponse

from rw import company, export
from rw.config import load

KEYS = "ust.10y calc.hedge_cost calc.hedged_yield fred.DFEDTARL fred.DFEDTARU bot.policy_rate cal.3 cal.4 calc.fx.yield calc.fx.start_rate calc.fx.strong_rate calc.fx.strong_gain calc.fx.weak_rate calc.fx.weak_gain".split()


@pytest.fixture
def known(facts):
    from tests.conftest import fact

    found = {}
    for ref, key in enumerate(KEYS, 1):
        day = key.startswith("cal.")
        found[ref] = fact(ref, "2026-12-23" if day else "1.5", "date" if day else "pct", value_type="date" if day else "number", status="confirmed")
        found[ref].key = key
    return found


def test_adviser_page_passes_every_check(known):
    assert company.problems(company.adviser(known), known) == []


def test_adviser_page_refuses_an_unconfirmed_figure(known):
    known[1].status = "conflict"
    with pytest.raises(LookupError, match="ust.10y"):
        company.adviser(known)


def test_adviser_page_blocks_advice_and_internal_names(known):
    page = company.adviser(known)
    page["short"].append({"kind": "explainer", "text": "ลูกค้าควรซื้อ ACME", "fact_ids": []})
    found = " ".join(company.problems(page, known, ["ACME"]))
    assert "ควรซื้อ" in found and "ใช้ภายในเท่านั้น" in found


def test_company_links_stay_on_the_company_site():
    assert all(link["url"].startswith("https://www.robowealth.co.th/") for link in load("company")["links"])


@pytest.mark.parametrize("body", ["ซื้อ ACME วันนี้", '<a href="/preview/2026-12-22/check">x</a>', '<a href="/import">x</a>'])
def test_export_stops_on_internal_content(monkeypatch, tmp_path, body):
    page = lambda *_: HTMLResponse(f'<meta charset="utf-8">{body}')
    for name in ("team_page", "adviser_page", "story"):
        monkeypatch.setattr(export.web, name, page)
    monkeypatch.setattr(export.snapshot, "read", lambda *_: {"internal": [{"text": "ซื้อ ACME วันนี้"}]})
    monkeypatch.setattr(export.brief, "secret_words", lambda _: ["ACME"])
    with pytest.raises(LookupError, match="ภายใน"):
        export.run(date(2026, 12, 22), tmp_path / "out")
    assert not (tmp_path / "out").exists()
