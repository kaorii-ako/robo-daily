import re
from datetime import datetime
from zoneinfo import ZoneInfo

from markupsafe import Markup, escape

from rw.facts import PLACEHOLDER, display, refs_in, thai_date, thai_period
from rw.write.common import KINDS

MOMENTS = {"open": "ช่วงเปิดตลาด", "intraday": "ระหว่างวัน", "midday": "ช่วงกลางวัน", "afternoon": "รายงานช่วงบ่าย", "close": "ราคาปิด"}


PRICE = {"settlement": "ราคาชำระ (settlement)", "official_close": "ราคาปิดทางการ", "reference": "อัตราอ้างอิงทางการ", "delayed": "ราคาล่าช้า", "live": "ราคาระหว่างซื้อขาย"}
CITIES = {"America/New_York": "นิวยอร์ก", "Europe/London": "ลอนดอน", "Asia/Bangkok": "ไทย", "Europe/Berlin": "แฟรงก์เฟิร์ต"}


def price_time(text):
    moment = datetime.fromisoformat(text)
    offset = moment.utcoffset()
    city = next((name for zone, name in CITIES.items() if moment.replace(tzinfo=ZoneInfo(zone)).utcoffset() == offset), "")
    return f"{thai_date(moment.date())} เวลา {moment:%H:%M} น. {city}".strip()


def ranges(numbers):
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in runs)


class Citations:
    def __init__(self, facts, inputs=None):
        self.facts, self.inputs, self.order = facts, inputs, []

    def mark(self, ref):
        if ref not in self.facts:
            return Markup("")
        if ref not in self.order:
            self.order.append(ref)
        number = self.order.index(ref) + 1
        return Markup('<a class="cite" href="#s{0}" aria-label="แหล่งข้อมูลที่ {0}">[{0}]</a>').format(number)

    def text(self, text, extra=()):
        out, last = Markup(""), 0
        for match in PLACEHOLDER.finditer(text):
            fact = self.facts.get(int(match[1]))
            if match[2] == "|cite":
                out += escape(text[last:match.start()].rstrip()) + self.mark(int(match[1]))
                last = match.end()
                continue
            shown = display(fact, bool(match[2])) if fact else "[ไม่พบข้อเท็จจริง]"
            tone = "" if fact and fact.value_type == "text" else "num" if not fact or fact.unit not in ("move", "change") else "up" if not fact.value.startswith("-") else "down"
            out += escape(text[last:match.start()]) + Markup('<span class="{}" title="{}">{}</span>').format(tone, f"ข้อมูล ณ {thai_period(fact.period)}" if fact else "", shown) + self.mark(int(match[1]))
            last = match.end()
        out += escape(text[last:])
        inline = set(refs_in(text))
        for ref in dict.fromkeys(extra):
            if ref not in inline:
                out += self.mark(ref)
        return out

    def blocks(self, items):
        return [{"kind": b["kind"], "html": self.text(b["text"], b["fact_ids"])} for b in items]

    def table(self, table):
        if not table:
            return None
        return {"headers": table["headers"], "rows": [[self.text(cell["text"], cell["fact_ids"]) if isinstance(cell, dict) else self.text(cell) for cell in row] for row in table["rows"]]}

    def roots(self, fact):
        found = {}
        for ref in (fact.inputs or []) if self.inputs is None else self.inputs.get(fact.id, []):
            source = self.facts.get(ref)
            if source:
                found |= {ref: source} if source.source_url else self.roots(source)
        return found

    def listing(self):
        for number, ref in enumerate(self.order, 1):
            fact = self.facts[ref]
            yield {
                "n": number,
                "label": fact.label, "kind": KINDS[fact.kind], "period": thai_period(fact.period), "name": fact.source_name,
                "url": fact.source_url if re.match(r"https?://", fact.source_url or "") else None,
                "published": thai_date(fact.published_at.date()) if fact.published_at else None, "moment": f"{PRICE[fact.price_type]} {price_time(fact.price_time)}" if fact.price_type else MOMENTS.get(fact.moment, ""), "caveat": fact.caveat,
                "formula": fact.formula, "inputs": [{"name": f.source_name, "label": f.label, "url": f.source_url} for f in self.roots(fact).values()], "conflict": fact.status == "conflict",
                "also": [e["source"] for e in fact.evidence if e["agrees"] == "yes" and e["trusted"] and e["source"] != fact.source_name],
            }
