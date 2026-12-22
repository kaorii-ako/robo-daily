from decimal import Decimal

import pytest

from rw import calc
from rw.facts import mark_conflicts, show, thai_date, thai_period


def test_hedging_example():
    cost = calc.hedge_cost("4.00", "4.25", "1.00")
    assert cost == Decimal("3.125")
    assert calc.tidy(calc.hedged_yield("5.02", cost), 1) == "1.9"


def test_currency_round_trip():
    strong, weak = calc.round_trip(34000, 34, 5, "32.40"), calc.round_trip(34000, 34, 5, "35.70")
    assert (strong["back"], weak["back"]) == (34020, 37485)
    assert calc.tidy(weak["gain"]) == "10.25"


def test_moves_and_streaks():
    assert calc.tidy(calc.percent_move("101", "100")) == "1.00"
    assert calc.streak([5, 1, 2, 3]) == 2
    assert calc.value_on([("2026-12-08", 1), ("2026-12-10", 2)], "2026-12-09") == 1


@pytest.mark.parametrize("value,unit,about,shown", [
    ("5.02", "pct", False, "5.02%"), ("5.02", "pct", True, "ประมาณ 5%"), ("4.25", "pct", True, "ประมาณ 4.25%"),
    ("0.66", "move", False, "+0.66%"), ("-1.5", "move", False, "−1.50%"), ("7349.16", "index", True, "ประมาณ 7,350"),
    ("1050", "dollar", True, "ประมาณ 1,050 ดอลลาร์"), ("37.9", "thb", False, "37.90 บาท"), ("36330000000", "usd_big", False, "36.3 พันล้านดอลลาร์"),
])
def test_display(value, unit, about, shown):
    assert show(value, unit, about=about) == shown


def test_thai_dates():
    import datetime
    assert thai_date(datetime.date(2026, 12, 22)) == "22 ธ.ค. 2569"
    assert thai_period("2026-11") == "พ.ย. 2569"
    assert thai_period("2026-12-09 ถึง 2026-12-21") == "9 ธ.ค. 2569 ถึง 21 ธ.ค. 2569"


def test_disagreeing_sources_are_marked():
    price = {"key": "px.^SET.BK", "unit": "index", "value": "1451.74", "period": "2026-12-21"}
    news = {"key": "news.1.f1", "unit": "index", "value": "1441.74", "period": "2026-12-21", "compare": "px.^SET.BK"}
    mark_conflicts([price, news])
    assert price["conflict_group"] == news["conflict_group"] == "px.^SET.BK"
    close = news | {"value": "1451.7"}
    close.pop("conflict_group")
    mark_conflicts([price, close])
    assert "conflict_group" not in close
