"""The Control Center's monitoring numbers for one run, in a single read.

Counts and distributions only — no rows. Read together so the panel describes the crawl at
one moment rather than at fourteen.
"""

from psycopg2.extras import DictCursor

from crawler.domain.policy import risk


class CrawlStatsRepository:
    """Monitoring reads for one run. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def snapshot(self):
        """Channel, task, entity and risk counts, plus the recent and active task lists."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT status, count(*) as cnt FROM channels GROUP BY status")
            channel_stats = {row["status"]: row["cnt"] for row in cur.fetchall()}

            cur.execute("SELECT status, count(*) as cnt FROM crawl_tasks GROUP BY status")
            task_stats = {row["status"]: row["cnt"] for row in cur.fetchall()}

            cur.execute("SELECT task_type, status, count(*) as cnt FROM crawl_tasks GROUP BY task_type, status")
            task_type_stats = {}
            for row in cur.fetchall():
                tt = row["task_type"]
                task_type_stats.setdefault(tt, {})[row["status"]] = row["cnt"]

            cur.execute("SELECT count(*) FROM urls")
            url_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM domains")
            domain_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM crypto_wallets")
            wallet_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM emails")
            email_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM phone_numbers")
            phone_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM message_evidence")
            message_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM edges")
            edge_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM bots")
            bot_count = cur.fetchone()["count"]

            cur.execute("""
                SELECT t.task_id, t.channel_id, t.target_identifier, t.task_type,
                       t.status, t.finished_at, t.retry_count, t.last_error,
                       c.title, c.username
                FROM crawl_tasks t
                LEFT JOIN channels c ON t.channel_id = c.channel_id
                ORDER BY COALESCE(t.finished_at, t.started_at, t.created_at) DESC, t.task_id DESC
                LIMIT 30
            """)
            recent_tasks = [dict(row) for row in cur.fetchall()]

            cur.execute("""
                SELECT t.task_id, t.channel_id, t.target_identifier, t.task_type,
                       t.started_at, t.progress, t.progress_at, t.params, c.title,
                       -- From the DATABASE's clock, never the worker's. Three workers have
                       -- three clocks, and "no update for four minutes" is exactly the
                       -- reading that must not come from the machine that has gone quiet.
                       EXTRACT(EPOCH FROM (NOW() - t.progress_at))::int AS silent_for
                FROM crawl_tasks t
                LEFT JOIN channels c ON t.channel_id = c.channel_id
                WHERE t.status = 'CLAIMED'
                ORDER BY t.started_at DESC, t.task_id DESC
            """)
            active_tasks = [dict(row) for row in cur.fetchall()]

            cur.execute(f"""
                SELECT
                    -- The effective score, so these agree with the Dashboard's bands. Two
                    -- pages disagreeing about how many High Risk channels there are is a
                    -- support ticket nobody can resolve from either page. Thresholds come
                    -- from crawler.domain.policy.risk, the one place they are allowed to
                    -- be defined, and are interpolated rather than passed as query
                    -- parameters only because they are ints from that constant, never
                    -- user input.
                    count(*) FILTER (WHERE effective_risk_score >= {risk.HIGH_RISK_THRESHOLD})
                        as high_risk,
                    count(*) FILTER (WHERE effective_risk_score >= {risk.MEDIUM_RISK_THRESHOLD}
                                       AND effective_risk_score < {risk.HIGH_RISK_THRESHOLD})
                        as med_risk,
                    count(*) FILTER (WHERE effective_risk_score < {risk.MEDIUM_RISK_THRESHOLD}
                                       AND status = 'DONE') as low_risk
                FROM channels
            """)
            risk_dist = dict(cur.fetchone())

        return {
            "channel_stats": channel_stats,
            "task_stats": task_stats,
            "task_type_stats": task_type_stats,
            "entity_counts": {
                "urls": url_count,
                "domains": domain_count,
                "wallets": wallet_count,
                "emails": email_count,
                "phones": phone_count,
                "messages": message_count,
                "edges": edge_count,
                "bots": bot_count,
            },
            "recent_tasks": recent_tasks,
            "active_tasks": active_tasks,
            "risk_dist": risk_dist,
        }
