"""The HTTP backend: the same operations, answered by the API.

What the front end that replaces Streamlit will do. Running a page through this is the only
way to find out whether the API actually serves what the UI needs — a gap otherwise surfaces
on the day of the rewrite, when there is no working page left to compare against.
"""

import requests

from crawler.presentation.client import wire
from crawler.presentation.client.base import Client

#: A page render must not hang on a slow query. Streamlit reruns the whole script on every
#: interaction, so a stuck request blocks the analyst, not just one panel.
TIMEOUT_SECONDS = 30


class ApiError(RuntimeError):
    """The API refused or failed. Carries the status so a caller can tell 403 from 500."""

    def __init__(self, status, detail):
        self.status, self.detail = status, detail
        super().__init__(f"API returned {status}: {detail}")


class HttpClient(Client):
    """Answers from the API over HTTP. `verify` is False for the self-signed LAN cert."""

    def __init__(self, base_url, token, *, verify=True, timeout=TIMEOUT_SECONDS):
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._verify, self._timeout = verify, timeout

    def _get(self, path, **params):
        clean = {k: v for k, v in params.items() if v is not None}
        response = requests.get(f"{self._base}{path}", params=clean, headers=self._headers,
                                timeout=self._timeout, verify=self._verify)
        if response.status_code >= 400:
            detail = ""
            try:
                detail = response.json().get("detail", "")
            except ValueError:
                detail = response.text[:200]
            raise ApiError(response.status_code, detail)
        return response.json()

    def stats(self):
        return self._get("/api/stats")

    def find_channels(self, query):
        return self._get("/api/channels", q=query)["channels"]

    def channel(self, channel_id):
        try:
            return self._get(f"/api/channels/{channel_id}")
        except ApiError as exc:
            if exc.status == 404:
                return None            # the local path returns None; so must this one
            raise

    def channel_evidence(self, channel_id):
        body = self._get(f"/api/channels/{channel_id}/evidence")
        body.pop("channel_id", None)
        return body

    def channel_messages(self, channel_id, *, limit=100, offset=0):
        body = self._get(f"/api/channels/{channel_id}/messages",
                         limit=limit, offset=offset)
        return body["items"], body["total"]

    def channel_network(self, channel_id, *, include_bots=False):
        body = self._get(f"/api/channels/{channel_id}/network",
                         include_bots=str(include_bots).lower())
        return {"outbound": body["outbound"], "inbound": body["inbound"],
                "nodes": {int(k): v for k, v in body["nodes"].items()}}

    def iocs(self, kind, *, limit=100, offset=0, search=None):
        body = self._get(f"/api/iocs/{kind}", limit=limit, offset=offset, q=search)
        return body["items"], body["total"]

    def search(self, actor, text, *, kind=None, include_subdomains=True,
               include_message_text=False):
        """`actor` is ignored: the credential authorises, and the API applies `require()`
        against the service principal behind it. The one asymmetry, stated in `base.py`."""
        body = self._get("/api/search", q=text, kind=kind,
                         include_subdomains=str(include_subdomains).lower(),
                         include_message_text=str(include_message_text).lower(),
                         full="true")
        return wire.search_from_json(body)
