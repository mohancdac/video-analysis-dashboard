"""Talking to the crawler's OCR API.

Thin on purpose. Every rule about what may be claimed, how long a lease runs and when to give
up lives on the server, so this is four calls and a retry policy — nothing here decides
anything about the work.

**The certificate is pinned, and that is a feature.** The console uses a self-signed
certificate, so `requests` refuses it by default and the tempting fix is `verify=False`. That
would be worse than no TLS at all in one specific way: this client sends a bearer token on
every claim, and `verify=False` means it will send it to anything that answers on that
address. Pinning to the bundled `crawler-console.crt` instead means the client trusts exactly
one server — no certificate authority anywhere can impersonate it, which is a stronger
guarantee than a public CA would give.

If the server ever gets a CDAC-issued certificate, point `ca_bundle` at that instead, or pass
`None` to fall back to the system trust store.
"""

import json
import time
from urllib.parse import quote

import requests

#: Retried: the server restarting, nginx reloading, a desktop's wifi dropping. Not retried:
#: 401 (a token does not become valid by asking again) and 4xx generally.
_RETRY_STATUS = (429, 500, 502, 503, 504)


class OcrApiError(RuntimeError):
    """The server could not be reached, or answered in a way the client cannot use."""


class OcrAuthError(OcrApiError):
    """The token was rejected. Fatal — retrying will not help."""


class OcrApi:
    """The crawler's OCR endpoints, as seen from a desktop."""

    def __init__(self, base_url, token, ca_bundle=None, timeout=60, retries=3,
                 backoff=2.0):
        self._base = (base_url or "").rstrip("/")
        self._timeout = timeout
        self._retries = max(0, int(retries))
        self._backoff = backoff
        self._session = requests.Session()
        self._session.headers.update({
            "Authorization": f"Bearer {token}",
            "User-Agent": "crawler-ocr-desktop/1.0",
        })
        # False is never passed here — see the module docstring. None means the system store.
        self._verify = ca_bundle if ca_bundle else True

    # ------------------------------------------------------------------------ requests
    def _call(self, method, path, **kwargs):
        url = f"{self._base}{path}"
        last = None
        for attempt in range(self._retries + 1):
            try:
                response = self._session.request(
                    method, url, timeout=self._timeout, verify=self._verify, **kwargs)
            except requests.exceptions.SSLError as exc:
                # Never retried and never downgraded: a certificate that does not match is
                # either a misconfiguration or someone between us and the server, and both
                # want a human rather than another attempt.
                raise OcrApiError(
                    f"TLS verification failed for {url}. The bundled certificate does not "
                    f"match this server: {exc}") from exc
            except requests.RequestException as exc:
                last = exc
            else:
                if response.status_code == 401:
                    raise OcrAuthError(
                        "The server rejected this worker token. It may have been disabled, "
                        "or the token may be for a different server.")
                if response.status_code not in _RETRY_STATUS:
                    return response
                last = OcrApiError(f"{response.status_code} from {url}")

            if attempt < self._retries:
                time.sleep(self._backoff * (2 ** attempt))
        raise OcrApiError(f"{url} did not answer after {self._retries + 1} attempts: {last}")

    # ------------------------------------------------------------------------ the calls
    def status(self):
        """Queue counts. Unauthenticated on the server, so this doubles as a reachability
        check that works before a token has been issued."""
        return _json(self._call("GET", "/status"))

    def claim(self, batch):
        """Lease a batch. An empty list means the queue is drained — the steady state, not an
        error."""
        payload = _json(self._call("POST", "/claim", json={"batch": int(batch)}))
        return payload.get("tasks") or []

    def blob(self, sha256):
        """The bytes for a hash, or None if the server no longer has them."""
        response = self._call("GET", f"/blob/{quote(str(sha256))}")
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise OcrApiError(f"blob {sha256[:12]}… returned {response.status_code}")
        return response.content

    def submit(self, sha256, findings, engine=None):
        """Report findings. Returns False when the lease had lapsed and another desktop owns
        the blob — expected under load, not an error worth stopping for."""
        response = self._call("POST", "/result", json={
            "sha256": sha256, "findings": findings, "engine": engine})
        if response.status_code == 409:
            return False
        if response.status_code != 200:
            raise OcrApiError(f"submitting {sha256[:12]}… returned {response.status_code}")
        return True

    def report_failure(self, sha256, error):
        """Tell the server this blob could not be read, so it stops waiting on the lease."""
        response = self._call("POST", "/failed", json={
            "sha256": sha256, "error": str(error)[:500]})
        return response.status_code == 200


def _json(response):
    if response.status_code != 200:
        raise OcrApiError(f"{response.request.method} {response.url} "
                          f"returned {response.status_code}")
    try:
        return response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise OcrApiError(f"{response.url} did not return JSON") from exc
