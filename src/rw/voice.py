import hashlib
import json
import re
import subprocess
from itertools import combinations

import httpx
from pythainlp.util import num_to_thaiword

from rw.config import data_dir, load, secret, settings

DIGITS = "ศูนย์ หนึ่ง สอง สาม สี่ ห้า หก เจ็ด แปด เก้า".split()
MONTHS = {"ม.ค.": "มกราคม", "ก.พ.": "กุมภาพันธ์", "มี.ค.": "มีนาคม", "เม.ย.": "เมษายน", "พ.ค.": "พฤษภาคม", "มิ.ย.": "มิถุนายน", "ก.ค.": "กรกฎาคม", "ส.ค.": "สิงหาคม", "ก.ย.": "กันยายน", "ต.ค.": "ตุลาคม", "พ.ย.": "พฤศจิกายน", "ธ.ค.": "ธันวาคม"}
NUMBER = r"\d[\d,]*(?:\.\d+)?"


class VoiceOff(LookupError):
    pass


def number(text):
    whole, _, part = text.replace(",", "").partition(".")
    return num_to_thaiword(int(whole)) + (" จุด " + " ".join(DIGITS[int(d)] for d in part) if part else "")


def spoken(text):
    text = text.replace("สหรัฐฯ", "สหรัฐ")
    text = re.sub(r"^(\d)\. ", r"เรื่องที่ \1 ", text)
    text = re.sub(r"[−-]?0\.00 จุด", " ไม่เปลี่ยนแปลง ", text)
    text = re.sub(r"(?:เปลี่ยนแปลง|(โต))\s*(?=\+)", lambda m: m[1] or "", text)
    text = re.sub(r"โต\+", "โต ", text)
    text = re.sub(r"เปลี่ยนแปลง\s*(?=[−-]\d)", "", text)
    text = re.sub(r"\s*\((.+?)\)", r" \1", text)
    for written, said in sorted(load("pronunciation").items(), key=lambda p: -len(p[0])):
        text = re.sub(rf"(?<![A-Za-z]){re.escape(written)}(?![A-Za-z])", f" {said} ", text)
    for short, full in MONTHS.items():
        text = text.replace(short, full)
    text = re.sub(rf"(\d{{1,2}}):(\d{{2}})(?:\s*น\.)?", lambda m: f"{number(m[1])} นาฬิกา" + (f" {number(m[2])} นาที" if int(m[2]) else ""), text)
    text = re.sub(r"\bQ([1-4])\b", lambda m: f"ไตรมาส {number(m[1])}", text)
    text = re.sub(rf"([+\-−])?\s?\$({NUMBER})", lambda m: {"+": "เพิ่มขึ้น ", "-": "ลดลง ", "−": "ลดลง "}.get(m[1], " ") + number(m[2]) + " ดอลลาร์", text)
    text = re.sub(rf"(?<![\d\w])([+\-−])\s?({NUMBER})", lambda m: ("เพิ่มขึ้น " if m[1] == "+" else "ลดลง ") + m[2], text)
    text = re.sub(rf"({NUMBER})\s*%", lambda m: number(m[1]) + " เปอร์เซ็นต์", text)
    text = re.sub(NUMBER, lambda m: number(m[0]), text)
    return re.sub(r"\s+", " ", text).strip()


def plan(lines):
    options, segments = settings()["voice"], [""]
    for line in (spoken(t) for t in lines):
        if segments[-1] and len(segments[-1]) + len(line) + 1 > options["segment_characters"]:
            segments.append("")
        segments[-1] = f"{segments[-1]} {line}".strip()
    total = sum(map(len, segments))
    return {"segments": segments, "per_segment": [len(s) for s in segments], "characters": total, "cost_usd": round(total / 1000 * options["usd_per_1000"], 2), "monthly_limit": options["monthly_characters"], "within_limit": total <= options["monthly_characters"], "model": options["model"], "voice": options["name"], "enabled": options["api_enabled"]}


def joined(text):
    digit = "|".join(DIGITS)
    text = re.sub(rf"\s+จุด((?:\s+(?:{digit}))+)(?=\s|$)", lambda m: "จุด" + "".join(m[1].split()), text)
    return re.sub(r"\s*:\s*", ", ", text)


def clips(scenes, count):
    blocks = ["\n".join(joined(spoken(line)) for line in s["say"]) for s in scenes]
    cuts = min(combinations(range(1, len(blocks)), count - 1), key=lambda c: max(len("\n\n".join(blocks[a:b])) for a, b in zip((0, *c), (*c, len(blocks)))))
    return [{"scenes": list(range(a, b)), "text": "\n\n".join(blocks[a:b])} for a, b in zip((0, *cuts), (*cuts, len(blocks)))]


def export(built, day, count=3):
    folder = data_dir() / "voice" / str(day)
    folder.mkdir(parents=True, exist_ok=True)
    made = [{"file": f"bua-{n}", "sha256": hashlib.sha256(c["text"].encode()).hexdigest(), "characters": len(c["text"]), **c} for n, c in enumerate(clips(built["scenes"], count), 1)]
    for clip in made:
        path = folder / f"{clip['file']}.txt"
        if not path.exists() or path.read_text(encoding="utf-8") != clip["text"] + "\n":
            path.write_text(clip["text"] + "\n", encoding="utf-8")
    (folder / "clips.json").write_text(json.dumps({"content_hash": built["row"].content_hash, "clips": made}, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder, made


def recorded(built, day):
    folder, made = export(built, day)
    for clip in made:
        text, sound = (folder / f"{clip['file']}{end}" for end in (".txt", ".mp3"))
        if not sound.exists():
            raise VoiceOff(f"ยังไม่มีไฟล์ {sound.name} ใน {folder}")
        if sound.stat().st_mtime + 1 < text.stat().st_mtime:
            raise VoiceOff(f"ไฟล์ {sound.name} เก่ากว่าบท ต้องสร้างเสียงใหม่จาก {text.name}")
        clip["sound"] = sound
    return made


def listen(sound):
    said = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(sound), "-af", "silencedetect=noise=-35dB:d=0.06", "-f", "null", "-"], capture_output=True, text=True, check=True, timeout=60).stderr
    length = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(sound)], capture_output=True, text=True, check=True, timeout=20).stdout
    return float(length), [(float(end) - float(size) / 2, float(size)) for end, size in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", said)]


def align(units, length, pauses):
    rate, stops = length / sum(w for w, _ in units), sorted((t, d) for t, d in pauses if 0 < t < length)
    points = sorted(stops + [(n / 4, 0.0) for n in range(1, int(length * 4))])
    best = {0.0: (0.0, ())}
    for n, (weight, breath) in enumerate(units):
        want, fresh = weight * rate, {}
        for at, pause in points if n < len(units) - 1 else [(length, 0.0)]:
            options = []
            for before, (cost, _) in best.items():
                if 0.2 < at - before < 3 * want + 3:
                    ignored = sum(d for t, d in stops if before < t < at and d > 0.25)
                    options.append((cost + (at - before - want) ** 2 / want + 2 * ignored - (6 if breath else 0) * min(pause, 0.5), before))
            if options:
                cost, before = min(options)
                fresh[at] = (cost, (*best[before][1], at))
        best = fresh
    return best[length][1]


def request(text, voice_id):
    o = settings()["voice"]
    return {"inputs": [{"text": text, "voice_id": voice_id}], "model_id": o["model"], "language_code": o["language"], "settings": {"stability": o["stability"], "similarity": o["similarity"], "clone_strength": o["clone_strength"]}, "apply_text_normalization": "off"}


def speak(made, post=httpx.post):
    options = settings()["voice"]
    if not options["api_enabled"]:
        raise VoiceOff("ปิดการสร้างเสียงไว้ใน config (voice.api_enabled) จึงไม่มีการเรียก ElevenLabs")
    if not made["within_limit"]:
        raise VoiceOff(f"บทยาว {made['characters']:,} ตัวอักษร เกินเพดานรายเดือน {made['monthly_limit']:,}")
    key, voice_id = secret("ELEVENLABS_API_KEY"), secret("ELEVENLABS_VOICE_ID")
    if not key or not voice_id:
        raise VoiceOff("ยังไม่ได้ตั้งค่า ELEVENLABS_API_KEY หรือ ELEVENLABS_VOICE_ID")
    folder, files = data_dir() / "voice", []
    folder.mkdir(exist_ok=True)
    for text in made["segments"]:
        body = request(text, voice_id)
        path = folder / (hashlib.sha256(repr(body).encode()).hexdigest() + ".mp3")
        if not path.exists():
            reply = post("https://api.elevenlabs.io/v1/text-to-dialogue", params={"output_format": options["output"]}, headers={"xi-api-key": key}, json=body, timeout=180)
            if reply.status_code != 200:
                raise VoiceOff(f"ElevenLabs ไม่รับคำขอ (HTTP {reply.status_code}) ระบบไม่เปลี่ยนไปใช้เสียงอื่นเอง")
            path.write_bytes(reply.content)
        files.append(path)
    return files
