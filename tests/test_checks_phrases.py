import pytest

from rw.checks import advice, check_length, check_text, check_view


@pytest.mark.parametrize("text", [
    "ช่วงนี้ควรซื้อหุ้นกลุ่มนี้", "ควร ขาย ทันที", "ควร\u200bซื้อ", "เราแนะนำซื้อ", "ราคาเป้าหมายอยู่สูงกว่านี้", "กองทุนนี้การันตีผลตอบแทน",
    "ทยอยสะสมได้", "มี Price Target ใหม่", "“ควรซื้อ” คือข้อสรุป",
])
def test_advice_is_blocked(text, facts):
    assert check_text("t", text, facts)


def test_cited_direct_quotation_is_allowed(facts):
    text = "บทความเขียนว่า “แนะนำซื้อ หุ้นตัวนี้”"
    assert advice(text, [facts[3]]) == []
    assert advice(text, [facts[1]])


def test_empty_view_is_blocked():
    assert check_view([]) and check_view([{"text": "  "}])
    assert not check_view([{"text": "ทีมติดตามค่าเงิน"}])


def test_length_range():
    assert check_length("retail", 119) and check_length("retail", 181) and check_length("institutional", 299)
    assert not check_length("retail", 150)
