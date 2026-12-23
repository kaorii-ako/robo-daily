import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import feedparser
from bs4 import BeautifulSoup

from rw.config import load, tz
from rw.sources.base import Observation, Result, SourceUnavailable, clock, get

MONTHS = ("ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.")
NUMBER = r"([\d,]+(?:\.\d+)?)"
SHAPES = {
    "contract": r"{name}[^\n]*?(เพิ่มขึ้น|ลดลง)\s*" + NUMBER + r"\s*(ดอลลาร์|เซนต์)[^\n]*?ปิดที่\s*" + NUMBER + r"\s*{unit}",
    "index": r"{name}[^\n]*?ปิดที่\s*" + NUMBER + r"\s*จุด\s*(เพิ่มขึ้น|ลดลง)\s*" + NUMBER + r"\s*จุด",
    "rate": r"{name}\s*(?:อยู่)?ที่ระดับ\s*" + NUMBER + r"\s*{unit}",
}


def fetched(url):
    try:
        return get(url)
    except Exception:
        return get(url)


def reports(spec):
    feed = feedparser.parse(fetched("https://www.infoquest.co.th/?" + urlencode({"s": spec["query"], "feed": "rss2"})).content)
    for entry in feed.entries:
        title = entry.title.replace("\xa0", " ").strip()
        if title.startswith(spec["query"]) and re.search("(?<!เ)ปิด(?!เช้า)", title):
            yield datetime(*entry.published_parsed[:6], tzinfo=ZoneInfo("UTC")), entry.link


def lines(url):
    page = BeautifulSoup(fetched(url).text, "html.parser")
    for junk in page(["script", "style", "nav", "footer", "aside", "form"]):
        junk.decompose()
    return page.get_text("\n", strip=True)


def read(text, item):
    found = re.search(SHAPES[item["shape"]].format(name=item["name"], unit=item.get("unit_th", "")), text)
    if not found:
        return None
    if item["shape"] == "rate":
        return Decimal(found[1].replace(",", "")), None
    way, change, close, small = (found[1], found[2], found[4], found[3] == "เซนต์") if item["shape"] == "contract" else (found[2], found[3], found[1], False)
    size = Decimal(change.replace(",", "")) / (100 if small else 1)
    return Decimal(close.replace(",", "")), size if way == "เพิ่มขึ้น" else -size


def session(published, spec):
    return published.astimezone(ZoneInfo(spec["zone"])).date()


def group(spec, until):
    listed = [(session(at, spec), link) for at, link in reports(spec)]
    usable = [(day, link) for day, link in listed if day < until.date()][:2]
    if not usable:
        raise SourceUnavailable("ไม่พบรายงานปิดตลาด")
    texts = [(day, link, lines(link)) for day, link in usable]
    for day, _, text in texts:
        if not spec.get("undated") and f"({day.day} {MONTHS[day.month - 1]})" not in text:
            raise SourceUnavailable(f"วันที่ในรายงานไม่ตรงกับ {day}")
    return texts


def fetch(until):
    specs, result = load("instruments")["reports"], Result()
    with ThreadPoolExecutor(2) as pool:
        jobs = [(spec, pool.submit(group, spec, until)) for spec in specs]
    for spec, job in jobs:
        try:
            texts = job.result()
        except Exception as error:
            result.gaps.append(f"InfoQuest: {spec['query']} ({str(error)[:80] or type(error).__name__})")
            continue
        day, link, text = texts[0]
        for item in spec["items"]:
            now = read(text, item)
            if now is None:
                result.gaps.append(f"InfoQuest: ไม่พบราคาปิดของ{item['label']} ในรายงานวันที่ {day}")
                continue
            older = read(texts[1][2], item) if len(texts) > 1 and day - texts[1][0] <= timedelta(days=5) else None
            result.observations.append(Observation(
                key=item["key"], label=item["label"], value=str(now[0]), unit=item["unit"], period=str(day), source="infoquest", url=link,
                previous=str(older[0]) if older else None, price_type=item["price_type"], price_time=clock(day, item.get("time") or item["key"]), change=str(now[1]) if now[1] is not None else None,
            ))
    if not result.observations:
        raise SourceUnavailable("ไม่มีรายงานปิดตลาดที่ใช้ได้")
    return result
