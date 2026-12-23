import json
import re
import shutil

from sqlalchemy import select

from rw import web
from rw.config import ROOT, data_dir
from rw.db import Published, session
from rw.facts import thai_date

GUEST = {"role": "viewer", "guest": True}
TWO = ("retail", "institutional")


def address(link):
    path, _, query = link.partition("?")
    return path + ("/institutional" if query == "audience=institutional" else "")


def build(day):
    folder = data_dir() / "site"
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(ROOT / "static", folder / "static")
    with session() as db:
        found = sorted({(p.item_type, p.item) for p in db.scalars(select(Published))})
    film = max((data_dir() / "video" / str(day)).glob("*-public.mp4"), default=None, key=lambda f: f.stat().st_mtime)
    if film:
        shutil.copy(film, folder / "static" / film.name)
    token = web.USER.set(GUEST | {"week": f"/weekly/{day}", "video": "/video" if film else None})
    try:
        pages = {"/": web.home(), "/groups": web.list_groups(), f"/weekly/{day}": web.show_week(day)}
        if film:
            pages["/video"] = web.simple("video.html", title="วิดีโอสรุปข่าว (Voice: elevenlabs.io)", source=f"/static/{film.name}", date=thai_date(day))
        for kind, item in found:
            if kind == "group":
                pages[f"/groups/{item}"] = web.show_group(item)
            if kind == "event":
                pages |= {f"/events/{item}" + ("" if a == "retail" else f"/{a}"): web.show_event(item, a) for a in TWO}
    finally:
        web.USER.reset(token)
    for path, page in pages.items():
        if page.status_code != 200:
            raise ValueError(f"{path}: {page.status_code}")
        text = re.sub(r'href="(/[^"]*)"', lambda m: f'href="{address(m[1])}"', page.body.decode())
        lost = {a for a in re.findall(r'href="(/[^"#]*)', text) if a not in pages and not a.startswith("/static/")}
        if lost or re.search(r"<form|<script|csrf", text):
            raise ValueError(f"{path}: {sorted(lost) or 'form or script'}")
        target = folder / (path.strip("/") or "index")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.with_name(target.name + ".html").write_text(text, encoding="utf-8")
    headers = {k: v for k, v in web.HEADERS.items() if k != "Cache-Control"} | {"X-Robots-Tag": "noindex, nofollow"}
    settings = {"cleanUrls": True, "git": {"deploymentEnabled": False}, "headers": [{"source": "/(.*)", "headers": [{"key": k, "value": v} for k, v in headers.items()]}]}
    (folder / "vercel.json").write_text(json.dumps(settings, indent=1), encoding="utf-8")
    return folder, sorted(pages)
