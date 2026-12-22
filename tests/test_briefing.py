from conftest import fact

from rw.write.briefing import SHAPES, Cause, Explained, table_for
from rw.write.common import NOT_FOUND


def test_every_section_is_required():
    names = [name for shape in SHAPES for name in shape.model_fields if name.startswith("section_")]
    assert names == [f"section_{n}" for n in range(1, 13)]
    assert all(field.is_required() for shape in SHAPES for field in shape.model_fields.values())


def test_a_cause_without_news_is_not_shown():
    rows = {1: fact(1, "0.66", "move"), 2: fact(2, "-0.69", "move"), 3: fact(3, "ข่าว", "", "reported", "text")}
    rows[1].key, rows[2].key = "mv.^GSPC", "mv.^N225"
    causes = [Cause(move_ref=1, text="เดาเอง", fact_ids=[1]), Cause(move_ref=2, text="หุ้นชิปถูกขาย", fact_ids=[3])]
    table = {row[0]: row for row in table_for(1, Explained(blocks=[], causes=causes), rows)["rows"]}
    assert table["S&P 500"][2] == NOT_FOUND
    assert table["Nikkei 225"][1:] == ["{{fact:2}}", {"text": "หุ้นชิปถูกขาย", "fact_ids": [3]}]
