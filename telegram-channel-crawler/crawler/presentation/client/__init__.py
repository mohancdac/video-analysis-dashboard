"""Picking a backend. In process by default; over HTTP when the environment says so.

`CRAWLER_API_URL` (plus `CRAWLER_API_TOKEN`) switches a process to the HTTP client. Set it
for one deployment, compare the pages against a local one, and you learn whether the API
covers what the UI needs while there is still a working page to compare against.
"""

import os

from crawler.presentation.client.base import Client
from crawler.presentation.client.http import ApiError, HttpClient
from crawler.presentation.client.local import LocalClient

__all__ = ["ApiError", "Client", "HttpClient", "LocalClient", "for_run"]


def for_run(run):
    """The client this process should use for `run`."""
    url = os.getenv("CRAWLER_API_URL")
    token = os.getenv("CRAWLER_API_TOKEN")
    if url and token:
        verify = os.getenv("CRAWLER_API_VERIFY", "1") not in ("0", "false", "no")
        return HttpClient(url, token, verify=verify)
    return LocalClient(run)
