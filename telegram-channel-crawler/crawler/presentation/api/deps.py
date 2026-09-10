"""Assembling repositories for one API request, and turning a bearer token into an actor.

The API's composition root. Connections are
opened and closed inside the request that uses them; nothing is held between requests.
"""

from contextlib import contextmanager
from datetime import datetime

from crawler.adapters.persistence.postgres.account_repository import AccountRepository
from crawler.adapters.persistence.postgres.channel_evidence_repository import ChannelEvidenceRepository
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.crawl.seed_registry import SeedRegistry
from crawler.adapters.persistence.postgres.crawl_stats_repository import CrawlStatsRepository
from crawler.adapters.persistence.postgres.graph_repository import GraphRepository
from crawler.adapters.persistence.postgres.ioc_rollup_repository import IocRollupRepository
from crawler.adapters.persistence.postgres.message_repository import MessageRepository
from crawler.adapters.persistence.postgres.connection import (
    DEFAULT_RUN,
    registry_connection,
    run_connection,
)
from crawler.adapters.persistence.postgres.intel.intel_lookup_repository import IntelLookupRepository
from crawler.adapters.persistence.postgres.investigation_repository import InvestigationRepository
from crawler.adapters.persistence.postgres.registry.analyst_repository import AnalystRepository
from crawler.adapters.persistence.postgres.registry.audit_log import AuditLog
from crawler.adapters.persistence.postgres.registry.service_client_repository import ServiceClientRepository
from crawler.adapters.persistence.postgres.registry.session_repository import SessionRepository
from crawler.adapters.persistence.postgres.seed_repository import SeedRepository
from crawler.adapters.persistence.postgres.sightings_repository import SightingsRepository
from crawler.adapters.persistence.postgres.task_queue_repository import TaskQueueRepository
from crawler.adapters.persistence.postgres.website_lookup_repository import WebsiteLookupRepository
from crawler.application import service_admin_use_case as service_admin, session_control_use_case as session_control
from crawler.domain.policy import service_tokens
from crawler.domain.policy import sessions as session_policy

#: The API deliberately does not expose `run`. It is pinned to `default` and is on its way
#: out; publishing it would turn a private concept into a contract with other teams.
RUN = DEFAULT_RUN


@contextmanager
def actor_for(token):
    """The principal a bearer token names: a ServiceClient, or an Analyst holding a session.

    Raises ServiceAuthFailed or SessionRestoreFailed. The caller turns both into one 401 --
    which of the two applies is a fact about our tables, not about the request.

    **The prefix decides, and the order is not arbitrary.** `tgc_` marks a service credential.
    A service token also satisfies the session shape test (it is 47 URL-safe characters), and
    a session token never satisfies the service one, so testing for the prefix first is what
    keeps the two apart. Reversing these lines would send every service credential down the
    analyst path, where it matches no session and is refused -- correctly, and for entirely
    the wrong reason.

    Both shape checks run *before* the connection is opened, so a missing or malformed header
    costs no database round trip. Each use case makes its own check again; a use case cannot
    assume its caller applied one.
    """
    if service_tokens.looks_like_token(token):
        with registry_connection() as reg:
            reg.autocommit = True
            yield service_admin.authenticate(
                token, services=ServiceClientRepository(reg), now=datetime.now(),
                audit=AuditLog(reg))
        return

    if not session_policy.looks_like_token(token):
        raise service_admin.ServiceAuthFailed("malformed")
    with registry_connection() as reg:
        reg.autocommit = True
        # `restore_session` re-reads the analyst from `registry.analysts` rather than trusting
        # anything in the session row, so a deactivation or a demotion takes effect on the
        # next request instead of whenever the holder happens to sign out. It also `touch`es
        # the row, which is what keeps the 12-hour idle clock from expiring an analyst who has
        # been working the whole time.
        yield session_control.restore_session(
            token, sessions=SessionRepository(reg), analysts=AnalystRepository(reg),
            now=datetime.now())


@contextmanager
def sign_in():
    """(AnalystRepository, SessionRepository, AuditLog) on one connection, for /api/auth."""
    with registry_connection() as reg:
        reg.autocommit = True
        yield AnalystRepository(reg), SessionRepository(reg), AuditLog(reg)


@contextmanager
def channels():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield ChannelRepository(conn)


@contextmanager
def channel_evidence():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield ChannelEvidenceRepository(conn)


@contextmanager
def messages():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield MessageRepository(conn)


@contextmanager
def graph():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield GraphRepository(conn)


@contextmanager
def case():
    """Everything one channel's case file is read from, on one run connection.

    One connection because a case file is a single claim about a channel at one moment: read
    across several, the websites could come from before a crawl finished and the message count
    from after.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield {
                "channels": ChannelRepository(conn),
                "evidence": ChannelEvidenceRepository(conn),
                "messages": MessageRepository(conn),
                "graph": GraphRepository(conn),
                "investigation": InvestigationRepository(conn),
                "websites": WebsiteLookupRepository(conn),
                "audit": AuditLog(reg),
            }


@contextmanager
def ocr():
    """(OcrQueueRepository, OcrWorkerRepository, AuditLog) for the OCR desktop roster.

    All on the registry connection: the `media` schema is global, like `registry`, because a
    blob's OCR text does not belong to any one dataset.
    """
    from crawler.adapters.persistence.postgres.media.ocr_queue_repository import (
        OcrQueueRepository, OcrWorkerRepository)
    with registry_connection() as conn:
        conn.autocommit = True
        yield OcrQueueRepository(conn), OcrWorkerRepository(conn), AuditLog(conn)


def ocr_fleet():
    """The OCR readers this machine runs itself. An adapter, not a repository — no connection."""
    from crawler.adapters import ocr_fleet as fleet
    return fleet


#: Where a reader started on this machine sends its claims. Loopback on purpose: it is the
#: same host, so there is no nginx hop and no self-signed certificate to trust.
LOCAL_OCR_API = "http://127.0.0.1:8600/ocr"


@contextmanager
def control():
    """(CrawlStatsRepository, TaskQueueRepository, AccountRepository) for the operator view.

    One connection: the banner, the queue tally and the account health are one claim about
    what the crawl is doing right now, and read apart they can contradict each other.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield CrawlStatsRepository(conn), TaskQueueRepository(conn), AccountRepository(conn)


def blobs():
    """The content-addressed store an image is served out of."""
    import config
    from crawler.adapters.storage.filesystem import FilesystemMediaStore
    return FilesystemMediaStore(config.MEDIA_ROOT)


@contextmanager
def overview():
    """(ChannelRepository, GraphRepository, IocRollupRepository) on one connection.

    One connection because the Dashboard is a single claim about the dataset at one moment:
    read across several, the node count could come from before a crawl finished and the edge
    count from after, and the graph would describe a state that never existed.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield ChannelRepository(conn), GraphRepository(conn), IocRollupRepository(conn)


@contextmanager
def iocs():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield IocRollupRepository(conn)


@contextmanager
def stats():
    """(CrawlStatsRepository, IntelLookupRepository, SightingsRepository) — the denominators.

    Read together: a sister project reading "0 wallet matches" needs to know whether that is
    against 27,831 collected or against none, and those two are different findings.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield (CrawlStatsRepository(conn), IntelLookupRepository(conn),
               SightingsRepository(conn))


@contextmanager
def sightings():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield SightingsRepository(conn)


@contextmanager
def search():
    """(IntelLookupRepository, SightingsRepository, AuditLog) — the reverse lookup."""
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield IntelLookupRepository(conn), SightingsRepository(conn), AuditLog(reg)


@contextmanager
def investigation():
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield InvestigationRepository(conn), AuditLog(reg)


# --------------------------------------------------------------------------- Stage B: writes
# Everything below hands a use case its repositories. The guard is inside the use case, not
# here: a check written at the composition root protects the callers who came through it and
# nobody else.


def rescorer():
    """The single-channel re-scoring function `rescore_channel` is given.

    Lives here rather than in the use case because `crawler.application` may not import the
    flat modules -- the use case takes it as an argument, and this is the composition root
    that supplies it.
    """
    from crawler.adapters.persistence.postgres import channel_rescorer as rescore_channels
    return rescore_channels.rescore_channel


def ocr_rescorer():
    """The whole-batch re-scoring pass `rescore_stale_ocr` is given, for the same reason."""
    from crawler.adapters.persistence.postgres import channel_rescorer as rescore_channels
    return rescore_channels.rescore_stale_ocr


def expand_min_risk():
    """The score at or above which a classification expands the crawl frontier.

    Read here because the application layer does no I/O and does not import `config`. The
    console reads the same attribute with the same fallback; two different defaults would mean
    an override made from a page and one made through the API disagreed about whether it opened
    the crawl -- and that answer is shown to the analyst before they commit to it.
    """
    import config
    return getattr(config, "EXPAND_MIN_RISK", 30)


@contextmanager
def queue():
    """(InvestigationRepository, AuditLog) for cancel, release and stop.

    **`InvestigationRepository`, not `TaskQueueRepository`** -- `queue_actions` calls `task`,
    `cancel_task`, `release_claim`, `request_stop` and `set_task_params`, which live on the
    first; `queue_admin` calls `retry_failed` and `clear_pending`, which live on the second.
    Both take the argument as `tasks`, so the mistake type-checks, reads correctly and fails
    only when the endpoint is actually called. The console passes the same repository here,
    through `deps.launch`.

    The two connections commit independently, so an audit row is not atomic with the operation
    it describes. `AuditLog.record` swallows its own failures, so the worst case is an action
    that happened without a log line, never a legitimate action refused because the log was
    briefly unavailable.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield InvestigationRepository(conn), AuditLog(reg)


@contextmanager
def queue_sweeps():
    """(TaskQueueRepository, AuditLog) for the whole-queue admin sweeps. See `queue` above."""
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield TaskQueueRepository(conn), AuditLog(reg)


@contextmanager
def queue_with_accounts():
    """(InvestigationRepository, AccountRepository, AuditLog) — repointing a task.

    Both repositories share the run connection because they answer halves of one question:
    which account may take this task, and what the queue currently says about it. An
    `access_hash` is issued per account and per dataset, so reading them on two connections
    would let a pin be offered against access the roster no longer has.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield InvestigationRepository(conn), AccountRepository(conn), AuditLog(reg)


@contextmanager
def seeds():
    """(SeedRepository, SeedRegistry, AuditLog) for adding a seed.

    Two repositories because a seed is two things: work for the queue, and the record that a
    human nominated the target at all. The registry lives in the global `crawl` schema and
    survives the dataset being reset, which is exactly when reconstructing who asked for what
    from live data fails.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield SeedRepository(conn), SeedRegistry(reg), AuditLog(reg)


@contextmanager
def launch():
    """(InvestigationRepository, AccountRepository, SeedRegistry, AuditLog) for a launch."""
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield (InvestigationRepository(conn), AccountRepository(conn),
                   SeedRegistry(reg), AuditLog(reg))


# ------------------------------------------------------------------- Stage B: admin surfaces
# `process_manager` and `account_manager` are flat legacy modules. Presentation may import
# them; `crawler.application` may not, which is why each use case takes them as an argument
# and this is where they are supplied.


def workers():
    """The process manager the worker use cases drive.

    Workers are tracked by **pidfile** in `run/`, not by parent process, so one started
    through the API is visible to the console and to `get_all_worker_statuses` exactly as one
    started from the Control Center is. That is what makes exposing this safe.
    """
    from crawler.adapters import worker_supervisor as process_manager
    return process_manager


def account_manager():
    """The Telegram account roster and the interactive login flow.

    **The login flow is stateful and the state is a module global in this process.**
    `account_manager._pending` holds a live Telethon client between `begin_login` and
    `complete_login`, so a login started here can only be finished here: not from the console,
    which is a different process, and not from a second uvicorn worker. The deploy unit must
    stay single-worker for these four endpoints to work at all.
    """
    from crawler.adapters.telegram import account_manager
    return account_manager


def settings_store():
    """Where crawl tuning overrides are written.

    They are process-wide rather than per-analyst, and `config.py` re-reads them at import, so
    a save affects **newly started** workers and not the ones already running.
    """
    # `config` rather than a path constant of the API's own: config.py is what READS this
    # file at import, and a worker started from here inherits that reading. Two spellings of
    # where the overrides live is how the console saves to one file and the crawl reads
    # another, with both looking correct.
    import pathlib

    import config
    from crawler.adapters.settings import RuntimeOverrides
    # `Path`, because `config` stores it as a string and `RuntimeOverrides` calls `.exists()`
    # on what it is given. The old constant here was already a Path, so the conversion is the
    # difference between the two spellings and not a new decision.
    return RuntimeOverrides(pathlib.Path(config.RUNTIME_OVERRIDES_FILE))


def reclassifier():
    """The whole-run re-scoring function `reclassify_run` is given."""
    from crawler.adapters.persistence.postgres import channel_reclassifier
    return channel_reclassifier.reclassify_run


@contextmanager
def registry():
    """(AnalystRepository, AuditLog) for managing analyst accounts."""
    with registry_connection() as reg:
        reg.autocommit = True
        yield AnalystRepository(reg), AuditLog(reg)


@contextmanager
def registry_with_sessions():
    """(AnalystRepository, SessionRepository, AuditLog) — deactivating and signing out."""
    with registry_connection() as reg:
        reg.autocommit = True
        yield AnalystRepository(reg), SessionRepository(reg), AuditLog(reg)


@contextmanager
def services():
    """(ServiceClientRepository, AuditLog) for issuing and revoking sister-project tokens."""
    with registry_connection() as reg:
        reg.autocommit = True
        yield ServiceClientRepository(reg), AuditLog(reg)


@contextmanager
def audit():
    """AuditLog alone, for the use cases that take no repository of their own."""
    with registry_connection() as reg:
        reg.autocommit = True
        yield AuditLog(reg)


@contextmanager
def crawler_accounts():
    """(AccountRepository, AuditLog) for the crawler-account roster."""
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield AccountRepository(conn), AuditLog(reg)


# ------------------------------------------------------------------------ Stage C: files


@contextmanager
def case_file():
    """Every repository a channel case file is assembled from, on one run connection.

    One connection because a case file is a single claim about a channel at one moment: read
    across several, the websites could come from before a crawl finished and the message
    count from after, and the document would describe a state that never existed.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield {
                "channels": ChannelRepository(conn),
                "evidence": ChannelEvidenceRepository(conn),
                "messages": MessageRepository(conn),
                "graph": GraphRepository(conn),
                "investigation": InvestigationRepository(conn),
                "websites": WebsiteLookupRepository(conn),
                "audit": AuditLog(reg),
            }


def message_window():
    """How many stored messages a case file carries.

    `config.MESSAGES_PER_CHANNEL`, the same attribute with the same fallback the Investigation
    page reads. A different default here would make the API's report and the console's differ
    in message count for the same channel, which is exactly what Stage C is measured against.
    """
    import config
    return getattr(config, "MESSAGES_PER_CHANNEL", 300)


# --------------------------------------------------------------------- Stage D: progress


@contextmanager
def progress():
    """(InvestigationRepository, AccountRepository) for following a task or a launch.

    Both on the run connection: "where is this task" and "which account could take it" are
    halves of one answer, and read a moment apart the page could report a task as waiting on a
    budget that has since freed.
    """
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield InvestigationRepository(conn), AccountRepository(conn)


# ------------------------------------------------------------------- Complaints

@contextmanager
def complaints():
    """`ComplaintRepository` alone, for reading a complaint and gating a report.

    The run connection, even though `complaints` is a global schema: every question it answers
    is half about a complaint and half about a channel in the dataset, and read across two
    connections a target's state could disagree with the channel row it was derived from.
    """
    from crawler.adapters.persistence.postgres.complaints.complaint_repository import ComplaintRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield ComplaintRepository(conn)


@contextmanager
def complaint_console():
    """(ComplaintRepository, DeliveryRepository, AuditLog) for the complaints work queue.

    The outbox comes with it because the console is the only reader that needs it: their tool
    is being told, so what we have said is our record rather than an answer to their question.
    """
    from crawler.adapters.persistence.postgres.complaints.complaint_repository import ComplaintRepository
    from crawler.adapters.persistence.postgres.complaints.delivery_repository import DeliveryRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield ComplaintRepository(conn), DeliveryRepository(conn), AuditLog(reg)


@contextmanager
def complaint_intake():
    """(ComplaintRepository, SeedRepository, SeedRegistry, AuditLog) for filing a complaint.

    Four, because filing one is four separate records: the complaint's own view of what it
    named, the crawl work, the standing nomination that outlives the dataset, and the audit
    row. `SeedRepository` is not optional -- it is the single path a human-chosen target takes
    into the queue, shared with the Seeds page and the Investigation launcher.
    """
    from crawler.adapters.persistence.postgres.complaints.complaint_repository import ComplaintRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield (ComplaintRepository(conn), SeedRepository(conn), SeedRegistry(reg),
                   AuditLog(reg))


@contextmanager
def complaint_delivery():
    """(ComplaintRepository, DeliveryRepository, case-file repositories, AuditLog).

    What the dispatcher needs to decide, render and record in one pass. One run connection for
    all of it, for the reason `complaint_report` states: a result is a single claim about a
    channel at one moment, and the state it is delivered under must be the state its document
    was built from.
    """
    from crawler.adapters.persistence.postgres.complaints.complaint_repository import ComplaintRepository
    from crawler.adapters.persistence.postgres.complaints.delivery_repository import DeliveryRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield ComplaintRepository(conn), DeliveryRepository(conn), {
                "channels": ChannelRepository(conn),
                "evidence": ChannelEvidenceRepository(conn),
                "messages": MessageRepository(conn),
                "graph": GraphRepository(conn),
                "investigation": InvestigationRepository(conn),
                "websites": WebsiteLookupRepository(conn),
            }, AuditLog(reg)


@contextmanager
def complaint_report():
    """Everything a complaint's report needs: the complaint, the case file's repositories,
    and the audit log.

    One connection for the whole thing, for the reason `case_file` states: a report is a
    single claim about a channel at one moment.
    """
    from crawler.adapters.persistence.postgres.complaints.complaint_repository import ComplaintRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield ComplaintRepository(conn), {
                "channels": ChannelRepository(conn),
                "evidence": ChannelEvidenceRepository(conn),
                "messages": MessageRepository(conn),
                "graph": GraphRepository(conn),
                "investigation": InvestigationRepository(conn),
                "websites": WebsiteLookupRepository(conn),
                "audit": AuditLog(reg),
            }, AuditLog(reg)


# ------------------------------------------------------- The labelling study (contained)


@contextmanager
def label_study():
    """`LabelStudyRepository` on the run connection.

    The run connection because the cards are read from `public.channels` and
    `public.message_evidence`; the verdicts go to `research`, which lives in the same
    database. Nothing here reaches the registry, because a verdict is study data and not an
    audited operation — see `channel_labelling.record_label`.
    """
    from crawler.adapters.persistence.postgres.research.label_study_repository import LabelStudyRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        yield LabelStudyRepository(conn)


@contextmanager
def label_study_admin():
    """(LabelStudyRepository, AuditLog) — drawing the cohort, which is audited."""
    from crawler.adapters.persistence.postgres.research.label_study_repository import LabelStudyRepository
    with run_connection(RUN) as conn:
        conn.autocommit = True
        with registry_connection() as reg:
            reg.autocommit = True
            yield LabelStudyRepository(conn), AuditLog(reg)
