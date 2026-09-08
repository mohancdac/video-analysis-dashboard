"""Posting a finished complaint result to the complaint-tracking tool's callback.

The only module that knows their callback exists. It knows nothing about complaints, states or
reports: it is handed what to say and says it, so what we tell them is decided in one place
(`application/complaint_delivery.py`) and how it travels is decided here.

**multipart/form-data, with the report as a file part**, which is one of the two shapes their
handler accepts. The other -- JSON with the report as a string -- would work today and would
have to be replaced the first time the document is not HTML. A file part carries its own
filename and content type, so sending a PDF or a Word file instead is a different
`ReportFile` and nothing else: not a different body, not a different handler at their end.
That is the whole reason for choosing the heavier of the two shapes.

**Their callback is open: no bearer, no signature.** That is their decision, recorded here
because it is not visible from the payload: anyone who can reach their box can post a result
against any complaint number they can guess, and neither side can tell that delivery from
ours. `COMPLAINT_CALLBACK_TOKEN` is sent as a bearer when it is set, so the day they enforce
one this is a line in `.env` rather than a code change.
"""

from dataclasses import dataclass

import requests

#: How long to wait on their box before calling the attempt failed. A hung callback must not
#: hold the dispatcher: every other target behind it is waiting on this one socket.
TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class ReportFile:
    """The document as it goes on the wire: bytes, a filename and a content type.

    The three things a file part needs and the three things that change when the container
    changes. `channel_report`'s renderers already declare `EXTENSION` and `MIME` on the
    instance, so a PDF or a DOCX delivery is built from the same two attributes the console's
    download uses -- there is no second table of formats to keep in step.
    """

    content: bytes
    filename: str
    mime: str


class ComplaintCallback:
    """Their callback endpoint, as one `send` call. `requests`, already a dependency."""

    def __init__(self, url, *, token=None, timeout=TIMEOUT_SECONDS, session=None):
        self.url = url
        self._token = token
        self._timeout = timeout
        self._http = session or requests

    def send(self, *, complaint_number, channel, status, report=None, error=None, job_id=None):
        """POST one result. `report` is a `ReportFile` or None. Returns (ok, status, error).

        **Never raises.** A refused connection, a DNS failure and a 500 are all the same kind
        of event to the caller -- an attempt that did not land -- and the caller has to record
        it against the row either way. An exception escaping here would abandon the rest of the
        run over one unreachable box.
        """
        files = None
        if report is not None:
            files = {"file": (report.filename, report.content, report.mime)}
        try:
            answer = self._http.post(
                self.url,
                data=self._fields(complaint_number=complaint_number, channel=channel,
                                  status=status, error=error, job_id=job_id),
                files=files, headers=self._headers(), timeout=self._timeout)
        except requests.RequestException as exc:
            # No status at all. `worth_retrying(None)` treats that as their box having a bad
            # minute, which is what a connection error nearly always is.
            return False, None, f"{type(exc).__name__}: {exc}"

        if 200 <= answer.status_code < 300:
            return True, answer.status_code, None
        # Their words, not ours, and truncated: a validation error names the field it refused
        # and that is the whole value of keeping it, but an HTML error page is not an error
        # message and must not fill the column.
        return False, answer.status_code, (answer.text or "")[:500]

    def _headers(self):
        if not self._token:
            return {}
        return {"Authorization": f"Bearer {self._token}"}

    @staticmethod
    def _fields(*, complaint_number, channel, status, error, job_id):
        """The form fields, in one place.

        They match a result on the complaint number and the channel as we were given it,
        normalised at their end -- `t.me/x`, `telegram.me/x` and `@x` all resolve -- so the
        channel is sent exactly as it was filed and never re-spelled here.

        `job_id` rides along when the filing carried one. It names their dispatch attempt, they
        accept it, and it is what ties a result to the job they raised.

        **The field names were settled against their running service on 2026-09-08**, because
        their handler reads the request itself rather than a declared schema, so nothing in
        their OpenAPI document states them. A callback carrying only `complaint_number` is
        refused with "must include complaint_number and the channel URL we submitted"; adding
        `channel` gets past validation and reaches the complaint lookup. So `channel` is the
        name, `complaint_number` is the other, and the earlier belt-and-braces `channel_url`
        was removed rather than left as a second copy of one value.
        """
        fields = {"complaint_number": str(complaint_number),
                  "channel": channel,
                  "status": status}
        if job_id:
            fields["job_id"] = job_id
        if error:
            fields["error"] = error
        return fields
