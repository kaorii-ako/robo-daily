import csv
import re
from datetime import date, datetime
from functools import cache

from rw.config import data_dir, load, settings
from rw.facts import thai_date

LEVELS = ("asset", "index", "theme")


class Blocked(Exception):
    def __init__(self, code, reason):
        super().__init__(f"{code}: {reason}")
        self.code, self.reason = code, reason


def problems(items):
    found, by_id = [], {}
    for item in items:
        if item["id"] in by_id:
            found.append(f"{item['id']}: รหัสซ้ำ")
        by_id[item["id"]] = item
    for name, item in by_id.items():
        if item["level"] not in LEVELS:
            found.append(f"{name}: ระดับ {item['level']} ใช้ไม่ได้")
        if item["parent"] and item["parent"] not in by_id:
            found.append(f"{name}: ไม่พบกลุ่มแม่ {item['parent']}")
        seen, step = set(), name
        while step in by_id and step not in seen:
            seen.add(step)
            step = by_id[step]["parent"]
        if step in seen:
            found.append(f"{name}: กลุ่มแม่วนเป็นวง")
        proxy = item["proxy"]
        if bool(proxy.get("symbol")) == bool(proxy.get("basket_from")) or proxy.get("return_type") != "total" or not proxy.get("currency"):
            found.append(f"{name}: ตัวแทนราคาไม่ครบ")
        if proxy.get("basket_from") and not (item.get("holdings") or {}).get("symbols"):
            found.append(f"{name}: ไม่มีรายชื่อหุ้นในกลุ่มย่อย")
        if "benchmark" not in item:
            found.append(f"{name}: ต้องระบุตัวเปรียบเทียบ หรือเว้นว่างไว้")
        link = (item.get("funds") or {}).get("url")
        if link and not link.startswith("https://www.robowealth.co.th/"):
            found.append(f"{name}: ลิงก์กองทุนต้องเป็นของ Robowealth")
    return found


@cache
def groups():
    items = load("groups")["groups"]
    found = problems(items)
    if found:
        raise ValueError("config/groups.yaml: " + "; ".join(found))
    return {item["id"]: item for item in items}


def group(name):
    if name not in groups():
        raise LookupError(f"ไม่รู้จักกลุ่ม {name}")
    return groups()[name]


def holdings(name, weights):
    spec = group(name).get("holdings")
    if not spec:
        return {}
    rows = {w.symbol: w for w in weights if w.fund == spec["fund"]}
    latest = max((w.as_of for w in rows.values()), default=None)
    return {s: w for s, w in rows.items() if w.as_of == latest and s in (spec.get("symbols") or rows)}


COLUMNS = {
    "symbol": ("symbol", "holding ticker", "ticker"), "name": ("name", "holding name", "security name"),
    "weight": ("weight", "% of net assets", "percentage of fund"), "as_of": ("as_of", "date", "as of date"),
}


def dated(text):
    for shape in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return str(datetime.strptime(text.strip(), shape).date())
        except ValueError:
            continue
    raise LookupError(f"อ่านวันที่ “{text}” ในไฟล์น้ำหนักกองทุนไม่ได้")


def read_holdings(fund):
    path = data_dir() / "holdings" / f"{fund}.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        lines = list(csv.reader(handle))
    for number, line in enumerate(lines):
        names = [cell.strip().lower() for cell in line]
        where = {field: next((names.index(o) for o in options if o in names), None) for field, options in COLUMNS.items()}
        if None not in where.values():
            break
    else:
        raise LookupError(f"{path.name}: ต้องมีคอลัมน์รหัสหุ้น ชื่อ น้ำหนัก และวันที่")
    rows = [{f: line[i].strip() for f, i in where.items()} for line in lines[number + 1:] if len(line) > max(where.values()) and re.fullmatch(r"[A-Z][A-Z0-9.]*", line[where["symbol"]].strip())]
    sizes = [float(r["weight"].rstrip("%").replace(",", "")) for r in rows]
    scale = 100 if sum(sizes) > 2 else 1
    if not 0.5 < sum(sizes) / scale < 1.05:
        raise LookupError(f"{path.name}: น้ำหนักรวมเป็น {sum(sizes) / scale:.0%} จึงใช้ไม่ได้")
    return [r | {"fund": fund, "weight": round(size / scale, 6), "as_of": dated(r["as_of"])} for r, size in zip(rows, sizes)]


def exposure(name, weights, shares, apart=()):
    held = holdings(name, weights)
    total = sum(w.weight for w in held.values())
    known = {s: w.weight for s, w in held.items() if s in shares}
    other = {s: w.weight for s, w in held.items() if s in apart}
    covered = sum(known.values())
    coverage = (covered + sum(other.values())) / total if total else 0.0
    return {
        "coverage": coverage, "averaged": covered / total if total else 0.0, "companies": sorted(known, key=known.get, reverse=True), "apart": sorted(other), "missing": sorted(set(held) - set(known) - set(other)),
        "share": sum(w * shares[s] for s, w in known.items()) / covered if covered else None,
        "measured": bool(total) and covered / total >= settings()["impact"]["min_coverage"], "weights_as_of": max((w.as_of for w in held.values()), default=None),
    }


def index_weight(name, index, weights, today):
    rule = group(index).get("weights")
    if not rule:
        raise Blocked("E202", f"ไม่มีน้ำหนักของ {group(index)['name_th']} โดยตรง จึงแสดงผลต่อดัชนีนี้ไม่ได้")
    inside = [w for w in weights if w.fund == rule["fund"]]
    day = max((w.as_of for w in inside), default=None)
    if day is None:
        raise Blocked("E202", f"ยังไม่มีน้ำหนักของ {group(index)['name_th']}")
    if day < str(rule["members_changed"]):
        raise Blocked("E202", f"น้ำหนักของ {group(index)['name_th']} เป็นของวันที่ {thai_date(date.fromisoformat(day))} ก่อนดัชนีปรับรายชื่อเมื่อ {thai_date(rule['members_changed'])}")
    if (today - date.fromisoformat(day)).days > rule["max_age_days"]:
        raise Blocked("E202", f"น้ำหนักของ {group(index)['name_th']} เก่าเกิน {rule['max_age_days']} วัน")
    members = holdings(name, weights)
    return sum(w.weight for w in inside if w.as_of == day and w.symbol in members), day
