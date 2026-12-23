from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from rw import claims, history, past, trend
from rw.db import PastCase, PastReturn, session

DAY = date(2026, 12, 23)


def prices(start, count, step=0.0, base=100.0):
    first, made, price = date.fromisoformat(start), {}, base
    for n in range(count * 7 // 5 + 7):
        day = first + timedelta(days=n)
        if day.weekday() < 5 and len(made) < count:
            made[str(day)] = price
            price *= 1 + step * (1.5 if n % 2 else 0.5)
    return made


@pytest.fixture
def market(monkeypatch):
    rows = {"SMH": prices("2018-01-01", 2300, 0.001), "ACWI": prices("2018-01-01", 2300, 0.0005)}
    rows["3191.HK"] = rows["SMH"]
    monkeypatch.setattr(history, "read", lambda symbol: rows[symbol])
    return rows


def answer(rows):
    listed = {"count": len(rows), "results": [{"title": t, "publication_date": d, "document_number": n, "html_url": f"https://www.federalregister.gov/{n}", "action": a, "raw_text_url": f"raw/{n}"} for n, d, t, a, _ in rows]}
    stamps = {f"raw/{n}": s for n, _, _, _, s in rows}
    return lambda url, **_: SimpleNamespace(text=stamps[url]) if url in stamps else SimpleNamespace(json=lambda: listed)


RULES = [
    ("A", "2022-10-13", "Semiconductor Manufacturing Items", "Interim final rule", "Filed 10-7-22; 11:15 am"),
    ("B", "2022-10-13", "Advanced Computing Items", "Final rule.", "Filed 10-7-22; 4:15 pm"),
    ("C", "2023-01-01", "Additions to the Entity List", "Final rule.", ""),
    ("D", "2026-01-15", "Revision to License Review Policy for Advanced Computing Commodities", "Final rule.", ""),
    ("E", "2024-01-01", "Public Briefing on Advanced Computing", "Notification of public briefing", ""),
]


def test_the_saved_rule_picks_cases_of_both_directions(home, market):
    with session() as db:
        past.save(db, "chip_rules", answer(RULES))
        cases = db.query(PastCase).order_by(PastCase.public_at).all()
        assert [c.key for c in cases] == ["A", "D"] and cases[0].public_at == "2022-10-07T16:15:00"
        with pytest.raises(LookupError):
            past.save(db, "chip_rules", answer(RULES))


def test_cases_cannot_change_after_returns_exist(home, market, monkeypatch):
    with session() as db:
        past.save(db, "chip_rules", answer(RULES))
        monkeypatch.setattr(past, "weights_of", lambda db, name: {"SMH": 1.0})
        past.calculate(db, "chip_rules")
        assert db.query(PastReturn).count() > 0
        with pytest.raises(Exception, match="cannot change"):
            db.query(PastCase).filter_by(key="A").delete()


@pytest.mark.parametrize("public, first", [("2024-01-02T08:45:00", "2024-01-02"), ("2024-01-02T16:15:00", "2024-01-03"), ("2024-01-06T09:00:00", "2024-01-08")])
def test_returns_start_at_the_first_close_after_the_news(public, first):
    days = ["2024-01-02", "2024-01-03", "2024-01-08"]
    assert days[past.start_after(days, public)] == first


def test_fewer_than_five_separate_periods_give_no_summary():
    row = lambda n, start, end: SimpleNamespace(starts_on=start, ends_on=end, node_return=0.1 * n, benchmark_return=0.1)
    apart = [row(n, f"202{n}-01-01", f"202{n}-02-01") for n in range(5)]
    assert past.summary(apart)["fell"] == 0.2 and past.summary(apart[:4]) is None
    assert past.summary([row(n, "2020-01-01", "2021-01-01") for n in range(8)]) is None


def test_one_bad_price_is_dropped_but_a_real_fall_stays():
    assert history.without_slips({"1": 100.0, "2": 60.0, "3": 101.0})[1] == ["2"]
    assert history.without_slips({"1": 100.0, "2": 60.0, "3": 61.0})[1] == []


def test_an_unfinished_week_is_not_used():
    assert history.weekly(prices("2026-12-07", 13), DAY)[-1][0] == "2026-12-18"


def test_claim_limits_use_only_prices_from_before_publication(home, market):
    with session() as db:
        before = claims.frozen_numbers(db, "theme_semiconductors", "negative", "3-12m", date(2025, 6, 2))
        for day in market["SMH"]:
            if day >= "2025-06-02":
                market["SMH"][day] *= 9
        assert claims.frozen_numbers(db, "theme_semiconductors", "negative", "3-12m", date(2025, 6, 2)) == before
        assert set(before[1]) == {"4", "13", "26", "52"} and before[0]["until"] < "2025-06-02"


def test_the_trend_uses_no_later_prices(monkeypatch):
    rows = list(prices("2015-01-01", 400, 0.002).values())
    falls = rows + [rows[-1] * (1 - 0.02 * n) for n in range(1, 20)]
    settings = trend.Settings(**trend.STARTING)
    assert [r["state"] for r in trend.analyse(falls, settings)][:400] == [r["state"] for r in trend.analyse(rows, settings)]
