from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select

from rw import checks, snapshot
from rw.brief import secret_words
from rw.config import load, settings
from rw.db import Story, Text, session
from rw.facts import by_ref, edition_facts, thai_period
from rw.write.common import KINDS, Block, fact_list, improve

SECTIONS = {
    "what_happened": "เกิดอะไรขึ้น",
    "key_numbers": "ตัวเลขสำคัญ",
    "earnings": "ผลประกอบการ",
    "comparison": "เปรียบเทียบ",
    "outlook": "แนวโน้ม",
    "risks": "ความเสี่ยงและสัญญาณที่ต้องจับตา",
}

VOICES = {
    "retail": """ผู้อ่านเป็นผู้ลงทุนรายย่อยที่ลงทุนผ่านกองทุน ใช้ภาษาง่าย น้ำเสียงเป็นกันเองแต่สุภาพ อธิบายศัพท์เทคนิคทุกคำเมื่อใช้ครั้งแรกด้วยคำสั้น ๆ
เปิดด้วยคำถามหรือสิ่งที่ผู้อ่านคาดไม่ถึง แล้วตอบทีละขั้น ใช้ตัวเลข |about เป็นหลัก และใช้ตัวอย่างสมมติเรื่องเงินบาทถ้าช่วยให้เข้าใจง่าย
เขียนรวมทั้งเรื่องไม่เกิน 7 ประโยคสั้น: what_happened 2 ประโยค, key_numbers 1, comparison 1, outlook 2, risks 1 และใช้ตัวอย่างค่าเงินเพียงกรณีเดียว
table_refs เป็นรายการว่าง""",
    "institutional": """ผู้อ่านเป็นลูกค้าสถาบันที่รู้จักตลาดดี เขียนกระชับ แน่นด้วยข้อมูล ไม่ต้องอธิบายศัพท์พื้นฐาน เชื่อมโยงผลข้ามสินทรัพย์ ดอกเบี้ย ค่าเงิน และหุ้น
บอกวิธีคำนวณของตัวเลขประมาณการ ใช้ค่าละเอียด ไม่ใช้ |about ใส่ table_refs เป็นเลขอ้างอิงของตัวเลขสำคัญ 4 ถึง 8 รายการ ระบบจะสร้างตารางเอง เขียนรวมราว 16 ถึง 20 ประโยค""",
}


class Draft(BaseModel):
    headline: str
    excerpt: str = Field(description="ไม่เกินสองประโยค")
    what_happened: list[Block]
    key_numbers: list[Block]
    earnings: list[Block] = Field(description="รายการว่างถ้าไม่เกี่ยวกับผลประกอบการหรือกองทุน")
    comparison: list[Block]
    outlook: list[Block] = Field(description="อย่างน้อยสองสถานการณ์ ขึ้นต้นด้วยเงื่อนไข ถ้า")
    risks: list[Block]
    table_refs: list[int]


def as_body(draft, facts):
    data = draft.model_dump()
    rows = [facts[ref] for ref in dict.fromkeys(draft.table_refs) if ref in facts and facts[ref].value_type == "number"]
    table = {
        "headers": ["รายการ", "ค่า", "ข้อมูล ณ", "ชนิด"],
        "rows": [[f.label, f"{{{{fact:{f.ref}}}}}", thai_period(f.period), KINDS[f.kind]] for f in rows],
    }
    return {"sections": {key: data[key] for key in SECTIONS if data[key]}, "table": table if rows else None}


def problems_in(draft, audience, facts, needed=()):
    body = as_body(draft, facts)
    problems = checks.check_text("พาดหัว", draft.headline, facts) + checks.check_text("เกริ่นนำ", draft.excerpt, facts)
    if checks.sentences(draft.excerpt) > 2:
        problems.append("เกริ่นนำ: ยาวเกินสองประโยค")
    for key, heading in SECTIONS.items():
        if key != "earnings" and key not in body["sections"]:
            problems.append(f"{heading}: ยังว่างอยู่")
        problems += checks.check_blocks(heading, body["sections"].get(key, []), facts)
    if not any(b["kind"] == "scenario" for b in body["sections"].get("outlook", [])):
        problems.append("แนวโน้ม: ต้องเขียนเป็นสถานการณ์พร้อมเงื่อนไข")
    if audience == "institutional" and len((body["table"] or {"rows": []})["rows"]) < 4:
        problems.append("ตาราง: ฉบับสถาบันต้องมีตัวเลขใน table_refs อย่างน้อย 4 รายการ")
    used = set(checks.refs_in(" ".join(b["text"] for blocks in body["sections"].values() for b in blocks)))
    skipped = [f"{{{{fact:{f.ref}}}}} {f.label}" for f in facts.values() if f.key in needed and f.ref not in used]
    if skipped:
        problems.append(f"ยังไม่ได้ตอบคำถามหลัก ต้องใช้และอธิบาย: {'; '.join(skipped)}")
    if not any("ไม่มีอยู่" in p for p in problems):
        problems += checks.check_length(audience, checks.body_words(body, facts))
    return problems


def lead_story(db, saved):
    lead = load("lead")
    values = {name: lead[name] for name in ("kind", "question", "chart")} | {"tickers": lead["tickers"] + lead["touches"]}
    db.execute(insert(Story).prefix_with("OR IGNORE").values(snapshot_id=saved.id, rank=1, **values))
    db.commit()
    story = db.scalar(select(Story).where(Story.snapshot_id == saved.id, Story.rank == 1))
    return story, tuple(lead["fact_keys"])


def checked(facts):
    return [f for f in facts if f.status == "confirmed" or f.kind == "hypothetical"]


def write(edition, audience, provider=None):
    with session() as db:
        saved, rows = edition_facts(db, edition)
        story, keys = lead_story(db, saved)
        useful = checked(f for f in rows if f.key.startswith(keys))
        lead = load("lead")
        needed = lead["must_use"][audience]
        facts, (low, high) = by_ref(useful), settings()["lengths"][audience]
        prompt = (
            f"เขียนบทวิเคราะห์หนึ่งเรื่อง ตอบคำถามว่า: {story.question}\nเรื่องนี้เกี่ยวกับ: {', '.join(lead['touches'])} ให้บอกผู้อ่านตั้งแต่ต้นว่าเกี่ยวกับใครและอย่างไร\n{VOICES[audience]}\n"
            f"ความยาวรวมของ what_happened ถึง risks หลังเติมตัวเลขแล้วต้องอยู่ระหว่าง {low} ถึง {high} คำไทย เล็งที่ {(low + high) // 2} คำ "
            f"ไม่นับ table\n\nความรู้พื้นฐานที่ตรวจแล้ว เรียบเรียงใหม่ได้\n{lead['background']}\nต้องใช้ {', '.join(f'{{{{fact:{f.ref}}}}}' for f in useful if f.key in needed)} เพื่อตอบคำถามหลักทีละขั้น\n\nข้อเท็จจริง\n{fact_list(useful)}"
        )
        draft, model, problems = improve(
            edition, f"story-1-{audience}", prompt, Draft, lambda d: problems_in(d, audience, facts, needed), provider, tries=3
        )
        db.execute(delete(Text).where(Text.story_id == story.id, Text.audience == audience))
        body = as_body(draft, facts)
        prose = " ".join([draft.headline, draft.excerpt, *(b.text for key in SECTIONS for b in getattr(draft, key))])
        brief = snapshot.read(edition, "briefing.json")
        problems += checks.leaks(prose, secret_words(brief) if brief else []) + checks.check_view([]) + checks.spelling_notes(prose)
        safe = not any("ไม่มีอยู่" in p for p in problems)
        db.add(Text(
            story_id=story.id, audience=audience, headline=draft.headline, excerpt=draft.excerpt, body=body,
            view=[], model=model, failed_checks=problems,
            word_count=checks.body_words(body, facts) if safe else 0,
        ))
        db.commit()
    return problems
