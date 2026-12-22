import json
import re
import shutil
from html import unescape

from rw import brief, snapshot, web
from rw.checks import leaks, squeeze
from rw.config import ROOT


def run(day, folder):
    pages = {
        "index.html": (f"/preview/{day}/team", web.team_page(day)),
        "retail.html": (f"/preview/{day}/stories/1?audience=retail", web.story(day, 1, "retail")),
        "adviser.html": (f"/preview/{day}/adviser", web.adviser_page(day)),
        "institutional.html": (f"/preview/{day}/stories/1?audience=institutional", web.story(day, 1, "institutional")),
    }
    parsed = snapshot.read(day, "briefing.json") or {"internal": []}
    secret = brief.secret_words(parsed) if parsed["internal"] else []
    done = {}
    for name, (_, response) in pages.items():
        html = response.body.decode()
        for target, (path, _) in pages.items():
            html = html.replace(f'href="{path}"', f'href="/{target}"')
        html = html.replace(f'href="/preview/{day}"', 'href="/index.html"')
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
