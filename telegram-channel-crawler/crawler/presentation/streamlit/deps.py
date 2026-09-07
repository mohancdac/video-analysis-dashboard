"""Assembling dependencies for a use case, for the duration of one interaction.

A small composition root. Views call these instead of constructing repositories and
connections inline, which keeps the plumbing in one place and keeps `run` from being
forgotten — `run_connection` refuses to guess.

Connections are never held across a Streamlit rerun. Streamlit re-executes the whole script
on every interaction, so a connection parked in session state would outlive its usefulness
and leak; each of these opens and closes within the callback that uses it.

Two connections are often needed at once: the run's schema for the work, and the global
`registry` schema for the audit entry. They are separate schemas and, eventually, separate
databases. They are also *separate transactions* — see `queue` below.
"""

from contextlib import contextmanager

from crawler.adapters.persistence.postgres.accounts import AccountRepository
from crawler.adapters.persistence.postgres.connection import (
    registry_connection,
    run_connection,
)
from crawler.adapters.persistence.postgres.channel_evidence import ChannelEvidenceRepository
from crawler.adapters.persistence.postgres.channels import ChannelRepository
from crawler.adapters.persistence.postgres.crawl_stats import CrawlStatsRepository
from crawler.adapters.persistence.postgres.graph import GraphRepository
from crawler.adapters.persistence.postgres.ioc_rollup import IocRollupRepository
from crawler.adapters.persistence.postgres.investigation import InvestigationRepository
from crawler.adapters.persistence.postgres.messages import MessageRepository
from crawler.adapters.persistence.postgres.media.queue import (
    OcrQueueRepository,
    OcrWorkerRepository,
)
from crawler.adapters.persistence.postgres.registry.analysts import AnalystRepository
from crawler.adapters.persistence.postgres.registry.audit import AuditLog
from crawler.adapters.persistence.postgres.registry.sessions import SessionRepository
from crawler.adapters.persistence.postgres.crawl.seeds import SeedRegistry
from crawler.adapters.persistence.postgres.seeds import SeedRepository
from crawler.adapters.persistence.postgres.sightings import SightingsRepository
from crawler.adapters.persistence.postgres.tasks import TaskQueueRepository
from crawler.adapters.persistence.postgres.intel.lookup import IntelLookupRepository
from crawler.adapters.persistence.postgres.intel.websites import IntelWebsiteLookupRepository
from crawler.adapters.persistence.postgres.websites import WebsiteLookupRepository


@contextmanager
def reads(run):
    """A run-scoped connection for reads. Autocommit: nothing here writes."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield conn


@contextmanager
def channels(run):
    """ChannelRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield ChannelRepository(conn)


@contextmanager
def channel_evidence(run):
    """ChannelEvidenceRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield ChannelEvidenceRepository(conn)


@contextmanager
def crawl_stats(run):
    """CrawlStatsRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield CrawlStatsRepository(conn)


def reclassifier():
    """The whole-run re-scoring function the use case is given.

    Lives here because `crawler.application` may not import `db_pg` -- the use case takes it
    as an argument, and this is the composition root that supplies it.
    """
    import db_pg
    return db_pg.reclassify_run


@contextmanager
def ioc_rollup(run):
    """IocRollupRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield IocRollupRepository(conn)


@contextmanager
def dashboard(run):
    """(ChannelRepository, GraphRepository, MessageRepository) on one connection.

    The Dashboard's one big read pulls the roster, the aggregated edges and every stored
    message together, so they describe the run at a single moment rather than three.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        yield ChannelRepository(conn), GraphRepository(conn), MessageRepository(conn)


@contextmanager
def fetch_panel(run):
    """(AccountRepository, InvestigationRepository) on one connection.

    The Investigation fetch panel asks three questions at once — who can read the channel,
    is a fetch already open, what did the last few do — and they are read together so the
    panel cannot describe a queue state that never existed at one moment.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        yield AccountRepository(conn), InvestigationRepository(conn)


@contextmanager
def graph(run):
    """GraphRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield GraphRepository(conn)


@contextmanager
def sightings(run):
    """SightingsRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield SightingsRepository(conn)


@contextmanager
def messages(run):
    """MessageRepository for one run. Autocommit: it reads."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield MessageRepository(conn)


@contextmanager
def queue(run):
    """(TaskQueueRepository, AuditLog) for the queue use cases.

    The two connections commit independently. An audit row is therefore not atomic with the
    operation it describes: `AuditLog.record` swallows its own failures, so the worst case
    is a queue action that happened without a log line, never a legitimate action refused
    because the log was unavailable. That trade is deliberate — see audit.py.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield TaskQueueRepository(conn), AuditLog(reg)


@contextmanager
def seeds(run):
    """(SeedRepository, SeedRegistry, AuditLog) for adding and reviewing seeds.

    Two repositories because a seed is two things: work for *this* run's queue, and a record
    that a human nominated the target at all. The registry lives in the global `crawl` schema
    and is reached on the registry connection, so it is the same record whichever run is
    selected — which is the point of it.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield SeedRepository(conn), SeedRegistry(reg), AuditLog(reg)


@contextmanager
def investigation(run):
    """(InvestigationRepository, AuditLog) for the analyst actions on a channel."""
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield InvestigationRepository(conn), AuditLog(reg)


@contextmanager
def launch(run):
    """(InvestigationRepository, AccountRepository, SeedRegistry, AuditLog) for the panel.

    The first two share the run connection because both answer parts of one question: *which
    account can read this channel, and what is the queue doing about it.* An `access_hash` is
    issued per account and per dataset, so the roster and the queue are peers in the same
    schema — reading them on two connections would let the panel offer an account that a
    moment later has no access.

    `SeedRegistry` comes off the registry connection because `crawl.seeds` is global: a target
    a human nominated is nominated whichever dataset is selected, and that is the whole point
    of the registry surviving runs.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield (InvestigationRepository(conn), AccountRepository(conn),
                   SeedRegistry(reg), AuditLog(reg))


@contextmanager
def websites(run):
    """(WebsiteLookupRepository, AuditLog) for a reverse lookup scoped to one run.

    Paired with the audit log even though the lookup only reads: the CSV it produces is
    handed on as evidence, so which site was searched and what came back belongs in the
    record. See `application/reverse_lookup.py`.

    Kept alongside `intel_websites` so a single crawl can still be interrogated on its own —
    "what did *this* run find" is a real question when checking a crawl, it is just not the
    one an analyst working a lead is asking.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield WebsiteLookupRepository(conn), AuditLog(reg)


@contextmanager
def intel_lookup(run):
    """(IntelLookupRepository, AuditLog) for a reverse lookup on any selector kind.

    A run connection is still opened because `probe_results` reads `url_status`, which has not
    moved into `intel`; every other read is against fully-qualified `intel.*` tables.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield IntelLookupRepository(conn), AuditLog(reg)


@contextmanager
def universal_search(run):
    """(IntelLookupRepository, SightingsRepository, AuditLog) for the Reverse Lookup page.

    Both repositories share the one run connection: the index answers *who and how many* from
    `intel.*`, the sightings answer *where* from the run's own link tables, and they are read
    within a single interaction so a message cannot appear against counts computed before it
    existed. `probe_results` needs the same connection anyway for `url_status`.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield IntelLookupRepository(conn), SightingsRepository(conn), AuditLog(reg)


@contextmanager
def intel_websites(run):
    """(IntelWebsiteLookupRepository, AuditLog) for a reverse lookup across every crawl.

    The default for the Reverse Lookup page. A run connection is still opened because
    `probe_results` reads `url_status`, which has not moved into `intel`; every other read is
    against fully-qualified `intel.*` tables and does not depend on the search path.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield IntelWebsiteLookupRepository(conn), AuditLog(reg)


@contextmanager
def accounts(run):
    """AccountRepository for the crawler-account (phone number) roster."""
    with run_connection(run) as conn:
        conn.autocommit = True
        yield AccountRepository(conn)


@contextmanager
def registry():
    """(AnalystRepository, AuditLog) for the analyst registry itself."""
    with registry_connection() as reg:
        reg.autocommit = True
        yield AnalystRepository(reg), AuditLog(reg)


@contextmanager
def session_store():
    """(SessionRepository, AnalystRepository) for restoring a signed-in analyst.

    Both come off the same connection: a restore reads the session and then re-reads the
    analyst, and there is no reason for those to be two connections. This runs on every page
    load for a signed-in analyst, so it is the hottest path in the app — keep it to one.
    """
    with registry_connection() as reg:
        reg.autocommit = True
        yield SessionRepository(reg), AnalystRepository(reg)


@contextmanager
def ocr():
    """(OcrQueueRepository, OcrWorkerRepository, AuditLog) for the OCR desktop roster.

    All on the registry connection: the `media` schema is global, like `registry`, because a
    blob's OCR text does not belong to any one run.
    """
    with registry_connection() as conn:
        conn.autocommit = True
        yield OcrQueueRepository(conn), OcrWorkerRepository(conn), AuditLog(conn)


@contextmanager
def audit():
    """AuditLog alone, for operations whose target is not a run's schema.

    Worker control, crawl tuning and run lifecycle all fall here: they act on processes,
    files or whole schemas, so there is no run connection to pair with.
    """
    with registry_connection() as reg:
        reg.autocommit = True
        yield AuditLog(reg)
