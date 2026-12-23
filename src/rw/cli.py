import argparse
import json
import sys
from datetime import date

from rw import config
from rw.db import NeedsMigration
from rw.groups import Blocked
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


def migrate(args):
    from rw.migrate import run

    backup, report = run()
    for old, new, before, after in report:
        print(f"{old:12} -> {new:12} ก่อน {before:6} หลัง {after:6}")
    print("สำเนาฐานข้อมูลเดิม:", backup)


def event(args):
    from pathlib import Path

    from rw import events
    from rw.db import session

    with session() as db:
        saved, changed = events.load_folder(db, Path(args.folder))
        print(f"{saved.slug} รุ่น {saved.version} {'บันทึกแล้ว' if changed else 'ไม่มีอะไรเปลี่ยน'}")
        for line in events.explain(db, saved):
            print(line)


def recheck(args):
    from pathlib import Path

    from rw.db import session
    from rw.recheck import run

    with session() as db:
        found = run(db, Path(args.folder))
        print(f"ตรวจเมื่อ {found.checked_at}:", "สถานะเหมือนเดิม" if found.same else "สถานะเปลี่ยน")
        for line in found.found:
            print("  ", line)
        return 0 if found.same else 2


def stories(args):
    from rw import stories as pipeline

    with timed("stories", args.date):
        reports, other, notes = pipeline.run(args.date, f"{args.date}-{args.edition}", args.only)
    for r in reports:
        print(f"{r['name']}: {r['state']} | พบ {r['found']} ข่าว อ่าน {r.get('read', 0)} | เก็บ {len(r.get('kept', []))} ตัด {len(r.get('rejected', []))} | คะแนน {r.get('score', '-')} | {r.get('slug') or r.get('why')}")
    print(f"ข่าวที่ไม่เข้ากลุ่มใด {len(other)} ข่าว")
    for line in notes:
        print("  ", line)


def daily(args):
    from rw.run import Busy, run

    try:
        state, _ = run(args.date, args.edition)
    except Busy as error:
        raise LookupError(str(error)) from error
    return {"done": 0, "short": 2, "failed": 1}[state]


def past(args):
    from rw import past as cases
    from rw.config import load
    from rw.db import PastSet, session

    with session() as db:
        for key in load("past_events"):
            if not db.query(PastSet).filter_by(key=key).count():
                cases.save(db, key)
            cases.calculate(db, key)
        for found in cases.shown(db):
            print(found["title"], found["count"], "เหตุการณ์ บันทึกกติกาเมื่อ", found["saved_at"])


def backtest(args):
    from rw import trend
    from rw.db import session

    with session() as db:
        made = trend.backtest(db)
        print("แบ่งช่วงที่", made.split_on, "ผลช่วงใหม่:", made.result_json["newest"])
        print("ดีกว่าเกณฑ์เปรียบเทียบ" if made.result_json["beats"] else "ไม่ดีกว่าเกณฑ์เปรียบเทียบ ใช้ภายในทีมเท่านั้น")


def amend(args):
    from rw import events
    from rw.db import session

    with session() as db:
        print("แก้", events.amend(db, args.slug, args.old, args.new, args.why, args.date), "จุด")


def site(args):
    from rw.site import build

    folder, made = build(args.date)
    print(folder, *made, sep="\n")


def demo(args):
    from rw.demo import make

    folder, done = make(args.date)
    for path, passed in done:
        print("อนุมัติทดสอบแล้ว" if passed else "ไม่ผ่าน", path)
    print("สำเนาทดสอบอยู่ที่", folder, "ฐานข้อมูลจริงไม่ถูกแก้")
    return 0 if all(p for _, p in done) else 2


def video(args):
    from rw.video import make

    print(make(args.date, args.voice, args.public))


def voice(args):
    from rw.video import script_for

    made = script_for(args.date)
    if args.export:
        from rw.voice import export

        folder, clips = export(made, args.date)
        for clip in clips:
            print(folder / f"{clip['file']}.txt", clip["characters"], "ตัวอักษร")
        return
    print(json.dumps({k: v for k, v in made["voice"].items() if k != "segments"}, ensure_ascii=False, indent=1))


def experts(args):
    from rw.db import session
    from rw.experts import load_file

    with session() as db:
        saved, refused = load_file(db)
    print(f"บันทึกมุมมองผู้เชี่ยวชาญใหม่หรือที่เปลี่ยน {saved} รายการ")
    for problem in refused:
        print("  ไม่รับ:", problem)
    return 2 if refused else 0


def user(args):
    from getpass import getpass

    from rw.accounts import add_user
    from rw.db import session

    password = getpass("รหัสผ่าน (อย่างน้อย 12 ตัวอักษร): ")
    if password != getpass("พิมพ์อีกครั้ง: "):
        raise LookupError("รหัสผ่านสองครั้งไม่ตรงกัน")
    with session() as db:
        add_user(db, args.name, password, args.role)
    print(f"เพิ่มผู้ใช้ {args.name} สิทธิ์ {args.role} แล้ว")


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
    commands.add_parser("migrate").set_defaults(run=migrate)
    command = commands.add_parser("event")
    command.add_argument("folder")
    command.set_defaults(run=event)
    command = commands.add_parser("recheck")
    command.add_argument("folder")
    command.set_defaults(run=recheck)
    commands.add_parser("experts").set_defaults(run=experts)
    command = commands.add_parser("stories")
    command.add_argument("--only", nargs="*")
    command.add_argument("--edition", default="morning")
    command.set_defaults(run=stories)
    command = commands.add_parser("daily")
    command.add_argument("--edition", default="morning")
    command.set_defaults(run=daily)
    commands.add_parser("past").set_defaults(run=past)
    commands.add_parser("backtest").set_defaults(run=backtest)
    command = commands.add_parser("amend")
    for name in ("slug", "old", "new", "why"):
        command.add_argument(name)
    command.set_defaults(run=amend)
    commands.add_parser("demo").set_defaults(run=demo)
    commands.add_parser("site").set_defaults(run=site)
    command = commands.add_parser("video")
    command.add_argument("--voice", choices=["mock", "clips", "api"], default="mock")
    command.add_argument("--public", action="store_true")
    command.set_defaults(run=video)
    command = commands.add_parser("voice")
    command.add_argument("--export", action="store_true")
    command.set_defaults(run=voice)
    command = commands.add_parser("user")
    command.add_argument("name")
    command.add_argument("--role", choices=["viewer", "reviewer", "admin"], default="reviewer")
    command.set_defaults(run=user)
    command = commands.add_parser("serve")
    command.add_argument("--port", type=int, default=8000)
    command.set_defaults(run=serve)
    args = parser.parse_args()
    try:
        sys.exit(args.run(args) or 0)
    except (WriterFailed, LookupError, EditionLocked, FileNotFoundError, NeedsMigration, Blocked) as error:
        sys.exit(f"ทำไม่สำเร็จ: {error}")
