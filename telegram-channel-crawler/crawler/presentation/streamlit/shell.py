"""App chrome: the things that belong to every page rather than to one.

**There is no dataset picker any more.** Every run was merged into `default` and the six other
schemas dropped, so there is one dataset and nothing to choose between.

Removing the control was the point rather than a consequence. Once Reverse Lookup and Seeds
started reading the global `intel` and `crawl` schemas, the selector governed three pages and
was ignored by two, with nothing on the control itself to say which — an analyst could not
tell from looking whether what was on screen was scoped. A picker that means different things
on different pages is worse than either extreme.

`run` is still threaded through the repositories and use cases, pinned to `default`. Ripping
that parameter out would be a large mechanical change through code that currently works, for
no behavioural gain — the same judgement `CLAUDE.md` records about not finishing the `db_pg`
split as a project. What it costs is one constant; what it buys is that a second dataset
remains possible without reconstructing the plumbing.
"""

from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN


def render_run_selector(actor):
    """No-op kept as the shell's seam for anything global that belongs beside the nav.

    Returns the single dataset so callers need no branch. Retained rather than deleted
    because `app.py` calls it once per rerun and the sidebar is where a future global control
    would go; an empty function is cheaper to find than a removed one.
    """
    return None if actor is None else DEFAULT_RUN
