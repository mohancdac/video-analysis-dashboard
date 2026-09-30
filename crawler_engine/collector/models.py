"""
Collector tables, kept in their OWN database (separate from the video-analysis DB).

By default that is a database named `crawl_similarity_db` on the same server as the
project's DATABASE_URL (created automatically on first use); override the whole URL with
COLLECTOR_DATABASE_URL. task_id is a plain indexed column that matches video_tasks.id by value.
"""
from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from crawler_engine.collector import settings


def _database_url() -> str:
    if settings.DATABASE_URL:
        return settings.DATABASE_URL
    from database import DATABASE_URL  # only to reuse the project's server/credentials
    base = make_url(DATABASE_URL)
    if base.get_backend_name() == "sqlite":
        return "sqlite:///./crawl_similarity.db"
    return base.set(database="crawl_similarity_db").render_as_string(hide_password=False)


DATABASE_URL = _database_url()
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}
                       if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
JSON_TYPE = JSONB if engine.name == "postgresql" else JSON


class CrawlCapture(Base):
    __tablename__ = "crawl_capture"

    # One row per crawl run
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, index=True, nullable=False)
    clean_domain = Column(String, index=True, nullable=False)
    input_url = Column(Text, nullable=False)
    final_url = Column(Text, nullable=True)
    redirect_chain = Column(JSON_TYPE, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    collector_version = Column(String, nullable=False)
    network_label = Column(String, nullable=True)
    exit_ip = Column(String, nullable=True)
    user_agent = Column(Text, nullable=True)
    viewport = Column(JSON_TYPE, nullable=True)
    server_ip = Column(String, index=True, nullable=True)
    asn = Column(JSON_TYPE, nullable=True)
    tls = Column(JSON_TYPE, nullable=True)
    dns = Column(JSON_TYPE, nullable=True)
    error_count = Column(Integer, nullable=False, default=0)
    errors = Column(JSON_TYPE, nullable=True)


class CrawlRequest(Base):
    __tablename__ = "crawl_request"

    # One row per network response / websocket / served site file (robots, favicon, ...)
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, index=True, nullable=False)
    page_url = Column(Text, nullable=True)
    request_url = Column(Text, nullable=False)
    method = Column(String, nullable=True)
    resource_type = Column(String, index=True, nullable=True)  # document/script/.../websocket/site:robots.txt
    status = Column(Integer, nullable=True)
    content_type = Column(String, nullable=True)
    headers = Column(JSON_TYPE, nullable=True)  # response headers, set-cookie reduced to names
    redirect_chain = Column(JSON_TYPE, nullable=True)
    body_path = Column(Text, nullable=True)
    body_sha256 = Column(String(64), index=True, nullable=True)
    size = Column(Integer, nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=False)


class CrawlPage(Base):
    __tablename__ = "crawl_page"

    # One row per snapshot (rendered HTML + raw HTML + screenshot)
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, index=True, nullable=False)
    phase_label = Column(String, nullable=False)
    page_url = Column(Text, nullable=False)
    title = Column(Text, nullable=True)
    rendered_html_path = Column(Text, nullable=True)
    rendered_sha256 = Column(String(64), index=True, nullable=True)
    raw_html_path = Column(Text, nullable=True)
    raw_sha256 = Column(String(64), index=True, nullable=True)
    screenshot_path = Column(Text, nullable=True)
    response_headers = Column(JSON_TYPE, nullable=True)
    cookies = Column(JSON_TYPE, nullable=True)  # [{"name", "domain"}] - never values
    seen_at = Column(DateTime(timezone=True), nullable=False)


class CrawlForensic(Base):
    __tablename__ = "crawl_forensic"

    # One row per top-level forensic_store key, stored as-is
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, index=True, nullable=False)
    kind = Column(String, index=True, nullable=False)
    payload = Column(JSON_TYPE, nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=False)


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


def ensure_tables():
    """Create the collector database (Postgres) and its tables if missing."""
    global _tables_ready
    if not _tables_ready:
        if engine.name == "postgresql":
            _ensure_database()
        Base.metadata.create_all(bind=engine)
        _tables_ready = True
