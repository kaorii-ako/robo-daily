import hashlib
import json
from dataclasses import asdict

import numpy as np
from sqlalchemy import select

from rw import history
from rw.accounts import now, stamp
from rw.db import Trend, TrendTest
from rw.groups import group, groups
from rw.turning_point import Settings, analyse, new_events

STARTING = dict(window=13, peak_lookback=104, min_days_down=4, min_drawdown=0.10, sigma_window=52, min_history=52, sigma_days_cap=13, slowing_days=2, turned_days=2, max_days_to_flat=6, memory_days=13)
TRIED = [STARTING | {"window": window} for window in (9, 13, 17)]
AHEAD, SPLIT, FEWEST, ROUNDS = 13, 0.70, 20, 2000
STATE = {
    "not_enough_data": "ข้อมูลไม่พอ", "no_fall": "ไม่ได้อยู่ในช่วงปรับลงแรง", "falling": "กำลังปรับลง", "slowing": "การปรับลงเริ่มช้าลง", "turned_up": "ราคาหันขึ้นหลังปรับลง",
    "flat_or_unclear": "ทรงตัวหรือยังไม่ชัด", "signal_failed": "ปรับลงต่อหลังจากช้าลง",
}
DOWN = ("falling", "flat_or_unclear", "slowing", "signal_failed")
PASS = f"จำนวนสัญญาณในช่วงทดสอบอย่างน้อย {FEWEST} ครั้ง ค่ากลางผลตอบแทน {AHEAD} สัปดาห์ถัดไปสูงกว่าทั้งสัปดาห์ทั่วไปและสัปดาห์อื่นที่กำลังปรับลง และขอบล่างของช่วงความเชื่อมั่น 90% ของส่วนต่างสัดส่วนที่ราคาขึ้นมากกว่าศูนย์"


def nodes():
    return [name for name, spec in groups().items() if spec["proxy"].get("symbol")]


def update(db):
    made = {}
    for name in nodes():
        rows = history.weekly(history.series(name))
        if len(rows) < STARTING["window"]:
            continue
        last = analyse([p for _, p in rows], Settings(**STARTING))[-1]
        week = rows[-1][0]
        detail = {"weeks_down": int(last["days_down"]), "from_peak": round(float(last["drawdown"]), 4), "weeks": len(rows)}
        db.merge(Trend(node=name, week=week, state=last["state"], detail_json=detail, computed_at=stamp(now())))
        made[name] = last["state"]
    db.commit()
    return made


def sample(chosen):
    found = []
    for name in nodes():
        rows = history.weekly(history.series(name))
        if len(rows) < 200:
            continue
        prices = [p for _, p in rows]
        states = analyse(prices, Settings(**chosen))
        signals = set(new_events(states, "turned_up", cooldown=AHEAD))
        for i in range(len(rows) - AHEAD):
            if states[i]["state"] != "not_enough_data":
                kind = "signal" if i in signals else "falling" if states[i]["state"] in DOWN else "ordinary"
                found.append((rows[i][0], rows[i + AHEAD][0], name, kind, prices[i + AHEAD] / prices[i] - 1))
    return found


def measure(rows):
    out = {}
    for kind in ("signal", "falling", "ordinary"):
        values = np.array([r[4] for r in rows if r[3] == kind])
        out[kind] = {"count": len(values), "median": round(float(np.median(values)), 4), "rose": round(float((values > 0).mean()), 4), "worst": round(float(values.min()), 4)} if len(values) else {"count": 0}
    return out


def lower_bound(rows, against):
    weeks = {}
    for day, _, _, kind, value in rows:
        if kind in ("signal", against):
            weeks.setdefault(day[:7], []).append((kind == "signal", value > 0))
    blocks = [np.array(v) for v in weeks.values()]
    rng, gaps = np.random.default_rng(7), []
    for _ in range(ROUNDS):
        drawn = np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), len(blocks))])
        signal = drawn[:, 0].astype(bool)
        if signal.any() and not signal.all():
            gaps.append(drawn[signal, 1].mean() - drawn[~signal, 1].mean())
    return round(float(np.quantile(gaps, 0.05)), 4) if gaps else None


def backtest(db):
    samples = {s["window"]: sample(s) for s in TRIED}
    days = sorted({r[0] for r in samples[STARTING["window"]]})
    split = days[int(len(days) * SPLIT)]
    tuning = {w: measure([r for r in rows if r[1] < split]) for w, rows in samples.items()}
    best = max(tuning, key=lambda w: tuning[w]["signal"].get("median", -1) - tuning[w]["falling"].get("median", 0))
    chosen = next(s for s in TRIED if s["window"] == best)
    asked = {"tried": TRIED, "chosen": chosen, "ahead_weeks": AHEAD, "split": SPLIT, "pass_rule": PASS, "groups": nodes()}
    code = hashlib.sha256(json.dumps(asked, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    done = db.scalar(select(TrendTest).where(TrendTest.settings_hash == code))
    if done:
        return done
    newest = [r for r in samples[best] if r[0] >= split]
    result = measure(newest)
    bounds = {k: lower_bound(newest, k) for k in ("falling", "ordinary")}
    signal = result["signal"]
    beats = signal["count"] >= FEWEST and all(result[k]["count"] and signal["median"] > result[k]["median"] and (bounds[k] or 0) > 0 for k in bounds)
    made = TrendTest(settings_hash=code, settings_json=asked, split_on=split, result_json={"oldest": {str(w): m for w, m in tuning.items()}, "newest": result, "lower_bounds": bounds, "beats": bool(beats), "first": days[0], "last": days[-1], "by_group": {n: sum(r[2] == n and r[3] == "signal" for r in newest) for n in nodes()}}, made_at=stamp(now()))
    db.add(made)
    db.commit()
    return made


def shown(db):
    test = db.scalar(select(TrendTest).order_by(TrendTest.id.desc()))
    rows = []
    for name in nodes():
        last = db.scalar(select(Trend).where(Trend.node == name).order_by(Trend.week.desc()))
        if last:
            rows.append({"name": group(name)["name_th"], "state": STATE[last.state], "week": last.week, "from_peak": f"{last.detail_json['from_peak']:.1%}", "weeks_down": last.detail_json["weeks_down"]})
    return {"rows": rows, "test": test}
