from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import stdev

from sqlalchemy import select

from rw import history
from rw.accounts import now, stamp
from rw.config import today
from rw.db import Chain, Claim, ClaimResult, Event, MechanismCheck
from rw.event_page import CONFIDENCE, HORIZON, shown_warnings, thai
from rw.events import current_links
from rw.groups import group
from rw.impact_rules import base_rate, neutral_band, resolve
from rw.past import weights_of

CHECKS = {"3-12m": (4, 13, 26, 52), "1-3y": (4, 13, 26, 52, 104, 156)}
MAIN = {"3-12m": (26, 52), "1-3y": (52, 104, 156)}
OUTCOME = {"right": "ตรงทิศทาง", "wrong": "ผิดทิศทาง", "unclear": "สรุปไม่ได้", "no_data": "ไม่มีข้อมูล"}
SPREAD_WEEKS, FEWEST = 156, 30


def pair(db, name, until=None, benchmark="group"):
    against = group(name).get("benchmark") if benchmark == "group" else benchmark
    node = history.series(name, weights_of(db, name))
    other = history.read(against) if against else dict.fromkeys(node, 1.0)
    return {d: (node[d], other[d]) for d in sorted(node.keys() & other.keys()) if until is None or d < str(until)}, against


def frozen_numbers(db, name, direction, horizon, day):
    rows, against = pair(db, name, day)
    weeks = [price for _, price in history.weekly(rows, day)]
    relative = [(b[0] / a[0] - 1) - (b[1] / a[1] - 1) for a, b in zip(weeks, weeks[1:])]
    if len(relative) < SPREAD_WEEKS:
        raise LookupError("ราคาย้อนหลังไม่พอ")
    spread = stdev(relative[-SPREAD_WEEKS:])
    bands, rates = {"sd": spread, "source": "Yahoo Finance ราคาปรับเงินปันผลแล้ว", "until": max(rows)}, {}
    for span in CHECKS[horizon]:
        bands[str(span)] = neutral_band(spread, span)
        earlier = [(b[0] / a[0] - 1) - (b[1] / a[1] - 1) for a, b in zip(weeks, weeks[span:])]
        rates[str(span)] = {"rate": base_rate(direction, earlier, bands[str(span)]), "periods": len(earlier), "overlapping": True}
    return bands, rates, against


def record(db, event, user, content_hash):
    warnings, moment, made = shown_warnings(db, event, today()), stamp(now()), []
    links = current_links(db, event)
    for chain, link in links:
        if link.direction == "unclear":
            continue
        try:
            bands, rates, against = frozen_numbers(db, link.to_node, link.direction, chain.horizon, today())
        except LookupError as error:
            bands, rates, against = {"missing": str(error)}, {}, group(link.to_node).get("benchmark")
        warning = warnings.get((link.to_node, chain.horizon))
        copy = [{"position": x.position, "from": x.from_node, "to": x.to_node, "direction": x.direction, "kind": x.kind, "mechanism_th": x.mechanism_th, "counter_reason_th": x.counter_reason_th, "disproved_by_th": x.disproved_by_th, "confidence": x.chain_confidence, "inputs": x.inputs_json} for c, x in links if c.id == chain.id and x.position <= link.position]
        before = db.scalar(select(Claim).join(Chain, Chain.id == Claim.chain_id).where(Chain.event_id == event.id, Chain.horizon == chain.horizon, Claim.node == link.to_node).order_by(Claim.id.desc()))
        claim = Claim(
            chain_id=chain.id, node=link.to_node, direction=link.direction, confidence=link.chain_confidence, warning_level=warning.level if warning else "none", text_th=link.mechanism_th, condition_th=event.condition_th or "",
            benchmark=against, neutral_band_json=bands, base_rate_json=rates, chain_json=copy, published_at=moment, approved_by=user["name"], content_hash=content_hash, supersedes_id=before.id if before else None,
        )
        db.add(claim)
        made.append(claim)
    db.flush()
    return made


class WrongDate(ValueError):
    pass


def on_time(claim, due, first, last):
    begun, until = claim.published_at[:10], claim.neutral_band_json.get("until", "")
    if not until < begun < first <= last <= str(due):
        raise WrongDate(f"E601: ผลของมุมมอง {claim.id} ใช้ราคาผิดวันที่ (เกณฑ์ถึง {until} เผยแพร่ {begun} ราคา {first} ถึง {last} ครบกำหนด {due})")


def check(db, day=None):
    day, made = day or today(), []
    for claim in db.scalars(select(Claim)):
        horizon, begun = db.get(Chain, claim.chain_id).horizon, date.fromisoformat(claim.published_at[:10])
        for weeks in CHECKS[horizon]:
            due = begun + timedelta(weeks=weeks)
            if due >= day or db.get(ClaimResult, (claim.id, weeks)):
                continue
            result = ClaimResult(claim_id=claim.id, weeks=weeks, outcome="no_data", checked_at=stamp(now()))
            try:
                if str(weeks) not in claim.neutral_band_json:
                    raise LookupError("ไม่มีเกณฑ์ที่บันทึกไว้ตอนเผยแพร่")
                rows, _ = pair(db, claim.node, benchmark=claim.benchmark)
                first, last = next(d for d in rows if d > str(begun)), max(d for d in rows if d <= str(due))
                if date.fromisoformat(last) < due - timedelta(days=10):
                    raise LookupError("ราคาไม่ถึงวันตรวจ")
                on_time(claim, due, first, last)
                result.node_return, result.benchmark_return = (rows[last][i] / rows[first][i] - 1 for i in (0, 1))
                result.relative_return = result.node_return - result.benchmark_return
                result.outcome = resolve(claim.direction, result.relative_return, claim.neutral_band_json[str(weeks)])
            except (LookupError, StopIteration):
                pass
            db.add(result)
            made.append(result)
    db.commit()
    return made


def shown(db):
    rows, by_event, counts = [], defaultdict(set), Counter()
    replaced = {c.supersedes_id for c in db.scalars(select(Claim))}
    for claim in db.scalars(select(Claim).order_by(Claim.id.desc())):
        chain = db.get(Chain, claim.chain_id)
        event = db.get(Event, chain.event_id)
        results = {r.weeks: r for r in db.scalars(select(ClaimResult).where(ClaimResult.claim_id == claim.id))}
        cells = []
        for weeks in CHECKS[chain.horizon]:
            r, base, band = results.get(weeks), claim.base_rate_json.get(str(weeks)) or {}, claim.neutral_band_json.get(str(weeks))
            main = weeks in MAIN[chain.horizon]
            cells.append({"weeks": weeks, "main": main, "due": thai(str(date.fromisoformat(claim.published_at[:10]) + timedelta(weeks=weeks))), "outcome": r.outcome if r else None, "text": OUTCOME[r.outcome] if r else "ยังไม่ถึงกำหนด",
                          "relative": f"{r.relative_return:+.1%}" if r and r.relative_return is not None else "", "base": f"{base['rate']:.0%}" if base.get("rate") is not None else "", "band": f"±{band:.1%}" if band else ""})
            if r and main and claim.id not in replaced:
                counts[(CONFIDENCE[claim.confidence], HORIZON[chain.horizon], r.outcome)] += 1
                by_event[event.slug].add(r.outcome)
        checks = db.scalars(select(MechanismCheck).where(MechanismCheck.claim_id == claim.id).order_by(MechanismCheck.id)).all()
        rows.append({"id": claim.id, "event": event.title_th, "slug": event.slug, "group": group(claim.node)["name_th"], "direction": {"negative": "แย่กว่า", "positive": "ดีกว่า"}[claim.direction], "against": {"ACWI": "หุ้นโลก"}.get(claim.benchmark, claim.benchmark) or "ราคาเดิมของตัวเอง",
                     "confidence": CONFIDENCE[claim.confidence], "horizon": HORIZON[chain.horizon], "text": claim.text_th, "published": thai(claim.published_at[:10]), "cells": cells, "old": claim.id in replaced, "missing": claim.neutral_band_json.get("missing"), "mechanism": checks[-1] if checks else None})
    table = defaultdict(Counter)
    for (sure, span, outcome), n in counts.items():
        table[(sure, span)][outcome] += n
    done = len(by_event)
    return {"claims": rows, "outcomes": OUTCOME, "table": [{"confidence": k[0], "horizon": k[1], **{o: v[o] for o in OUTCOME}} for k, v in table.items()], "events": done, "enough": done >= FEWEST, "fewest": FEWEST}
