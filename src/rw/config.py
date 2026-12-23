import os
from datetime import datetime
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[2]


@cache
def load(name):
    return yaml.safe_load((ROOT / "config" / f"{name}.yaml").read_text(encoding="utf-8"))


def settings():
    return load("config")


@cache
def _env_file():
    path = ROOT / ".env"
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line and not line.startswith("#"))
    return {key.strip(): value.strip().strip("\"'") for key, value in pairs}


def secret(name):
    return os.environ.get(name) or _env_file().get(name) or None


def tz():
    return ZoneInfo(settings()["timezone"])


def today():
    return datetime.now(tz()).date()


def data_dir():
    path = Path(os.environ.get("RW_DATA_DIR") or ROOT / settings()["data_dir"]).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path
