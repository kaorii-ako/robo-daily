import os
import re
import secrets
import shutil
import sqlite3

from sqlalchemy import select

from rw.config import ROOT, data_dir


def hidden(page):
    return dict(re.findall(r'name="(csrf|content_hash|read)" value="([^"]+)"', page.text))


def make(day):
    real, demo = data_dir().resolve(), (ROOT / "data" / "demo").resolve()
    if real == demo:
        raise LookupError("ให้รันคำสั่งนี้จากข้อมูลจริง ระบบจะสร้างสำเนาทดสอบให้เอง")
    shutil.rmtree(demo, ignore_errors=True)
    demo.mkdir(parents=True)
    with sqlite3.connect(real / "rw.sqlite") as source, sqlite3.connect(demo / "rw.sqlite") as target:
        source.backup(target)
    for name in ("snapshots", "history", "holdings", "status"):
        if (real / name).exists():
            shutil.copytree(real / name, demo / name)
    os.environ["RW_DATA_DIR"] = str(demo)
    from fastapi.testclient import TestClient

    from rw import events
    from rw.accounts import add_user
    from rw.db import Event, session
    from rw.groups import groups
    from rw.web import app

    word = secrets.token_urlsafe(18)
    with session() as db:
        add_user(db, "ผู้อนุมัติทดสอบ (สำเนา)", word, "reviewer")
        chosen = db.scalars(select(Event).order_by(Event.id)).all()
        slugs = [e.slug for e in chosen]
        nodes = sorted({link.to_node for e in chosen for _, link in events.current_links(db, e)})
    client = TestClient(app, base_url="http://localhost", follow_redirects=False)
    if client.post("/login", data={"username": "ผู้อนุมัติทดสอบ (สำเนา)", "password": word}).status_code != 303:
        raise LookupError("เข้าสู่ระบบในสำเนาทดสอบไม่ได้")
    done = []
    for path in [*(f"/events/{s}" for s in slugs), f"/days/{day}", f"/weekly/{day}", *(f"/groups/{n}" for n in nodes if n in groups())]:
        sent = hidden(client.get(path))
        state = client.post(f"{path}/approve", data=sent).status_code if "content_hash" in sent else None
        done.append((path, state == 303))
    return demo, done
