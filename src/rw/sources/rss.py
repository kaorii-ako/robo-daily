from calendar import timegm
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import feedparser

from rw.config import load, settings
from rw.sources.base import Result, SourceUnavailable, get, now


def read(key, spec):
    oldest = now() - timedelta(hours=settings()["news_max_age_hours"])
    found = []
    for entry in feedparser.parse(get(spec["feed"]).content).entries:
        stamp = entry.get("published_parsed") or entry.get("updated_parsed")
        if not stamp or not entry.get("link"):
            continue
        published = datetime.fromtimestamp(timegm(stamp), timezone.utc)
        fed_statement = key == "fed" and "FOMC statement" in entry.title
        if published > now() or (published < oldest and not fed_statement):
            continue
        found.append(
            {"source": key, "url": entry.link, "headline": entry.title.strip(), "published_at": published.isoformat()}
        )
    return found


def fetch(until):
    feeds, result = {k: v for k, v in load("sources").items() if v.get("feed")}, Result()
    with ThreadPoolExecutor(6) as pool:
        jobs = {key: pool.submit(read, key, spec) for key, spec in feeds.items()}
    seen = set()
    for key, job in jobs.items():
        try:
            fresh = [a for a in job.result() if a["url"] not in seen]
        except Exception as error:
            result.gaps.append(f"{feeds[key]['name']}: อ่านข่าวไม่ได้ ({str(error)[:80]})")
            continue
        seen |= {a["url"] for a in fresh}
        result.articles += fresh
        if not fresh:
            result.gaps.append(f"{feeds[key]['name']}: ไม่มีข่าวใหม่ในช่วงเวลาที่กำหนด")
    if not result.articles:
        raise SourceUnavailable("ไม่มีแหล่งข่าวใดใช้งานได้")
    return result
