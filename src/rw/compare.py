from concurrent.futures import ThreadPoolExecutor, as_completed
from time import monotonic

from rw import checks, llm, snapshot
from rw.config import load, settings
from rw.db import session
from rw.facts import by_ref, edition_facts, fill
from rw.write import story
from rw.write.common import RULES, fact_list


def attempt(edition, number, spec, rows, provider):
    useful = [f for f in rows if f.key.startswith(tuple(spec["keys"])) and f.status != "conflict" and f.kind not in ("briefing", "reported")]
    facts, (low, high) = by_ref(useful), settings()["lengths"]["retail"]
    prompt = (
        f"เขียนบทวิเคราะห์หนึ่งเรื่อง ตอบคำถามว่า: {spec['question']}\n{story.VOICES['retail']}\n"
        f"ความยาวรวมหลังเติมตัวเลขแล้วต้องอยู่ระหว่าง {low} ถึง {high} คำไทย\n\nข้อเท็จจริง\n{fact_list(useful)}"
    )
    started = monotonic()
    try:
        draft, model = llm.generate(edition, f"compare-{number}", prompt, RULES, story.Draft, provider)
    except Exception as error:
        return {"question": spec["question"], "error": str(error)[:200] or type(error).__name__}
    text = [draft.headline, draft.excerpt, *(b.text for key in story.SECTIONS for b in getattr(draft, key))]
    known = lambda t: all(ref in facts for ref in checks.refs_in(t))
    return {
        "question": spec["question"], "model": model, "seconds": round(monotonic() - started, 1),
        "problems": story.problems_in(draft, "retail", facts), "spelling": checks.suspect_words(" ".join(text)),
        "text": [fill(t, facts) if known(t) else t for t in text],
    }


def run(edition, provider):
    llm._refused.add(settings()["writer"]["models"][-1])
    with session() as db:
        rows = edition_facts(db, edition)[1]
    name, stories = f"compare-{provider}.json", load("test_stories")
    done = {r["question"]: r for r in snapshot.read(edition, name) or [] if "error" not in r}
    waiting = [(n, spec) for n, spec in enumerate(stories, 1) if spec["question"] not in done]
    with ThreadPoolExecutor(settings()["reader"]["parallel"] if provider == "local" else 1) as pool:
        for job in as_completed([pool.submit(attempt, edition, n, spec, rows, provider) for n, spec in waiting]):
            done[job.result()["question"]] = job.result()
            snapshot.write(edition, name, [done[s["question"]] for s in stories if s["question"] in done])
    return [done[s["question"]] for s in stories]
