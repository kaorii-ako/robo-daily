from rw.config import secret
from rw.sources.base import Observation, Result, SourceUnavailable, get

COMPANIES = {"AAPL": 320193, "MSFT": 789019, "NVDA": 1045810, "GOOGL": 1652044, "AMZN": 1018724, "META": 1326801}


def fetch(until):
    contact = secret("EDGAR_CONTACT_EMAIL")
    if not contact:
        raise SourceUnavailable("ยังไม่ได้ตั้งค่า EDGAR_CONTACT_EMAIL")
    result = Result()
    for ticker, cik in COMPANIES.items():
        url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010}/us-gaap/NetIncomeLoss.json"
        try:
            rows = get(url, headers={"User-Agent": f"market-briefing-prototype {contact}"}).json()["units"]["USD"]
        except Exception as error:
            result.gaps.append(f"SEC EDGAR: {ticker} ({type(error).__name__})")
            continue
        quarters = sorted((r for r in rows if r.get("frame", "").count("Q")), key=lambda r: r["end"])
        if not quarters:
            result.gaps.append(f"SEC EDGAR: {ticker} ไม่มีกำไรรายไตรมาส")
            continue
        last = quarters[-1]
        year_ago = next((r for r in quarters if r["frame"] == f"CY{int(last['frame'][2:6]) - 1}{last['frame'][6:]}"), None)
        result.observations.append(
            Observation(
                key=f"edgar.{ticker}.net_income",
                label=f"กำไรสุทธิรายไตรมาสของ {ticker} (ตัวก่อนหน้าคือไตรมาสเดียวกันปีก่อน)",
                value=str(last["val"]),
                unit="usd_big",
                period=f"{last['start']} ถึง {last['end']}",
                source="edgar",
                url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010}&type={last['form']}",
                published_at=f"{last['filed']}T00:00:00+00:00",
                previous=str(year_ago["val"]) if year_ago else None,
            )
        )
    return result
