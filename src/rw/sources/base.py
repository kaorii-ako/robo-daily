from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

BROWSER_AGENT = "Mozilla/5.0 (compatible; market-briefing-prototype)"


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
    response = httpx.get(url, headers=headers, timeout=25, follow_redirects=True, **options)
    response.raise_for_status()
    return response


def now():
    return datetime.now(timezone.utc)
