from pydantic import BaseModel, Field, create_model
from sqlalchemy import delete

from rw import checks
from rw.config import load
from rw.db import Briefing, session
from rw.facts import by_ref, edition_facts, thai_date
from rw.write.common import NOT_FOUND, Block, fact_list, improve

HEADINGS = [
    "อะไรขับเคลื่อนตลาด",
    "สำรวจตลาดรายภูมิภาค",
    "ตลาดไทย",
    "เศรษฐกิจ ธนาคารกลาง และดอกเบี้ย",
    "กลุ่มอุตสาหกรรมและธีม",
    "หุ้นรายตัวที่เคลื่อนไหวเด่น",
    "สินค้าโภคภัณฑ์ ค่าเงิน และคริปโต",
    "ตราสารหนี้ เครดิต และตลาดนอกระบบ",
    "กระแสเงินทุนและมุมมองสถาบัน",
    "ปฏิทิน",
    "ธีมที่ควรชั่งน้ำหนัก",
    "เรื่องชวนคิด",
]

GUIDES = [
    "4 ถึง 7 ย่อหน้า เรียงตามความสำคัญ แต่ละย่อหน้าเริ่มด้วยใจความหลัก ตามด้วยสาเหตุจากข่าว และความหมายต่อผู้ลงทุน",
    "หนึ่งถึงสองย่อหน้าสรุปภาพรวมภูมิภาค ระบบจะสร้างตารางตัวเลขเอง ให้ส่ง causes เป็นสาเหตุสั้น ๆ ของดัชนีที่มีข่าวรองรับ",
    "SET Index มูลค่าซื้อขาย เงินทุนต่างชาติ ค่าเงินบาท ดอกเบี้ยไทย และหุ้นไทยรายตัวที่มีข้อมูล ปิดท้ายด้วยสิ่งที่ต้องติดตามในวันถัดไป",
    "ดอกเบี้ยเฟด เส้นผลตอบแทน ผลตอบแทนที่แท้จริง เงินเฟ้อ และธนาคารกลางอื่นที่มีข้อมูล พร้อมบอกว่าภาพรวมสื่อถึงอะไร",
    "ย่อหน้าสรุปกลุ่มที่นำและตามพร้อมตัวเลข ระบบจะสร้างตารางธีมเอง ให้ส่ง causes เฉพาะธีมที่มีข่าวรองรับ",
    "หุ้นไม่เกิน 6 ตัวที่ขยับมาก บอกความเคลื่อนไหวและสาเหตุที่มีข่าวยืนยัน ถ้าไม่มีข่าวให้บอกว่าไม่พบสาเหตุ",
    "น้ำมัน ทองคำ เงิน ทองแดง ดัชนีดอลลาร์ เยน และ Bitcoin พร้อมปัจจัยที่มีข้อมูลรองรับ",
    "ส่วนต่างผลตอบแทนหุ้นกู้และความหมาย ส่วนสินเชื่อนอกระบบถ้าไม่มีข้อมูลให้ใช้ย่อหน้า gap",
    "กระแสเงินทุนและมุมมองสถาบันที่มีในข่าว บอกเหตุผลได้แต่ห้ามใส่ราคาเป้าหมาย ถ้าไม่มีข้อมูลให้ใช้ย่อหน้า gap",
    "ระบบจะสร้างตารางเวลาเอง ให้เขียนหนึ่งย่อหน้าบอกว่าเหตุการณ์ใดสำคัญที่สุดเพราะอะไร",
    "ไม่เกิน 3 ย่อหน้า ย่อหน้าละหนึ่งธีม บอกว่าทำไมเป็นประเด็นตอนนี้ และอะไรจะทำให้ภาพนี้เปลี่ยน ให้ข้อมูลสองด้าน ห้ามบอกว่าควรทำอะไร",
    "2 ถึง 3 ย่อหน้า มุมคิดที่คนมักมองข้ามสำหรับผู้ลงทุนไทย ใช้ตัวเลขต้นทุนป้องกันค่าเงินหรือค่าเงินบาทถ้ามี และจบด้วยคำถามให้ผู้อ่านคิดต่อ",
]

PARTS = [(0, 3), (3, 8), (8, 12)]


REGIONS = ["us", "europe", "japan", "korea", "taiwan", "hongkong", "india", "indonesia", "malaysia", "singapore", "brazil", "mexico"]


class Cause(BaseModel):
    move_ref: int = Field(description="เลขอ้างอิงของความเคลื่อนไหวที่อธิบาย")
    text: str
    fact_ids: list[int] = Field(description="เลขข่าวที่ระบุสาเหตุนี้")


class Section(BaseModel):
    blocks: list[Block]


class Explained(Section):
    causes: list[Cause]


CAUSED = {1, 4}
SHAPES = [
    create_model(
        f"Part{number}",
        **({"bottom_line": (list[Block], ...), "market_status": (list[Block], ...)} if start == 0 else {}),
        **{f"section_{i + 1}": (Explained if i in CAUSED else Section, Field(description=HEADINGS[i])) for i in range(start, stop)},
    )
    for number, (start, stop) in enumerate(PARTS, 1)
]


def table_for(index, section, facts):
    by_key, labels = {f.key: f for f in facts.values()}, load("instruments")["groups"]
    causes = {}
    for cause in getattr(section, "causes", []):
        if any(facts[ref].kind == "reported" for ref in cause.fact_ids if ref in facts):
            causes[cause.move_ref] = {"text": cause.text, "fact_ids": cause.fact_ids}

    def cell(key):
        return f"{{{{fact:{by_key[key].ref}}}}}" if key in by_key else NOT_FOUND

    def reason(key):
        return causes.get(by_key[key].ref, NOT_FOUND) if key in by_key else NOT_FOUND

    if index == 1:
        items = [item for group in REGIONS for item in labels[group]["items"].items()]
        return {"headers": ["ดัชนี", "วันล่าสุด", "ปัจจัยจากข่าว"], "rows": [[name, cell(f"mv.{t}"), reason(f"mv.{t}")] for t, name in items]}
    if index == 4:
        return {
            "headers": ["ธีม", "วันล่าสุด", "ตั้งแต่ประชุมเฟด", "ปัจจัยจากข่าว"],
            "rows": [[name, cell(f"mv.{t}"), cell(f"fed.{t}"), reason(f"mv.{t}")] for t, name in labels["theme"]["items"].items()],
        }
    if index == 9:
        rows = [[cell(f.key), f.label.removeprefix("กำหนดการ: ")] for f in facts.values() if f.key.startswith("cal.")]
        return {"headers": ["วันเวลา", "เหตุการณ์"], "rows": rows} if rows else None
    return None


def problems_in(output, start, stop, facts):
    problems = []
    if start == 0:
        for name, blocks in (("สรุป", output.bottom_line), ("สถานะตลาด", output.market_status)):
            problems += [] if blocks else [f"{name}: ยังว่างอยู่"]
            problems += checks.check_blocks(name, [b.model_dump() for b in blocks], facts)
    for index in range(start, stop):
        section, heading = getattr(output, f"section_{index + 1}"), HEADINGS[index]
        if not section.blocks:
            problems.append(f"{heading}: ยังว่างอยู่")
        problems += checks.check_blocks(heading, [b.model_dump() for b in section.blocks], facts)
        for cause in getattr(section, "causes", []):
            problems += checks.check_text(f"{heading} ปัจจัย", cause.text, facts, cause.fact_ids)
    return problems


def write(edition, provider=None):
    with session() as db:
        saved, rows = edition_facts(db, edition)
        facts, listing = by_ref(rows), fact_list(rows)
        gaps = "\n".join(saved.gaps) or "ไม่มี"
        parts, sections, failed, models, told = [], [], [], [], ""
        for number, (start, stop) in enumerate(PARTS, 1):
            shape = SHAPES[number - 1]
            guide = "\n".join(f"section_{i + 1} {HEADINGS[i]}: {GUIDES[i]}" for i in range(start, stop))
            opening = (
                "bottom_line คือสรุปใจความสำคัญที่สุดของวัน 2 ถึง 3 ประโยค\n"
                "market_status คือบอกว่าข้อมูลเป็นราคาปิดของวันใด และเหตุการณ์สำคัญที่กำลังจะมาถึง\n" if start == 0 else ""
            )
            prompt = (
                f"เขียนบทสรุปตลาดเช้าสำหรับผู้ลงทุนสถาบันไทย ฉบับวันที่ {thai_date(saved.edition_date)} "
                f"เขียนส่วนที่ {number} จาก {len(PARTS)} ให้ครบทุกหัวข้อต่อไปนี้\n{opening}{guide}\n\n"
                f"ข้อเท็จจริง\n{listing}\n\nข้อมูลที่ขาดในวันนี้\n{gaps}\n\nเนื้อหาที่เขียนไปแล้ว ห้ามเล่าซ้ำ\n{told or 'ยังไม่มี'}"
            )
            output, model, problems = improve(
                edition, f"briefing-{number}", prompt, shape, lambda o: problems_in(o, start, stop, facts), provider, tries=2
            )
            parts.append(output)
            written = [getattr(output, f"section_{i + 1}") for i in range(start, stop)]
            sections += [
                {"heading": HEADINGS[start + i], "blocks": [b.model_dump() for b in s.blocks], "table": table_for(start + i, s, facts)}
                for i, s in enumerate(written)
            ]
            prose = " ".join(b.text for s in written for b in s.blocks)
            failed += problems + checks.spelling_notes(prose)
            models.append(model)
            told += prose[:2500] + "\n"
        db.execute(delete(Briefing).where(Briefing.snapshot_id == saved.id))
        db.add(Briefing(
            snapshot_id=saved.id, edition_date=saved.edition_date, sections=sections, failed_checks=failed,
            bottom_line=[b.model_dump() for b in parts[0].bottom_line],
            market_status=[b.model_dump() for b in parts[0].market_status], model=", ".join(sorted(set(models))),
        ))
        db.commit()
    return failed
