from datetime import date, datetime

from markupsafe import Markup

from rw import charts, checks, stocks
from rw.config import load
from rw.facts import display, thai_date, thai_period

STATES = {
    "falling": ("ยังปรับลง", "ราคายังอยู่ในช่วงขาลงตามเกณฑ์ของเรา"),
    "slowing": ("แรงขายเริ่มชะลอ", "ราคายังลงอยู่ แต่ความเร็วของการลงลดลงติดต่อกัน 3 วัน"),
    "turned_up": ("เริ่มเปลี่ยนทิศ", "เส้นแนวโน้มช่วงสั้นกลับมาชี้ขึ้นติดต่อกัน 3 วัน หลังจากลงมาแรง"),
    "none": ("ไม่มีสัญญาณ", "ราคาไม่เข้าเกณฑ์ขาลงของเรา หรือหุ้นแกว่งแรงจนแยกแนวโน้มไม่ออก"),
}
PARTS = {"move": "ราคาขยับผิดปกติ", "volume": "ปริมาณซื้อขาย", "turn": "เพิ่งเปลี่ยนทิศ", "news": "จำนวนสำนักข่าว", "event": "เหตุการณ์สำคัญ", "reach": "ใกล้ตัวผู้ลงทุน"}
MARKETS = ("^GSPC", "^IXIC", "^SOX", "^SET.BK", "^KS11", "^TWII", "^N225", "^HSI")
US_STATS = ("fred.DFEDTARL", "fred.DFEDTARU", "ust.10y", "fred.CPIAUCSL", "fred.UNRATE")
TH_STATS = ("bot.policy_rate", "th.cpi", "px.THB=X")


def signed(value, places=2):
    text = f"{abs(value):,.{places}f}%"
    return "0.00%" if round(value, places) == 0 else ("+" if value > 0 else "−") + text


def tone(value):
    return "up" if round(value, 2) > 0 else "down" if round(value, 2) < 0 else "num"


def day_name(text):
    return thai_date(date.fromisoformat(text[:10]))


def brief(data, symbol, name):
    stock = data["stocks"][symbol]
    state = stocks.group(stock)
    return {
        "symbol": symbol.removesuffix(".BK"), "slug": stocks.slug(symbol), "name": name, "price": f"{stock['last']:,.2f}", "currency": stocks.currency(symbol),
        "move": signed(stock["move"]), "tone": tone(stock["move"]), "state": state, "state_name": STATES[state][0], "below": f"{abs(stock['drawdown']):.0f}%" if stock["drawdown"] < -0.5 else "",
        "days_down": stock["days_down"], "spark": Markup(charts.spark(stock["closes"][-90:])), "day": day_name(stock["day"]),
    }


def names():
    return {symbol: spec["name"] for theme in stocks.themes().values() for symbol, spec in theme["stocks"].items()}


def notes_for(day, symbol):
    return load("stock_notes").get(day, {}).get(symbol, {})


def headline(stock, name):
    state, below = stocks.group(stock), f"{abs(stock['drawdown']):.0f}%"
    if state == "turned_up":
        return f"{name} เริ่มเปลี่ยนทิศ หลังลงมา {below} จากจุดสูงสุด"
    if state == "slowing":
        return f"{name} แรงขายเริ่มชะลอ หลังลงมา {below} จากจุดสูงสุด"
    if state == "falling":
        return f"{name} ยังปรับลง ต่ำกว่าจุดสูงสุด {below}"
    move = "บวก" if stock["move"] > 0 else "ลบ" if stock["move"] < 0 else "ทรงตัว"
    size = f" {abs(stock['move']):.2f}%" if move != "ทรงตัว" else ""
    return f"{name} {move}{size}" + (f" แต่ยังต่ำกว่าจุดสูงสุด {below}" if stock["drawdown"] <= -20 and stock["move"] > 0 else f" และต่ำกว่าจุดสูงสุด {below}" if stock["drawdown"] <= -20 else "")


def tested(data, state):
    result, usual = data["backtest"].get(state), data["backtest"]["ordinary"]
    if state not in ("slowing", "turned_up") or not result:
        return None
    better = result["up"][2] > usual["up"][2]
    return {
        "text": f"ทดสอบกับราคาจริงย้อนหลัง สัญญาณนี้เกิด {result['count']} ครั้ง ราคาสูงขึ้นหลังผ่านไป 20 วันทำการ {result['up'][2]}% ของครั้งทั้งหมด เทียบกับ {usual['up'][2]}% ในวันทั่วไป",
        "verdict": "ต่างจากวันทั่วไปเพียงเล็กน้อย และหุ้นในธีมเดียวกันมักขยับพร้อมกัน จึงใช้อธิบายกราฟเท่านั้น" if better else "ผลไม่ได้ดีกว่าวันทั่วไป จึงใช้อธิบายกราฟเท่านั้น ไม่ได้บอกว่าราคาจะขึ้นต่อ",
        "new_low": f"หลังเกิดสัญญาณ ราคาลงไปทำจุดต่ำใหม่ภายใน 20 วัน {result['new_low']}% ของครั้งทั้งหมด",
    }


def money(value):
    size = abs(value)
    text = f"{size / 1e9:,.2f} พันล้าน" if size >= 1e9 else f"{size / 1e6:,.0f} ล้าน"
    return ("−" if value < 0 else "") + text


def earnings(data, symbol):
    found = data["earnings"].get(symbol)
    if not found or not found["rows"]:
        return None
    rows = []
    for row in found["rows"]:
        growth = (row["value"] / row["before"] - 1) * 100 if row["before"] and row["before"] > 0 else None
        rows.append({"label": row["label"], "period": day_name(row["period"]), "value": money(row["value"]), "growth": signed(growth, 1) if growth is not None else "ไม่มีข้อมูลปีก่อน", "tone": tone(growth or 0)})
    words = [f"{r['label']} {r['value']} เทียบปีก่อน {r['growth']}" for r in rows]
    return {"rows": rows, "currency": found["currency"], "text": f"งวดล่าสุดสิ้นสุด {rows[0]['period']}: " + " และ ".join(words)}


def stats(facts, thai):
    by_key = {f.key: f for f in facts.values() if f.kind != "briefing" and f.status in ("confirmed", "single_source")}
    keys = TH_STATS + ("ust.10y",) if thai else US_STATS
    return [{"label": f.label, "value": display(f), "period": thai_period(f.period), "source": f.source_name, "url": f.source_url, "single": f.status == "single_source"} for f in (by_key.get(k) for k in keys) if f]


def markets(facts):
    by_key = {f.key: f for f in facts.values()}
    rows = []
    for symbol in MARKETS:
        level, move = by_key.get(f"px.{symbol}"), by_key.get(f"mv.{symbol}")
        if level:
            rows.append({"name": level.label, "value": display(level), "move": display(move) if move else "", "tone": tone(float(move.value)) if move else "num", "day": thai_period(level.period), "url": level.source_url})
    return rows


def home(data, day):
    label, book = names(), stocks.themes()
    picks = []
    for pick in data["picks"]:
        symbol, note = pick["symbol"], notes_for(day, pick["symbol"])
        parts = sorted(pick["parts"].items(), key=lambda p: -p[1])
        picks.append(brief(data, symbol, label[symbol]) | {
            "headline": headline(data["stocks"][symbol], label[symbol]), "excerpt": note.get("excerpt") or "ยังไม่พบสาเหตุที่ยืนยันได้ว่าทำไมราคาขยับวันนี้",
            "why": [PARTS[k] for k, v in parts if v][:3], "score": pick["score"], "parts": [(PARTS[k], v) for k, v in parts],
        })
    fresh = [brief(data, s, label[s]) for s in sorted(label) if s in data["stocks"] and stocks.turned(data["stocks"][s]) and data["stocks"][s]["held"] <= 3]
    return {"picks": picks, "fresh": fresh, "tested": tested(data, "turned_up"), "themes": [theme(data, key) for key in book]}


def theme(data, key):
    spec, label = stocks.themes()[key], names()
    found = stocks.breadth(data, spec)
    rows = [brief(data, s, label[s]) for s in found["ranked"]]
    return {
        "key": key, "name": spec["name"], "etf": spec["etf"], "source": spec["source"], "funds": spec["funds"], "note": spec.get("note"), "rows": rows, "median": signed(found["median"]), "tone": tone(found["median"]),
        "up": found["up"], "known": len(rows), "total": found["total"], "missing": [label[s] for s in found["missing"]], "states": [(k, STATES[k][0], found["states"][k]) for k in STATES],
        "mixed": 0 < found["up"] < len(rows),
    }


def stock(data, day, symbol, facts, audience):
    item, label, note = data["stocks"][symbol], names(), notes_for(day, symbol)
    homes = [k for k, t in stocks.themes().items() if symbol in t["stocks"]]
    around = theme(data, homes[0])
    state, parts = stocks.group(item), stocks.split(data, symbol, stocks.themes()[homes[0]]["etf"])
    facts_line = f"ราคาปิด {item['last']:,.2f} {stocks.currency(symbol)} เปลี่ยนแปลง {signed(item['move'])} ในวันที่ {day_name(item['day'])}"
    position = f"ราคาต่ำกว่าจุดสูงสุดในรอบ 120 วันทำการอยู่ {abs(item['drawdown']):.1f}% และผ่านจุดสูงสุดมาแล้ว {item['days_down']} วันทำการ ({day_name(item['peak_day'])})" if item["drawdown"] < -0.5 else "ราคาอยู่ที่หรือใกล้จุดสูงสุดในรอบ 120 วันทำการ"
    if parts:
        rows = [("ตลาดหุ้นสหรัฐฯ โดยรวม", parts["market"]), (f"กลุ่ม{around['name']}", parts["theme"]), ("เฉพาะตัวบริษัท", parts["own"])]
        parts = [(name, signed(value, 1), tone(value)) for name, value in rows]
    depth = None
    if audience == "institutional":
        depth = [("ความชันของแนวโน้ม 15 วัน", f"{item['slope'] * 100:+.2f}% ต่อวัน".replace("-", "−")), ("ความโค้งของแนวโน้ม", f"{item['curvature'] * 100:+.3f}% ต่อวัน²".replace("-", "−")),
                 ("ขนาดการขยับเทียบกับปกติ 60 วัน", f"{item['unusual']:.2f} เท่า"), ("ปริมาณซื้อขายเทียบกับเฉลี่ย 20 วัน", f"{item['volume']:.2f} เท่า" if item["volume"] else "ไม่มีข้อมูล"),
                 ("อยู่ในสถานะนี้มาแล้ว", f"{item['held']} วันทำการ")]
    top = brief(data, symbol, label[symbol])
    return top | {
        "headline": headline(item, label[symbol]), "excerpt": note.get("excerpt", ""), "facts_line": facts_line, "position": position, "state_text": STATES[state][1],
        "chart": Markup(charts.turning(item["closes"], item["peak_day"], f"กราฟราคา {label[symbol]}")), "tested": tested(data, state),
        "why": [e | {"on": thai_date(e["day"])} for e in note.get("why", [])], "today": [e | {"on": thai_date(e["day"])} for e in note.get("today", [])],
        "outlook": note.get("outlook", []), "signs": note.get("signs", []), "split": parts, "earnings": earnings(data, symbol), "stats": stats(facts, symbol.endswith(".BK")),
        "theme": around, "peers": [r for r in around["rows"] if r["slug"] != top["slug"]], "markets": markets(facts), "depth": depth, "picked": any(p["symbol"] == symbol for p in data["picks"]),
        "news": [n | {"on": thai_date(datetime.fromisoformat(n["at"]).date())} for n in data["news"].get(symbol, [])], "quote": f"https://finance.yahoo.com/quote/{symbol}",
    }


def problems(day, secret=()):
    found = []
    for symbol, note in load("stock_notes").get(day, {}).items():
        events = note.get("why", []) + note.get("today", [])
        for event in events:
            if not str(event.get("url", "")).startswith("https://") or not event.get("source") or not isinstance(event.get("day"), date) or event["day"] > day:
                found.append(f"{symbol}: เหตุการณ์ต้องมีวันที่ แหล่งข่าว และลิงก์")
        text = " ".join([note.get("excerpt", ""), *(e["text"] for e in events), *note.get("outlook", []), *note.get("signs", [])])
        found += [f"{symbol}: มีถ้อยคำชี้นำการลงทุน “{p}”" for p in checks.advice(text)] + [f"{symbol}: {p}" for p in checks.leaks(text, secret)]
    return found
