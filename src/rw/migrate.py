import os
import sqlite3
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from rw.config import data_dir
from rw.db import VERSION, _engines, Fact, FactInput, FactSource, Snapshot, Source, connect, create, last_date
from rw.facts import attach, connect_inputs

RENAMED = {"source": "feed"}
COLUMNS = {"warning": {"closed_at": "ended_at", "close_reason_th": "end_reason_th"}}


def rows(connection, table, columns=None):
    names = columns or [r[1] for r in connection.execute(f'PRAGMA table_info("{table}")')]
    listed = ", ".join(f'"{n}"' for n in names)
    return names, connection.execute(f'SELECT {listed} FROM "{table}" ORDER BY 1').fetchall()


def run():
    live = data_dir() / "rw.sqlite"
    if not live.exists():
        raise FileNotFoundError("ยังไม่มีฐานข้อมูลเดิม ไม่ต้องย้าย")
    old = sqlite3.connect(f"file:{live}?mode=ro", uri=True)
    if old.execute("PRAGMA user_version").fetchone()[0] >= VERSION:
        old.close()
        raise LookupError("ฐานข้อมูลเป็นรุ่นล่าสุดแล้ว")
    backup = live.with_name(f"rw-before-v{VERSION}-{datetime.now():%Y%m%d-%H%M%S}.sqlite")
    fresh = live.with_name("rw-new.sqlite")
    fresh.unlink(missing_ok=True)
    with sqlite3.connect(backup) as copy:
        old.backup(copy)
    made = connect(fresh)
    try:
        create(made)
        report = move(old, made)
    except Exception:
        made.dispose()
        fresh.unlink(missing_ok=True)
        raise
    finally:
        old.close()
    made.dispose()
    os.replace(fresh, live)
    if live in _engines:
        _engines.pop(live).dispose()
    return backup, report


def move(old, made):
    version = old.execute("PRAGMA user_version").fetchone()[0]
    report, first, unlinked = [], version < 2, version < 3
    tables = [n for (n,) in old.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    days = dict(old.execute("SELECT id, edition_date FROM snapshot"))
    raw = made.raw_connection()
    raw.execute("PRAGMA foreign_keys = OFF")
    for table in tables:
        target = RENAMED.get(table, table) if first else table
        names, found = rows(old, table)
        if table == "warning" and unlinked:
            state_warnings(raw, names, found)
        elif table == "fact" and first:
            spots = {n: i for i, n in enumerate(names)}
            extra = [(r[spots["label"]], as_of(r[spots["period"]], days[r[spots["snapshot_id"]]])) for r in found]
            write(raw, target, [*names, "statement", "as_of"], [r + e for r, e in zip(found, extra)])
        else:
            write(raw, target, names, found)
        moved = rows(raw, target, [COLUMNS.get(table, {}).get(n, n) if unlinked else n for n in names])[1]
        if moved != found:
            raise LookupError(f"ข้อมูลตาราง {table} หลังย้ายไม่ตรงกับของเดิม")
        report.append((table, target, len(found), len(moved)))
    raw.commit()
    if raw.execute("PRAGMA foreign_key_check").fetchall():
        raise LookupError("ข้อมูลที่ย้ายมามีการอ้างอิงที่ขาดหาย")
    raw.execute("PRAGMA foreign_keys = ON")
    raw.close()
    if not unlinked:
        return report
    with Session(made) as db:
        times = {s.id: s.finished_at or s.started_at for s in db.scalars(select(Snapshot))}
        everything = db.scalars(select(Fact).order_by(Fact.id)).all()
        refs = {(f.snapshot_id, f.ref): f.id for f in everything if f.snapshot_id}
        for fact in everything:
            if first:
                attach(db, fact, times[fact.snapshot_id])
            connect_inputs(db, fact, [refs[fact.snapshot_id, n] if fact.snapshot_id else n for n in fact.inputs])
        db.commit()
        report += [("(ใหม่)", t.__tablename__, 0, len(db.scalars(select(t)).all())) for t in ((Source, FactSource, FactInput) if first else (FactInput,))]
    return report


def state_warnings(raw, names, found):
    at = {n: i for i, n in enumerate(names)}
    latest = {}
    for row in found:
        latest[row[at["event_id"]]] = max(latest.get(row[at["event_id"]], 0), row[at["version"]])
    extra = []
    for row in found:
        newer = row[at["version"]] < latest[row[at["event_id"]]]
        ended = row[at["closed_at"]] is not None
        extra.append(("superseded" if ended and newer else "closed" if ended else "open", row[at["version"]] + 1 if ended and newer else None))
    write(raw, "warning", [*(COLUMNS["warning"].get(n, n) for n in names), "state", "superseded_by"], [r + e for r, e in zip(found, extra)])


def as_of(period, day):
    found = last_date(period)
    return found if found[:4].isdigit() else str(day)


def write(raw, table, names, found):
    if found:
        listed = ", ".join(f'"{n}"' for n in names)
        raw.executemany(f'INSERT INTO "{table}" ({listed}) VALUES ({", ".join("?" * len(names))})', found)
