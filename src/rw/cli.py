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


def serve(args):
    import uvicorn

    uvicorn.run("rw.web:app", host="127.0.0.1", port=args.port)


def main():
    parser = argparse.ArgumentParser(prog="rw")
    parser.add_argument("--date", type=date.fromisoformat, default=config.today())
    commands = parser.add_subparsers(required=True)
    commands.add_parser("collect").set_defaults(run=collect)
    command = commands.add_parser("facts")
    command.add_argument("--skip-news", action="store_true")
    command.set_defaults(run=facts)
    command = commands.add_parser("write")
    command.add_argument("what", choices=["briefing", "stories"])
    command.add_argument("--audience", choices=["retail", "institutional"])
    command.add_argument("--replay", action="store_true")
    command.set_defaults(run=write)
    command = commands.add_parser("serve")
    command.add_argument("--port", type=int, default=8000)
    command.set_defaults(run=serve)
    args = parser.parse_args()
    try:
        sys.exit(args.run(args) or 0)
    except (WriterFailed, LookupError, EditionLocked) as error:
        sys.exit(f"ทำไม่สำเร็จ: {error}")
