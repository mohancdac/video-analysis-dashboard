"""Building `intel` from the run schemas.

Purely additive: it reads collected evidence and writes the index. It never writes to a run
schema, so a projection that is wrong costs a rebuild and nothing else. That property is what
makes it safe to run against live data, and it is why the index is built before anything is
merged or dropped — the index can be checked against the runs it came from while both exist.

**Normalization happens in Python, not SQL**, even though it costs a round trip. The rule in
`domain/policy/selectors` has to be the only thing that decides what two values share an
identity; a second copy expressed in SQL would drift, and the failure when it drifts is a
reverse lookup that returns nothing and looks like an honest miss.

Aggregation happens twice for the same reason: SQL groups by the *raw* stored value because it
cannot know the rule, then Python regroups by the normalized value. Both `HTTPS://Site.com/`
and `https://site.com` reach the index as one observation with their counts summed.
"""

import psycopg2.extras

from crawler.adapters.persistence.postgres.connection import schema_for_run

from crawler.domain.policy import media as policy_media
from crawler.domain.policy import selectors as S

#: Where a channel's selectors come from: (kind, link table, fk column, value table, column).
#: `upi_ids` uses a different fk name from the rest -- an inconsistency in the run schema, not
#: worth a migration to tidy, but it has to be stated somewhere.
_SELECTOR_SOURCES = (
    (S.DOMAIN, "message_domains", "domain_id", "domains", "domain"),
    (S.URL, "message_urls", "url_id", "urls", "url"),
    (S.WALLET, "message_crypto_wallets", "wallet_id", "crypto_wallets", "address"),
    (S.PHONE, "message_phone_numbers", "phone_id", "phone_numbers", "phone"),
    (S.EMAIL, "message_emails", "email_id", "emails", "email"),
    (S.UPI, "message_upi_ids", "upi_id_ref", "upi_ids", "upi_id"),
)

#: How the Telegram crawler's own risk numbers are labelled in the index. Never compared with
#: another producer's score without a mapping somebody owns -- see `intel.entities.risk_scheme`.
RISK_SCHEME = "telegram/v1"

SOURCE = "telegram"
ENTITY_KIND = "telegram_channel"

class IntelProjection:
    """Projects one run schema into `intel`. Wraps a connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------ entry point
    def project_run(self, run, *, campaign=None):
        """Project every channel and selector in `run`. Returns a counts dict.

        Idempotent: re-running updates counts and timestamps in place rather than duplicating.
        `campaign` defaults to the run name, which is the honest provenance for a projection —
        the run is where this evidence was collected.
        """
        schema = _safe_schema(self._conn, run)
        campaign = campaign or run
        observed = self._observation_times(schema)

        counts = {"entities": self._project_entities(schema, campaign),
                  "selectors": 0, "observations": 0}
        for kind, link, fk, table, column in _SELECTOR_SOURCES:
            selectors, observations = self._project_selector(
                schema, campaign, kind, link, fk, table, column, observed)
            counts["selectors"] += selectors
            counts["observations"] += observations

        aliases = self._project_aliases(schema, campaign, observed)
        counts["selectors"] += aliases[0]
        counts["observations"] += aliases[1]

        images = self._project_media(schema, campaign, observed)
        counts["selectors"] += images[0]
        counts["observations"] += images[1]
        return counts

    # ------------------------------------------------------------------ the second clock
    def _observation_times(self, schema):
        """When each channel was last *looked at*, as `{channel_id: timestamp}`.

        Observation time is the whole reason this index can distinguish "they stopped
        promoting it" from "we stopped looking", so it cannot be left to a single column that
        is NULL for any channel the crawl reached without recording a finish time.

        The chain is ordered by how directly each source answers the question.
        `raw_messages.created_at` sits above the channel's own bookkeeping because it is the
        moment a row was actually written by a crawler — the most literal record of a look
        having happened — and it is present for exactly the channels that yield observations.
        """
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT c.channel_id,
                       COALESCE(c.last_crawled, rm.written_at, c.last_seen, c.first_seen)
                  FROM {schema}.channels c
             LEFT JOIN (SELECT channel_id, max(created_at) AS written_at
                          FROM {schema}.raw_messages GROUP BY channel_id) rm
                    ON rm.channel_id = c.channel_id
            """)
            times = {cid: when for cid, when in cur.fetchall()}

        # A run-level floor for the handful of rows where every per-channel source is NULL.
        # Approximate, and it must stay an approximation of when we looked rather than
        # `now()` — a projection run today did not observe anything today.
        fallback = max((w for w in times.values() if w is not None), default=None)
        return {"per_channel": times, "fallback": fallback}

    # ------------------------------------------------------------------ entities
    def _project_entities(self, schema, campaign):
        """Channels become entities keyed by `channel_id`, which is global to Telegram.

        A channel seen by several runs is one entity. Where they disagree the freshest crawl
        wins — measured, only 3 of 135 cross-run channels genuinely disagree, and in each case
        the runs saw different message windows, so neither verdict is wrong and the later one
        is simply better informed.

        `state` is `banned` only where the crawl actually recorded a restriction. Everything
        else is `unknown`, not `alive`: nothing has been re-checked since it was collected, and
        claiming liveness we have not verified is exactly the kind of confident wrong answer
        this index must not produce.
        """
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT c.channel_id, c.username, c.title, c.effective_risk_score, c.status,
                       c.restricted, c.first_seen, c.last_crawled, c.member_count,
                       c.effective_classifier_result, c.targets_india, c.language,
                       c.description, c.classifier_reasons, c.niche_match,
                       (SELECT count(*) FROM {schema}.message_evidence me
                         WHERE me.channel_id = c.channel_id) AS evidence_count,
                       (c.manual_classifier_result IS NOT NULL) AS risk_is_manual,
                       c.manual_risk_by,
                       c.status_state, c.status_checked_at, c.status_checked_by
                  FROM {schema}.channels c
            """)
            rows = cur.fetchall()

        payload = []
        for (cid, username, title, risk, status, restricted, first_seen, last_crawled,
             members, classifier, targets_india, language, description, reasons,
             niche_match, evidence_count, risk_is_manual, risk_set_by,
             status_state, status_checked_at, status_checked_by) in rows:
            state = "banned" if (restricted or status == "RESTRICTED") else "unknown"
            payload.append((
                ENTITY_KIND, str(cid), title or (f"@{username}" if username else None),
                _tme_link(username), SOURCE, state, last_crawled if state == "banned" else None,
                risk, RISK_SCHEME if risk is not None else None,
                first_seen, last_crawled,
                # Everything the channel CSV needs beyond the columns above. Summary metadata,
                # not evidence — the messages behind `evidence_count` stay where they were
                # collected. Carried here so a reverse lookup answers from one place instead
                # of fanning back out to whichever run happens to hold the freshest copy.
                psycopg2.extras.Json({
                    "username": username, "member_count": members,
                    "classifier_result": classifier, "targets_india": targets_india,
                    "language": language, "campaign": campaign,
                    "description": description, "classifier_reasons": reasons,
                    "niche_match": niche_match, "status": status,
                    "evidence_count": evidence_count,
                    # `risk_score` and `classifier_result` above are the *effective* values,
                    # so an analyst's escalation reaches Reverse Lookup instead of stopping at
                    # the page it was entered on. The provenance travels with them because a
                    # verdict a human set and one a model produced are different claims, and
                    # this index feeds documents that get handed on.
                    "risk_source": "analyst" if risk_is_manual else "classifier",
                    "risk_set_by": (risk_set_by or "") if risk_is_manual else "",
                    # Liveness, so a lookup can say whether a channel is still up rather than
                    # only whether Telegram has acted. `state` above is banned-or-unknown and
                    # cannot tell "checked, and live" from "nobody has looked" -- which is the
                    # distinction the whole `bans` module exists to keep.
                    "status_state": status_state,
                    "status_checked_at": status_checked_at.isoformat()
                                         if status_checked_at else None,
                    "status_checked_by": status_checked_by,
                }),
            ))

        if not payload:
            return 0
        with self._conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, """
                INSERT INTO intel.entities
                    (kind, key, display_name, link, source, state, state_at,
                     risk_score, risk_scheme, first_seen, last_seen, attrs)
                VALUES %s
                ON CONFLICT (kind, key) DO UPDATE SET
                    display_name = COALESCE(EXCLUDED.display_name, intel.entities.display_name),
                    link         = COALESCE(EXCLUDED.link, intel.entities.link),
                    first_seen   = LEAST(intel.entities.first_seen, EXCLUDED.first_seen),
                    -- Freshest crawl wins for the derived fields, and only when it is
                    -- actually fresher; a re-projection of an older run must not overwrite.
                    last_seen    = GREATEST(intel.entities.last_seen, EXCLUDED.last_seen),
                    risk_score   = CASE WHEN EXCLUDED.last_seen IS NOT NULL
                                         AND (intel.entities.last_seen IS NULL
                                              OR EXCLUDED.last_seen >= intel.entities.last_seen)
                                        THEN COALESCE(EXCLUDED.risk_score, intel.entities.risk_score)
                                        ELSE intel.entities.risk_score END,
                    risk_scheme  = COALESCE(EXCLUDED.risk_scheme, intel.entities.risk_scheme),
                    state        = CASE WHEN EXCLUDED.state = 'banned' THEN 'banned'
                                        ELSE intel.entities.state END,
                    state_at     = COALESCE(EXCLUDED.state_at, intel.entities.state_at),
                    attrs        = intel.entities.attrs || EXCLUDED.attrs
            """, payload, page_size=500)
        return len(payload)

    # ------------------------------------------------------------------ selectors
    def _project_selector(self, schema, campaign, kind, link, fk, table, column, observed):
        """One selector kind for one run.

        The SQL groups by raw stored value and carries event time from `message_evidence`.
        Observation time is supplied per channel by `_observation_times` rather than joined
        here, so every selector kind dates its sightings the same way.
        """
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT m.channel_id,
                       s.{column}                AS raw,
                       count(*)                  AS times,
                       min(me.message_date)      AS first_at,
                       max(me.message_date)      AS last_at
                  FROM {schema}.{link} m
                  JOIN {schema}.{table} s ON s.id = m.{fk}
             LEFT JOIN {schema}.message_evidence me
                    ON me.channel_id = m.channel_id AND me.message_id = m.message_id
                 WHERE s.{column} IS NOT NULL
              GROUP BY m.channel_id, s.{column}
            """)
            rows = cur.fetchall()
        return self._write(rows, kind, campaign, observed)

    def _project_aliases(self, schema, campaign, observed):
        """Handles come from `channel_aliases`, which already records first/last sighting.

        Worth indexing separately from the channel's current username: a handle survives a
        rename, and an analyst handed an old handle from a report needs it to resolve.
        """
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT a.channel_id, a.alias, 1, a.first_seen, a.last_seen
                  FROM {schema}.channel_aliases a
                 WHERE a.alias IS NOT NULL
            """)
            rows = cur.fetchall()
        return self._write(rows, S.TG_HANDLE, campaign, observed)

    def _project_media(self, schema, campaign, observed):
        """Images become `image_sha256` selectors, so a creative is searchable like any other.

        The content hash is already the primary key of `media.objects`, so unlike every other
        selector there is no value table to dedupe against — the hash *is* the value.

        **Exact bytes, not a perceptual hash, and that is a measured choice.** A re-encoded or
        watermarked repost gets a different SHA-256, so this only finds literal file reuse.
        Computing dHash over all 3501 stored images and comparing what each scheme links:
        SHA-256 connects 47 channel pairs, perceptual connects 48 — one extra edge for a new
        index, a backfill and a similarity search. Not worth it on this corpus. If operators
        start re-encoding (141 files here already are re-encodes of another), the natural home
        for a perceptual hash is the OCR desktop, which decodes every image anyway.

        **Images and APKs are separated by the sniffed format**, which lives on
        `media.objects` rather than on the run's `message_media` — the junction stores only
        the hash. Before APK downloading existed every blob was projected as `image_sha256`
        regardless, so without this join an installer would be indexed as a creative and an
        analyst uploading an APK would be told it was an image. Formats outside both sets
        (video today) are no longer added to `image_sha256`; rows already written for them
        are left alone, because this projection upserts and never deletes evidence.
        """
        if not _table_exists(self._conn, schema, "message_media"):
            return 0, 0
        selectors = observations = 0
        for kind, formats in ((S.IMAGE_SHA256, sorted(policy_media.OCR_FORMATS)),
                              (S.APK_SHA256, ["apk"])):
            wrote_s, wrote_o = self._project_blobs(schema, campaign, observed, kind, formats)
            selectors += wrote_s
            observations += wrote_o
        return selectors, observations

    def _project_blobs(self, schema, campaign, observed, kind, formats):
        """One selector kind's worth of stored blobs, chosen by sniffed format."""
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT mm.channel_id, mm.sha256, count(*) AS times,
                       min(me.message_date) AS first_at, max(me.message_date) AS last_at
                  FROM {schema}.message_media mm
                  JOIN media.objects mo ON mo.sha256 = mm.sha256
             LEFT JOIN {schema}.message_evidence me
                    ON me.channel_id = mm.channel_id AND me.message_id = mm.message_id
                 WHERE mm.sha256 IS NOT NULL AND mo.format = ANY(%s)
              GROUP BY mm.channel_id, mm.sha256
            """, (list(formats),))
            rows = cur.fetchall()
        return self._write(rows, kind, campaign, observed)

    # ------------------------------------------------------------------ the write
    def _write(self, rows, kind, campaign, observed):
        """Normalize, regroup, upsert. Returns (selectors, observations)."""
        per_channel = observed["per_channel"]
        fallback = observed["fallback"]

        grouped = {}
        for channel_id, raw, times, first_at, last_at in rows:
            norm = S.normalize(kind, raw)
            if not norm:
                continue
            observed_at = per_channel.get(channel_id) or fallback
            key = (channel_id, norm)
            existing = grouped.get(key)
            if existing is None:
                grouped[key] = [raw, int(times or 0), first_at, last_at, observed_at]
                continue
            existing[1] += int(times or 0)
            existing[2] = _min(existing[2], first_at)
            existing[3] = _max(existing[3], last_at)
            existing[4] = _max(existing[4], observed_at)

        if not grouped:
            return 0, 0

        distinct = {norm: raw for (_cid, norm), (raw, *_rest) in grouped.items()}
        with self._conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, """
                INSERT INTO intel.selectors (kind, value_norm, value_display)
                VALUES %s
                ON CONFLICT (kind, value_norm) DO NOTHING
            """, [(kind, norm, raw) for norm, raw in distinct.items()], page_size=1000)

            cur.execute("""
                SELECT value_norm, selector_id FROM intel.selectors
                 WHERE kind = %s AND value_norm = ANY(%s)
            """, (kind, list(distinct)))
            selector_ids = dict(cur.fetchall())

            cur.execute("""
                SELECT key, entity_id FROM intel.entities
                 WHERE kind = %s AND key = ANY(%s)
            """, (ENTITY_KIND, [str(cid) for cid, _ in grouped]))
            entity_ids = dict(cur.fetchall())

        payload = []
        for (channel_id, norm), (raw, times, first_at, last_at, observed_at) in grouped.items():
            entity_id = entity_ids.get(str(channel_id))
            selector_id = selector_ids.get(norm)
            # A link row for a channel with no `channels` row is possible — the crawl saw the
            # reference before it resolved the channel. Skipping keeps the FK honest; the
            # channel gets its observations on the next projection after it is resolved.
            if entity_id is None or selector_id is None:
                continue
            # An observation nobody can date is not an observation. Dropping it is better than
            # inventing a time, because every question this index answers about staleness reads
            # that column and a fabricated value would be indistinguishable from a real one.
            if observed_at is None:
                continue
            payload.append((entity_id, selector_id, SOURCE, times, first_at, last_at,
                            observed_at, observed_at, raw, campaign))

        if not payload:
            return len(distinct), 0
        with self._conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, """
                INSERT INTO intel.observations
                    (entity_id, selector_id, source, times, first_at, last_at,
                     first_observed, last_observed, raw_value, campaign)
                VALUES %s
                ON CONFLICT (entity_id, selector_id, source) DO UPDATE SET
                    times          = GREATEST(intel.observations.times, EXCLUDED.times),
                    first_at       = LEAST(intel.observations.first_at, EXCLUDED.first_at),
                    last_at        = GREATEST(intel.observations.last_at, EXCLUDED.last_at),
                    first_observed = LEAST(intel.observations.first_observed,
                                           EXCLUDED.first_observed),
                    last_observed  = GREATEST(intel.observations.last_observed,
                                              EXCLUDED.last_observed),
                    raw_value      = COALESCE(intel.observations.raw_value, EXCLUDED.raw_value)
            """, payload, page_size=1000)
        return len(distinct), len(payload)


# ---------------------------------------------------------------------------- helpers
def _table_exists(conn, schema, table):
    """Whether a run has this table. `message_media` postdates the older runs, and a
    projection must report no images rather than failing on a table that never existed."""
    with conn.cursor() as cur:
        cur.execute("""SELECT 1 FROM information_schema.tables
                        WHERE table_schema = %s AND table_name = %s""", (schema, table))
        return bool(cur.fetchone())


def _safe_schema(conn, run):
    """The schema holding `run`, confirmed to exist, so it can be interpolated into SQL.

    Schema names cannot be parameterised, and the run name reaches here from a page and a CLI.
    Checking it against `pg_namespace` means only a name Postgres already has can ever be
    substituted — a whitelist maintained by the database rather than by this module.

    **The run name is not the schema name.** `default` lives in `public` — see the
    single-dataset move in `CLAUDE.md` — so resolving it through `schema_for_run` rather
    than using it directly is what makes this work at all. It did not: the projection raised
    `no such run schema: 'default'` for the only dataset there is, so nothing had refreshed
    the index since the runs were merged and Reverse Lookup was quietly answering from a
    frozen snapshot.
    """
    schema = schema_for_run(run)
    with conn.cursor() as cur:
        cur.execute("SELECT nspname FROM pg_namespace WHERE nspname = %s", (schema,))
        if not cur.fetchone():
            raise ValueError(f"no such run schema: {schema!r} (for run {run!r})")
    return schema


def _min(a, b):
    return a if b is None else b if a is None else min(a, b)


def _max(a, b):
    return a if b is None else b if a is None else max(a, b)


def _tme_link(username):
    return f"https://t.me/{username}" if username else None


__all__ = ["ENTITY_KIND", "RISK_SCHEME", "SOURCE", "IntelProjection"]
