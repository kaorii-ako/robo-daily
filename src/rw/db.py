import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, validates

from rw.config import data_dir

LICENCES = ("cleared", "demo_only", "unknown")
FACT_KINDS = ("observed", "reported", "calculated", "hypothetical", "briefing")
FACT_STATUSES = ("confirmed", "single_source", "conflict", "unverified")
STATUSES = ("draft", "reviewed", "approved", "published")
STORY_KINDS = ("equity_th", "equity_us", "fund", "theme")
AUDIENCES = ("retail", "institutional")


def one_of(column, values):
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})", name=f"{column}_allowed")


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


class Source(Base):
    __tablename__ = "source"
    __table_args__ = (one_of("licence_status", LICENCES),)
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(unique=True)
    licence_status: Mapped[str] = mapped_column(default="demo_only")
    terms_url: Mapped[str]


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
        CheckConstraint("kind NOT IN ('observed','reported') OR source_url IS NOT NULL", name="source_url_required"),
        CheckConstraint("kind != 'reported' OR published_at IS NOT NULL", name="published_at_required"),
        CheckConstraint("kind NOT IN ('calculated','hypothetical') OR formula IS NOT NULL", name="formula_required"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshot.id"), index=True)
    ref: Mapped[int]
    key: Mapped[str] = mapped_column(index=True)
    label: Mapped[str]
    kind: Mapped[str]
    value_type: Mapped[str]
    value: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str] = mapped_column(default="")
    previous: Mapped[str | None]
    period: Mapped[str]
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


class Approval(Base):
    __tablename__ = "approval"
    __table_args__ = (CheckConstraint("length(trim(actor)) > 0", name="actor_required"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    item_type: Mapped[str]
    item_id: Mapped[int]
    actor: Mapped[str]
    approved_at: Mapped[datetime]
    content_hash: Mapped[str]


_engines = {}


def engine():
    path = data_dir() / "rw.sqlite"
    if path not in _engines:
        _engines[path] = create_engine(
            f"sqlite:///{path}", json_serializer=lambda value: json.dumps(value, ensure_ascii=False)
        )
        Base.metadata.create_all(_engines[path])
    return _engines[path]


def session():
    return Session(engine(), expire_on_commit=False)
