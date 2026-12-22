import argparse
import sys
from datetime import date

from rw import config
from rw.facts import EditionLocked
from rw.llm import WriterFailed
from rw.timing import timed


def collect(args):
    from rw import snapshot

    with timed("collect", args.date):
        content = snapshot.collect(args.date)
    print(f"{len(content['observations'])} ตัวเลข, {len(content['articles'])} ข่าว, {len(content['points'])} จุดข้อมูล")
    print("สถานะ:", content["sources"])
    for gap in content["gaps"]:
        print("  ช่องว่าง:", gap)
    return 2 if content["gaps"] else 0


def brief(args):
    from pathlib import Path

    from rw.brief import load_text

    parsed = load_text(Path(args.file).read_text(encoding="utf-8"), args.date)
    print(f"ฉบับ {parsed['edition']}: {len(parsed['claims'])} รายการ, ใช้ภายในเท่านั้น {len(parsed['internal'])}, อ่านไม่ครบ {len(parsed['unread'])}")
    for item in parsed["unread"]:
        print("  อ่านไม่ครบ:", item["text"][:80], "|", item["reason"])
    return 2 if parsed["unread"] else 0


def facts(args):
    from rw import extract
    from rw.facts import store

    if not args.skip_news:
        with timed("read_news", args.date):
            extract.run(args.date)
    with timed("facts", args.date):
        count, gaps = store(args.date)
    print(f"บันทึกข้อเท็จจริง {count} รายการ ช่องว่าง {len(gaps)} รายการ")
    return 2 if gaps else 0


def write(args):
    from rw.write import briefing, story

    failed, provider = [], "fixture" if args.replay else None
    with timed(f"write_{args.what}", args.date):
        if args.what == "briefing":
            failed = briefing.write(args.date, provider)
        else:
            for audience in [args.audience] if args.audience else ["retail", "institutional"]:
                failed += story.write(args.date, audience, provider)
    for problem in failed:
        print("  ไม่ผ่าน:", problem)
    return 2 if failed else 0


def compare(args):
    from rw.compare import run

    with timed(f"compare_{args.provider}", args.date):
        results = run(args.date, args.provider)
    for number, result in enumerate(results, 1):
        print(number, result.get("model", ""), result.get("seconds", ""), result.get("error") or result["problems"] or "ผ่าน")


def stocks(args):
    from rw.stocks import collect

    with timed("stocks", args.date):
        data = collect(args.date)
    print(f"หุ้น {len(data['stocks'])} ตัว ข้อมูลไม่พอ {data['missing']}")
    for pick in data["picks"]:
        print(" ", pick["symbol"], pick["score"], pick["parts"])
    print("ผลทดสอบย้อนหลัง:", data["backtest"])


def export(args):
    from pathlib import Path

    from rw.export import run

    print("ส่งออกแล้ว:", ", ".join(run(args.date, Path(args.folder))))


def serve(args):
    import uvicorn

    uvicorn.run("rw.web:app", host="127.0.0.1", port=args.port)


def main():
    parser = argparse.ArgumentParser(prog="rw")
    parser.add_argument("--date", type=date.fromisoformat, default=config.today())
    commands = parser.add_subparsers(required=True)
    commands.add_parser("collect").set_defaults(run=collect)
    command = commands.add_parser("brief")
    command.add_argument("file")
    command.set_defaults(run=brief)
    command = commands.add_parser("facts")
    command.add_argument("--skip-news", action="store_true")
    command.set_defaults(run=facts)
    command = commands.add_parser("write")
    command.add_argument("what", choices=["briefing", "stories"])
    command.add_argument("--audience", choices=["retail", "institutional"])
    command.add_argument("--replay", action="store_true")
    command.set_defaults(run=write)
    command = commands.add_parser("compare")
    command.add_argument("provider", choices=["local", "gemini"])
    command.set_defaults(run=compare)
    commands.add_parser("stocks").set_defaults(run=stocks)
    command = commands.add_parser("export")
    command.add_argument("folder")
    command.set_defaults(run=export)
    command = commands.add_parser("serve")
    command.add_argument("--port", type=int, default=8000)
    command.set_defaults(run=serve)
    args = parser.parse_args()
    try:
        sys.exit(args.run(args) or 0)
    except (WriterFailed, LookupError, EditionLocked, FileNotFoundError) as error:
        sys.exit(f"ทำไม่สำเร็จ: {error}")
