import re
import unicodedata
from functools import cache

from pythainlp.corpus import thai_words
from pythainlp.tokenize import word_tokenize

from rw.config import load, settings
from rw.facts import PLACEHOLDER, display, fill, refs_in

NUMBER_WORDS = set("ศูนย์ หนึ่ง สอง สาม สี่ ห้า หก เจ็ด แปด เก้า สิบ ยี่สิบ เอ็ด ร้อย พัน หมื่น แสน ล้าน ครึ่ง ครึ่งหนึ่ง".split())
ENGLISH_NUMBERS = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million|billion|trillion|half|double|triple)\b", re.I)
UP_WORDS = ("เพิ่มขึ้น", "ปรับขึ้น", "บวก", "พุ่ง", "ปรับตัวขึ้น", "แข็งแกร่งขึ้น", "สูงขึ้น", "ขยับขึ้น")
DOWN_WORDS = ("ลดลง", "ปรับลง", "ปรับตัวลง", "ร่วง", "ติดลบ", "ปิดลบ", "ต่ำลง", "อ่อนตัวลง", "ลงแรง")
NOTE = "หมายเหตุ:"
QUOTES = re.compile(r"“([^”]*)”|\"([^\"]*)\"")


def squeeze(text):
    return re.sub(r"[\s\u200b-\u200f\ufeff.\-_]+", "", unicodedata.normalize("NFKC", text)).lower()


@cache
def blocked_phrases():
    return [(phrase, squeeze(phrase)) for phrase in load("blocked_phrases")["blocked"]]


@cache
def allowed_pattern():
    book = load("blocked_phrases")
    names = [n for n in load("instruments")["groups"].values() for n in n["items"].values() if re.search(r"\d", n)]
    words = sorted({*book["allowed_names"], *book["allowed_number_words"], *names}, key=len, reverse=True)
    return re.compile("|".join((r"(?<![a-z0-9.])" if w[0].isascii() else "") + re.escape(w) + r"(?![\w.]*\d)" for w in words), re.I)


def stray_numbers(text):
    bare = allowed_pattern().sub(" ", PLACEHOLDER.sub(" ", text))
    found = re.findall(r"\d[\d.,]*", bare)
    found += ENGLISH_NUMBERS.findall(bare)
    found += [token for token in word_tokenize(re.sub(r"\s+", " ", bare), engine="newmm") if token in NUMBER_WORDS or is_compound(token)]
    return found


def is_compound(token):
    rest = token
    while rest:
        word = next((w for w in sorted(NUMBER_WORDS, key=len, reverse=True) if rest.startswith(w)), None)
        if word is None:
            return False
        rest = rest[len(word):]
    return bool(token)


def advice(text, cited=()):
    def keep(match):
        quote = squeeze(match[1] or match[2] or "")
        known = any(f.kind == "reported" and quote and quote in squeeze(f.value) for f in cited)
        return " " if known else match[0]

    plain = squeeze(QUOTES.sub(keep, text))
    return [phrase for phrase, bare in blocked_phrases() if bare in plain]


def misplaced(text, facts):
    found = []
    for match in re.finditer(r"(อายุ|ดัชนี|วันที่|ปี|รอบ)\s*" + PLACEHOLDER.pattern, text):
        fact = facts.get(int(match[2]))
        fits = {"วันที่": ("date",), "ปี": ("date",), "รอบ": ("days",)}.get(match[1], ())
        if fact and fact.value_type not in fits and fact.unit not in fits:
            found.append(f"ใส่ค่า {display(fact)} หลังคำว่า {match[1]} ผิดความหมาย ให้เขียนชื่อรายการเป็นคำ")
    return found


def wrong_direction(text, facts):
    found = []
    for match in PLACEHOLDER.finditer(text):
        fact = facts.get(int(match[1]))
        if fact is None or fact.unit != "move" or fact.number() == 0:
            continue
        near = re.split(r"\}\}|\s(?:แต่|ขณะที่|ส่วน|และ)", text[: match.start()])[-1][-30:]
        up, down = [max((near.rfind(w) for w in words), default=-1) for words in (UP_WORDS, DOWN_WORDS)]
        said = 0 if up == down else 1 if up > down else -1
        if said and (said > 0) != (fact.number() > 0):
            found.append(f"ทิศทางในประโยคไม่ตรงกับค่า {display(fact)}")
        if near.rstrip().endswith("ติดลบ"):
            found.append(f"เขียนติดลบซ้ำกับเครื่องหมายลบของ {display(fact)}")
    return found


INDEX_NAMES = re.compile(r"Nasdaq-100|Nasdaq Composite|QQQ|S&P 500 แบบถ่วงน้ำหนักเท่ากัน|S&P 500|SET50|SET(?: Index)?(?![A-Za-z])|Dow Jones|Russell 2000|PHLX Semiconductor")
LOOSE_NAMES = re.compile(r"nasdaq(?!-100(?!\d)| composite)|แนสแด[็]?[กค]|เอสแอนด์พี|s&p(?! 500(?!\d)| global ratings)", re.I)


def index_name(text):
    names = [match[0].removesuffix(" Index") for match in INDEX_NAMES.finditer(text)]
    return names[-1] if names else None


def wrong_names(text, facts):
    found, said, last = [f"เขียนชื่อดัชนีไม่ครบ “{m[0]}”" for m in LOOSE_NAMES.finditer(text)], None, 0
    for match in PLACEHOLDER.finditer(text):
        said, last = index_name(text[last:match.start()]) or said, match.end()
        fact = facts.get(int(match[1]))
        real = index_name(fact.label) if fact and fact.value_type == "number" else None
        if real and said != real:
            found.append(f"ตัวเลข {display(fact)} เป็นของ {real} แต่ข้อความเขียนว่า {said or 'ไม่ได้บอกชื่อดัชนี'}")
    return found


@cache
def dictionary():
    return thai_words()


def suspect_words(text):
    bare = PLACEHOLDER.sub(" ", text)
    tokens = word_tokenize(bare, engine="newmm", keep_whitespace=False)
    known = {squeeze(w) for w in load("blocked_phrases")["known_words"]}
    return sorted({t for t in tokens if re.fullmatch(r"[\u0e01-\u0e4e]{2,}", t) and t not in dictionary() and squeeze(t) not in known})


def check_text(where, text, facts, fact_ids=()):
    problems, used = [], refs_in(text)
    unknown = [n for n in [*used, *fact_ids] if n not in facts]
    if unknown:
        problems.append(f"{where}: อ้างข้อเท็จจริงที่ไม่มีอยู่ {unknown}")
    if re.search(r"\{\{|\}\}", PLACEHOLDER.sub("", text)):
        problems.append(f"{where}: รูปแบบการอ้างข้อเท็จจริงผิด")
    for number in stray_numbers(text):
        problems.append(f"{where}: มีตัวเลขที่ไม่ได้มาจากฐานข้อมูล “{number}”")
    problems += [f"{where}: {issue}" for issue in wrong_direction(text, facts) + misplaced(text, facts)]
    texts = [n for n in used if n in facts and facts[n].value_type == "text"]
    if texts:
        problems.append(f"{where}: ห้ามแทรกข้อความข่าวทั้งประโยค {texts} ให้เขียนใหม่แล้วใส่เลขใน fact_ids")
    cited = [facts[n] for n in [*used, *fact_ids] if n in facts]
    for phrase in advice(text, cited):
        problems.append(f"{where}: มีถ้อยคำชี้นำการลงทุน “{phrase}”")
    return problems


def check_blocks(where, blocks, facts):
    problems = []
    for number, block in enumerate(blocks, 1):
        spot = f"{where} ย่อหน้า {number}"
        problems += check_text(spot, block["text"], facts, block["fact_ids"])
        if block["kind"] == "fact" and not block["fact_ids"] and not refs_in(block["text"]):
            problems.append(f"{spot}: ข้อเท็จจริงไม่มีแหล่งอ้างอิง")
    return problems


def count_words(text):
    return sum(1 for token in word_tokenize(text, engine="newmm", keep_whitespace=False) if re.search(r"\w", token))


def sentences(text):
    return len([part for part in re.split(r"[.!?](?:\s|$)|\n", text) if part.strip()])


def body_words(body, facts):
    return sum(count_words(fill(block["text"], facts)) for blocks in body["sections"].values() for block in blocks)


def check_length(audience, words):
    low, high = settings()["lengths"][audience]
    if not low <= words <= high:
        middle = (low + high) // 2
        advice_text = f"ตัดออกราว {words - middle} คำ" if words > high else f"เพิ่มเนื้อหาจากข้อเท็จจริงราว {middle - words} คำ"
        return [f"ความยาว: {words} คำ ต้องอยู่ระหว่าง {low} ถึง {high} คำ {advice_text}"]
    return []


def leaks(text, words):
    plain = squeeze(text)
    return [f"พบชื่อจากส่วนที่ใช้ภายในเท่านั้น “{word}”" for word in words if squeeze(word) in plain]


def disclosure(model, text):
    for maker, spec in settings()["disclosures"].items():
        if model.lower().startswith(maker) and any(name.lower() in text.lower() for name in spec["names"]):
            return spec["text"]
    return None


def spelling_notes(text):
    words = suspect_words(text)
    return [f"{NOTE} คำที่ไม่พบในพจนานุกรม โปรดตรวจการสะกด: {', '.join(words)}"] if words else []


def blocking(problems):
    return [problem for problem in problems if not problem.startswith(NOTE)]
