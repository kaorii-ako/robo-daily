import hashlib
import json
import re
import subprocess
from pathlib import Path

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pythainlp.tokenize import word_tokenize

from rw import publish, voice
from rw.config import ROOT, data_dir, settings
from rw.db import session
from rw.facts import thai_date

STATIC = (ROOT / "static").as_uri()

GAP = 0.4
SOUND = {True: "เสียงบรรยายสร้างด้วย AI | Voice: elevenlabs.io", False: "ไม่มีเสียงบรรยายในฉบับทดสอบ"}
BAHT = {"−": " แปลว่าเงินบาทแข็งค่าขึ้น", "-": " แปลว่าเงินบาทแข็งค่าขึ้น", "+": " แปลว่าเงินบาทอ่อนค่าลง"}


class NotApproved(LookupError):
    pass


def words(node):
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def captions(text):
    limit, lines = settings()["video"]["caption_characters"], [""]
    for word in word_tokenize(text, keep_whitespace=True):
        if len(lines[-1]) + len(word) > limit and lines[-1].strip():
            lines.append("")
        lines[-1] += word
    if len(lines) > 1 and len(lines[-1]) < 14:
        lines[-2:] = [lines[-2] + lines[-1]]
    return [line.strip() for line in lines if line.strip()]


def scenes(html, day):
    page = BeautifulSoup(html, "html.parser")
    names = {f"#{li['id']}": words(li.find("a")) or words(li) for li in page.select("ol.sources li[id]")}

    def used(node):
        return list(dict.fromkeys(names[a["href"]] for a in node.select("a.cite") if a.get("href") in names))

    def clean(node):
        copy = BeautifulSoup(str(node), "html.parser")
        for a in copy.select("a.cite, .full"):
            a.decompose()
        return copy

    article, made = page.find("article"), []
    made.append({"kind": "open", "title": words(clean(article.h1)), "chapter": "เปิดรายการ", "say": [f"สรุปข่าวเช้านี้ {thai_date(day)}", words(clean(article.h1))], "sources": used(article.h1), "rows": []})
    for card in article.select("section.card"):
        head, sources = words(card.h2), used(card)
        if "summary" in card.get("class", []):
            continue
        body = clean(card)
        if card.select_one("table.market"):
            rows = [[words(c) for c in tr.select("th, td")] for tr in body.select("tbody tr")]
            short = BeautifulSoup(str(body), "html.parser")
            for note in short.select(".note"):
                note.decompose()
            made.append({"kind": "table", "title": head, "chapter": "ตลาด", "rows": rows, "say": [f"{words(th)} {r[2]}" + (BAHT.get(r[2][0], "") if "ลด=แข็งค่า" in r[0] else "") for th, r in zip(short.select("tbody th"), rows)], "sources": sources})
        elif head == "ข่าวสำคัญ":
            for raw, story in zip(card.select("div.effect"), body.select("div.effect")):
                lines = [words(p) for p in story.find_all("p", recursive=False) if words(p)]
                made.append({"kind": "points", "title": words(story.h3), "chapter": "ข่าวสำคัญ", "rows": lines, "chips": [words(c) for c in story.select(".level")], "say": [words(story.h3), *lines], "sources": used(raw)})
                if story.select_one(".alert"):
                    alert = [words(p) for p in story.select(".alert p")]
                    made.append({"kind": "alert", "title": words(story.h3), "chapter": "ข่าวสำคัญ", "rows": alert, "chips": [words(c) for c in story.select(".level")][:1], "say": alert, "sources": used(raw)})
        else:
            rows = [words(x) for x in body.select("li, div.effect > p:not(.meta), p") if words(x) and not x.find_parent("li")]
            rows = list(dict.fromkeys(rows))
            made.append({"kind": "points", "title": head, "chapter": head, "rows": rows, "say": [head, *(words(x) for x in body.select("li"))] if body.select("li") else [head, *rows], "sources": sources})
    labels = settings()["labels"]
    made.append({"kind": "close", "title": "ก่อนจบ", "chapter": "ก่อนจบ", "rows": [labels["disclaimer"], labels["ai"]], "say": [labels["disclaimer"], labels["ai"]], "sources": []})
    for scene in made:
        scene["say"] = [re.sub(r"(\.[ก-ฮ]\.) 25\d\d", r"\1", line) for line in scene["say"]]
    return made


def script_for(day):
    with session() as db:
        row = publish.latest(db, "day", day)
        if row is None:
            raise NotApproved("หน้าประจำวันยังไม่ผ่านการอนุมัติ จึงยังสร้างวิดีโอไม่ได้")
        db.expunge(row)
    made = scenes(row.bodies_json["page"], day)
    return {"row": row, "scenes": made, "voice": voice.plan([line for s in made for line in s["say"]])}


def screens(rows):
    room, groups = settings()["video"]["screen_characters"], [[]]
    for number, row in enumerate(rows):
        if groups[-1] and (isinstance(row, str) and sum(len(rows[n]) for n in groups[-1]) + len(row) > room):
            groups.append([])
        groups[-1].append(number)
    return groups


FIT = """() => {
  const box = document.querySelector('#fit'), main = document.querySelector('main'), over = e => e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2;
  if (box) for (let z = 1; over(main) && z >= 0.8; z -= 0.04) box.style.zoom = z;
  return over(main) || over(document.querySelector('.caption')) || over(document.querySelector('footer'));
}"""


def shots(made):
    speed, found = settings()["voice"]["characters_per_second"], []
    for number, scene in enumerate(made):
        for index, line in enumerate(scene["say"]):
            parts = captions(line)
            for count, part in enumerate(parts, 1):
                found.append({"last": count == len(parts), "scene": number, "row": index - (scene["say"][0] == scene["title"]), "caption": part, "seconds": max(1.8, round(len(voice.spoken(part)) / speed, 2))})
    return found


def fit(plan, clips):
    for clip in clips:
        mine = [s for s in plan if s["scene"] in clip["scenes"]]
        length, pauses = voice.listen(clip["sound"])
        before = 0.0
        pieces = [(n, piece, k < len(cut) or shot["last"]) for n, shot in enumerate(mine) for cut in [re.split(r"(?<=:)\s", shot["caption"])] for k, piece in enumerate(cut, 1)]
        ends = {n: end for (n, _, _), end in zip(pieces, voice.align([(max(len(voice.joined(voice.spoken(p))), 1), breath) for _, p, breath in pieces], length, pauses))}
        for n, shot in enumerate(mine):
            shot["seconds"], before = round(ends[n] - before, 3), ends[n]
        mine[-1]["seconds"] += GAP


def shorten(plan, made, clip):
    labels, (length, pauses) = settings()["labels"], voice.listen(clip["sound"])
    begin = length - plan[-1]["seconds"] + GAP
    guess = begin + (length - begin) * len(voice.spoken(labels["ai_public"])) / len(voice.spoken(labels["ai"]))
    cut = min((t for t, _ in pauses), key=lambda t: abs(t - guess), default=0)
    if abs(cut - guess) > 0.6:
        raise voice.VoiceOff("ไม่พบช่วงเงียบสำหรับตัดประโยคสุดท้าย")
    plan[-1] |= {"caption": labels["ai_public"], "seconds": round(cut - begin, 3)}
    made[-1]["rows"][-1] = labels["ai_public"]


def clock(seconds):
    whole = int(seconds)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d},{int(round((seconds - whole) * 1000)) % 1000:03d}"


def draw(made, plan, folder, day, label, sound):
    from playwright.sync_api import sync_playwright

    template = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape()).get_template("scene.html")
    chapters, files = list(dict.fromkeys(s["chapter"] for s in made)), []
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
        shell = folder / "scene.html"
        for shot in plan:
            scene = made[shot["scene"]]
            part = next((g for g in screens(scene["rows"]) if shot["row"] in g), screens(scene["rows"])[0])
            scene, shot = scene | {"rows": [scene["rows"][n] for n in part]}, shot | {"row": part.index(shot["row"]) if shot["row"] in part else -1}
            html = template.render(static=STATIC, scene=scene, shot=shot, day=thai_date(day), label=label, chapters=chapters, sound=sound, disclaimer=settings()["labels"]["disclaimer"])
            path = folder / f"{hashlib.sha256(html.encode()).hexdigest()[:24]}.png"
            if not path.exists():
                shell.write_text(html, encoding="utf-8")
                page.goto(shell.as_uri())
                page.evaluate("document.fonts.ready")
                if page.evaluate(FIT):
                    raise LookupError(f"ข้อความล้นจอในฉาก {scene['title']}")
                page.screenshot(path=path)
            files.append(path)
        browser.close()
    return files


def make(day, mode="mock", public=False):
    built = script_for(day)
    row, plan = built["row"], shots(built["scenes"])
    if mode == "api":
        voice.speak(built["voice"])
        raise voice.VoiceOff("ยังไม่ได้จับเวลาภาพกับเสียงจริง ต้องทดสอบเมื่อเปิดใช้เสียง")
    clips = voice.recorded(built, day) if mode == "clips" else []
    fit(plan, clips)
    if public and clips:
        shorten(plan, built["scenes"], clips[-1])
    name = f"summary-{day}-v{row.version}-{'bua' if clips else 'test'}{'-public' if public and clips else ''}"
    folder = data_dir() / "video" / str(day)
    frames = folder / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    files = draw(built["scenes"], plan, frames, day, settings()["video"]["test_label"], SOUND[bool(clips)])
    listing, at, subtitles = [], 0.0, []
    for number, (shot, path) in enumerate(zip(plan, files), 1):
        listing.append(f"file '{path}'\nduration {shot['seconds']}")
        subtitles.append(f"{number}\n{clock(at)} --> {clock(at + shot['seconds'])}\n{shot['caption']}\n")
        at += shot["seconds"]
    (folder / f"{name}.txt").write_text("\n".join([*listing, f"file '{files[-1]}'"]) + "\n", encoding="utf-8")
    (folder / f"{name}.srt").write_text("\n".join(subtitles), encoding="utf-8")
    target = folder / f"{name}.mp4"
    heard = [x for c in clips for x in ("-i", str(c["sound"]))] or ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    count = max(len(clips), 1)
    mix = "".join(f"[{n}:a]aresample=44100,aformat=channel_layouts=stereo{f',loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,apad=pad_dur={GAP}' if clips else ''}[a{n}];" for n in range(1, count + 1)) + "".join(f"[a{n}]" for n in range(1, count + 1)) + f"concat=n={count}:v=0:a=1[a]"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(folder / f"{name}.txt"), *heard, "-i", str(folder / f"{name}.srt"), "-filter_complex", mix,
                    "-map", "0:v", "-map", "[a]", "-map", f"{count + 1}:s", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-c:s", "mov_text", "-metadata:s:s:0", "language=tha", "-metadata", f"title=สรุปข่าวเช้านี้ {day}" + (" (Voice: elevenlabs.io)" if clips else ""), "-t", f"{at:.2f}", "-movflags", "+faststart", str(target)], check=True, timeout=500)
    (folder / f"{name}.json").write_text(json.dumps({"file": target.name, "state": "waiting_for_approval", "published_id": row.id, "content_hash": row.content_hash, "seconds": round(at, 1), "shots": len(plan), "voice": {k: v for k, v in built["voice"].items() if k != "segments"}, "script": [s["say"] for s in built["scenes"]]}, ensure_ascii=False, indent=1), encoding="utf-8")
    return Path(target)
