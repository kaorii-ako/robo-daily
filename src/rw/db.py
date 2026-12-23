import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import DDL, JSON, CheckConstraint, Computed, ForeignKey, String, UniqueConstraint, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, validates

from rw.config import data_dir

LICENCES = ("cleared", "demo_only", "unknown")
FACT_KINDS = ("observed", "reported", "calculated", "hypothetical", "briefing")
FACT_STATUSES = ("confirmed", "single_source", "conflict", "unverified")
STATUSES = ("draft", "reviewed", "approved", "published")
STORY_KINDS = ("equity_th", "equity_us", "fund", "theme")
AUDIENCES = ("retail", "institutional")
VERSION = 4
PRICE_TYPES = ("settlement", "official_close", "reference", "delayed", "live")
FINAL = ("settlement", "official_close", "reference")
MEASURES = ("price_level", "price_gain", "total_return", "growth")
LEGAL = ("proposed", "passed_one", "passed", "signed", "in_force", "not_applicable", "reversed", "failed")
OUTCOMES = ("not_applicable", "pending", "signed", "unsigned_law", "vetoed", "overridden", "died_unsigned")
DIRECTIONS = ("negative", "positive", "unclear")
CONFIDENCE = ("low", "medium", "high")
WARNINGS = ("none", "watch", "caution", "elevated")
HORIZONS = ("3-12m", "1-3y")
STATES = ("open", "superseded", "closed")
ITEMS = ("event", "text", "day", "group", "week", "video")
ROLES = ("viewer", "reviewer", "admin")


def one_of(column, values):
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})", name=f"{column}_allowed")


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


def last_date(period):
    return (re.findall(r"\d{4}-\d{2}(?:-\d{2})?", period or "") or [period])[-1]


class Feed(Base):
    __tablename__ = "feed"
    __table_args__ = (one_of("licence_status", LICENCES),)
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(unique=True)
    licence_status: Mapped[str] = mapped_column(default="demo_only")
    terms_url: Mapped[str]


class Source(Base):
    __tablename__ = "source"
    __table_args__ = (one_of("licence_status", LICENCES), CheckConstraint("tier IN (1, 2, 3)", name="tier_allowed"), CheckConstraint("url LIKE 'http://%' OR url LIKE 'https://%'", name="url_is_web"))
    id: Mapped[int] = mapped_column(primary_key=True)
    publisher: Mapped[str]
    title: Mapped[str] = mapped_column(default="")
    url: Mapped[str] = mapped_column(unique=True)
    tier: Mapped[int]
    owner_group: Mapped[str | None]
    origin: Mapped[str | None]
    published_at: Mapped[str | None]
    fetched_at: Mapped[str]
    licence_status: Mapped[str] = mapped_column(default="demo_only")


class Snapshot(Base):
    __tablename__ = "snapshot"
    id: Mapped[int] = mapped_column(primary_key=True)
    edition_date: Mapped[date] = mapped_column(unique=True)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    gaps: Mapped[list] = mapped_column(default=list)


class PricePoint(Base):
    __tablename__ = "price_point"
    __table_args__ = (UniqueConstraint("series", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    series: Mapped[str] = mapped_column(index=True)
    day: Mapped[date]
    value: Mapped[float]
    volume: Mapped[float | None]


class Article(Base):
    __tablename__ = "article"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(unique=True)
    headline: Mapped[str]
    source_key: Mapped[str]
    published_at: Mapped[datetime]
    event_group: Mapped[str | None]


class Fact(Base):
    __tablename__ = "fact"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "ref"),
        one_of("kind", FACT_KINDS),
        one_of("status", FACT_STATUSES),
        CheckConstraint("value_type IN ('number', 'text', 'date')", name="value_type_allowed"),
        CheckConstraint("kind NOT IN ('observed','reported') OR source_url IS NOT NULL", name="source_url_required"),
        CheckConstraint("kind != 'reported' OR published_at IS NOT NULL", name="published_at_required"),
        CheckConstraint("kind NOT IN ('calculated','hypothetical') OR formula IS NOT NULL", name="formula_required"),
        one_of("price_type", PRICE_TYPES),
        CheckConstraint("price_type IS NULL OR length(trim(price_time)) > 0", name="price_time_required"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("snapshot.id"), index=True)
    ref: Mapped[int | None]
    key: Mapped[str] = mapped_column(index=True)
    label: Mapped[str]
    statement: Mapped[str] = mapped_column(default=lambda row: row.get_current_parameters()["label"])
    kind: Mapped[str]
    value_type: Mapped[str]
    value: Mapped[str] = mapped_column(String(300))
    value_text: Mapped[str | None] = mapped_column(Computed("CASE value_type WHEN 'text' THEN value END", persisted=False))
    value_number: Mapped[float | None] = mapped_column(Computed("CASE value_type WHEN 'number' THEN CAST(value AS REAL) END", persisted=False))
    value_date: Mapped[str | None] = mapped_column(Computed("CASE value_type WHEN 'date' THEN value END", persisted=False))
    unit: Mapped[str] = mapped_column(default="")
    previous: Mapped[str | None]
    period: Mapped[str]
    as_of: Mapped[str] = mapped_column(default=lambda row: last_date(row.get_current_parameters()["period"]))
    source_name: Mapped[str]
    source_url: Mapped[str | None]
    published_at: Mapped[datetime | None]
    formula: Mapped[str | None]
    inputs: Mapped[list] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(default="unverified")
    moment: Mapped[str] = mapped_column(default="")
    section: Mapped[str] = mapped_column(default="")
    notes: Mapped[list] = mapped_column(default=list)
    evidence: Mapped[list] = mapped_column(default=list)
    price_type: Mapped[str | None]
    price_time: Mapped[str | None]
    change: Mapped[str | None]
    caveat: Mapped[str | None]

    @validates("value")
    def _value(self, _, value):
        if not str(value).strip() or len(str(value)) > 300:
            raise ValueError("Fact.value must hold 1 to 300 characters")
        return str(value)

    @validates("value_type")
    def _value_type(self, _, value_type):
        if value_type not in ("number", "date", "text"):
            raise ValueError("Fact.value_type is unknown")
        return value_type

    def number(self):
        try:
            return Decimal(self.value)
        except InvalidOperation as error:
            raise ValueError(f"fact {self.ref} is not a number") from error


class Item:
    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(default="draft")
    failed_checks: Mapped[list] = mapped_column(default=list)


class Story(Base):
    __tablename__ = "story"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "rank"),
        one_of("kind", STORY_KINDS),
        CheckConstraint("rank BETWEEN 1 AND 5", name="rank_range"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshot.id"))
    rank: Mapped[int]
    kind: Mapped[str]
    question: Mapped[str]
    tickers: Mapped[list] = mapped_column(default=list)
    chart: Mapped[str | None]


class Text(Item, Base):
    __tablename__ = "text"
    __table_args__ = (
        UniqueConstraint("story_id", "audience"),
        one_of("audience", AUDIENCES),
        one_of("status", STATUSES),
    )
    story_id: Mapped[int] = mapped_column(ForeignKey("story.id"))
    audience: Mapped[str]
    headline: Mapped[str]
    excerpt: Mapped[str]
    word_count: Mapped[int]
    body: Mapped[dict]
    view: Mapped[list] = mapped_column(default=list)
    model: Mapped[str]


class Briefing(Item, Base):
    __tablename__ = "briefing"
    __table_args__ = (one_of("status", STATUSES),)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshot.id"))
    edition_date: Mapped[date] = mapped_column(unique=True)
    bottom_line: Mapped[list]
    market_status: Mapped[list]
    sections: Mapped[list]
    model: Mapped[str]

    @validates("sections")
    def _sections(self, _, sections):
        if len(sections) != 12:
            raise ValueError("Briefing.sections must hold exactly 12 sections")
        return sections


class FactSource(Base):
    __tablename__ = "fact_source"
    __table_args__ = (CheckConstraint("supports IN (0, 1)", name="supports_allowed"),)
    fact_id: Mapped[int] = mapped_column(ForeignKey("fact.id"), primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"), primary_key=True)
    supports: Mapped[int]


class FactInput(Base):
    __tablename__ = "fact_input"
    __table_args__ = (CheckConstraint("fact_id != input_id", name="not_its_own_input"),)
    fact_id: Mapped[int] = mapped_column(ForeignKey("fact.id"), primary_key=True)
    input_id: Mapped[int] = mapped_column(ForeignKey("fact.id"), primary_key=True)


class Event(Base):
    __tablename__ = "event"
    __table_args__ = (one_of("legal_status", LEGAL), one_of("outcome", OUTCOMES))
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(unique=True)
    title_th: Mapped[str]
    summary_th: Mapped[str]
    event_type: Mapped[str]
    first_seen: Mapped[str]
    verified_at: Mapped[str]
    legal_status: Mapped[str]
    outcome: Mapped[str]
    condition_th: Mapped[str] = mapped_column(default="")
    received_on: Mapped[str | None]
    persistence_months: Mapped[int]
    material_score: Mapped[float]
    score_json: Mapped[dict]
    details_json: Mapped[dict]
    view_th: Mapped[str] = mapped_column(default="")
    version: Mapped[int]
    input_hash: Mapped[str]


class EventFact(Base):
    __tablename__ = "event_fact"
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id"), primary_key=True)
    fact_id: Mapped[int] = mapped_column(ForeignKey("fact.id"), primary_key=True)


class StatusCheck(Base):
    __tablename__ = "status_check"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id"), index=True)
    checked_at: Mapped[str]
    same: Mapped[bool]
    found: Mapped[list] = mapped_column(default=list)


class EventPart(Base):
    __tablename__ = "event_part"
    __table_args__ = (UniqueConstraint("event_id", "position"), one_of("legal_status", LEGAL))
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id"))
    position: Mapped[int]
    name_th: Mapped[str]
    start_th: Mapped[str]
    legal_status: Mapped[str]
    days_after_law: Mapped[int]
    extra_days: Mapped[int] = mapped_column(default=0)
    starts_on: Mapped[str | None]
    fact_id: Mapped[int] = mapped_column(ForeignKey("fact.id"))


class Weight(Base):
    __tablename__ = "weight"
    __table_args__ = (UniqueConstraint("fund", "symbol", "as_of"), CheckConstraint("weight BETWEEN 0 AND 1", name="weight_range"))
    id: Mapped[int] = mapped_column(primary_key=True)
    fund: Mapped[str]
    symbol: Mapped[str]
    name: Mapped[str]
    weight: Mapped[float]
    as_of: Mapped[str]
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))


class Chain(Base):
    __tablename__ = "chain"
    __table_args__ = (UniqueConstraint("event_id", "horizon", "version", "branch"), one_of("horizon", HORIZONS))
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id"))
    horizon: Mapped[str]
    version: Mapped[int]
    created_at: Mapped[str]
    branch: Mapped[int] = mapped_column(default=1)


class ChainLink(Base):
    __tablename__ = "chain_link"
    __table_args__ = (
        UniqueConstraint("chain_id", "position"), CheckConstraint("position BETWEEN 1 AND 3", name="position_range"),
        one_of("direction", DIRECTIONS), one_of("kind", ("fact", "supported", "inference")),
        one_of("link_confidence", CONFIDENCE), one_of("chain_confidence", CONFIDENCE),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    chain_id: Mapped[int] = mapped_column(ForeignKey("chain.id"))
    position: Mapped[int]
    from_node: Mapped[str]
    to_node: Mapped[str]
    direction: Mapped[str]
    kind: Mapped[str]
    mechanism_th: Mapped[str]
    counter_reason_th: Mapped[str]
    disproved_by_th: Mapped[str]
    link_confidence: Mapped[str]
    chain_confidence: Mapped[str]
    inputs_json: Mapped[dict]


class LinkEvidence(Base):
    __tablename__ = "link_evidence"
    __table_args__ = (one_of("role", ("primary", "secondary", "exposure", "analog", "contrary")),)
    link_id: Mapped[int] = mapped_column(ForeignKey("chain_link.id"), primary_key=True)
    fact_id: Mapped[int] = mapped_column(ForeignKey("fact.id"), primary_key=True)
    role: Mapped[str] = mapped_column(primary_key=True)


class Warning(Base):
    __tablename__ = "warning"
    __table_args__ = (
        UniqueConstraint("event_id", "node", "horizon", "version"), one_of("level", WARNINGS), one_of("state", STATES),
        CheckConstraint("(state = 'open') = (ended_at IS NULL)", name="ended_when_not_open"),
        CheckConstraint("state != 'closed' OR length(trim(end_reason_th)) > 0", name="close_reason_required"),
        CheckConstraint("(state = 'superseded') = (superseded_by IS NOT NULL)", name="new_version_required"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id"))
    chain_id: Mapped[int] = mapped_column(ForeignKey("chain.id"))
    node: Mapped[str]
    horizon: Mapped[str]
    version: Mapped[int]
    level: Mapped[str]
    reasons_json: Mapped[list]
    opened_at: Mapped[str]
    review_by: Mapped[str]
    state: Mapped[str] = mapped_column(default="open")
    superseded_by: Mapped[int | None]
    ended_at: Mapped[str | None]
    end_reason_th: Mapped[str | None]


class ExpertView(Base):
    __tablename__ = "expert_view"
    __table_args__ = (one_of("stance", ("positive", "neutral", "cautious")), one_of("measure", MEASURES), CheckConstraint("forecast IS NULL OR (measure IS NOT NULL AND forecast_period IS NOT NULL)", name="forecast_needs_measure"), one_of("retail_status", ("cleared", "team_only")), CheckConstraint("retail_status != 'cleared' OR cleared_by IS NOT NULL", name="clearing_person_required"))
    id: Mapped[int] = mapped_column(primary_key=True)
    firm: Mapped[str]
    unit: Mapped[str]
    author: Mapped[str | None]
    node: Mapped[str]
    stance: Mapped[str]
    horizon: Mapped[str | None]
    summary_th: Mapped[str]
    published_at: Mapped[str]
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    retail_status: Mapped[str] = mapped_column(default="team_only")
    still_current: Mapped[bool] = mapped_column(default=False)
    cleared_by: Mapped[str | None]
    cleared_at: Mapped[str | None]
    measure: Mapped[str | None]
    forecast: Mapped[str | None]
    forecast_period: Mapped[str | None]


class Day(Base):
    __tablename__ = "day"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[str] = mapped_column(unique=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshot.id"))
    event_ids: Mapped[list] = mapped_column(default=list)
    left_out: Mapped[list] = mapped_column(default=list)
    view_th: Mapped[str] = mapped_column(default="")
    view_by: Mapped[str | None]
    view_at: Mapped[str | None]


class Claim(Base):
    __tablename__ = "claim"
    __table_args__ = (
        one_of("direction", DIRECTIONS), one_of("confidence", CONFIDENCE), one_of("warning_level", WARNINGS),
        CheckConstraint("json_valid(chain_json) AND json_array_length(chain_json) > 0", name="chain_copy_required"),
        CheckConstraint("length(trim(approved_by)) > 0", name="approver_required"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    chain_id: Mapped[int] = mapped_column(ForeignKey("chain.id"))
    node: Mapped[str]
    direction: Mapped[str]
    confidence: Mapped[str]
    warning_level: Mapped[str]
    text_th: Mapped[str]
    condition_th: Mapped[str] = mapped_column(default="")
    benchmark: Mapped[str | None]
    neutral_band_json: Mapped[dict]
    base_rate_json: Mapped[dict]
    chain_json: Mapped[list]
    published_at: Mapped[str]
    approved_by: Mapped[str]
    content_hash: Mapped[str]
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("claim.id"))


class ClaimResult(Base):
    __tablename__ = "claim_result"
    __table_args__ = (CheckConstraint("weeks IN (4, 13, 26, 52, 104, 156)", name="weeks_allowed"), one_of("outcome", ("right", "wrong", "unclear", "no_data")))
    claim_id: Mapped[int] = mapped_column(ForeignKey("claim.id"), primary_key=True)
    weeks: Mapped[int] = mapped_column(primary_key=True)
    node_return: Mapped[float | None]
    benchmark_return: Mapped[float | None]
    relative_return: Mapped[float | None]
    outcome: Mapped[str]
    checked_at: Mapped[str]


class User(Base):
    __tablename__ = "user"
    __table_args__ = (one_of("role", ROLES), CheckConstraint("length(trim(username)) > 0", name="username_required"))
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]


class LoginSession(Base):
    __tablename__ = "login_session"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"))
    csrf: Mapped[str]
    expires_at: Mapped[str]


class Approval(Base):
    __tablename__ = "approval"
    __table_args__ = (one_of("item_type", ITEMS), CheckConstraint("length(trim(label)) > 0", name="label_required"))
    id: Mapped[int] = mapped_column(primary_key=True)
    item_type: Mapped[str]
    item_id: Mapped[int]
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"))
    label: Mapped[str]
    approved_at: Mapped[str]
    content_hash: Mapped[str]


class Published(Base):
    __tablename__ = "published"
    __table_args__ = (one_of("item_type", ITEMS), UniqueConstraint("item_type", "item", "version"), CheckConstraint("version = 1 OR (supersedes_id IS NOT NULL AND length(trim(note_th)) > 0)", name="correction_note_required"))
    id: Mapped[int] = mapped_column(primary_key=True)
    item_type: Mapped[str]
    item: Mapped[str]
    version: Mapped[int]
    title_th: Mapped[str]
    bodies_json: Mapped[dict]
    facts_json: Mapped[list]
    detail_json: Mapped[dict]
    content_hash: Mapped[str]
    approval_id: Mapped[int] = mapped_column(ForeignKey("approval.id"))
    published_at: Mapped[str]
    note_th: Mapped[str | None]
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("published.id"))


class MechanismCheck(Base):
    __tablename__ = "mechanism_check"
    __table_args__ = (one_of("happened", ("yes", "no", "unclear")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claim.id"), index=True)
    happened: Mapped[str]
    note_th: Mapped[str]
    checked_by: Mapped[str]
    checked_at: Mapped[str]


class PastSet(Base):
    __tablename__ = "past_set"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    title_th: Mapped[str]
    rule_json: Mapped[dict]
    saved_at: Mapped[str]


class PastCase(Base):
    __tablename__ = "past_case"
    __table_args__ = (UniqueConstraint("set_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    set_id: Mapped[int] = mapped_column(ForeignKey("past_set.id"))
    key: Mapped[str]
    name_th: Mapped[str]
    public_at: Mapped[str]
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    alongside_th: Mapped[str] = mapped_column(default="")
    removed_reason: Mapped[str | None]
    removed_by: Mapped[str | None]


class PastReturn(Base):
    __tablename__ = "past_return"
    case_id: Mapped[int] = mapped_column(ForeignKey("past_case.id"), primary_key=True)
    node: Mapped[str] = mapped_column(primary_key=True)
    days: Mapped[int] = mapped_column(primary_key=True)
    starts_on: Mapped[str]
    ends_on: Mapped[str]
    node_return: Mapped[float]
    benchmark: Mapped[str | None]
    benchmark_return: Mapped[float | None]
    computed_at: Mapped[str]


class Trend(Base):
    __tablename__ = "trend"
    node: Mapped[str] = mapped_column(primary_key=True)
    week: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[str]
    detail_json: Mapped[dict]
    computed_at: Mapped[str]


class TrendTest(Base):
    __tablename__ = "trend_test"
    __table_args__ = (UniqueConstraint("settings_hash"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    settings_hash: Mapped[str]
    settings_json: Mapped[dict]
    split_on: Mapped[str]
    result_json: Mapped[dict]
    made_at: Mapped[str]


class Run(Base):
    __tablename__ = "run"
    __table_args__ = (one_of("state", ("running", "done", "short", "failed")),)
    id: Mapped[str] = mapped_column(primary_key=True)
    started_at: Mapped[str]
    finished_at: Mapped[str | None]
    state: Mapped[str]
    problems: Mapped[list] = mapped_column(default=list)


class Stage(Base):
    __tablename__ = "stage"
    __table_args__ = (one_of("state", ("running", "done", "failed", "skipped")),)
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id"), primary_key=True)
    name: Mapped[str] = mapped_column(primary_key=True)
    input_hash: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[str]
    started_at: Mapped[str]
    seconds: Mapped[float | None]
    model: Mapped[str | None]
    detail: Mapped[dict] = mapped_column(default=dict)


class ModelCall(Base):
    __tablename__ = "model_call"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(index=True)
    task: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    prompt_version: Mapped[str]
    input_hash: Mapped[str]
    output: Mapped[str] = mapped_column(default="")
    error: Mapped[str | None]
    seconds: Mapped[float]
    at: Mapped[str]


class Audit(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[str]
    actor: Mapped[str]
    action: Mapped[str]
    detail: Mapped[dict] = mapped_column(default=dict)


LOCKED = {"claim": "NEW.id = id", "claim_result": "NEW.claim_id = claim_id AND NEW.weeks = weeks", "audit_log": "NEW.id = id", "approval": "NEW.id = id", "published": "NEW.id = id", "mechanism_check": "NEW.id = id", "past_set": "NEW.id = id OR NEW.key = key", "past_return": "NEW.case_id = case_id AND NEW.node = node AND NEW.days = days", "trend_test": "NEW.id = id OR NEW.settings_hash = settings_hash", "model_call": "NEW.id = id"}
for table, same in LOCKED.items():
    for action, moment in (("insert", "BEFORE INSERT"), ("update", "BEFORE UPDATE"), ("delete", "BEFORE DELETE")):
        when = f"WHEN EXISTS (SELECT 1 FROM {table} WHERE {same}) " if action == "insert" else ""
        event.listen(Base.metadata, "after_create", DDL(
            f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action} {moment} ON {table} {when}BEGIN SELECT RAISE(ABORT, 'published records in {table} cannot change'); END"
        ))


SEEN = "EXISTS (SELECT 1 FROM past_return JOIN past_case ON past_case.id = past_return.case_id WHERE past_case.set_id = {row}.set_id)"
for action, row in (("INSERT", "NEW"), ("UPDATE", "OLD"), ("DELETE", "OLD")):
    event.listen(Base.metadata, "after_create", DDL(
        f"CREATE TRIGGER IF NOT EXISTS past_case_fixed_{action.lower()} BEFORE {action} ON past_case WHEN {SEEN.format(row=row)} BEGIN SELECT RAISE(ABORT, 'cases cannot change after returns were calculated'); END"
    ))


class NeedsMigration(Exception):
    pass


_engines = {}


def connect(path):
    made = create_engine(f"sqlite:///{path}", json_serializer=lambda value: json.dumps(value, ensure_ascii=False))

    @event.listens_for(made, "connect")
    def protect(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA recursive_triggers = ON")

    return made


def create(made):
    Base.metadata.create_all(made)
    with made.begin() as connection:
        connection.execute(text(f"PRAGMA user_version = {VERSION}"))


def engine():
    path = data_dir() / "rw.sqlite"
    if path not in _engines:
        made = connect(path)
        with made.connect() as connection:
            version = connection.execute(text("PRAGMA user_version")).scalar()
            used = connection.execute(text("SELECT count(*) FROM sqlite_master WHERE type = 'table'")).scalar()
        if used and version != VERSION:
            made.dispose()
            raise NeedsMigration("ฐานข้อมูลเป็นรุ่นเก่า ให้รัน uv run rw migrate ก่อน")
        create(made)
        _engines[path] = made
    return _engines[path]


def session():
    return Session(engine(), expire_on_commit=False)
