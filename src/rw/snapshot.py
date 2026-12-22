import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime

from rw.config import data_dir
from rw.sources import csv_import, edgar, fred, rss, treasury, yfinance
from rw.sources.base import Result

LIVE = {
    "yfinance": yfinance.fetch,
    "treasury": treasury.fetch,
    "fred": fred.fetch,
    "rss": rss.fetch,
    "edgar": edgar.fetch,
    "csv": csv_import.fetch,
}


def folder(edition):
    path = data_dir() / "snapshots" / str(edition)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write(edition, name, content):
    (folder(edition) / name).write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")


def read(edition, name):
    path = folder(edition) / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def collect(edition, sources=None):
    started, combined, statuses = datetime.now(), Result(), {}
    sources = sources or LIVE
    with ThreadPoolExecutor(len(sources)) as pool:
        jobs = {name: pool.submit(fetch) for name, fetch in sources.items()}
    for name, job in jobs.items():
        try:
            part = job.result()
        except Exception as error:
            combined.gaps.append(f"{name}: {str(error)[:120] or type(error).__name__}")
            statuses[name] = "failed"
            continue
        statuses[name] = "partial" if part.gaps else "ok"
        for field in ("observations", "points", "articles", "gaps"):
            getattr(combined, field).extend(getattr(part, field))
    content = asdict(combined) | {
        "edition": str(edition),
        "started_at": started.isoformat(),
        "finished_at": datetime.now().isoformat(),
        "sources": statuses,
    }
    write(edition, "collected.json", content)
    return content
