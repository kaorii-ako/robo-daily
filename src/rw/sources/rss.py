import re
from calendar import timegm
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import feedparser

from rw.config import load, settings
from rw.sources.base import Result, SourceUnavailable, get, now


def search(key, spec, query):
    try:
        return read(key, {"feed": spec["search"].format(query=quote(query))}), None
    except Exception as error:
        return [], f"{spec['name']}: ค้นข่าวเรื่อง {query} ไม่ได้ ({str(error)[:60] or type(error).__name__})"


def read(key, spec):
    oldest = now() - timedelta(hours=settings()["news_max_age_hours"])
    if spec.get("sitemap"):
        listed = {m[0]: datetime.strptime(m[1] + "07", "%Y%m%d%H").replace(tzinfo=timezone.utc) for m in re.finditer(spec["sitemap"], get(spec["feed"]).text)}
        return [{"source": key, "url": url, "headline": spec["headline"], "published_at": at.isoformat()} for url, at in listed.items() if oldest <= at <= now()]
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
        wider = [pool.submit(search, key, spec, query) for key, spec in feeds.items() for query in spec.get("queries", ())]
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
    for job in wider:
        found, failed = job.result()
        result.gaps += [failed] if failed else []
        for article in found:
            if article["url"] not in seen:
                seen.add(article["url"])
                result.articles.append(article)
    if not result.articles:
        raise SourceUnavailable("ไม่มีแหล่งข่าวใดใช้งานได้")
    return result
