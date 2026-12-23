import hashlib
import re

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
    for written, said in sorted(load("pronunciation").items(), key=lambda p: -len(p[0])):
        text = re.sub(rf"(?<![A-Za-z]){re.escape(written)}(?![A-Za-z])", f" {said} ", text)
    for short, full in MONTHS.items():
        text = text.replace(short, full)
    text = re.sub(rf"(\d{{1,2}}):(\d{{2}})(?:\s*น\.)?", lambda m: f"{number(m[1])} นาฬิกา" + (f" {number(m[2])} นาที" if int(m[2]) else ""), text)
    text = re.sub(r"\bQ([1-4])\b", lambda m: f"ไตรมาส {number(m[1])}", text)
    text = re.sub(rf"([+\-−])?\s?\$({NUMBER})", lambda m: {"+": "เพิ่มขึ้น ", "-": "ลดลง ", "−": "ลดลง "}.get(m[1], "") + number(m[2]) + " ดอลลาร์", text)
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
