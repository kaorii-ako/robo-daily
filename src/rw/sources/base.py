from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from threading import Semaphore
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from rw.config import load

BROWSER_AGENT = "Mozilla/5.0 (compatible; market-briefing-prototype)"
_slow = defaultdict(lambda: Semaphore(4))


@dataclass
class Observation:
    key: str
    label: str
    value: str
    unit: str
    period: str
    source: str
    url: str
    kind: str = "observed"
    published_at: str | None = None
    previous: str | None = None
    value_type: str = "number"
    price_type: str | None = None
    price_time: str | None = None
    change: str | None = None


@dataclass
class Result:
    observations: list = field(default_factory=list)
    points: list = field(default_factory=list)
    articles: list = field(default_factory=list)
    gaps: list = field(default_factory=list)


class SourceUnavailable(Exception):
    pass


def get(url, **options):
    headers = {"User-Agent": BROWSER_AGENT} | options.pop("headers", {})
    with _slow[urlsplit(url).hostname]:
        response = httpx.get(url, headers=headers, timeout=25, follow_redirects=True, **options)
    response.raise_for_status()
    return response


def clock(day, key):
    times = load("instruments")["price_times"]
    zone, at = times.get(key.removeprefix("px."), times.get(key)) or times["US"]
    return datetime.combine(date.fromisoformat(str(day)), time.fromisoformat(at), ZoneInfo(zone)).isoformat()


def now():
    return datetime.now(timezone.utc)
