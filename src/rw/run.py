import fcntl
import hashlib
import json
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime

import httpx
from sqlalchemy import select

from rw import claims, history, recheck, snapshot, stories, trend, web
from rw.accounts import now, stamp
from rw.config import ROOT, data_dir, settings
from rw.db import ModelCall, Run, Stage, session
from rw.facts import store
from rw.web import RUN_STAGES as NAMES

LAWS = ROOT / "fixtures"


class Busy(Exception):
    pass


@contextmanager
def alone():
    with open(data_dir() / "run.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Busy("มีรอบอื่นกำลังทำงานอยู่") from error
        yield


def alive():
    try:
        return httpx.get(f"{settings()['reader']['url']}/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


@contextmanager
def reader(say):
    started = None
    if not alive():
        say("เปิดโมเดลอ่านข่าวในเครื่อง")
        try:
            started = subprocess.Popen([str(ROOT / "run-reader.sh")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(60):
                if alive() or started.poll() is not None:
                    break
                time.sleep(1)
        except OSError as error:
            say(f"เปิดโมเดลอ่านข่าวไม่ได้: {type(error).__name__}")
    try:
        yield
    finally:
        if started and started.poll() is None:
            started.terminate()
            started.wait(20)


def collect(day, run_id):
    found = snapshot.collect(day)
    broken = [name for name, state in found["sources"].items() if state == "failed"]
    if not found["observations"]:
        raise LookupError("ไม่มีแหล่งข้อมูลใดตอบกลับ")
    return {"articles": len(found["articles"]), "numbers": len(found["observations"])}, [f"แหล่งข้อมูลใช้ไม่ได้: {name}" for name in broken]


def facts(day, run_id):
    count, gaps = store(day)
    return {"facts": count, "gaps": len(gaps)}, []


def check_laws(day, run_id):
    found = {}
    with session() as db:
        for folder in sorted(p.parent for p in LAWS.glob("*/event.yaml")):
            try:
                found[folder.name] = recheck.run(db, folder).same
            except LookupError:
                found[folder.name] = None
    return found, [f"สถานะร่างกฎหมายเปลี่ยน: {name}" for name, same in found.items() if same is False]


def tell_stories(day, run_id):
    made, _, _ = stories.run(day, run_id)
    failed = [f"เรื่องที่ไม่ผ่าน {r['name']}: {r['why']}" for r in made if r["state"] == "failed"]
    return {r["name"]: r["state"] for r in made}, failed


def prices(day, run_id):
    made = history.update()
    return {"symbols": len(made)}, [f"ราคาย้อนหลังของ {s} ใช้ไม่ได้" for s, _, error in made if error]


def check_claims(day, run_id):
    with session() as db:
        made = claims.check(db, day)
        return {"checked": len(made), "outcomes": [r.outcome for r in made]}, []


def trends(day, run_id):
    with session() as db:
        return trend.update(db), []


def pages(day, run_id):
    with session() as db:
        built, week = web.build_day(db, day), web.build_week(db, day)
        problems = [f"หน้าประจำวัน: {p}" for p in built["problems"] + built["stale"]] + [f"หน้าประจำสัปดาห์: {p}" for p in week["problems"]]
        return {"stories": [e.slug for e in built["events"]], "characters": built["size"], "waiting": len(built["waiting"])}, problems


STAGES = [("collect", collect), ("facts", facts), ("laws", check_laws), ("stories", tell_stories), ("prices", prices), ("claims", check_claims), ("trend", trends), ("pages", pages)]
NEEDS = {"facts": ["collect"], "stories": ["facts"], "pages": ["facts"]}


def inputs(name, run_id, before):
    config = "".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "config").glob("*.yaml"))) if name in ("facts", "stories", "pages") else ""
    return hashlib.sha256("|".join([run_id, name, config, *(before.get(n, "") for n in NEEDS.get(name, []))]).encode()).hexdigest()


def run(day, edition="morning", stages=None, talk=print):
    run_id, problems, states, hashes, worst = f"{day}-{edition}", [], {}, {}, "done"
    (data_dir() / "logs").mkdir(exist_ok=True)
    log = data_dir() / "logs" / f"{run_id}.log"

    def say(text):
        line = f"{datetime.now():%H:%M:%S} {text}"
        with open(log, "a", encoding="utf-8") as file:
            file.write(line + "\n")
        talk(line)

    with alone(), reader(say):
        with session() as db:
            row = db.get(Run, run_id) or Run(id=run_id, started_at=stamp(now()), state="running")
            row.state, row.finished_at, row.problems = "running", None, []
            db.add(row)
            db.commit()
        for name, work in stages or STAGES:
            code, begun = inputs(name, run_id, hashes), time.monotonic()
            hashes[name] = code
            missing = [n for n in NEEDS.get(name, []) if states.get(n) == "failed"]
            with session() as db:
                old = db.get(Stage, (run_id, name, code))
                if old and old.state == "done" and name != "pages":
                    states[name] = "done"
                    problems += old.detail.get("problems", [])
                    say(f"{NAMES.get(name, name)}: ทำแล้ว ข้าม")
                    continue
                db.merge(Stage(run_id=run_id, name=name, input_hash=code, state="running", started_at=stamp(now()), detail={}))
                db.commit()
            try:
                if missing:
                    raise LookupError(f"ข้ามเพราะขั้นก่อนหน้าไม่สำเร็จ: {', '.join(NAMES.get(n, n) for n in missing)}")
                made, found = work(day, run_id)
                state, detail = "done", {"made": made, "problems": found}
            except Exception as error:
                found = [f"{NAMES.get(name, name)}ไม่สำเร็จ: {str(error)[:300] or type(error).__name__}"]
                state, detail = "failed", {"problems": found}
            states[name] = state
            problems += found
            seconds = round(time.monotonic() - begun, 1)
            with session() as db:
                stage = db.get(Stage, (run_id, name, code))
                used = db.scalars(select(ModelCall.model).where(ModelCall.run_id == run_id, ModelCall.at >= stage.started_at, ModelCall.error.is_(None)).distinct()).all() if name == "stories" else []
                stage.state, stage.seconds, stage.detail, stage.model = state, seconds, json.loads(json.dumps(detail, default=str)), ", ".join(used) or None
                db.commit()
            say(f"{NAMES.get(name, name)}: {'สำเร็จ' if state == 'done' else 'ไม่สำเร็จ'} {seconds} วินาที")
        worst = "failed" if states.get("pages") == "failed" else "short" if "failed" in states.values() or problems else "done"
        with session() as db:
            row = db.get(Run, run_id)
            row.state, row.finished_at, row.problems = worst, stamp(now()), problems
            db.commit()
        for line in problems:
            say(f"  แจ้งผู้ตรวจ: {line}")
        say("ร่างพร้อมให้ตรวจแล้ว ยังไม่เผยแพร่จนกว่าจะมีคนอนุมัติ" if worst != "failed" else "สร้างหน้าไม่สำเร็จ ผู้อ่านยังเห็นฉบับล่าสุดที่อนุมัติไว้")
    return worst, problems
