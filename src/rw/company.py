import re

from rw import checks
from rw.config import load

KEY = re.compile(r"\{\{([a-zA-Z][\w.]*)(\|about)?\}\}")


def fill_keys(text, by_key):
    return KEY.sub(lambda m: f"{{{{fact:{by_key[m[1]].ref}{m[2] or ''}}}}}", text)


def adviser(facts):
    page = load("company")["adviser"]
    usable = {f.key: f for f in facts.values() if f.key and f.kind != "briefing" and (f.status == "confirmed" or f.kind == "hypothetical")}

    def blocks(items):
        return [{"kind": i.get("kind", "fact"), "text": fill_keys(i["text"], usable), "fact_ids": []} for i in items]

    try:
        short = blocks(page["short"])
        questions = [{"ask": q["ask"], "answer": blocks(q["answer"])} for q in page["questions"]]
    except KeyError as missing:
        raise LookupError(f"หน้าผู้แนะนำใช้ข้อมูลที่ยังไม่ยืนยัน: {missing.args[0]}") from missing
    return page | {"short": short, "questions": questions}


def problems(page, facts, secret=()):
    plain = [page["title"], page["intro"], page["care"], *page["ask_client"], *page["factsheet"], *(q["ask"] for q in page["questions"])]
    found = [p for text in plain for p in checks.check_text("หน้าผู้แนะนำ", text, facts)]
    found += checks.check_blocks("สรุป", page["short"], facts)
    for q in page["questions"]:
        found += checks.check_blocks(q["ask"], q["answer"], facts)
    prose = " ".join(plain + [b["text"] for b in [*page["short"], *(b for q in page["questions"] for b in q["answer"])]])
    return found + checks.leaks(prose, secret)
