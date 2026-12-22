import json
import time
from contextlib import contextmanager
from datetime import datetime

from rw.config import data_dir


@contextmanager
def timed(step, edition):
    started = time.monotonic()
    try:
        yield
    finally:
        record = {
            "edition": str(edition),
            "step": step,
            "seconds": round(time.monotonic() - started, 1),
            "at": datetime.now().isoformat(timespec="seconds"),
        }
        with open(data_dir() / "timings.jsonl", "a") as log:
            log.write(json.dumps(record) + "\n")
        print(f"[{step}] {record['seconds']}s")
