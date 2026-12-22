from datetime import date, timedelta

import numpy as np
import pytest
from starlette.responses import HTMLResponse

from rw import export, pages, stocks


def closes(values):
    return [[(date(2026, 1, 1) + timedelta(days=i)).isoformat(), float(v)] for i, v in enumerate(values)]


def path(*legs):
    logs = np.concatenate([[0], np.cumsum(np.concatenate([np.full(days, step) for days, step in legs]))])
    return 100 * np.exp(logs + 0.002 * np.sin(np.arange(len(logs)) * 2.1))


def look(values):
    return stocks.measure(closes(values), [1000] * len(values))


def test_a_steady_fall_is_falling_and_a_rebound_has_turned():
    assert stocks.group(look(path((100, 0.001), (40, -0.01)))) == "falling"
    after = look(path((100, 0.001), (40, -0.01), (14, 0.008)))
    assert stocks.group(after) == "turned_up" and after["drawdown"] < -8


def test_a_tiny_dip_is_never_called_a_turn():
    assert not stocks.turned({"state": "turned_up", "drawdown": -1.0})


def test_a_later_price_cannot_change_an_earlier_state():
    values = path((100, 0.001), (40, -0.01), (14, 0.008))
    first = [r["state"] for r in stocks.analyse(values[:140])]
    assert first == [r["state"] for r in stocks.analyse(values)][:140]


def test_choice_respects_the_theme_limit_and_the_minimum():
    scored = {f"S{i}": {"move": 90 - i} for i in range(6)} | {"T": {"move": 50}, "LOW": {"move": 5}}
    homes = {s: "chips" if s.startswith("S") else "other" for s in scored}
    assert [p["symbol"] for p in stocks.choose(scored, homes)] == ["S0", "S1", "S2", "T"]


def test_a_signal_that_loses_to_ordinary_days_says_so():
    data = {"backtest": {"turned_up": {"count": 9, "up": [1, 1, 40], "new_low": 20}, "ordinary": {"up": [1, 1, 60]}}}
    assert "ไม่ได้ดีกว่าวันทั่วไป" in pages.tested(data, "turned_up")["verdict"]


@pytest.mark.parametrize("event", [{"url": "", "source": "A", "day": date(2026, 12, 21)}, {"url": "https://a.b", "source": "", "day": date(2026, 12, 21)}, {"url": "https://a.b", "source": "A", "day": date(2026, 12, 30)}])
def test_a_reason_needs_a_source_a_link_and_a_past_date(monkeypatch, event):
    day = date(2026, 12, 22)
    monkeypatch.setattr(pages, "load", lambda _: {day: {"X": {"why": [event | {"text": "ลง"}]}}})
    assert pages.problems(day)


def test_a_note_cannot_give_advice_or_leak(monkeypatch):
    day = date(2026, 12, 22)
    monkeypatch.setattr(pages, "load", lambda _: {day: {"X": {"excerpt": "ควรซื้อ ACME"}}})
    assert len(pages.problems(day, ["ACME"])) == 2


def test_real_notes_pass():
    assert pages.problems(date(2026, 12, 22)) == []


@pytest.mark.parametrize("body", ["ซื้อ ACME วันนี้", '<a href="/preview/2026-12-22/check">x</a>', '<a href="/import">x</a>'])
def test_export_stops_on_internal_content(monkeypatch, tmp_path, body):
    page = lambda *_: HTMLResponse(f'<meta charset="utf-8">{body}')
    for name in ("front", "story", "stock_page", "theme_page"):
        monkeypatch.setattr(export.web, name, page)
    monkeypatch.setattr(export.snapshot, "read", lambda _, name: {"stocks": {"NVDA": {}}} if name == "stocks.json" else {"internal": [{"text": "ซื้อ ACME วันนี้"}]})
    monkeypatch.setattr(export.brief, "secret_words", lambda _: ["ACME"])
    with pytest.raises(LookupError, match="ภายใน"):
        export.run(date(2026, 12, 22), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_chart_marks_the_peak_and_draws_both_lines():
    item = look(path((100, 0.001), (40, -0.01), (14, 0.008)))
    svg = pages.charts.turning(item["closes"], item["peak_day"], "ทดสอบ")
    assert "จุดสูงสุด" in svg and svg.count("<path") == 2 and "nan" not in svg


@pytest.mark.parametrize(("title", "wanted"), [("Nvidia shares fall again", True), ("NVDA slips", True), ("SoFi could be worth this much", False)])
def test_only_headlines_that_name_the_company_count(title, wanted):
    assert stocks.about(title, "NVDA", "NVIDIA") is wanted


def test_an_unclear_state_is_not_shown_as_falling():
    assert stocks.group({"state": "flat_or_unclear", "drawdown": -20}) == "none"
