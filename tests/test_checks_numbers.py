import pytest

from rw.checks import check_blocks, check_text


@pytest.mark.parametrize("text", [
    "ดัชนีขึ้น 5%", "ดัชนีขึ้น ๕ จุด", "บวกติดต่อกันสี่วัน", "เพิ่มขึ้นสามเท่า", "มูลค่าหมื่นล้านบาท", "ลดลงครึ่งหนึ่ง",
    "เพิ่มเป็น $4.2", "ยี่สิบห้าจุด", "up two million", "ปี 2569", "S&P 500 ขึ้น 12 จุด",
])
def test_figures_outside_facts_are_blocked(text, facts):
    assert check_text("t", text, facts)


@pytest.mark.parametrize("text", [
    "ผลตอบแทนอยู่ที่ {{fact:1}}", "ผลตอบแทน{{fact:1|about}}ต่อปี", "S&P 500 และ Nasdaq-100 ปรับขึ้น", "หุ้นใน SET50 เป็นหนึ่งในกลุ่มที่นำตลาด",
    "สามารถติดตามพันธบัตรได้", "ทั้งสองประเทศ", "ส่วนต่างระหว่างสองประเทศที่เปลี่ยนไป",
])
def test_facts_and_names_are_allowed(text, facts):
    assert check_text("t", text, facts) == []


def test_unknown_fact_is_blocked(facts):
    assert check_text("t", "อยู่ที่ {{fact:99}}", facts)


def test_malformed_placeholder_is_blocked(facts):
    assert check_text("t", "อยู่ที่ {{fact:abc}}", facts)


def test_uncited_fact_block_is_blocked(facts):
    assert check_blocks("t", [{"kind": "fact", "text": "ตลาดปรับขึ้น", "fact_ids": []}], facts)
    assert not check_blocks("t", [{"kind": "fact", "text": "ตลาดปรับขึ้น", "fact_ids": [1]}], facts)


@pytest.mark.parametrize("text", ["ดัชนีเพิ่มขึ้น {{fact:2}}", "ให้ผลตอบแทนติดลบ {{fact:2}}"])
def test_direction_must_match_the_sign(text, facts):
    assert check_text("t", text, facts)
    assert not check_text("t", "ดัชนีปรับลง {{fact:2}}", facts)


def test_value_where_a_name_belongs_is_blocked(facts):
    assert check_text("t", "พันธบัตรอายุ {{fact:1}} ปรับขึ้น", facts)
    assert check_text("t", "ดัชนี {{fact:2}} ปรับลง", facts)
