"""Content-based duplicate detection for Report Intelligence ingestion.

A protected and unprotected copy of the same report have different raw file
bytes (and therefore different `file_hash`), but identical extracted text.
This module normalizes extracted text and fingerprints it so ingestion can
recognize "same report, different file" without ever assuming filename
conventions (an unprotected PDF is not automatically a duplicate — many are
the only copy that exists).
"""

from __future__ import annotations

import hashlib
import re

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text_for_hashing(text: str) -> str:
    """Collapse cosmetic differences (line-ending style, repeated
    whitespace, case) that would otherwise make two extractions of the same
    underlying report hash differently."""

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.lower()
    normalized = _WHITESPACE_RE.sub(" ", normalized)
    return normalized.strip()


def compute_text_hash(text: str) -> str:
    """SHA-256 of the normalized text, as a lowercase hex digest."""

    normalized = normalize_text_for_hashing(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
