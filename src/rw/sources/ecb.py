import re

from rw.sources.base import Observation, Result, SourceUnavailable, clock, get

RATES = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
PAGE = "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html"


def fetch(until):
    days = []
    for day, block in re.findall(r"<Cube time=['\"]([\d-]+)['\"]>(.*?)</Cube>", get(RATES).text, re.S):
        rates = dict(re.findall(r"currency=['\"](\w+)['\"] rate=['\"]([\d.]+)['\"]", block))
        if day < until.date().isoformat() and {"USD", "THB"} <= rates.keys():
            days.append((day, round(float(rates["THB"]) / float(rates["USD"]), 4)))
    if len(days) < 2:
        raise SourceUnavailable("ธนาคารกลางยุโรปไม่มีอัตราอ้างอิงล่าสุด")
    (day, rate), (_, before) = sorted(days, reverse=True)[:2]
    return Result(observations=[Observation(
        key="px.THB=X", label="บาทต่อดอลลาร์สหรัฐ", value=f"{rate:.4f}", unit="rate", period=day, source="ecb", url=PAGE, previous=f"{before:.4f}",
        price_type="reference", price_time=clock(day, "THB=X"),
    )])
