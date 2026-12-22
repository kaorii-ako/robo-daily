import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from rw import llm
from rw.config import settings
from rw.llm import generate
from rw.facts import display, thai_period

RULES = """คุณเป็นนักเขียนบทวิเคราะห์ตลาดการเงินภาษาไทยของ Robowealth บริษัทเทคโนโลยีการลงทุนที่เน้นกองทุนรวม
กฎที่ห้ามฝ่าฝืน
1. ห้ามเขียนตัวเลขเองทุกรูปแบบ ทั้งเลขอารบิก เลขไทย และคำบอกจำนวน เช่น สอง สามวัน ครึ่งหนึ่ง หมื่นล้าน ให้ใส่ {{fact:เลขอ้างอิง}} แทน ระบบจะเติมค่าพร้อมหน่วยและเครื่องหมายให้เอง จึงห้ามเขียนหน่วย เช่น % บาท ดอลลาร์ ต่อท้าย
2. {{fact:เลขอ้างอิง|about}} จะแสดงเป็น "ประมาณ ..." ที่ปัดแล้ว ใช้เมื่อต้องการให้อ่านง่าย และห้ามเขียนคำว่าประมาณซ้ำ
3. ชื่อเฉพาะที่มีเลข เช่น S&P 500, Nasdaq-100, SET50, Nikkei 225 เขียนได้ และเขียนอายุพันธบัตรได้ว่า อายุ 2 ปี, อายุ 10 ปี, อายุ 30 ปี ไตรมาสและวันที่ให้เลี่ยงหรือใช้ข้อเท็จจริงชนิดวันที่
4. ใช้เฉพาะข้อเท็จจริงในรายการ ห้ามเติมเหตุการณ์ สาเหตุ หรือชื่อบุคคลที่ไม่มีในรายการ ถ้าไม่มีข่าวยืนยันสาเหตุ ให้บอกตรง ๆ ว่าไม่พบสาเหตุ ห้ามเดา เช่น แรงขายทำกำไร
5. ย่อหน้าชนิด fact ต้องใส่ fact_ids ของทุกข้อเท็จจริงที่ใช้ รวมถึงข่าว ข้อเท็จจริงชนิดข่าวห้ามแทรกด้วย {{fact}} ให้เรียบเรียงใหม่เป็นภาษาไทยแล้วใส่เลขใน fact_ids
6. ห้ามชี้นำการลงทุน ห้ามบอกให้ซื้อ ขาย ถือ ทยอยลงทุน เพิ่มหรือลดน้ำหนัก ห้ามราคาเป้าหมาย ห้ามรับประกันผลตอบแทน ให้ข้อมูลเพื่อให้ผู้อ่านตัดสินใจเอง
7. ห้ามเขียนหรือเดามุมมองของ Robowealth เพราะทีมจัดการลงทุนเป็นผู้เขียนเอง ชนิดย่อหน้า: fact คือข้อเท็จจริง, explainer คือความรู้ทั่วไปที่ไม่มีตัวเลข, scenario คือสถานการณ์พร้อมเงื่อนไข "ถ้า...", gap คือบอกว่าไม่พบข้อมูล
8. ข้อเท็จจริงที่ขึ้นว่า ขัดแย้ง ต้องบอกผู้อ่านว่าแหล่งข้อมูลไม่ตรงกัน และแสดงทั้งคู่
9. ตัวเลขชนิด "ประมาณการ" หรือ "ตัวอย่างสมมติ" ต้องบอกผู้อ่านให้ชัด
10. ค่าความเคลื่อนไหวมีเครื่องหมาย + หรือ − อยู่แล้ว ให้เขียนว่า ปรับขึ้น หรือ ปรับลง ตามเครื่องหมาย ห้ามเขียน ติดลบ นำหน้า
11. ชื่อดัชนี ชื่อสินทรัพย์ และอายุพันธบัตรให้เขียนเป็นคำ ใส่ {{fact}} เฉพาะตำแหน่งที่ต้องการแสดงค่า เช่น S&P 500 ปรับขึ้น {{fact:เลข}}
12. ค่าเงินเป็นบาทต่อดอลลาร์ ค่าลดลงแปลว่าบาทแข็งค่า ค่าเพิ่มขึ้นแปลว่าบาทอ่อนค่า
เขียนไทยที่เป็นธรรมชาติ สะกดให้ถูกต้อง ประโยคสั้น ไม่แปลตรงตัวจากอังกฤษ ไม่ใช้คำโอ้อวด"""


class Block(BaseModel):
    kind: Literal["fact", "explainer", "scenario", "gap"]
    text: str
    fact_ids: list[int] = Field(description="เลขอ้างอิงของข้อเท็จจริงทุกข้อที่รองรับย่อหน้านี้")

    @field_validator("text")
    @classmethod
    def _one_about(cls, text):
        text = re.sub(r"(?<=[\u0e00-\u0e7f])(?=\{\{fact:)", " ", text)
        return re.sub(r"(?:ประมาณ|ราว)\s*(?=\{\{fact:\d+\|about\}\})", "", text)


NOT_FOUND = settings()["labels"]["not_found"]
KINDS = {"observed": "ข้อมูล", "reported": "ข่าว", "calculated": "คำนวณ", "hypothetical": "ตัวอย่างสมมติ", "briefing": "รายงาน"}


def fact_list(facts):
    numbers, news = [], []
    for fact in facts:
        parts = [KINDS[fact.kind], fact.label, display(fact), thai_period(fact.period), fact.source_name]
        if fact.status == "conflict":
            parts.append("ขัดแย้ง")
        line = " | ".join(parts)
        if fact.value_type == "text":
            news.append(f"{fact.ref} | {line}")
        else:
            numbers.append(f"{{{{fact:{fact.ref}}}}} | {line}")
    return (
        "ตัวเลขและวันที่ แทรกในข้อความได้\n" + "\n".join(numbers)
        + "\n\nข่าว ห้ามแทรก ให้เรียบเรียงใหม่แล้วใส่เลขใน fact_ids เท่านั้น\n" + "\n".join(news)
    )


def redo(prompt, output, problems):
    listed = "\n".join(f"- {p}" for p in problems[:40])
    return f"{prompt}\n\nร่างก่อนหน้า:\n{output.model_dump_json()}\n\nร่างนี้ไม่ผ่านการตรวจ แก้เฉพาะจุดต่อไปนี้ แล้วส่งฉบับเต็มกลับมา:\n{listed}"


def improve(edition, task, prompt, shape, check, provider, tries):
    output, model = generate(edition, task, prompt, RULES, shape, provider)
    problems = check(output)
    for _ in range(0 if provider == "fixture" else tries):
        if not problems:
            break
        try:
            better, better_model = generate(edition, task, redo(prompt, output, problems), RULES, shape, provider)
        except llm.WriterFailed as error:
            problems.append(f"แก้ร่างต่อไม่ได้เพราะบริการ AI ไม่ตอบ ({error})")
            break
        remaining = check(better)
        if len(remaining) <= len(problems):
            output, model, problems = better, better_model, remaining
    if provider != "fixture":
        llm.keep(edition, task, output, model)
    return output, model, problems
