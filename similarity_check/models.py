"""
Similarity-check schema: the `features` schema inside the collector's database (same engine).
The collector's crawl_* tables are only ever READ; everything here is derived and can be rebuilt
from them at any time (`python -m similarity_check rebuild`).

    site 1─N alias          (other domains that are the same website: redirects, www, mirrors)
    site 1─N site_capture   (which crawls were folded into which website)
    site N─M value          (through site_value: each distinct value stored once - a graph as tables)
    site N─N site           (through site_link: every scored pair, with its evidence)
"""
from datetime import datetime, timezone

from sqlalchemy import (
    Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, text
)
from sqlalchemy.orm import declarative_base, sessionmaker

from crawler_engine.collector.models import JSON_TYPE, engine

# sqlite (offline tests) has no schemas: the tables go in the default one there.
SCHEMA = None if engine.name == "sqlite" else "features"
PREFIX = f"{SCHEMA}." if SCHEMA else ""
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
SITE_FK = f"{PREFIX}site.id"


def utcnow():
    return datetime.now(timezone.utc)


class Site(Base):
    """One row per distinct website (not per crawl, not per URL)."""
    __tablename__ = "site"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, autoincrement=True)
    domain = Column(String, unique=True, nullable=False)       # registrable domain, e.g. fairplay4.com
    title = Column(Text, nullable=True)
    first_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Alias(Base):
    """Another domain that IS the same website. Reversible: delete the row and run `rebuild`."""
    __tablename__ = "alias"
    __table_args__ = {"schema": SCHEMA}

    domain = Column(String, primary_key=True)
    site_id = Column(Integer, ForeignKey(SITE_FK, ondelete="CASCADE"), index=True, nullable=False)
    reason = Column(String, nullable=False)                    # redirect / manual
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SiteCapture(Base):
    """Crawls already processed - so the worker never processes one twice."""
    __tablename__ = "site_capture"
    __table_args__ = {"schema": SCHEMA}

    capture_id = Column(Integer, primary_key=True)             # crawl_capture.id (other schema, no FK)
    site_id = Column(Integer, ForeignKey(SITE_FK, ondelete="CASCADE"), index=True, nullable=True)
    status = Column(String, nullable=False)                    # ok / empty (crawl never loaded a page)
    extractor_version = Column(String, nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Value(Base):
    """One row per distinct parameter value, e.g. (gtm, GTM-NS99QVGQ). Shared values = graph edges."""
    __tablename__ = "value"
    __table_args__ = (UniqueConstraint("kind", "value"), {"schema": SCHEMA})

    id = Column(Integer, primary_key=True, autoincrement=True)
    kind = Column(String, index=True, nullable=False)
    value = Column(Text, nullable=False)


class SiteValue(Base):
    __tablename__ = "site_value"
    __table_args__ = {"schema": SCHEMA}

    site_id = Column(Integer, ForeignKey(SITE_FK, ondelete="CASCADE"), primary_key=True)
    value_id = Column(Integer, ForeignKey(f"{PREFIX}value.id", ondelete="CASCADE"), primary_key=True,
                      index=True)
    first_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_capture_id = Column(Integer, nullable=True)
    sources = Column(JSON_TYPE, nullable=True)  # identifiers: where found (blob sha / "url" / "multi:<sha>")


class SiteLink(Base):
    """Every scored pair (site_a < site_b). Thresholds apply only when showing results."""
    __tablename__ = "site_link"
    __table_args__ = {"schema": SCHEMA}

    site_a = Column(Integer, ForeignKey(SITE_FK, ondelete="CASCADE"), primary_key=True)
    site_b = Column(Integer, ForeignKey(SITE_FK, ondelete="CASCADE"), primary_key=True, index=True)
    template_score = Column(Float, nullable=False)             # 0-1: same software / template
    operator_score = Column(Float, nullable=False)             # 0-1: same owner
    tier = Column(String, index=True, nullable=False)
    evidence = Column(JSON_TYPE, nullable=False)
    scored_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


_ready = False


def ensure_tables():
    global _ready
    if _ready:
        return
    if SCHEMA:
        with engine.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
    Base.metadata.create_all(bind=engine)
    # One readable table for DB tools: every website with every parameter (site + site_value + value).
    create = "CREATE OR REPLACE VIEW" if SCHEMA else "CREATE VIEW IF NOT EXISTS"
    with engine.begin() as conn:
        conn.execute(text(
            f"{create} {PREFIX}site_parameters AS "
            f"SELECT s.domain, v.kind, v.value, sv.first_seen_at, sv.last_seen_at, sv.last_capture_id, sv.sources "
            f"FROM {PREFIX}site s JOIN {PREFIX}site_value sv ON sv.site_id = s.id "
            f"JOIN {PREFIX}value v ON v.id = sv.value_id"))
    _ready = True
