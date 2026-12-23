from datetime import date

import pytest

from rw.impact_rules import *

strong = Evidence(primary=True, independent_secondary=2, exposure_measured=True)
fair = Evidence(independent_secondary=2)


def test_missing_source_stops_chain():
    assert chain_confidence([Link("fact", strong), Link("inference"), Link("inference", strong)]) == ["high"]


def test_confidence_never_rises_along_chain():
    links = [Link("fact", strong), Link("inference", fair), Link("supported", strong)]
    assert chain_confidence(links) == ["high", "medium", "medium"]


def test_second_inference_is_low():
    links = [Link("fact", strong), Link("inference", strong), Link("inference", strong)]
    assert chain_confidence(links) == ["high", "medium", "low"]


def test_contrary_evidence_lowers_level():
    e = Evidence(independent_secondary=2, credible_contrary=True)
    assert link_confidence(Link("supported", e)) == "low"


def test_warning_levels():
    law = Event(80, 12, True, 3)
    assert warning_level(law, "negative", "high", True, True) == "elevated"
    assert warning_level(law, "negative", "high", True, False) == "caution"
    assert warning_level(law, "negative", "medium", True, True) == "caution"
    assert warning_level(law, "negative", "low", True, True) == "watch"
    assert warning_level(law, "positive", "high", True, True) == "none"
    assert warning_level(Event(80, 1, True, 3), "negative", "high", True, True) == "watch"
    assert warning_level(Event(80, 12, False, 3), "negative", "high", True, True) == "caution"


def test_index_effect():
    assert direct_index_effect(0.25, -0.10) == pytest.approx(-0.025)
    with pytest.raises(ValueError):
        direct_index_effect(25, -0.10)


def test_resolution_and_base_rate():
    band = neutral_band(0.02, 25)
    assert band == pytest.approx(0.05)
    assert resolve("negative", -0.06, band) == "right"
    assert resolve("negative", 0.06, band) == "wrong"
    assert resolve("negative", -0.01, band) == "unclear"
    assert base_rate("negative", [-0.06, 0.06, 0.0, -0.10], band) == 0.5
    assert not is_due(date(2026, 12, 23), 91, date(2027, 3, 23))
    assert is_due(date(2026, 12, 23), 91, date(2027, 3, 24))
