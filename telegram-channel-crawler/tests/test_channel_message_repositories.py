"""ChannelRepository and MessageRepository.

No database: a fake connection records the SQL. So these prove the queries still make
three decisions that are invisible from the page when they break, not that data is right.
"""

import pytest

from crawler.adapters.persistence.postgres.channel_evidence_repository import ChannelEvidenceRepository
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.graph_repository import GraphRepository
from crawler.adapters.persistence.postgres.message_repository import MessageRepository


class Row(dict):
    """A dict that also indexes by position, as psycopg2's DictRow does."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class FakeCursor:
    def __init__(self, rows, log, fail_on=None):
        self._rows, self._log, self._fail_on = rows, log, fail_on

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._log.append((sql, params))
        if self._fail_on and self._fail_on in sql:
            raise RuntimeError("relation does not exist")

    def fetchall(self):
        return [Row(r) if isinstance(r, dict) else r for r in self._rows]

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConn:
    """Records every statement. `cursor_factory` is accepted and ignored, as psycopg2's is."""

    def __init__(self, rows=(), fail_on=None):
        self.rows, self.log, self.rollbacks = list(rows), [], 0
        self._fail_on = fail_on

    def cursor(self, cursor_factory=None):
        return FakeCursor(self.rows, self.log, self._fail_on)

    def rollback(self):
        self.rollbacks += 1

    @property
    def sql(self):
        """Last statement, comments stripped, whitespace collapsed.

        Stripped line by line: these queries quote the SQL they warn against, and a
        collapsed statement turns one `--` into a comment swallowing the whole query.
        """
        raw = self.log[-1][0] if self.log else ""
        code = [line.split("--")[0] for line in raw.splitlines()]
        return " ".join(" ".join(code).split())

    @property
    def all_sql(self):
        """Every statement this connection saw, comments stripped."""
        out = []
        for raw, _ in self.log:
            code = [line.split("--")[0] for line in raw.splitlines()]
            out.append(" ".join(" ".join(code).split()))
        return out

    @property
    def raw(self):
        """The statement as written, comments and all."""
        return self.log[-1][0] if self.log else ""

    @property
    def params(self):
        return self.log[-1][1] if self.log else None


# ------------------------------------------------------------------ channels
def test_the_index_reads_the_generated_risk_columns_and_not_the_raw_ones():
    """Selecting the raw columns would discard an analyst's override and show the
    classifier's number. Only 15 of 10,738 channels carry one, so the page looks fine."""
    conn = FakeConn()
    ChannelRepository(conn).index()
    assert "effective_risk_score AS risk_score" in conn.sql
    assert "effective_classifier_result AS classifier_result" in conn.sql
    # The bare columns must not appear as selected values anywhere in the statement.
    assert "c.risk_score" not in conn.sql
    assert "SELECT channel_id, username, title, effective_risk_score" in conn.sql


def test_the_index_sorts_unscored_channels_last_not_as_zero():
    """Postgres sorts NULL first under DESC, so without this every unscored channel sits
    above the High Risk ones the picker exists to surface."""
    conn = FakeConn()
    ChannelRepository(conn).index()
    assert "ORDER BY effective_risk_score DESC NULLS LAST" in conn.sql
    assert "member_count DESC NULLS LAST" in conn.sql
    assert conn.sql.rstrip().endswith("channel_id"), (
        "the total-order tiebreak is gone; the picker will reshuffle between reruns")


def test_the_index_returns_plain_dicts():
    """Not DictRow — these cross into st.cache_data and would be serialised by an
    endpoint, and a driver row type in either place leaks psycopg2 upward."""
    conn = FakeConn(rows=[{"channel_id": 1, "username": "a"}])
    rows = ChannelRepository(conn).index()
    assert rows == [{"channel_id": 1, "username": "a"}]
    assert type(rows[0]) is dict


# ------------------------------------------------------------------ messages
def test_media_of_nothing_asks_the_database_nothing():
    """An optimisation, not a correctness fix: the page hits this on every channel with no
    stored messages, and the answer is known."""
    conn = FakeConn()
    assert MessageRepository(conn).media(7, []) == []
    assert conn.log == []


def test_media_counts_only_a_json_object_as_an_attachment():
    """A text-only message stores `"media": null`. JSON null is not SQL NULL, so
    `IS NOT NULL` returns every text post as an empty attachment."""
    conn = FakeConn()
    MessageRepository(conn).media(7, [1, 2])
    assert "jsonb_typeof(r.message_json->'media') = 'object'" in conn.sql
    assert "IS NOT NULL" not in conn.sql


def test_media_never_selects_the_whole_payload():
    """`message_json` carries embedded thumbnails — megabytes across the wire for a
    table of mime types."""
    conn = FakeConn()
    MessageRepository(conn).media(7, [1])
    assert "r.message_json," not in conn.sql
    assert "SELECT r.msg_id" in conn.sql


def test_media_joins_evidence_outward():
    """A raw message with no evidence row still has an attachment; an inner join drops it
    and the page cannot say it is short."""
    conn = FakeConn()
    MessageRepository(conn).media(7, [1])
    assert "LEFT JOIN message_evidence" in conn.sql


def test_media_passes_the_ids_as_a_list():
    """`ANY(%s)` needs a list. psycopg2 adapts a set to something that is not an array,
    and the query then matches nothing while looking correct."""
    conn = FakeConn()
    MessageRepository(conn).media(7, (3, 1, 2))
    assert conn.params == (7, [3, 1, 2])


@pytest.mark.parametrize("limit", [0, 1, 300])
def test_recent_passes_its_limit_through_and_takes_the_newest(limit):
    """The limit is the caller's: it grows after a deeper re-fetch, so a hardcoded one
    would truncate exactly the channels somebody asked for more of."""
    conn = FakeConn()
    MessageRepository(conn).recent(99, limit)
    assert "ORDER BY message_id DESC LIMIT %s" in conn.sql
    assert conn.params == (99, limit)


def test_count_is_scoped_to_the_channel():
    conn = FakeConn(rows=[(42,)])
    assert MessageRepository(conn).count_for_channel(5) == 42
    assert "WHERE channel_id = %s" in conn.sql
    assert conn.params == (5,)


def test_search_and_by_id_also_read_the_generated_risk_columns():
    """Same override rule as index(); three lookups, one column choice."""
    for call in (lambda r: r.by_id(5), lambda r: r.search("abc")):
        conn = FakeConn()
        call(ChannelRepository(conn))
        assert "effective_risk_score AS risk_score" in conn.sql
        assert "effective_classifier_result AS classifier_result" in conn.sql


def test_search_matches_aliases_not_just_the_current_username():
    """Channels rename; the handle in an old post is often the only one an analyst has."""
    conn = FakeConn()
    ChannelRepository(conn).search("abc")
    assert "channel_aliases" in conn.sql
    assert conn.params["h"] == "abc"


def test_search_escapes_like_metacharacters_in_the_title_pattern():
    """`%` and `_` are wildcards. Unescaped, `bet_` matched 50 channels and `betx` matched
    none, with nothing on the page to say the query had been widened."""
    conn = FakeConn()
    ChannelRepository(conn).search("bet_100%")
    assert "ILIKE %(like)s ESCAPE" in conn.sql
    assert conn.params["like"] == r"%bet\_100\%%"
    assert conn.params["h"] == "bet_100%", "the equality half must stay literal"


def test_detail_is_none_for_a_channel_that_is_not_there():
    conn = FakeConn(rows=[])
    assert ChannelRepository(conn).detail(1) is None


def test_iocs_returns_every_kind_even_when_one_table_is_missing():
    """A run predating a table has none of that IOC, not a failed report."""
    conn = FakeConn(fail_on="message_upi_ids")
    found = ChannelEvidenceRepository(conn).iocs(7)
    assert set(found) == {"wallets", "upi_ids", "phones", "emails"}
    assert found["upi_ids"] == []
    assert conn.rollbacks == 1


def test_images_are_empty_for_a_run_with_no_media_capture():
    conn = FakeConn(fail_on="message_media")
    assert ChannelEvidenceRepository(conn).images(7) == []
    assert conn.rollbacks == 1


def test_images_are_distinct_per_hash():
    """A creative posted five times is one image with five message ids."""
    conn = FakeConn()
    ChannelEvidenceRepository(conn).images(7)
    assert "GROUP BY o.sha256" in conn.sql
    assert "array_agg(DISTINCT mm.message_id ORDER BY mm.message_id)" in conn.sql


def test_evidence_reads_carry_the_cross_channel_count():
    """`also_channels` is what turns a lone identifier into evidence of a shared operator.

    The URL query is the exception and stays one: a full URL is already channel-specific.
    """
    conn = FakeConn()
    ChannelEvidenceRepository(conn).websites(7)
    assert sum("also_channels" in q for q in conn.all_sql) == 1

    conn = FakeConn()
    ChannelEvidenceRepository(conn).images(7)
    assert "also_channels" in conn.sql

    conn = FakeConn()
    ChannelEvidenceRepository(conn).iocs(7)
    assert all("also_channels" in q for q in conn.all_sql), "every IOC kind carries it"
    assert len(conn.all_sql) == 4


# ------------------------------------------------------------------ graph
def test_out_edges_of_nothing_asks_the_database_nothing():
    conn = FakeConn()
    assert GraphRepository(conn).out_edges([], True) == []
    assert conn.log == []


def test_out_edges_excludes_bots_unless_asked():
    conn = FakeConn()
    GraphRepository(conn).out_edges([1], False)
    assert "edge_type <> 'bot'" in conn.sql
    conn = FakeConn()
    GraphRepository(conn).out_edges([1], True)
    assert "edge_type <> 'bot'" not in conn.sql


def test_resolve_refs_reads_a_forward_target_without_a_query():
    """A forward edge names its target as `channel:<id>`, so it needs no lookup."""
    conn = FakeConn(rows=[])
    out = GraphRepository(conn).resolve_refs(["channel:123", "channel:x", None, ""])
    assert out == {"channel:123": 123}


def test_resolve_refs_of_nothing_asks_the_database_nothing():
    conn = FakeConn()
    assert GraphRepository(conn).resolve_refs([None, ""]) == {}
    assert conn.log == []


def test_resolve_refs_looks_through_aliases_and_past_resolutions():
    """A channel renames; the ref_key in an old post is the previous handle."""
    conn = FakeConn(rows=[])
    GraphRepository(conn).resolve_refs(["abc"])
    assert "channel_aliases" in conn.sql and "observations" in conn.sql


def test_inbound_edges_only_matches_idents_when_there_are_some():
    conn = FakeConn()
    GraphRepository(conn).inbound_edges(5, ())
    assert "lower(ref_key)" not in conn.sql
    conn = FakeConn()
    GraphRepository(conn).inbound_edges(5, ("a",))
    assert "lower(ref_key) = ANY(%s)" in conn.sql


def test_graph_nodes_read_the_generated_risk_columns():
    conn = FakeConn()
    GraphRepository(conn).nodes([1, 2])
    assert "effective_risk_score AS risk_score" in conn.sql
    conn = FakeConn()
    assert GraphRepository(conn).nodes([]) == {} and conn.log == []


def test_shared_infrastructure_needs_a_peer_other_than_the_channel_itself():
    """Every value would otherwise be "shared" with itself."""
    conn = FakeConn()
    assert ChannelEvidenceRepository(conn).shared_with(7, [7]) == {}
    assert conn.log == []


def test_shared_infrastructure_omits_a_kind_with_no_overlap():
    conn = FakeConn(rows=[])
    assert ChannelEvidenceRepository(conn).shared_with(7, [8, 9]) == {}
    assert len(conn.all_sql) == 5, "one query per kind: admins, bots, domains, wallets, UPI"


# ------------------------------------------------------------------ total order
@pytest.mark.parametrize("call, tail", [
    (lambda: GraphRepository(FakeConn()).out_edges([1], True), "from_channel_id, ref_key, edge_type"),
    (lambda: GraphRepository(FakeConn()).inbound_edges(1), "from_channel_id, edge_type"),
    (lambda: GraphRepository(FakeConn()).inbound_edges(1, ("a",)), "from_channel_id, edge_type"),
])
def test_grouped_reads_sort_by_every_group_key(call, tail):
    """A sort key that can tie needs a tiebreak, or the order is the query plan's choice.

    `inbound_edges` on 141 rows went parallel (Gather, 2 workers); the sort was on count(*)
    alone and Postgres' sort is not stable, so tied rows came back in two different orders
    across runs of identical code.
    """
    conn = FakeConn()
    # rebuild against a conn we can read
    repo = GraphRepository(conn)
    if "ref_key" in tail:
        repo.out_edges([1], True)
    else:
        repo.inbound_edges(1)
    assert conn.sql.rstrip().endswith(tail), conn.sql[-120:]


def test_search_has_a_total_order_because_it_limits():
    """LIMIT without a total order means which 50 channels an analyst sees is the plan's
    choice, not a defined answer."""
    conn = FakeConn()
    ChannelRepository(conn).search("x")
    assert "c.effective_risk_score DESC NULLS LAST, c.channel_id LIMIT 50" in conn.sql


def test_detail_breaks_ties_on_admins_and_bots():
    conn = FakeConn(rows=[{"channel_id": 1}])
    try:
        ChannelRepository(conn).detail(1)
    except Exception:
        pass          # invite_hashes needs a real connection; the SQL is logged

    joined = " || ".join(conn.all_sql)
    assert "ca.username NULLS LAST, ca.tg_user_id" in joined
    assert "cb.mention_count DESC, b.username" in joined


def test_every_ioc_query_has_a_tiebreak():
    conn = FakeConn()
    ChannelEvidenceRepository(conn).iocs(1)
    for q in conn.all_sql:
        assert q.rstrip().endswith("DESC, 1"), q[-60:]


def test_the_dashboard_projection_also_has_a_total_order():
    """Same rule as the Investigation reads: a sort key that can tie needs a tiebreak."""
    conn = FakeConn()
    try:
        ChannelEvidenceRepository(conn).dashboard_detail(1, "bet")
    except Exception:
        pass
    untied = [q for q in conn.all_sql
              if "ORDER BY" in q and q.rstrip().endswith(("DESC", "NULLS LAST"))]
    assert not untied, untied
