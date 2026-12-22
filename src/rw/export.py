import json
import re
import shutil
from html import unescape

from rw import brief, snapshot, web
from rw.checks import leaks, squeeze
from rw.config import ROOT
from rw.pages import names
from rw.stocks import slug, themes


def run(day, folder):
    data = snapshot.read(day, "stocks.json")
    if data is None:
        raise LookupError("ยังไม่ได้รวบรวมข้อมูลหุ้นของวันนี้")
    base = f"/preview/{day}"
    pages = {"index.html": (base, web.front(day))}
    for audience, end in (("retail", ""), ("institutional", "-institutional")):
        pages[f"bond{end}.html"] = (f"{base}/stories/1?audience={audience}", web.story(day, 1, audience))
        for symbol in names():
            if symbol in data["stocks"]:
                pages[f"stock-{slug(symbol)}{end}.html"] = (f"{base}/stock/{slug(symbol)}?audience={audience}", web.stock_page(day, slug(symbol), audience))
    for key in themes():
        pages[f"theme-{key}.html"] = (f"{base}/theme/{key}", web.theme_page(day, key))
    targets = {path: f"/{name}" for name, (path, _) in pages.items()}
    parsed = snapshot.read(day, "briefing.json") or {"internal": []}
    secret = brief.secret_words(parsed) if parsed["internal"] else []
    done = {}
    for name, (_, response) in pages.items():
        html = response.body.decode()
        html = re.sub(r'<details class="card team">.*?</details>', "", html, flags=re.S)
        html = re.sub(r'href="(/preview[^"]*)"', lambda m: f'href="{targets.get(unescape(m[1]), m[1])}"', html)
        html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex,nofollow">')
        html = re.sub(r"<details><summary>ข้อมูลที่ขาด.*?</details>", "", html, flags=re.S)
        plain = squeeze(unescape(re.sub(r"<[^>]+>", " ", html)))
        found = leaks(plain, secret) + [i["text"][:40] for i in parsed["internal"] if squeeze(i["text"])[:60] in plain]
        found += re.findall(r'(?:href|src)="/(?:preview|import)[^"]*"', html)
        if found:
            raise LookupError(f"{name} มีเนื้อหาหรือลิงก์ภายใน: {found[:3]}")
        done[name] = html
    folder.mkdir(parents=True, exist_ok=True)
    for name, html in done.items():
        (folder / name).write_text(html, encoding="utf-8")
    shutil.copytree(ROOT / "static", folder / "static", dirs_exist_ok=True)
    noindex = {"headers": [{"source": "/(.*)", "headers": [{"key": "X-Robots-Tag", "value": "noindex, nofollow"}]}]}
    (folder / "vercel.json").write_text(json.dumps(noindex))
    return list(done)
