import xml.etree.ElementTree as ET

from rw.sources.base import Observation, Result, SourceUnavailable, clock, get

BASE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"
PAGE = f"{BASE}/TextView?type=daily_treasury_yield_curve&field_tdr_date_value_month="
FIELDS = {"BC_2YEAR": ("2y", "2 ปี"), "BC_10YEAR": ("10y", "10 ปี"), "BC_30YEAR": ("30y", "30 ปี")}


def rows(month):
    text = get(f"{BASE}/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month={month}").text
    found = []
    for entry in ET.fromstring(text).iter("{http://www.w3.org/2005/Atom}entry"):
        cells = {node.tag.split("}")[1]: node.text for node in entry.iter() if "}" in node.tag}
        if cells.get("NEW_DATE") and cells.get("BC_10YEAR"):
            found.append(cells)
    return sorted(found, key=lambda cells: cells["NEW_DATE"])


def fetch(until):
    day = until.date()
    month = f"{day:%Y%m}"
    before = f"{day.year - (day.month == 1)}{(day.month - 2) % 12 + 1:02}"
    table = [r for r in rows(before) + rows(month) if r["NEW_DATE"][:10] < day.isoformat()]
    if len(table) < 2:
        raise SourceUnavailable("กระทรวงการคลังสหรัฐฯ ไม่มีข้อมูลล่าสุด")
    last, previous = table[-1], table[-2]
    result = Result()
    for name, (key, tenor) in FIELDS.items():
        result.observations.append(
            Observation(
                key=f"ust.{key}",
                label=f"อัตราผลตอบแทนพันธบัตรรัฐบาลสหรัฐฯ อายุ {tenor}",
                value=last[name],
                unit="pct",
                period=last["NEW_DATE"][:10],
                source="treasury",
                url=PAGE + last["NEW_DATE"][:7].replace("-", ""),
                previous=previous[name],
                price_type="official_close",
                price_time=clock(last["NEW_DATE"][:10], "ust"),
            )
        )
        result.points += [
            {"series": f"ust.{key}", "day": row["NEW_DATE"][:10], "value": float(row[name]), "volume": None}
            for row in table
        ]
    return result
