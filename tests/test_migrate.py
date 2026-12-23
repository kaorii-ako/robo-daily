import sqlite3

import pytest
from sqlalchemy import select

from rw import migrate
from rw.db import Fact, FactInput, Feed, NeedsMigration, Source, Warning, session

OLD = """
CREATE TABLE source (id INTEGER PRIMARY KEY, key VARCHAR, name VARCHAR, licence_status VARCHAR, terms_url VARCHAR);
CREATE TABLE snapshot (id INTEGER PRIMARY KEY, edition_date DATE, started_at DATETIME, finished_at DATETIME, gaps JSON);
CREATE TABLE fact (id INTEGER PRIMARY KEY, snapshot_id INTEGER, ref INTEGER, key VARCHAR, label VARCHAR, kind VARCHAR, value_type VARCHAR, value VARCHAR, unit VARCHAR, previous VARCHAR, period VARCHAR,
  source_name VARCHAR, source_url VARCHAR, published_at DATETIME, formula VARCHAR, inputs JSON, status VARCHAR, moment VARCHAR, section VARCHAR, notes JSON, evidence JSON);
INSERT INTO source VALUES (1, 'fed', 'Federal Reserve', 'demo_only', 'https://example.com');
INSERT INTO snapshot VALUES (1, '2026-12-22', '2026-12-22 05:00:00', '2026-12-22 05:01:00', '[]');
INSERT INTO fact VALUES (7, 1, 1, 'a', 'ดอกเบี้ย', 'observed', 'number', '5.0200', 'pct', NULL, '2026-12-09 ถึง 2026-12-21', 'Federal Reserve', 'https://www.federalreserve.gov/x', NULL, NULL, '[]', 'confirmed', '', '', '[]',
  '[{"url": "https://www.cnbc.com/y", "source": "CNBC", "agrees": "no"}, {"url": null, "source": "z", "agrees": "yes"}]');
INSERT INTO fact VALUES (9, 1, 2, 'b', 'ตัวอย่าง', 'hypothetical', 'text', 'ข้อความ', '', NULL, 'ตัวอย่างสมมติระยะหนึ่งปี', 'ระบบ', NULL, NULL, 'x', '[1]', 'unverified', '', '', '[]', '[]');
"""


def test_old_database_moves_without_loss(home):
    with sqlite3.connect(home / "rw.sqlite") as old:
        old.executescript(OLD)
    with pytest.raises(NeedsMigration):
        session()
    backup, report = migrate.run()
    assert ("source", "feed", 1, 1) in report and ("fact", "fact", 2, 2) in report and backup.exists()
    with session() as db:
        first, second = db.scalars(select(Fact).order_by(Fact.id))
        assert (first.id, first.value, first.value_number, first.value_text, first.as_of) == (7, "5.0200", 5.02, None, "2026-12-21")
        assert (second.id, second.value_text, second.value_number, second.as_of) == (9, "ข้อความ", None, "2026-12-22")
        assert db.scalar(select(Feed.name)) == "Federal Reserve"
        assert [(i.fact_id, i.input_id) for i in db.scalars(select(FactInput))] == [(9, 7)]
        assert {(s.url, s.tier) for s in db.scalars(select(Source))} == {("https://www.federalreserve.gov/x", 1), ("https://www.cnbc.com/y", 2)}
    with sqlite3.connect(backup) as kept:
        assert kept.execute("SELECT count(*) FROM fact").fetchone() == (2,)
    with pytest.raises(LookupError):
        migrate.run()


def test_old_warnings_become_superseded_not_closed(home):
    with session() as db:
        db.connection()
    path = home / "rw.sqlite"
    with sqlite3.connect(path) as old:
        old.executescript("""
            PRAGMA foreign_keys = OFF;
            DROP TABLE warning; DROP TABLE fact_input; DROP TABLE status_check; DROP TABLE day;
            CREATE TABLE warning (id INTEGER PRIMARY KEY, event_id INTEGER, chain_id INTEGER, node VARCHAR, horizon VARCHAR, version INTEGER, level VARCHAR, reasons_json JSON, opened_at VARCHAR, review_by VARCHAR, closed_at VARCHAR, close_reason_th VARCHAR);
            INSERT INTO event (id, slug, title_th, summary_th, event_type, first_seen, verified_at, legal_status, outcome, condition_th, persistence_months, material_score, score_json, details_json, view_th, version, input_hash)
              VALUES (1, 'x', 'x', 'x', 'law', '2026-12-21', '2026-12-21', 'passed', 'pending', 'x', 1, 1, '{}', '{}', '', 2, 'x');
            INSERT INTO chain (id, event_id, horizon, branch, version, created_at) VALUES (1, 1, '3-12m', 1, 1, 'x'), (2, 1, '3-12m', 1, 2, 'x');
            INSERT INTO warning VALUES (1, 1, 1, 'a', '3-12m', 1, 'watch', '[]', '2026-12-21', '2027-01-20', '2026-12-22', 'ข้อมูลเปลี่ยน'), (2, 1, 2, 'a', '3-12m', 2, 'watch', '[]', '2026-12-22', '2027-01-21', NULL, NULL);
            PRAGMA user_version = 2;
        """)
    migrate.run()
    with session() as db:
        assert [(w.state, w.superseded_by) for w in db.scalars(select(Warning).order_by(Warning.id))] == [("superseded", 2), ("open", None)]
