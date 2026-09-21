"""The channel report format.

Reports leave the building. Two produced a month apart are compared side by side by someone
who has never seen this console, so the properties worth testing are about the *document*
being stable — every section present, always in the same order, an empty one saying so — not
about how any single value is worded.
"""

from datetime import date, datetime, timezone
import pytest

from crawler.application import channel_report_use_case as R
from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy import bans
from crawler.domain.policy.permissions import Action, NotAuthorized, Role, can


class RecordingRenderer:
    def __init__(self, out=b"%PDF-1.4 fake"):
        self.calls = []
        self._out = out

    def render(self, document):
        self.calls.append(document)
        return self._out


class RecordingAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append((actor, action, kwargs))


ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=1, username="root", role=Role.ADMIN)

CASE = {
    "channel": {"channel_id": 3385374840, "username": "abhilooters1",
                "title": "𝗔𝗯𝗵𝗶 𝗟𝗼𝗼𝘁𝗲𝗿𝘀", "members": 12000, "targets_india": True,
                "india_signals": ["UPI ID present"], "restricted": False},
    "verdict": {"classification": "High Risk (Gambling)", "risk_score": 72,
                "signals": [{"severity": "high", "category": "payment",
                             "detail": "UPI ID", "matched": ["x@psb"], "points": 20}]},
    "iocs": {"upi_ids": [{"value": "yonorummy.com@psb", "mentions": 4, "also_channels": 3}],
             "phones": [{"value": "+919352108965", "source": "whatsapp_link",
                         "mentions": 2, "also_channels": 0}]},
    "websites": [{"domain": "yesspin1.com", "mentions": 9, "also_in_channels": 2}],
    "attachments": {"counts": {"photo": 45}, "files": []},
    "messages": [{"message_id": 1, "date": "2026-07-01", "has_media": True, "text": "join"}],
    "images": [],
}


# --------------------------------------------------------------------------- the guard
def test_an_analyst_may_generate_a_report():
    """Filing reports is the job. A capability analysts lack is one an admin must do for
    them, which defeats the purpose of the page."""
    assert can(Role.ANALYST, Action.REPORT_GENERATE)


def test_an_unauthenticated_caller_never_reaches_the_renderer():
    """A guard that fires after the document is built is decoration."""
    renderer = RecordingRenderer()
    with pytest.raises(NotAuthorized):
        R.generate_channel_report(None, "default", CASE, renderer=renderer)
    assert renderer.calls == []


def test_the_refusal_is_audited_as_nothing_at_all():
    audit = RecordingAudit()
    renderer = RecordingRenderer()
    with pytest.raises(NotAuthorized):
        R.generate_channel_report(None, "default", CASE, renderer=renderer, audit=audit)
    assert renderer.calls == [] and audit.entries == []


def test_a_successful_report_is_audited_without_its_contents():
    """An audit row records that a document left the system — not a second copy of the
    evidence in it."""
    audit = RecordingAudit()
    R.generate_channel_report(ADMIN, "default", CASE,
                              renderer=RecordingRenderer(), audit=audit)
    assert len(audit.entries) == 1
    _actor, action, kwargs = audit.entries[0]
    assert action is Action.REPORT_GENERATE
    assert kwargs["target_key"] == "3385374840"
    blob = str(kwargs["detail"])
    assert "yonorummy" not in blob and "join" not in blob


# --------------------------------------------------------------------------- the format
def _html(case=None, layout=None):
    """The report HTML. **Defaults to the evidence layout**, because that is the document
    these tests are about: the twelve collected sections, which the 3.0 deliverable does not
    carry — it is the analyst's four-section starting point and the evidence lives in the
    other report. Tests for 3.0 pass `layout=R.DELIVERABLE` and live at the end of the file."""
    return R.build_report_html(case if case is not None else CASE,
                               {"run": "default", "generated_by": "asha",
                                "generated_at": None, "layout": layout or R.EVIDENCE,
                                "format_version": R.FORMAT_VERSION})


def test_every_section_appears_in_the_fixed_order():
    html = _html()
    positions = [html.find(f'data-section="{name}"') for name in R.SECTIONS]
    assert all(p >= 0 for p in positions), [
        n for n, p in zip(R.SECTIONS, positions) if p < 0]
    assert positions == sorted(positions), "sections must not be reordered"


def test_an_empty_section_says_so_rather_than_vanishing():
    """A missing section and an empty one mean different things to someone reading a stack of
    these, and only one of them is honest."""
    html = _html({"channel": {"channel_id": 1}, "verdict": {}})
    for name in R.SECTIONS:
        assert f'data-section="{name}"' in html, name
    assert "None." in html


def test_the_images_section_is_last():
    """It is the largest part and the part a reader scans; anywhere else it pushes the
    findings past the first page."""
    assert R.SECTIONS[-1] == "Images posted"
    html = _html()
    assert (html.find('data-section="Images posted"')
            > html.find('data-section="Message sample"'))


def test_provenance_is_in_the_document():
    """A report that omits its own basis invites being read as current long after it is.

    The document id and the format version, so a reader holding two of these can tell them
    apart and tell whether they are comparable. Trimmed to that on 2026-09-15."""
    html = _html()
    for expected in ("TCR-", R.FORMAT_VERSION):
        assert expected in html


def test_the_footer_names_neither_the_analyst_nor_the_run():
    """Removed at the owner's instruction. The analyst is still on the `REPORT_GENERATE`
    audit row -- which is the attributable copy, and the one that survives the document being
    forwarded -- and `run` has printed the single word `default` since the schemas merged."""
    html = _html()
    footer = html[html.index("<footer>"):]
    assert "asha" not in footer
    assert "default" not in footer


def test_a_report_pulled_under_a_complaint_still_says_which_one():
    """Why a document exists when an analyst did not press the button. The evidence layout
    keeps it in the footer; the deliverable puts it where the reference report does, under
    `Complaint:` at the head of section 1. Both must carry it — a report that reaches a
    recipient without saying what it was issued for cannot be filed against anything."""
    meta = {"run": "default", "generated_by": "svc", "generated_at": None,
            "format_version": R.FORMAT_VERSION, "issued_for": "complaint CX-1174"}
    assert "issued for complaint CX-1174" in R.build_report_html(
        CASE, {**meta, "layout": R.EVIDENCE})

    deliverable = R.build_report_html(CASE, {**meta, "layout": R.DELIVERABLE})
    assert "Complaint:" in deliverable and "complaint CX-1174" in deliverable


def test_a_restriction_is_stated_prominently():
    case = dict(CASE)
    case["channel"] = {**CASE["channel"], "restricted": True,
                       "restriction_reason": "violated local laws"}
    html = _html(case)
    assert "restricted this channel" in html
    assert "violated local laws" in html


def test_a_legal_takedown_leads_with_the_jurisdiction_that_acted():
    """"Restricted under local law (India)" is a jurisdiction acting on the conduct this
    report describes. Leaving that inside Telegram's own sentence understates the strongest
    external evidence the document carries — see `domain/policy/bans.py`."""
    case = dict(CASE)
    case["channel"] = {
        **CASE["channel"], "restricted": True,
        "restriction_reason": "all/law: This channel can’t be displayed because it "
                              "violated local laws (India)."}
    html = _html(case)
    assert "Already banned: Local law (India)" in html
    # And the identity table says which, rather than a bare yes.
    assert "yes, Local law (India)" in html


def test_an_apple_restriction_is_not_dressed_up_as_a_legal_finding():
    case = dict(CASE)
    case["channel"] = {
        **CASE["channel"], "restricted": True,
        "restriction_reason": "ios/appleterms: Unfortunately, this channel couldn't be "
                              "displayed on your device."}
    html = _html(case)
    assert "Apple terms" in html
    assert "Local law" not in html


def test_an_unrestricted_channel_says_so_rather_than_omitting_the_row():
    """`_fields` drops empty values, so a blank would remove the row entirely and read as
    though the question was never asked."""
    assert "no" in _html()
    assert "Already banned" not in _html()


# ------------------------------------------------------------------ is it still there
def _live(**channel):
    return {**CASE, "channel": {**CASE["channel"], **channel}}


def test_a_channel_nobody_checked_says_so_and_does_not_imply_it_is_up():
    """The majority of the corpus, and the whole reason `bans.status` returns UNCHECKED rather
    than LIVE. A report that omitted the row would read as though the question was never
    asked; one that said "live" would assert something nobody established."""
    html = _html()
    assert "Still up?" in html
    assert "not checked" in html


def test_a_verified_channel_states_when_and_by_what():
    """"Live" with no date cannot be told apart from "nobody has looked", which is the
    opposite conclusion. The checker matters too: an analyst deciding to look and the crawl
    reading the restriction on its way past are different claims."""
    from datetime import datetime, timezone
    html = _html(_live(status_state="live",
                       status_checked_at=datetime(2026, 8, 11, 9, 30, tzinfo=timezone.utc),
                       status_checked_by="asha"))
    assert "2026-08-11" in html
    assert "asha" in html


def test_a_check_by_the_crawl_is_not_presented_as_somebody_deciding_to_look():
    from datetime import datetime, timezone
    html = _html(_live(status_state="live",
                       status_checked_at=datetime(2026, 8, 11, 9, 30, tzinfo=timezone.utc),
                       status_checked_by=bans.CHECKED_BY_CRAWL))
    assert "by the crawl" in html


def test_an_old_check_says_it_is_old():
    """A verdict from four months ago is not a current one, and a document that presents it
    as current is the failure this row exists to prevent."""
    from datetime import datetime, timedelta, timezone
    old_check = datetime.now(timezone.utc) - timedelta(days=bans.STALE_AFTER_DAYS + 30)
    html = _html(_live(status_state="live", status_checked_at=old_check))
    assert "stale" in html


def test_a_banned_channel_reports_both_the_ban_and_the_liveness():
    """They answer different questions. "Restricted: yes" says Telegram acted. "Still up?"
    says what we believe now, and a recipient acting on this needs both."""
    from datetime import datetime, timezone
    html = _html(_live(restricted=True,
                       restriction_reason="all/law: violated local laws (India)",
                       status_state="banned",
                       status_checked_at=datetime(2026, 8, 11, tzinfo=timezone.utc)))
    assert "yes, Local law (India)" in html
    assert "Still up?" in html


def test_the_liveness_row_never_vanishes():
    """`_fields` drops empty values, so a blank would remove the row and read as though the
    document never considered whether the channel exists."""
    for case in (_html(), _html({"channel": {"channel_id": 1}, "verdict": {}})):
        assert "Still up?" in case


# --------------------------------------------------------------- whose verdict this is
def _verdict(**extra):
    return {**CASE, "verdict": {**CASE["verdict"], **extra}}


def test_a_classifier_verdict_is_labelled_as_the_machines_working():
    """Unchanged for the 2,982 channels nobody has overruled."""
    html = _html()
    assert "Automated classifier output" in html
    assert "Set by" not in html


def test_an_analyst_verdict_says_so_and_names_who_set_it():
    """A score a human set and a score a model produced are different claims, and this
    document is the one that leaves the building. Printing 85/100 with no attribution presents
    a judgement as a measurement — see `domain/policy/risk.py`."""
    html = _html(_verdict(risk_score=85, classification="High Risk (Gambling)",
                          risk_source="analyst", risk_set_by="vedant",
                          risk_reason="posts daily cricket odds with UPI collection",
                          risk_set_at="2026-08-07T15:31:35+00:00"))
    assert "Set by" in html
    assert "vedant" in html
    assert "2026-08-07" in html
    assert "Analyst assessment" in html


def test_the_reason_the_classifier_was_overruled_is_printed():
    """The field is mandatory and minimum-length precisely so a later reader can tell why.
    Collecting it and not printing it would make the requirement pointless."""
    html = _html(_verdict(risk_source="analyst", risk_set_by="vedant",
                          risk_reason="posts daily cricket odds with UPI collection"))
    assert "posts daily cricket odds with UPI collection" in html


def test_the_classifiers_own_numbers_survive_beside_the_override():
    """"The model said 12, we say 85" is the finding. Dropping the model's half would make
    the override unreviewable by anyone who did not watch it being entered."""
    html = _html(_verdict(risk_score=85, classification="High Risk (Gambling)",
                          risk_source="analyst", risk_set_by="vedant",
                          risk_reason="clear satta bazaar content, UPI collection",
                          classifier_classification="Low Risk / Clean",
                          classifier_risk_score=12))
    assert "Classifier said" in html
    assert "Low Risk / Clean" in html and "12/100" in html
    # ...and the headline figure is the one the team stands behind.
    assert "85/100" in html


def test_an_override_with_no_name_attached_still_declares_itself_manual():
    """`manual_risk_by` predates being mandatory, so old rows carry an override and no name.
    Falling back to the classifier's wording there would relabel a human verdict as a computed
    one, which is the exact error being guarded against."""
    html = _html(_verdict(risk_source="analyst", risk_set_by="", risk_reason="reviewed"))
    assert "an analyst" in html
    assert "Automated classifier output" not in html


def test_the_format_version_was_bumped_for_this():
    """Two reports on the same channel across these changes legitimately disagree — about the
    score at 2.1, and about whether the channel still exists at 2.2. That is what the version
    printed on the document is for."""
    assert R.FORMAT_VERSION >= "2.2"


# --------------------------------------------------------------------------- images
def _image(n, **extra):
    return {"sha256": f"{n:064x}", "thumbnail": f"data:image/jpeg;base64,AAA{n}", **extra}


def test_thumbnails_are_embedded_not_linked():
    """The renderer prints a local file with no network. A referenced image would silently
    not appear and nothing would fail."""
    html = _html({**CASE, "images": [_image(1)]})
    assert "data:image/jpeg;base64,AAA1" in html
    assert "<img src=\"http" not in html


def test_the_full_digest_is_printed_somewhere_a_reader_can_copy_it():
    """A tile caption is 84px wide and a SHA-256 is 64 characters, so the caption can only
    ever be a prefix. The manifest carries the whole digest — telling a reader the hash is
    searchable while printing twelve characters of it is an instruction they cannot follow."""
    full = f"{1:064x}"
    html = _html({**CASE, "images": [_image(1)]})
    assert full in html, "the complete SHA-256 must appear in the manifest"
    assert "Image manifest" in html


def test_the_contact_sheet_is_capped_and_says_when_it_truncates():
    images = [_image(n) for n in range(R.IMAGE_LIMIT + 25)]
    html = _html({**CASE, "images": images})
    assert html.count("<figure class='tile'>") == R.IMAGE_LIMIT
    assert f"{R.IMAGE_LIMIT} of {len(images)}" in html


def test_an_image_without_a_thumbnail_is_counted_but_not_drawn():
    """A blob missing from the store must not produce an empty tile that reads as a blank
    creative."""
    html = _html({**CASE, "images": [_image(1), {"sha256": "b" * 64, "thumbnail": None}]})
    assert html.count("<figure class='tile'>") == 1
    assert "omitted" in html.lower()


def test_cross_channel_reuse_is_flagged_on_the_tile():
    html = _html({**CASE, "images": [_image(1, posted_times=5, also_channels=3)]})
    assert "x5" in html
    assert "+3ch" in html


# --------------------------------------------------------------------------- escaping
def test_channel_supplied_text_cannot_inject_markup():
    """Titles, descriptions and message bodies are written by the target.

    The property is that no *tag* from the input survives — not that the characters do not
    appear. Escaped text legitimately still reads `onerror=alert(2)&gt;`, which renders as
    those literal characters and does nothing.
    """
    case = {**CASE,
            "channel": {**CASE["channel"], "title": "<script>alert(1)</script>",
                        "description": "<img src=x onerror=alert(2)>"},
            "messages": [{"message_id": 1, "text": "</td></table><h1>spoof"}]}
    html = _html(case)
    for tag in ("<script>", "</script>", "<img src=x", "</td></table><h1>"):
        assert tag not in html, tag
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;img src=x onerror=alert(2)&gt;" in html


# --------------------------------------------------------------------------- filename
def test_the_filename_is_stable_and_safe():
    from datetime import datetime, timezone
    when = datetime(2026, 8, 5, tzinfo=timezone.utc)
    assert R.report_filename(CASE, when=when) == "channel_report_abhilooters1_20260805.pdf"
    odd = {"channel": {"username": "a/b c..d", "channel_id": 7}}
    name = R.report_filename(odd, when=when)
    assert "/" not in name and " " not in name and name.endswith(".pdf")


def test_a_channel_with_no_username_still_gets_a_name():
    from datetime import datetime, timezone
    name = R.report_filename({"channel": {"channel_id": 42}},
                             when=datetime(2026, 8, 5, tzinfo=timezone.utc))
    assert name == "channel_report_42_20260805.pdf"


def test_phone_sources_are_spelled_out_for_a_reader_outside_this_console():
    """"whatsapp_link" means nothing to the recipient of a referral."""
    html = _html()
    assert "WhatsApp link" in html
    assert "whatsapp_link" not in html


def test_the_report_band_agrees_with_the_dashboards():
    """The report used to call a channel MEDIUM at a score the Dashboard, Control Center and
    Reverse Lookup all called HIGH — 60 to 69 was HIGH everywhere except its own exported
    report. `_risk_band` now delegates to `domain.policy.risk.band`, the one definition, so
    this can only regress by editing that module."""
    from crawler.domain.policy import risk

    assert R._risk_band(60) == risk.band(60) == {"cls": "high", "label": "HIGH"}
    assert R._risk_band(65)["label"] == "HIGH"
    assert R._risk_band(59)["label"] == "MEDIUM"
    assert R._risk_band(30)["label"] == "MEDIUM"
    assert R._risk_band(29)["label"] == "LOW"


# --------------------------------------------------------------------------- the URL list
def test_the_full_urls_are_listed_and_not_just_their_hosts():
    """The section carried hosts only until 2.3. `pay.example.com` is not the evidence — the
    affiliate id in the path is, and it was in the case file and the JSON export the whole
    time while the document that leaves the building dropped it."""
    html = _html({**CASE, "urls": [
        {"url": "https://yesspin1.com/r/?aff=9134", "mentions": 6, "verdict": "live"}]})
    assert "https://yesspin1.com/r/?aff=9134" in html
    assert "Full URLs as posted" in html


def test_the_url_list_is_capped_and_says_when_it_truncates():
    """The 99th-percentile channel posts 1,212 distinct URLs and one posts 7,825. A silently
    truncated list is the failure everything else here avoids."""
    urls = [{"url": f"https://a.example/{n}", "mentions": 1} for n in range(R.URL_LIMIT + 5)]
    html = _html({**CASE, "urls": urls})
    assert f"Showing {R.URL_LIMIT} of {len(urls)} distinct URLs" in html
    assert "https://a.example/0" in html
    assert f"https://a.example/{R.URL_LIMIT + 4}" not in html


def test_a_channel_that_posted_no_urls_says_so_rather_than_dropping_the_block():
    """Same rule the sections follow: a missing block and an empty one mean different things
    to someone working through a stack of these."""
    html = _html({**CASE, "urls": []})
    assert "Full URLs as posted" in html


# ------------------------------------------------------------------ website liveness, dated
WEBSITE = {"domain": "yesspin1.com", "mentions": 9, "also_in_channels": 2,
           "verdict": "dead", "http_status": 404,
           "checked_at": "2026-09-16T09:15:00", "last_live_at": "2026-08-02T11:00:00",
           "last_dead_at": "2026-09-16T09:15:00"}


def test_a_website_verdict_carries_the_date_it_was_taken():
    """A verdict from June printed on a report issued in September reads as current because
    nothing on the page says it is not -- the failure "Still up?" fixed for the channel."""
    html = _html({**CASE, "websites": [WEBSITE]})
    assert "2026-09-16 14:45 IST" in html
    assert "Checked" in html


def test_a_site_that_has_been_both_up_and_down_says_when_it_was_each():
    """One host can carry both dates, and that is the finding: a site serving in August and
    gone now is a different claim from one that never resolved."""
    html = _html({**CASE, "websites": [WEBSITE]})
    assert "2026-08-02 16:30 IST" in html, "last up"
    assert "Last up" in html and "Last down" in html


def test_a_never_probed_site_says_so_rather_than_reading_as_alive():
    html = _html({**CASE, "websites": [{"domain": "unknown.com", "mentions": 1}]})
    assert "not checked" in html
    assert "n/a" in html, "an unrecorded date is n/a, never blank"


def test_the_status_code_rides_with_the_verdict():
    """It qualifies that one word and nothing else; three date columns had to come from
    somewhere."""
    html = _html({**CASE, "websites": [WEBSITE]})
    assert "Dead (404)" in html


def test_a_site_with_no_status_code_does_not_print_empty_brackets():
    html = _html({**CASE, "websites": [
        {"domain": "gone.com", "mentions": 1, "verdict": "dead"}]})
    assert "dead (" not in html
    assert "Dead" in html


def test_the_section_states_when_its_checks_were_taken():
    """A page of verdicts needs the sweep's own date, and the OLDEST is the load-bearing
    half: "most recent today" says nothing if a row beside it was last probed in July."""
    html = _html({**CASE, "websites": [
        WEBSITE,
        {"domain": "old.com", "mentions": 1, "verdict": "live",
         "checked_at": "2026-07-04T08:00:00"}]})
    assert "Liveness checked" in html
    assert "oldest 2026-07-04 13:30 IST" in html
    assert "most recent 2026-09-16 14:45 IST" in html


def test_hosts_nobody_probed_are_counted_separately_in_the_sweep():
    """An unprobed host has not been found to be up -- the rule `bans.status` keeps by
    answering `unchecked` rather than `live`."""
    html = _html({**CASE, "websites": [WEBSITE, {"domain": "never.com", "mentions": 1}]})
    assert "1 of 2 hosts" in html
    assert "1 never probed" in html


def test_a_page_where_nothing_was_probed_says_exactly_that():
    html = _html({**CASE, "websites": [{"domain": "a.com", "mentions": 1}]})
    assert "No statement is made about whether any of them is up." in html


def test_a_url_verdict_carries_its_date_too():
    """This table used to print a verdict with no date at all, which is the failure the
    whole liveness change exists to fix."""
    html = _html({**CASE, "urls": [
        {"url": "https://yesspin1.com/r/?aff=9134", "mentions": 6, "verdict": "live",
         "http_status": 200, "checked_at": "2026-09-16T09:15:00"}]})
    urls = html[html.index("Full URLs as posted"):]
    assert "Checked" in urls
    assert "2026-09-16 14:45 IST" in urls
    assert "Live (200)" in urls


# ------------------------------------------------- the executive summary (3.0, stage 2)
def _summary_case(**over):
    case = {
        "channel": {"channel_id": 216, "title": "MAHADEV BOOK", "username": "Mahadevonlline",
                    "tme_link": "https://t.me/Mahadevonlline"},
        "verdict": {"classification": "High Risk (Gambling)", "risk_score": 85},
        "messages": [
            {"message_id": 1, "text": "WHATSAPP +44 7988 024485 https://allpanel9.global"},
            {"message_id": 2, "text": "call 447988024485 for my99exch.ink demo"},
            {"message_id": 3, "text": "clean post about notallpanel9.global"},
        ],
        "websites": [
            {"domain": "allpanel9.global", "mentions": 12, "verdict": "live",
             "http_status": 200, "checked_at": "2026-09-18T04:00:00Z",
             "mainstream_platform": False},
            {"domain": "my99exch.ink", "mentions": 4, "verdict": "dead",
             "mainstream_platform": False},
            {"domain": "youtube.com", "mentions": 99, "mainstream_platform": True},
        ],
        "urls": [{"url": "https://wa.link/mahadev_id", "mentions": 9, "verdict": "live"}],
        "iocs": {"phones": [{"value": "+44 7988 024485", "source": "whatsapp_link",
                             "mentions": 9}],
                 "upi_ids": [{"value": "6392710639@yespop", "count": 3}]},
        "network": {"out": [{"label": "@Crypto_MahadevBook", "edge_type": "mention",
                             "cnt": 14}]},
        "images": [], "attachments": {"counts": {}, "files": []},
    }
    case.update(over)
    return case


def test_the_summary_never_claims_a_channel_is_up_that_nobody_checked():
    """The deliverable uses the reference report's words — `Active & Available` for a host
    that answered. **`unchecked` is not one of them.** `bans.status` returns `Not Checked`
    when nothing has looked, and letting that print as available is the confident wrong answer
    the module exists to prevent."""
    assert R._channel_status({"channel_id": 1}) == R.NOT_CHECKED
    assert R._channel_status({"channel_id": 1, "status_state": "live",
                              "status_checked_at": datetime(2026, 9, 18, tzinfo=timezone.utc)}
                             ) == "Active & Available"
    assert R._availability({}) == R.NOT_CHECKED
    assert R._availability({"verdict": "dead"}) == "Not Available"
    # `blocked` is a site refusing *us*, which is not the same as available.
    assert R._availability({"verdict": "blocked"}) != "Active & Available"


def test_the_evidence_layout_keeps_its_own_technical_wording():
    """`Live (200)` is the right register for an internal record, and the HTTP code belongs
    with it. Only the deliverable speaks the reference report's language."""
    assert R._link_check({"verdict": "live", "http_status": 200}) == "Live (200)"


def test_mainstream_platforms_stay_out_of_what_the_channel_promotes():
    """Every channel links to youtube. Listing it here buries the hosts the report is about —
    the same judgement `link_liveness.due_for_probe` makes about what is worth a probe."""
    names = [r["name"] for r in R._promoted_rows(_summary_case())]
    assert "youtube.com" not in names
    assert "allpanel9.global" in names


def test_promoted_rows_are_grouped_by_kind_then_by_how_hard_each_was_pushed():
    rows = R._promoted_rows(_summary_case())
    assert [r["kind"] for r in rows] == ["Telegram channel", "Website", "Website", "WhatsApp"]
    assert [r["name"] for r in rows][1:3] == ["allpanel9.global", "my99exch.ink"]


def test_the_whatsapp_column_is_left_for_the_analyst_to_fill():
    """Table 3's "Links Promoted" is what the operator sends *after* somebody messages the
    number — a WhatsApp conversation the crawl has no access to. An earlier version filled it
    by co-occurrence in a Telegram message, which is a different and weaker claim, and it
    fired on a transaction reference containing the number's digits."""
    rows = R._contact_rows(_summary_case())
    assert rows == [{"number": "+44 7988 024485"}]
    assert not hasattr(R, "_numbers_promoting"), "the derivation is gone, not just unused"

    html = R.build_report_html(_summary_case(), {"run": "default", "generated_by": "a",
                                                 "generated_at": None})
    assert "Links Promoted" in html
    assert "filled in by the assessing analyst" in html


def test_the_uncollected_columns_say_so_rather_than_being_absent():
    """IP and certificate per host arrive in a later stage. A row that vanishes reads as
    "nothing found"; one that says "not collected" reads as the gap it is."""
    html = R.build_report_html(_summary_case(), {"run": "default", "generated_by": "a",
                                                 "generated_at": None})
    assert "Network Endpoint Details" in html and "SHA256 Certificate" in html
    assert "Not collected." in html
    assert "6392710639@yespop" in html, "the merchant accounts we do hold are printed"


def test_every_address_is_listed_one_per_line_under_its_host():
    """The reference draws a Website/IP grid, so the host is the column and is not repeated
    beside each address. Every address that resolved is listed — an earlier version folded
    shared CDN edges into a count, which reads well and loses the evidence."""
    case = _summary_case(websites=[
        {"domain": "allpanel.plus", "mentions": 12, "mainstream_platform": False,
         "ip_addresses": ["98.91.96.88", "108.158.251.46"],
         "ip_providers": ["Amazon Data Services", "Amazon.com"],
         "ip_ptr": ["ec2-98-91-96-88.compute-1.amazonaws.com",
                    "server-q.maa51.r.cloudfront.net"],
         "cert_sha256": "a" * 64},
        {"domain": "youtube.com", "mentions": 99, "mainstream_platform": True,
         "ip_addresses": ["142.250.0.1"], "cert_sha256": "b" * 64}])

    endpoints = R._endpoints(case)
    assert "Website Name" in endpoints and "IP Details" in endpoints
    assert "98.91.96.88\n108.158.251.46" in endpoints, "both addresses, one per line"
    assert endpoints.count("allpanel.plus") == 2, "once as link text, once as the href"
    assert "youtube" not in endpoints and "142.250" not in endpoints
    assert '<a href="http://allpanel.plus">' in endpoints, "the host is clickable"

    assert "Website Name" in R._certificates(case) and "a" * 64 in R._certificates(case)


def test_a_host_that_never_answered_says_so_rather_than_leaving_the_row_blank():
    assert "Not collected." in R._endpoints({"websites": []})
    assert "Not collected." in R._certificates({"websites": [
        {"domain": "x.com", "mentions": 1, "mainstream_platform": False,
         "ip_addresses": ["1.2.3.4"]}]})


def test_an_address_whose_holder_is_unknown_is_still_listed():
    """A short `ip_providers` array must not silently shorten the endpoint list. The grid
    prints addresses, so a missing provider costs nothing there — but it must not cost the
    address."""
    case = {"websites": [{"domain": "x.test", "mentions": 1, "mainstream_platform": False,
                          "ip_addresses": ["1.2.3.4", "5.6.7.8"],
                          "ip_providers": ["Amazon"]}]}
    assert "1.2.3.4\n5.6.7.8" in R._endpoints(case), "a short providers array loses no address"


def test_the_deliverable_identifier_follows_the_reference_scheme():
    """`Telegram-216-2026-10092026-MahadevOnline-11Sep2026` — platform, complaint, year, date
    of assignment, channel, date of report generation. A recipient files ours beside theirs,
    and an identifier in a different shape does not sort with the rest of the folder."""
    meta = {"run": "default", "generated_by": "a", "layout": R.DELIVERABLE,
            "generated_at": datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc),
            "complaint_date": date(2026, 9, 10), "complaint_number": 216}
    case = {"channel": {"channel_id": 216, "username": "MahadevOnline"}}
    assert R.document_id(case, meta) == "Telegram-216-2026-10092026-MahadevOnline-11Sep2026"
    assert R.deliverable_filename(case, {**meta, "document_id": R.document_id(case, meta)}) == (
        "Telegram-216-2026-10092026-MahadevOnline-11Sep2026.docx")


def test_a_channel_with_no_complaint_drops_both_complaint_segments():
    """A channel the crawl found for itself was not filed under a complaint: it has no number
    and no date of receipt, and **neither is substituted**. The channel id in the number's
    place reads as a complaint reference that does not exist, and the generation date in the
    date's place states a receipt that never happened."""
    meta = {"run": "default", "generated_by": "a", "layout": R.DELIVERABLE,
            "generated_at": datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc)}
    identifier = R.document_id({"channel": {"channel_id": 42, "title": "𝐌𝐀𝐇𝐀𝐃𝐄𝐕 BOOK!"}}, meta)
    assert identifier == "Telegram-2026-MAHADEVBOOK-11Sep2026", (
        "mathematical-bold letters are normalised to ASCII, case kept")
    assert "" not in identifier.split("-"), "no empty segment"
    assert "42" not in identifier.split("-"), "the channel id is not a complaint number"


def test_a_complaint_filed_without_a_date_drops_the_segment_too():
    """They may omit it. The report says so rather than inventing the day we recorded the
    filing, which is our date and not theirs."""
    meta = {"run": "default", "generated_by": "a", "layout": R.DELIVERABLE,
            "complaint_number": 216,
            "generated_at": datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc)}
    assert R.document_id({"channel": {"channel_id": 216, "username": "MahadevOnline"}},
                         meta) == "Telegram-216-2026-MahadevOnline-11Sep2026"


def test_a_complaint_date_is_a_calendar_date_and_is_never_shifted_by_a_zone():
    """A Postgres DATE arrives as `datetime.date`. Converting it through a zone would move it
    a day whenever the clock crossed midnight, and the date printed on the report would
    disagree with the one the filing officer sent."""
    from crawler.application import report_layout as L

    assert L.day(date(2026, 9, 10)) == "10 September 2026"
    assert L.as_ist(date(2026, 9, 10)).strftime("%d%m%Y") == "10092026"


def test_the_evidence_layout_keeps_its_own_identifier():
    """`TCR-…` is quoted in audit rows. Changing it would break the one thing an identifier
    is for."""
    meta = {"run": "default", "generated_by": "a", "layout": R.EVIDENCE,
            "generated_at": datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc)}
    assert R.document_id({"channel": {"channel_id": 42}}, meta).startswith("TCR-42-")
