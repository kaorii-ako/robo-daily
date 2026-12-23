import re
from collections import defaultdict
from datetime import date, timedelta

from markupsafe import Markup
from sqlalchemy import select

from rw import events, experts, recheck, verify
from rw.cite import PRICE, Citations, price_time
from rw.config import load, settings, tz
from rw.db import FINAL, Day, Event, Fact, FactInput, Weight
from rw.event_page import CONFIDENCE, LEVEL, ORDER, approval, bangkok, digest, effects, shown_warnings, thai
from rw.facts import edition_facts, unsourced
from rw.groups import group, groups, holdings

SPAN = {"3-12m": "3 ถึง 12 เดือน", "1-3y": "1 ถึง 3 ปี"}
MOOD = {(1,): "ปิดบวก", (-1,): "ปิดลบ", (0,): "ปิดทรงตัว"}
HIDDEN = {"watch": "สิ่งที่ต้องติดตามเหลือ 3 รายการ เพื่อให้ทุกเรื่องอยู่ในหน้าเดียว", "experts": "มุมมองผู้เชี่ยวชาญย้ายไปดูที่หน้ากลุ่ม เพื่อให้ทุกเรื่องอยู่ในหน้าเดียว"}
US = (("S&P 500", "mv.^GSPC"), ("Nasdaq-100", "mv.^NDX"))


def ref(fact):
    return f"{{{{fact:{fact.id}}}}}"


def linked(db, facts):
    found, inputs, fresh = dict(facts), defaultdict(list), list(facts)
    while fresh:
        for row in db.scalars(select(FactInput).where(FactInput.fact_id.in_(fresh))):
            inputs[row.fact_id].append(row.input_id)
        fresh = [n for n in {n for ids in inputs.values() for n in ids} if n not in found]
        found |= {f.id: f for f in db.scalars(select(Fact).where(Fact.id.in_(fresh)))}
    return found, inputs


def candidates(db, day):
    rules, kept, left_out = settings()["daily"], [], []
    for event in db.scalars(select(Event).order_by(Event.material_score.desc(), Event.first_seen.desc(), Event.id)):
        first = date.fromisoformat(event.first_seen)
        if first > day or day - first > timedelta(days=rules["story_days"]):
            continue
        problems = events.check(db, event, day)
        if event.material_score < rules["min_score"]:
            left_out.append([event.title_th, "คะแนนไม่ถึงเกณฑ์"])
        elif problems:
            left_out.append([event.title_th, problems[0]])
        elif not events.current_links(db, event):
            left_out.append([event.title_th, "E201: ยังบอกไม่ได้ว่ากระทบกลุ่มใด"])
        elif len(kept) == rules["max_stories"]:
            left_out.append([event.title_th, f"เกิน {rules['max_stories']} เรื่อง"])
        else:
            kept.append(event)
    return kept, left_out


class Page:
    def __init__(self, db, day, facts, stories):
        self.db, self.day, self.events, self.rules = db, day, stories, settings()["daily"]
        self.market = {f.key: f for f in facts}
        every, inputs = linked(db, {f.id: f for f in facts} | {n: f for e in stories for n, f in events.event_facts(db, e).items()})
        self.cite, self.texts, self.hidden, self.single, self.prices = Citations(every, inputs), [], [], [], []
        self.bill = any(events.unsigned(e) for e in stories)

    def say(self, where, text, extra=(), named=""):
        self.texts.append((where, f"{named} {text}"))
        return self.cite.text(text, extra)

    def fresh(self, fact):
        oldest = self.day - timedelta(days=self.rules["price_days"])
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", fact.period)) and str(oldest) <= fact.period <= str(self.day)

    def usable(self, key):
        fact = self.market.get(key)
        return fact if fact and fact.status != "conflict" and self.fresh(fact) else None

    def table(self):
        rows = []
        for spec in self.rules["market"]:
            pair = [self.market.get(spec[k]) for k in ("close", "change")]
            if not all(pair):
                self.hidden.append((spec["name"], "ไม่มีแหล่งข้อมูลที่ใช้ได้"))
            elif pair[0].price_type not in FINAL:
                self.hidden.append((spec["name"], "ยังไม่มีราคาปิดทางการหรือราคาชำระ (settlement)"))
            elif not verify.balanced(pair[0].previous, pair[0].change, pair[0].value):
                self.hidden.append((spec["name"], "ราคาปิดก่อนหน้าบวกส่วนต่างไม่เท่ากับราคาปิด"))
            elif any(f.status == "conflict" for f in pair):
                self.hidden.append((spec["name"], "แหล่งข้อมูลไม่ตรงกัน"))
            elif not all(self.fresh(f) for f in pair):
                self.hidden.append((spec["name"], "ข้อมูลเก่าเกินไป"))
            else:
                if pair[0].status != "confirmed":
                    self.single.append(spec["name"])
                self.prices.append({"name": spec["name"], "type": PRICE[pair[0].price_type], "time": price_time(pair[0].price_time), "source": pair[0].source_name, "own": "own_change" in pair[0].notes, "also": [e["source"] for e in pair[0].evidence if e["agrees"] == "yes" and e["trusted"]]})
                close, change = (self.say("ตารางตลาด", ref(f), named=spec["name"]) for f in pair)
                if spec.get("neutral"):
                    change = Markup(re.sub(r'class="(?:up|down)"', 'class="num"', change))
                rows.append({"name": spec["name"], "note": spec.get("note"), "close": close, "change": change, "date": thai(pair[0].period)})
        return rows

    def us_close(self):
        rows = [(name, f) for name, key in US if (f := self.usable(key))]
        rows = [(name, f) for name, f in rows if f.period == max(r[1].period for r in rows)]
        ways = tuple({(f.number() > 0) - (f.number() < 0) for _, f in rows})
        return rows, f"หุ้นสหรัฐฯ {MOOD.get(ways, 'ปิดคละกัน')}" if rows else ""

    def headline(self):
        rows, mood = self.us_close()
        first = self.events[0].details_json["daily"]["headline"] if self.events else ""
        joined = f"{first} ขณะที่{mood}" if first and mood else first or f"{mood} วันนี้ยังไม่มีข่าวใหญ่ที่ผ่านการตรวจ".strip()
        return self.say("พาดหัว", joined, [f.id for _, f in rows])

    def lines(self, moves):
        rows, mood = self.us_close()
        found = [(self.say("สรุป", f"{mood} โดย " + " และ ".join(f"{name} {ref(f)}" for name, f in rows)), thai(rows[0][1].period))] if rows else []
        found += [(self.say("สรุป", e.details_json["daily"]["line"]), None) for e in self.events]
        if moves:
            most = max(moves, key=lambda m: abs(m["fact"].number()))
            found.append((self.say("สรุป", f"กลุ่มที่ราคาเปลี่ยนมากที่สุดในกลุ่มที่เราติดตามคือ{most['name']} {ref(most['fact'])}"), thai(most["fact"].period)))
        return found[:3]

    def story(self, event):
        words = event.details_json["daily"]
        told = shown_warnings(self.db, event, self.day)
        links = {(link.to_node, chain.horizon): link for chain, link in events.current_links(self.db, event)}
        ranked = sorted((k for k in told if k in links), key=lambda k: (-ORDER.index(told[k].level), list(SPAN).index(k[1])))
        spans = defaultdict(list)
        for key in ranked:
            spans[(key[0], told[key].level, links[key].chain_confidence)].append(SPAN[key[1]])
        shown = {
            "title": self.say("ข่าวสำคัญ", words["headline"]), "what": self.say("ข่าวสำคัญ", words["what"], words["proof"]), "why": self.say("ข่าวสำคัญ", words["why"]), "slug": event.slug,
            "chips": [{"level": LEVEL[level], "tone": level, "group": group(node)["name_th"], "span": "3 เดือนถึง 3 ปี" if len(s) == len(SPAN) else s[0], "confidence": CONFIDENCE[sure]} for (node, level, sure), s in spans.items()],
            "groups": list(dict.fromkeys(group(node)["name_th"] for node, _ in links)), "more": len(ranked) - 1, "warning": None,
        }
        if ranked:
            link = links[ranked[0]]
            self.texts += [("คำเตือน", t) for t in (link.mechanism_th, link.counter_reason_th, link.disproved_by_th)]
            shown["warning"] = next(effects(self.db, event, self.cite, self.day, only={ranked[0]}, proof=False)) | {"span": SPAN[ranked[0][1]]}
        return shown

    def moves(self):
        found = []
        for name, spec in groups().items():
            fact = self.usable(f"mv.{spec['proxy'].get('symbol')}")
            if spec["level"] == "theme" and fact:
                found.append({"node": name, "name": spec["name_th"], "symbol": spec["proxy"]["symbol"], "fact": fact})
        return found

    def drivers(self, move, weights):
        names, total, found = load("instruments")["groups"]["us_stock"]["items"], move["fact"].number(), []
        for symbol, held in holdings(move["node"], weights).items():
            fact = self.usable(f"mv.{symbol}")
            if symbol in names and fact and fact.period == move["fact"].period and total and float(fact.number() / total) * held.weight >= self.rules["stock_share"]:
                found.append((float(fact.number() / total) * held.weight, names[symbol], fact))
        return [(name, fact) for _, name, fact in sorted(found, key=lambda x: -x[0])]

    def split(self, moves):
        weights, room, sides = self.db.scalars(select(Weight)).all(), self.rules["max_stocks"], {}
        for side, sign in (("up", 1), ("down", -1)):
            rows = sorted((m for m in moves if m["fact"].number() * sign > 0), key=lambda m: -abs(m["fact"].number()))[: self.rules["groups_each"]]
            sides[side] = []
            for m in rows:
                stocks = self.drivers(m, weights)[:room]
                room -= len(stocks)
                sides[side].append({"name": m["name"], "symbol": m["symbol"], "move": self.say("กลุ่มที่ขึ้นและลง", ref(m["fact"]), named=m["name"]), "date": thai(m["fact"].period),
                                    "stocks": [{"name": n, "move": self.say("กลุ่มที่ขึ้นและลง", ref(f), named=n)} for n, f in stocks]})
        days = {m["fact"].period for m in moves}
        return sides | {"day": thai(days.pop()) if len(days) == 1 else None, "total": len(moves)} if moves else None

    def watch(self, since):
        told = [t["words"] for n, t in load("story_topics")["topics"].items() if any(e.slug.startswith(n.replace("_", "-")) for e in self.events)]
        planned = [f for f in self.market.values() if f.key.startswith("cal.") and not (f.value == str(self.day) and any(re.search(w, f.label, re.I) for w in told))] + [self.cite.facts[n] for e in self.events for n in e.details_json["daily"]["watch"]]
        coming = sorted({(f.value, f.id): f for f in planned if f.value_type == "date" and f.value[:10] >= str(self.day) and (" " not in f.value or f.value >= since)}.items())
        return [{"label": f.label.removeprefix("กำหนดการ: ").removesuffix(" เวลาไทย"), "when": self.say("สิ่งที่ต้องติดตาม", ref(f)), "timed": " " in f.value} for _, f in coming][: self.rules["max_watch"]]


def compose(db, day, saved, facts, stories, view, cut=()):
    page = Page(db, day, facts, stories)
    moves = page.moves()
    nodes = {link.to_node for e in stories for _, link in events.current_links(db, e)}
    data = {
        "headline": page.headline(), "lines": page.lines(moves), "market": page.table(), "stories": [page.story(e) for e in stories], "moves": page.split(moves),
        "experts": None if "experts" in cut else experts.featured(db, nodes, day), "watch": page.watch(saved.finished_at.astimezone(tz()).strftime("%Y-%m-%d %H:%M"))[: 3 if "watch" in cut else None], "view": {"text": view.view_th, "by": view.view_by} if view and view.view_th.strip() else None,
        "day": thai(str(day)), "as_of": bangkok(saved.finished_at.astimezone().isoformat()),
    }
    checked = [p for v in (data["experts"] or {"views": []})["views"] for p in v["problems"]]
    if data["view"]:
        page.texts.append(("มุมมองของ Robowealth", view.view_th))
    data["dates"] = len({row["date"] for row in data["market"]}) > 1
    data["citations"] = list(page.cite.listing())
    found = [p for where, text in page.texts for p in events.text_problems(where, text, page.cite.facts, page.bill)] + checked
    found += [f"E101: {page.cite.facts[n].label} ไม่มีแหล่งอ้างอิง" for n in unsourced(db, [page.cite.facts[n] for n in page.cite.order])]
    return data, found, page


def length(html):
    article = re.sub(r'<a class="cite".*?</a>', "", html[html.index("<article") : html.index("</article>")], flags=re.S)
    return len(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", article)).strip())


def fit(measure, stories, limit):
    stories, left_out = list(stories), []
    while True:
        for cut in ([], ["watch"], ["watch", "experts"]):
            size = measure(stories, cut)
            if size <= limit:
                return stories, cut, size, left_out
        if len(stories) < 2:
            return stories, cut, size, left_out
        left_out.insert(0, [stories.pop().title_th, f"หน้าเกิน {limit:,} ตัวอักษร"])


def build(db, day, render, event_hash):
    saved, facts = edition_facts(db, day)
    view, limit = db.scalar(select(Day).where(Day.day == str(day))), settings()["daily"]["max_characters"]
    stories, left_out = candidates(db, day)
    stories, cut, size, over = fit(lambda some, less: length(render(compose(db, day, saved, facts, some, view, less)[0])), stories, limit)
    left_out = over + left_out
    data, found, page = compose(db, day, saved, facts, stories, view, cut)
    body = render(data)
    if size > limit:
        found.append(f"ความยาว: หน้านี้ยาว {size:,} ตัวอักษร เกินเกณฑ์ {limit:,}")
    hashes = {e.id: event_hash(db, e) for e in stories}
    waiting = [f"E701: ต้องอนุมัติเรื่องนี้ก่อน {e.title_th}" for e in stories if recheck.changed(db, e) or not approval(db, "event", e.id, hashes[e.id])]
    return {
        "stale": [p for e in stories for p in recheck.problems(db, e)], "day": day, "headline": str(data["headline"].striptags()), "body": body, "problems": list(dict.fromkeys(found)), "waiting": waiting, "left_out": left_out, "cut": [HIDDEN[name] for name in cut], "hidden": page.hidden, "single": page.single, "prices": page.prices, "cited": [page.cite.facts[n] for n in page.cite.order], "size": size, "events": stories,
        "snapshot": saved, "view": view, "hash": digest([body, *hashes.values()]), "nodes": {link.to_node for e in stories for _, link in events.current_links(db, e)},
    }


def number(day):
    return int(day.strftime("%Y%m%d"))


def row(built):
    return built["view"] or Day(day=str(built["day"]), snapshot_id=built["snapshot"].id)
