"""Each crawler account as it stands now: its budgets, its session, and whether a worker is up.

The facts `domain/policy/waiting.py` decides over. An adapter because they come from
`account_manager`, `config` and `process_manager`, which the domain may not import.
"""

from crawler.adapters import crawl_budget


def session_of(account):
    """The session name `process_manager` knows this account by, or "" when it has none.

    The one definition: five places spelled this out, and one spelled differently reports
    every worker as down.
    """
    return (account.get("session_file") or "").removesuffix(".session")


def uptimes(workers):
    """Session name -> uptime, for the running workers only.

    A stopped worker's last uptime is not a duration anything can be compared against.
    """
    return {w.get("session_name"): w.get("uptime")
            for w in workers if w.get("running")}


def with_state(roster, *, workers=None, processes=None):
    """The roster, each row also carrying its caps, its session and its worker.

    `authorized` is read per session: a session revoked from a phone still looks healthy in
    the database.
    """
    if processes is None:
        from crawler.adapters import worker_supervisor as process_manager
        processes = process_manager
    running = uptimes(workers if workers is not None
                      else processes.get_all_worker_statuses())
    out = []
    for account in crawl_budget.with_caps(roster):
        session = session_of(account)
        out.append({
            **account,
            "session": session,
            "worker_running": session in running,
            "worker_uptime": running.get(session),
            "authorized": (processes.is_session_authorized(session)
                           if session else False),
        })
    return out


def uptime_by_account(fleet):
    """Account id **as text** -> its worker's uptime, for `waiting.orphaned_claim`.

    Text because JSONB `->>` always yields text; an integer key misses every row and looks
    entirely correct.
    """
    return {str(a["account_id"]): a.get("worker_uptime") for a in fleet}
