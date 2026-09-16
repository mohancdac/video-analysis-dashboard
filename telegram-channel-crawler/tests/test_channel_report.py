"""The channel report format.

Reports leave the building. Two produced a month apart are compared side by side by someone
who has never seen this console, so the properties worth testing are about the *document*
being stable — every section present, always in the same order, an empty one saying so — not
about how any single value is worded.
"""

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
def _html(case=None):
    return R.build_report_html(case if case is not None else CASE,
                               {"run": "default", "generated_by": "asha",
                                "generated_at": None, "format_version": R.FORMAT_VERSION})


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
    """The one thing the footer keeps beyond the id: why a document exists when an analyst
    did not press the button."""
    html = R.build_report_html(CASE, {"run": "default", "generated_by": "svc",
                                      "generated_at": None,
                                      "format_version": R.FORMAT_VERSION,
                                      "issued_for": "complaint CX-1174"})
    assert "issued for complaint CX-1174" in html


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
    assert "2026-09-16 09:15 UTC" in html
    assert "Checked" in html


def test_a_site_that_has_been_both_up_and_down_says_when_it_was_each():
    """One host can carry both dates, and that is the finding: a site serving in August and
    gone now is a different claim from one that never resolved."""
    html = _html({**CASE, "websites": [WEBSITE]})
    assert "2026-08-02 11:00 UTC" in html, "last up"
    assert "Last up" in html and "Last down" in html


def test_a_never_probed_site_says_so_rather_than_reading_as_alive():
    html = _html({**CASE, "websites": [{"domain": "unknown.com", "mentions": 1}]})
    assert "not checked" in html
    assert "n/a" in html, "an unrecorded date is n/a, never blank"


def test_the_status_code_rides_with_the_verdict():
    """It qualifies that one word and nothing else; three date columns had to come from
    somewhere."""
    html = _html({**CASE, "websites": [WEBSITE]})
    assert "dead (404)" in html


def test_a_site_with_no_status_code_does_not_print_empty_brackets():
    html = _html({**CASE, "websites": [
        {"domain": "gone.com", "mentions": 1, "verdict": "dead"}]})
    assert "dead (" not in html
    assert "dead" in html


def test_the_section_states_when_its_checks_were_taken():
    """A page of verdicts needs the sweep's own date, and the OLDEST is the load-bearing
    half: "most recent today" says nothing if a row beside it was last probed in July."""
    html = _html({**CASE, "websites": [
        WEBSITE,
        {"domain": "old.com", "mentions": 1, "verdict": "live",
         "checked_at": "2026-07-04T08:00:00"}]})
    assert "Liveness checked" in html
    assert "oldest 2026-07-04 08:00 UTC" in html
    assert "most recent 2026-09-16 09:15 UTC" in html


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
    assert "2026-09-16 09:15 UTC" in urls
    assert "live (200)" in urls
