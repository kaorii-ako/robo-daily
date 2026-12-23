import os
import re
from datetime import date
from types import SimpleNamespace

import pytest

from conftest import client
from rw import daily, video, voice, weekly
from rw import run as morning
from rw.db import Approval, Published, Run, Stage, session

DAY = date(2026, 12, 23)


@pytest.fixture
def quiet(home, monkeypatch):
    monkeypatch.setattr(morning, "alive", lambda: True)
    return []


def stages(calls, broken=()):
    def step(name):
        def work(day, run_id):
            calls.append(name)
            if name in broken:
                raise RuntimeError("source down")
            return {"ok": 1}, []
        return work
    return [(n, step(n)) for n in ("collect", "facts", "stories", "pages")]


def test_a_restart_repeats_only_what_failed(quiet):
    calls, broken = [], ["stories"]
    state, problems = morning.run(DAY, stages=stages(calls, broken), talk=lambda t: None)
    assert state == "short" and "source down" in problems[0] and calls == ["collect", "facts", "stories", "pages"]
    calls.clear()
    assert morning.run(DAY, stages=stages(calls), talk=lambda t: None)[0] == "done" and calls == ["stories", "pages"]
    with session() as db:
        assert db.query(Run).count() == 1 and db.query(Stage).count() == 4


def test_a_dead_source_stops_only_what_needs_it(quiet):
    calls = []
    state, problems = morning.run(DAY, stages=stages(calls, ["collect"]), talk=lambda t: None)
    assert state == "failed" and calls == ["collect"] and len(problems) == 4


def test_the_daily_run_never_approves(quiet):
    morning.run(DAY, stages=stages([]), talk=lambda t: None)
    with session() as db:
        assert db.query(Approval).count() == 0 and db.query(Published).count() == 0


def test_two_runs_cannot_overlap(quiet):
    with morning.alone(), pytest.raises(morning.Busy), morning.alone():
        pass


def test_the_api_and_week_need_login_and_approval(people):
    assert client().get("/api/v1/events", follow_redirects=False).status_code == 303
    viewer = client("ผู้อ่าน")
    assert viewer.get("/api/v1/events").json() == [] and viewer.get("/api/v1/warnings").json() == []
    assert viewer.get(f"/weekly/{DAY}").status_code == 404 and viewer.get("/api/v1/groups/theme_ai").status_code == 404
    assert viewer.get("/review").status_code == 403 and viewer.get("/review/record").status_code == 403


@pytest.mark.parametrize("written, said", [
    ("-0.42%", "ลดลง ศูนย์ จุด สี่ สอง เปอร์เซ็นต์"), ("+3.63%", "เพิ่มขึ้น สาม จุด หก สาม เปอร์เซ็นต์"), ("$93.90", "เก้าสิบสาม จุด เก้า ศูนย์ ดอลลาร์"), ("7,318.07", "เจ็ดพันสามร้อยสิบแปด จุด ศูนย์ เจ็ด"),
    ("23 ธ.ค. 2569", "ยี่สิบสาม ธันวาคม สองพันห้าร้อยหกสิบเก้า"), ("20:30 น.", "ยี่สิบ นาฬิกา สามสิบ นาที"), ("S&P 500", "เอส แอนด์ พี ห้าร้อย"), ("Nasdaq-100", "แนสแด็ก หนึ่งร้อย"), ("Q3", "ไตรมาส สาม"),
    ("1. ธนาคารคงดอกเบี้ย", "เรื่องที่ หนึ่ง ธนาคารคงดอกเบี้ย"), ("พันธบัตรสหรัฐฯ 0.00 จุด", "พันธบัตรสหรัฐ ไม่เปลี่ยนแปลง"), ("เปลี่ยนแปลง +3.63%", "เพิ่มขึ้น สาม จุด หก สาม เปอร์เซ็นต์"),
    ("ยังโต +13% จากปีก่อน", "ยังโต สิบสาม เปอร์เซ็นต์ จากปีก่อน"), ("GDP (สหรัฐฯ)", "จีดีพี สหรัฐ"), ("กองทุน SMH", "กองทุน เอสเอ็มเอช"), ("SET50", "เซ็ต ห้าสิบ"), ("1.00%", "หนึ่ง จุด ศูนย์ ศูนย์ เปอร์เซ็นต์"), ("−1.2%", "ลดลง หนึ่ง จุด สอง เปอร์เซ็นต์"),
])
def test_thai_reading_of_numbers(written, said):
    assert voice.spoken(written) == said


def test_voice_is_off_and_sends_nothing(monkeypatch):
    made = voice.plan(["สวัสดี 1.00%"])
    assert made["characters"] == len("สวัสดี หนึ่ง จุด ศูนย์ ศูนย์ เปอร์เซ็นต์") and made["enabled"] is False
    with pytest.raises(voice.VoiceOff):
        voice.speak(made, post=lambda *a, **k: pytest.fail("sent a paid request"))
    assert voice.request("ก", "v")["model_id"] == "eleven_v4" and voice.request("ก", "v")["settings"] == {"stability": 0.5, "similarity": 0.75, "clone_strength": 0}


PAGE = """<article class="daily"><div class="lead"><h1>ราคาน้ำมันขึ้น<a class="cite" href="#s1">[1]</a></h1></div>
<section class="card summary"><h2>สรุปใน 3 บรรทัด</h2><ol><li>น้ำมัน +3.63%<a class="cite" href="#s1">[1]</a></li></ol></section>
<section class="card"><h2>ตลาด</h2><table class="market"><tbody><tr><th>น้ำมัน</th><td>$93.90</td><td>+3.63%</td><td>22 ธ.ค.</td></tr></tbody></table></section>
<section class="card"><h2>ข่าวสำคัญ</h2><div class="effect"><h3>1. เรื่องแรก</h3><p>ก</p></div><div class="effect"><h3>2. เรื่องที่สอง</h3><p>ข</p></div></section></article>
<ol class="sources"><li id="s1">ราคา <a href="https://x.test">InfoQuest</a></li></ol>"""


def test_the_video_follows_the_page_and_shows_sources():
    made = video.scenes(PAGE, DAY)
    assert [s["title"] for s in made] == ["ราคาน้ำมันขึ้น", "ตลาด", "1. เรื่องแรก", "2. เรื่องที่สอง", "ก่อนจบ"]
    assert made[0]["sources"] == ["InfoQuest"] and "[1]" not in str(made) and made[1]["say"] == ["น้ำมัน +3.63%"] and made[1]["rows"][0][1] == "$93.90"
    assert all(len(s["caption"]) <= 110 and s["seconds"] >= 1.8 for s in video.shots(made))


def test_no_video_before_the_page_is_approved(home):
    with pytest.raises(video.NotApproved):
        video.make(DAY)


def test_the_week_number_belongs_to_the_right_year():
    assert weekly.code(date(2027, 1, 1)) == "2026-W53" and weekly.number(DAY) == 202652


def test_extras_give_way_before_a_story():
    stories = [SimpleNamespace(title_th=str(n)) for n in range(3)]
    size = lambda some, cut: 100 * len(some) + 50 * (2 - len(cut))
    assert daily.fit(size, stories, 400)[1] == [] and daily.fit(size, stories, 350)[1] == ["watch"]
    kept, cut, _, left = daily.fit(size, stories, 250)
    assert len(kept) == 2 and cut == ["watch"] and left == [["2", "หน้าเกิน 250 ตัวอักษร"]]


def test_the_clip_files_hold_the_whole_script_without_symbols():
    made = voice.clips(video.scenes(PAGE, DAY), 3)
    assert [n for c in made for n in c["scenes"]] == list(range(5)) and all(c["text"].strip() for c in made)
    text = " ".join(c["text"] for c in made)
    assert not re.search(r"[A-Za-z0-9%$+−<>\\[\\]():]", text) and "สามจุดหกสาม เปอร์เซ็นต์" in text


def test_captions_follow_the_pauses_in_the_voice():
    ends = voice.align([(10, True), (10, True), (20, True)], 8.0, [(1.3, 0.1), (2.4, 0.5), (4.3, 0.5), (6.0, 0.1)])
    assert ends == (2.4, 4.3, 8.0)
    assert voice.align([(10, False), (10, False)], 4.0, []) == (2.0, 4.0)


def test_a_clip_older_than_its_text_is_refused(home):
    built = {"scenes": video.scenes(PAGE, DAY), "row": SimpleNamespace(content_hash="a")}
    folder, made = voice.export(built, DAY)
    with pytest.raises(voice.VoiceOff, match="ยังไม่มีไฟล์"):
        voice.recorded(built, DAY)
    for clip in made:
        (folder / f"{clip['file']}.mp3").write_bytes(b"x")
    assert len(voice.recorded(built, DAY)) == 3
    built["scenes"][0]["say"] = ["บทใหม่"]
    os.utime(folder / "bua-1.mp3", (1, 1))
    with pytest.raises(voice.VoiceOff, match="เก่ากว่าบท"):
        voice.recorded(built, DAY)
