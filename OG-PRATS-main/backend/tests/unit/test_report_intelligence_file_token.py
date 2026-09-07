"""Regression test for the Report Intelligence "View Report" bug: clicking
it did nothing because the file-token endpoint returned a `file_url` that
already included the API version prefix (e.g. "/api/v1/report-intelligence/
reports/{id}/file?token=..."). The frontend's axios client's own `baseURL`
is ALSO "/api/v1", and axios combines a relative `file_url` with `baseURL`
itself -- so the actual browser request went to
"/api/v1/api/v1/report-intelligence/reports/{id}/file?token=...", which
matches no registered route and 404s.

This is a pure function test (no DB, no auth) -- `_load_document` and
`create_file_view_token` are stubbed out so the test exercises only the URL
construction that was actually wrong.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.modules.report_intelligence.api import public_router


def test_file_token_url_has_no_duplicated_api_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    report_id = uuid4()
    fake_document = SimpleNamespace(id=report_id)
    monkeypatch.setattr(public_router, "_load_document", lambda session, rid: fake_document)
    monkeypatch.setattr(public_router, "create_file_view_token", lambda *, user_id, report_id: "fake-token")

    current_user = SimpleNamespace(id=str(uuid4()), username="analyst1", full_name="A. Nalyst", role="analyst")
    response = public_router.issue_file_view_token(report_id=report_id, session=None, current_user=current_user)

    assert response.file_url == f"/report-intelligence/reports/{report_id}/file?token=fake-token"
    # The specific historical bug: the prefix the frontend's own axios
    # baseURL already contributes must NOT also be baked into this value.
    assert not response.file_url.startswith(get_settings().api_v1_prefix)
