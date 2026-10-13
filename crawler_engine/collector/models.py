"""
Collector schema (v3), in the collector's OWN database (settings.DATABASE_URL, by default the
similarity_db container from docker-compose.yml in this folder). Nothing here imports or
touches the project's database.py / models.py.

    crawl_capture 1─┬─N crawl_host       (per distinct host: TLS / IP / ASN / DNS)
                    ├─N crawl_request ─┐  (per request/response/websocket/download/site file)
                    ├─N crawl_page ────┤  (per snapshot)
                    ├─N crawl_ws_frame │  (per WebSocket message)
                    └─N crawl_extra    │  (whatever the crawler hands to finish(), e.g. forensic_store)
                                       └─N:1 crawl_blob (content-addressed file store, 1 row per unique file)

    domain_lookup  (per domain, not per crawl: RDAP / crt.sh answers, filled by enrich.py)
"""
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, JSON, ForeignKey, create_engine, inspect, text
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from crawler_engine.collector import settings

DATABASE_URL = settings.DATABASE_URL
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}
                       if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
JSON_TYPE = JSONB if engine.name == "postgresql" else JSON

CAPTURE_FK = "crawl_capture.id"
BLOB_FK = "crawl_blob.sha256"


class CrawlCapture(Base):
    """One row per browser session the collector was attached to."""
    __tablename__ = "crawl_capture"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capture_uid = Column(String(36), unique=True, nullable=False)  # also the captures/<uid>/ folder
    task_id = Column(Integer, index=True, nullable=True)            # external link (video_tasks.id), optional
    source = Column(String, nullable=True)                           # which crawler attached: runner, benchmark, ...
    first_url = Column(Text, nullable=True)
    last_url = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    end_reason = Column(String, nullable=True)                       # finished / context_closed / browser_disconnected
    collector_version = Column(String, nullable=False)
    network_label = Column(String, nullable=True)
    exit_ip = Column(String, nullable=True)
    user_agent = Column(Text, nullable=True)
    viewport = Column(JSON_TYPE, nullable=True)
    error_count = Column(Integer, nullable=False, default=0)
    errors = Column(JSON_TYPE, nullable=True)


class CrawlBlob(Base):
    """Content-addressed store: one row per unique file, shared by every capture."""
    __tablename__ = "crawl_blob"

    sha256 = Column(String(64), primary_key=True)       # of the ORIGINAL bytes
    size = Column(Integer, nullable=False)              # original size
    content_type = Column(String, nullable=True)
    ext = Column(String(8), nullable=False)
    path = Column(Text, nullable=False)                 # relative to SIMILARITY_DATA_DIR: blobs/ab/cd/<sha>.<ext>[.gz]
    encoding = Column(String(16), nullable=True)        # "gzip" / "inline" / "inline+gzip", None = stored as-is
    stored_size = Column(Integer, nullable=True)        # bytes on disk
    first_seen_at = Column(DateTime(timezone=True), nullable=False)
    first_capture_id = Column(Integer, nullable=True)


class CrawlHost(Base):
    """One row per distinct host that served a page document (target, mirrors, gateways)."""
    __tablename__ = "crawl_host"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capture_id = Column(Integer, ForeignKey(CAPTURE_FK, ondelete="CASCADE"), index=True, nullable=False)
    host = Column(String, index=True, nullable=False)
    first_url = Column(Text, nullable=True)
    first_status = Column(Integer, nullable=True)
    redirect_chain = Column(JSON_TYPE, nullable=True)
    server_ip = Column(String, index=True, nullable=True)
    asn = Column(JSON_TYPE, nullable=True)
    tls = Column(JSON_TYPE, nullable=True)
    dns = Column(JSON_TYPE, nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=False)


class CrawlRequest(Base):
    """One row per response / websocket / download / source map / served site file."""
    __tablename__ = "crawl_request"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capture_id = Column(Integer, ForeignKey(CAPTURE_FK, ondelete="CASCADE"), index=True, nullable=False)
    page_seq = Column(Integer, nullable=True)           # which tab: 0 = first page of the session
    page_url = Column(Text, nullable=True)
    request_url = Column(Text, nullable=False)
    host = Column(String, index=True, nullable=True)
    method = Column(String, nullable=True)
    resource_type = Column(String, index=True, nullable=True)  # document/script/.../websocket/download/sourcemap/site:robots.txt
    status = Column(Integer, nullable=True)
    content_type = Column(String, nullable=True)
    request_headers = Column(JSON_TYPE, nullable=True)  # secret values replaced by null
    post_fields = Column(JSON_TYPE, nullable=True)      # POST/PUT body field NAMES only
    headers = Column(JSON_TYPE, nullable=True)          # response headers, set-cookie reduced to names
    redirect_chain = Column(JSON_TYPE, nullable=True)
    body_sha256 = Column(String(64), ForeignKey(BLOB_FK), index=True, nullable=True)
    body_note = Column(String, nullable=True)           # ok / refetched / too_large / timeout / unavailable ...
    size = Column(Integer, nullable=True)
    details = Column(JSON_TYPE, nullable=True)          # extras: download filename/hashes, source map origin
    seen_at = Column(DateTime(timezone=True), nullable=False)


class CrawlPage(Base):
    """One row per snapshot (rendered + raw HTML, screenshots)."""
    __tablename__ = "crawl_page"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capture_id = Column(Integer, ForeignKey(CAPTURE_FK, ondelete="CASCADE"), index=True, nullable=False)
    page_seq = Column(Integer, nullable=True)
    phase_label = Column(String, nullable=False)
    page_kind = Column(String, index=True, nullable=True)  # home / cashier / other
    page_url = Column(Text, nullable=False)
    title = Column(Text, nullable=True)
    rendered_sha256 = Column(String(64), ForeignKey(BLOB_FK), index=True, nullable=True)
    raw_sha256 = Column(String(64), ForeignKey(BLOB_FK), index=True, nullable=True)
    screenshot_sha256 = Column(String(64), ForeignKey(BLOB_FK), nullable=True)
    fullpage_sha256 = Column(String(64), ForeignKey(BLOB_FK), nullable=True)
    response_headers = Column(JSON_TYPE, nullable=True)
    cookies = Column(JSON_TYPE, nullable=True)          # [{"name", "domain"}] - never values
    window_globals = Column(JSON_TYPE, nullable=True)   # non-standard window property NAMES
    seen_at = Column(DateTime(timezone=True), nullable=False)


class CrawlWsFrame(Base):
    """WebSocket messages (bounded per socket). Sent frames keep only field names."""
    __tablename__ = "crawl_ws_frame"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capture_id = Column(Integer, ForeignKey(CAPTURE_FK, ondelete="CASCADE"), index=True, nullable=False)
    page_seq = Column(Integer, nullable=True)
    ws_url = Column(Text, nullable=False)
    direction = Column(String, nullable=False)          # received / sent
    is_binary = Column(Boolean, nullable=False, default=False)
    payload = Column(Text, nullable=True)               # received only (binary as base64), truncated
    payload_keys = Column(JSON_TYPE, nullable=True)
    size = Column(Integer, nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=False)


class CrawlExtra(Base):
    """Whatever the crawler passes to finish(extra=...) - today its forensic_store keys, as-is."""
    __tablename__ = "crawl_extra"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capture_id = Column(Integer, ForeignKey(CAPTURE_FK, ondelete="CASCADE"), index=True, nullable=False)
    kind = Column(String, index=True, nullable=False)
    payload = Column(JSON_TYPE, nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=False)


class DomainLookup(Base):
    """Per-domain facts from outside sources (RDAP, crt.sh, ...), filled by the separate enrichment job
    (enrich.py), not during crawls. One row per lookup; refreshing adds a new row (history kept).
    Joins to crawl data by value: crawl_host.host (minus "www.") = domain."""
    __tablename__ = "domain_lookup"

    id = Column(Integer, primary_key=True, autoincrement=True)
    domain = Column(String, index=True, nullable=False)
    source = Column(String, index=True, nullable=False)  # rdap / crtsh
    fetched_at = Column(DateTime(timezone=True), index=True, nullable=False)
    status = Column(String, nullable=False)               # ok / not_found / error
    http_status = Column(Integer, nullable=True)
    payload = Column(JSON_TYPE, nullable=True)            # the raw JSON answer, as received
    error = Column(Text, nullable=True)


_tables_ready = False


def _ensure_database():
    """Postgres only: CREATE DATABASE if it does not exist yet (via the server's 'postgres' DB)."""
    url = make_url(DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"),
                                  {"n": url.database}).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()


def _add_missing_columns():
    """Additive-only schema upgrade: columns added to a model later get ALTER TABLE ... ADD COLUMN.
    Never drops or changes existing columns, so stored data is never touched."""
    existing_tables = inspect(engine).get_table_names()
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            have = {c["name"] for c in inspect(conn).get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    col_type = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {col_type}'))


def ensure_tables():
    """Create the collector database (Postgres) and its tables if missing; add new columns."""
    global _tables_ready
    if not _tables_ready:
        if engine.name == "postgresql":
            _ensure_database()
        Base.metadata.create_all(bind=engine)
        _add_missing_columns()
        _tables_ready = True
