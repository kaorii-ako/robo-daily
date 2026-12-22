import re
from datetime import date, datetime, timedelta
from functools import cache
from urllib.parse import urlparse

from rw import snapshot
from rw.config import load, today

LINK = re.compile(r"\[([^\]]*)\]\((https?://[^\s)]+)\)")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DATE = re.compile(r"\b(\d{1,2})[ -](Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:[ -](\d{4}|\d{2})\b)?", re.I)
WEEKDAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
NUMBER = re.compile(
    r"(?<![\w.,:/-])(?P<sign>[+\-−])?(?P<money>\$|THB ?)?(?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:[–-](?P<high>\d+(?:\.\d+)?))?(?P<scale>[TBMK]\b)?(?P<unit>%|bps?\b)?(?![\w:/])"
)
MASK = re.compile(r"\b(?:19|20)\d\d\b(?!%)|\b\d{1,2}:\d\d\b|\b\d+-(?:day|week|month|year)\b|\bQ[1-4]\b|\bNasdaq-100\b", re.I)
UP = r"\b(?:up|rose|rises?|gained|gains?|added|climbed|higher|led at|bought|drawing)\b"
DOWN = r"\b(?:down|fell|falls?|lost|slid|dropped|drops?|lower|weaker|outflows?)\b"
FLAT = re.compile(r"went nowhere|(?:was|were|is) (?:flat|unchanged)|little changed", re.I)
SPAN = re.compile(r"to date|this year|this month|above its|below its|since|in \w+ weeks?|averaging|year ago", re.I)
RATES = ("ust", "fred", "bot", "ecb", "boj", "calc")
SCALES = {"T": 10**12, "B": 10**9, "M": 10**6, "K": 10**3}
MOMENTS = {"open": r"at the open|today's open|opening", "intraday": r"intraday", "midday": r"midday", "afternoon": r"/afternoon"}
ARITHMETIC = re.compile(r"my arithmetic", re.I)
MISSING = re.compile(r"not found|could not (?:find|get)|found no\b|n/a|not checked|no clear date", re.I)
ROUGH = re.compile(r"(?:about|around|near|roughly)\s*$", re.I)


@cache
def subjects():
    return [(re.compile(s["match"], re.I if s["match"][0].islower() else 0), s["key"], s["label"]) for s in load("briefing_format")["subjects"]]


def heading(line):
    found = re.match(r"^[^\w]*(\d{1,2})\.\s+(\S.{2,70})$", line)
    if not found or LINK.search(line) or found[2].rstrip().endswith("."):
        return None
    for name, words in load("briefing_format")["sections"].items():
        if re.search(words, found[2], re.I):
            return name
    return "unknown" if not re.match(r"^\s*\d", line) else None


def read_date(match, edition):
    year = int(match[3]) if match[3] else edition.year
    year += 2000 if year < 100 else 0
    try:
        day = date(year, MONTHS.index(match[2][:3].lower()) + 1, int(match[1]))
    except ValueError:
        return None
    return day.replace(year=year - 1) if not match[3] and day > edition + timedelta(days=60) else day


def find_date(text, edition):
    found = DATE.search(text)
    if found:
        return read_date(found, edition)
    if re.search(r"\btoday\b", text, re.I):
        return edition
    named = re.search(r"\b(" + "|".join(WEEKDAYS) + r")(?:'s)?\b", text)
    if named:
        return edition - timedelta(days=(edition.weekday() - WEEKDAYS.index(named[1])) % 7 or 7)
    return None


def moment_of(text, links=()):
    for name, words in MOMENTS.items():
        if re.search(words, text, re.I):
            return name
    for name in ("midday", "afternoon"):
        if any(name in link["url"] for link in links):
            return name
    return "close"


def subjects_in(text):
    taken, found = [], []
    for pattern, key, label in subjects():
        for match in pattern.finditer(text):
            if all(match.end() <= a or match.start() >= b for a, b in taken):
                taken.append(match.span())
                found.append((match.start(), match.end(), key, label))
    return sorted(found)


def target(key, unit):
    if key.split(".")[0] in RATES:
        return key if unit in ("pct", "bp") else None
    if unit == "move":
        return f"mv.{key}"
    return f"px.{key}" if unit in ("level", "usd") else None


def level_unit(key):
    for spec in load("instruments")["groups"].values():
        if key in spec["items"]:
            return spec["unit"]
    return "index"


def named_by(found, text, start):
    before = [s for s in found if s[1] <= start]
    if not before:
        return []
    group = [before[-1]]
    for item in reversed(before[:-1]):
        if not re.fullmatch(r"(?:\s|,|and)+", text[item[1]:group[0][0]]):
            break
        group.insert(0, item)
    return group


def values_in(text, inherited=()):
    found = subjects_in(text)
    hidden = text
    for start, end, *_ in found:
        hidden = hidden[:start] + "§" * (end - start) + hidden[end:]
    for pattern in (DATE, MASK):
        hidden = pattern.sub(lambda m: "§" * len(m[0]), hidden)
    last_end, currency = 0, ""
    for match in NUMBER.finditer(hidden):
        plain = match["number"].replace(",", "")
        if not (match["sign"] or match["money"] or match["scale"] or match["unit"] or "." in plain or "," in match["number"]):
            continue
        near = hidden[last_end:match.start()]
        last_end = match.end()
        ups, downs = [max((m.end() for m in re.finditer(p, near, re.I)), default=-1) for p in (UP, DOWN)]
        after = hidden[match.end():match.end() + 28]
        sign = "-" if match["sign"] in ("-", "−") else "+" if match["sign"] else "-" if downs > ups else "+" if ups > downs else ""
        named = named_by(found, text, match.start()) or list(inherited)
        spans_time = bool(SPAN.search(after) or SPAN.search(near[-20:]))
        currency = match["money"] or currency
        rates_only = named and all(s[2].split(".")[0] in RATES for s in named)
        if match["unit"] == "%":
            unit = "move" if match["sign"] or sign and not rates_only else "pct"
        elif match["unit"]:
            unit = "bp"
        elif match["scale"]:
            unit = "thb_big" if currency.startswith("THB") else "usd_big" if currency else "big"
        else:
            unit = "usd" if match["money"] else "level"
        value = format(float(plain) * SCALES.get(match["scale"], 1), "f").rstrip("0").rstrip(".") if match["scale"] else plain
        shared = {"value": ("-" if sign == "-" and unit in ("move", "thb_big", "usd_big", "big") else "") + value, "unit": unit,
                  "rough": bool(ROUGH.search(near)), "about": text[max(0, match.start() - 60):match.end() + 25].strip()}
        targets = [] if spans_time else [(target(k, unit), k, label) for _, _, k, label in named]
        targets = [t for t in targets if t[0] and (t[0] != "fred.DFEDTAR" or match["high"])]
        if targets and targets[0][1] == "fred.DFEDTAR":
            yield shared | {"key": "fred.DFEDTARL", "label": "กรอบล่างดอกเบี้ยนโยบายเฟด"}
            yield shared | {"key": "fred.DFEDTARU", "label": "กรอบบนดอกเบี้ยนโยบายเฟด", "value": match["high"]}
            continue
        for key, name, label in targets:
            row = shared | {"key": key, "label": label + (" เปลี่ยนแปลงจากวันทำการก่อน" if unit == "move" else "")}
            if key.startswith("px."):
                row["unit"] = level_unit(name)
            if unit == "bp" and key.startswith("fred."):
                row |= {"value": str(float(plain) / 100), "unit": "pct"}
            yield row
        if not targets:
            yield shared | {"key": None, "label": shared["about"], "unit": {"level": ""}.get(unit, unit)}
    for match in FLAT.finditer(hidden):
        for _, _, key, label in named_by(found, text, match.start()):
            yield {"key": f"mv.{key}", "label": f"{label} เปลี่ยนแปลงจากวันทำการก่อน", "value": "แทบไม่เปลี่ยนแปลง", "unit": "", "rough": True, "about": match[0]}


def split_sentences(text):
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z⚠“\"])", text) if part.strip()]


def split_row(line):
    if "\t" in line:
        return [cell.strip() for cell in line.split("\t")]
    if line.strip().startswith("|"):
        return [cell.strip() for cell in line.strip().strip("|").split("|")]
    cells = re.split(r"\s{3,}", line.strip())
    return cells if len(cells) > 2 else None


class Parser:
    def __init__(self, text, edition=None):
        self.text = text.replace("\r\n", "\n").replace("\u00a0", " ")[:200_000]
        title = DATE.search(self.text[:300])
        self.edition = read_date(title, edition or today()) if title and title[3] else edition or today()
        self.claims, self.internal, self.unread, self.seen = [], [], [], set()
        stated = re.search(r"figures are (\d{1,2} \w+) closes", self.text)
        fallback = self.edition - timedelta(days=3 if self.edition.weekday() == 0 else 1)
        self.close_day = (find_date(stated[1], self.edition) if stated else None) or fallback
        if not stated:
            self.unread.append({"text": "ไม่พบวันที่ของราคาปิดในหัวบรีฟ", "reason": f"ใช้วันทำการก่อนหน้า {fallback}"})
        self.opinion = re.compile(load("briefing_format")["opinion"], re.I)

    def add(self, section, sentence, links, day, moment, context="", extra=()):
        inherited = ()
        notes = [*extra] + [name for name, seen in (("warning", "⚠" in sentence), ("arithmetic", ARITHMETIC.search(sentence)), ("not_found", MISSING.search(sentence))) if seen]
        shared = {"section": section, "links": links, "notes": notes, "sentence": sentence}
        self.claims.append(shared | {"key": None, "label": sentence[:200], "value": sentence[:300], "unit": "", "value_type": "text",
                                     "period": (find_date(sentence, self.edition) or day).isoformat(), "moment": "", "rough": False})
        own_day = find_date(re.split(r"[;]|, against", sentence)[0], self.edition)
        for part in re.split(r";|, against", sentence):
            stated = find_date(part, self.edition)
            when = stated or own_day or day
            moment_here = moment_of(part, links) if moment == "close" else moment
            for row in values_in(part, inherited):
                about = row.pop("about")
                self.claims.append(shared | row | {
                    "label": f"{context}{row['label']}"[:200], "value_type": "text" if row["value"] == "แทบไม่เปลี่ยนแปลง" else "number",
                    "period": when.isoformat(), "moment": moment_here, "sentence": about if context else sentence,
                })
            names = {(s[2], s[3]) for s in subjects_in(part)}
            inherited = [s for s in subjects_in(part)][-1:] if len(names) == 1 else [] if names else inherited

    def line(self, section, line, day):
        links = [{"name": m[1].split(" +")[0], "url": m[2]} for m in LINK.finditer(line)]
        plain = re.sub(r"^\s*\d{1,2}\.\s+", "", LINK.sub(" ", line)).strip()
        dated = DATE.search(plain[:16])
        day = dated and read_date(dated, self.edition) or day
        ticker = re.match(r"^([A-Z0-9]{1,6}(?: [A-Z]{2})?): ([^,|]+), ([+\-−]\d+(?:\.\d+)?)%", plain)
        for sentence in [plain] if ticker else split_sentences(plain):
            if section == "unknown" or section in load("briefing_format")["internal_sections"] or self.opinion.search(sentence):
                self.internal.append({"section": section, "text": sentence, "links": links})
            elif ticker:
                self.add(section, sentence.replace(ticker[0], ticker[0].split(":")[0] + ":", 1), links, day, "close")
                self.claims.append({"section": section, "links": links, "notes": [], "sentence": sentence, "key": f"mv.{ticker[1]}",
                                    "label": f"{ticker[2]} เปลี่ยนแปลงจากวันทำการก่อน", "value": ticker[3].replace("−", "-").lstrip("+"), "unit": "move",
                                    "value_type": "number", "period": day.isoformat(), "moment": moment_of(sentence, links), "rough": False})
            else:
                self.add(section, sentence, links, day, "close")

    def table(self, section, rows, caption):
        header = rows[0]
        before = find_date(caption.split(":")[0], self.edition)
        for row in rows[1:]:
            whole = " | ".join(cell for cell in row if cell)
            if section == "unknown" or section in load("briefing_format")["internal_sections"] or self.opinion.search(whole):
                self.internal.append({"section": section, "text": whole, "links": []})
                continue
            if len(row) != len(header):
                self.unread.append({"text": whole[:300], "reason": f"ตารางมี {len(row)} ช่อง แต่หัวตารางมี {len(header)} ช่อง"})
            for number, cell in enumerate(row[1:], 1):
                if not cell:
                    continue
                name = header[number] if number < len(header) else "?"
                day = find_date(name, self.edition) or before or self.close_day
                self.add(section, cell, [], day, "close", f"{row[0]} | {name} | ", ("unclear_period",) if SPAN.search(name) else ())

    def run(self):
        section, rows, caption = "intro", [], ""
        for line in [*self.text.split("\n"), ""]:
            cells = split_row(line)
            if rows and not cells:
                self.table(section, rows, caption)
                rows = []
            if not line.strip():
                continue
            name = heading(line)
            if name:
                section = name
                self.seen.add(name)
                if name == "unknown":
                    self.unread.append({"text": line.strip(), "reason": "ไม่รู้จักหัวข้อนี้ จึงเก็บเนื้อหาไว้ภายในเท่านั้น"})
            elif cells:
                rows.append(cells)
            else:
                self.line(section, line, self.close_day)
                caption = line
        for name in load("briefing_format")["sections"]:
            if name not in self.seen:
                self.unread.append({"text": name, "reason": "ไม่พบหัวข้อนี้ในบรีฟ"})
        return {"edition": self.edition.isoformat(), "close_day": self.close_day.isoformat(), "claims": self.claims, "internal": self.internal, "unread": self.unread}


def secret_words(parsed):
    public = " ".join(c["sentence"] for c in parsed["claims"])
    words = {w for item in parsed["internal"] for w in re.findall(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9()]+)+|\b[A-Z]{5,}\b", item["text"])}
    return sorted(w for w in words if w not in public)


def published(url):
    found = re.search(r"(20\d\d)[/-](\d\d)[/-](\d\d)(?!\d)", url)
    try:
        return datetime(*map(int, found.groups())).isoformat() if found else None
    except ValueError:
        return None


def domain(url):
    return (urlparse(url).hostname or "").removeprefix("www.")


def load_text(text, edition=None):
    if not text.strip():
        raise LookupError("บรีฟว่างเปล่า")
    parsed = Parser(text, edition).run()
    if not parsed["claims"]:
        raise LookupError("อ่านบรีฟนี้ไม่ได้ ไม่พบข้อความที่ใช้ได้")
    snapshot.write(parsed["edition"], "briefing.json", parsed)
    (snapshot.folder(parsed["edition"]) / "briefing.txt").write_text(text, encoding="utf-8")
    return parsed
