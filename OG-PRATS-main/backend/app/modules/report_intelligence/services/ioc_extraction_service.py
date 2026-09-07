"""Extract indicators of compromise (IOCs) from a report's extracted PDF text.

Extraction proceeds from most-distinctive to least-distinctive pattern, masking
each match out of the working text before the next pattern runs. This prevents,
for example, an email's local part from being misread as a Telegram username, or
a SHA-256 hash's substring from being misread as an MD5 hash.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

# Order matters: earlier patterns claim their matches (via masking) before later,
# less-specific patterns run over the remaining text.
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_TELEGRAM_LINK_PATTERN = re.compile(
    r"(?:https?://)?(?:t\.me|telegram\.me|telegram\.org)/[\w+/]+", re.IGNORECASE
)
_URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_IPV4_PATTERN = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_SHA256_PATTERN = re.compile(r"\b[a-fA-F0-9]{64}\b")
_SHA1_PATTERN = re.compile(r"\b[a-fA-F0-9]{40}\b")
_MD5_PATTERN = re.compile(r"\b[a-fA-F0-9]{32}\b")
_TELEGRAM_USERNAME_PATTERN = re.compile(r"@[A-Za-z][A-Za-z0-9_]{4,31}\b")
_DOMAIN_PATTERN = re.compile(
    r"\b(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}\b"
)
_COMMON_TLDS = (
    "com|org|net|io|in|co|gov|edu|info|xyz|app|dev|biz|me|tv|club|online|site|top|"
    "win|bet|casino|shop|live|cc|us|uk|ai|id|vip|pro"
)
_PACKAGE_NAME_PATTERN = re.compile(
    rf"\b(?:[a-zA-Z][a-zA-Z0-9_]*\.){{2,}}(?!(?:{_COMMON_TLDS})\b)[a-zA-Z][a-zA-Z0-9_]*\b"
)
_PHONE_CANDIDATE_PATTERN = re.compile(r"(?<!\S)\+?[\d][\d\-.\s()]{6,18}\d(?!\S)")

# Report-intelligence document IOC type labels, matching the required extraction set.
IOC_TYPE_SHA256 = "sha256"
IOC_TYPE_SHA1 = "sha1"
IOC_TYPE_MD5 = "md5"
IOC_TYPE_PACKAGE_NAME = "package_name"
IOC_TYPE_TELEGRAM = "telegram"
IOC_TYPE_DOMAIN_URL = "domain_url"
IOC_TYPE_PHONE_NUMBER = "phone_number"
IOC_TYPE_EMAIL = "email"
IOC_TYPE_IP_ADDRESS = "ip_address"


@dataclass(frozen=True, slots=True)
class ExtractedIocs:
    """Group every extracted indicator by category."""

    sha256_hashes: list[str] = field(default_factory=list)
    sha1_hashes: list[str] = field(default_factory=list)
    md5_hashes: list[str] = field(default_factory=list)
    package_names: list[str] = field(default_factory=list)
    telegram_handles: list[str] = field(default_factory=list)
    domains_and_urls: list[str] = field(default_factory=list)
    phone_numbers: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    ip_addresses: list[str] = field(default_factory=list)

    def as_type_value_pairs(self) -> list[tuple[str, str]]:
        """Flatten every extracted indicator into (ioc_type, ioc_value) pairs."""

        return [
            *((IOC_TYPE_SHA256, value) for value in self.sha256_hashes),
            *((IOC_TYPE_SHA1, value) for value in self.sha1_hashes),
            *((IOC_TYPE_MD5, value) for value in self.md5_hashes),
            *((IOC_TYPE_PACKAGE_NAME, value) for value in self.package_names),
            *((IOC_TYPE_TELEGRAM, value) for value in self.telegram_handles),
            *((IOC_TYPE_DOMAIN_URL, value) for value in self.domains_and_urls),
            *((IOC_TYPE_PHONE_NUMBER, value) for value in self.phone_numbers),
            *((IOC_TYPE_EMAIL, value) for value in self.emails),
            *((IOC_TYPE_IP_ADDRESS, value) for value in self.ip_addresses),
        ]


def extract_iocs(extracted_text: str) -> ExtractedIocs:
    """Parse a PDF's extracted text for the required set of forensic indicators."""

    remaining = extracted_text

    emails, remaining = _extract_and_mask(remaining, _EMAIL_PATTERN)
    telegram_links, remaining = _extract_and_mask(remaining, _TELEGRAM_LINK_PATTERN)
    urls, remaining = _extract_and_mask(remaining, _URL_PATTERN)
    ip_addresses, remaining = _extract_and_mask(remaining, _IPV4_PATTERN)
    sha256_hashes, remaining = _extract_and_mask(remaining, _SHA256_PATTERN)
    sha1_hashes, remaining = _extract_and_mask(remaining, _SHA1_PATTERN)
    md5_hashes, remaining = _extract_and_mask(remaining, _MD5_PATTERN)
    telegram_usernames, remaining = _extract_and_mask(remaining, _TELEGRAM_USERNAME_PATTERN)
    package_names, remaining = _extract_and_mask(remaining, _PACKAGE_NAME_PATTERN)
    domains, remaining = _extract_and_mask(remaining, _DOMAIN_PATTERN)
    phone_numbers, _remaining = _extract_and_mask(
        remaining, _PHONE_CANDIDATE_PATTERN, predicate=_looks_like_phone_number
    )

    return ExtractedIocs(
        sha256_hashes=sha256_hashes,
        sha1_hashes=sha1_hashes,
        md5_hashes=md5_hashes,
        package_names=package_names,
        telegram_handles=_deduplicate([*telegram_links, *telegram_usernames]),
        domains_and_urls=_deduplicate([*urls, *domains]),
        phone_numbers=phone_numbers,
        emails=emails,
        ip_addresses=ip_addresses,
    )


def _extract_and_mask(
    text: str,
    pattern: re.Pattern[str],
    predicate: Callable[[str], bool] | None = None,
) -> tuple[list[str], str]:
    """Collect every unique match for a pattern and mask it out of the working text."""

    matches: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        candidate = match.group(0)
        if predicate is not None and not predicate(candidate):
            return candidate
        matches.append(candidate)
        return "#" * len(candidate)

    masked_text = pattern.sub(_replace, text)
    return _deduplicate(matches), masked_text


def _looks_like_phone_number(candidate: str) -> bool:
    """Accept a phone-number candidate only if its digit count is plausible."""

    digit_count = sum(character.isdigit() for character in candidate)
    return 8 <= digit_count <= 13


def _deduplicate(values: list[str]) -> list[str]:
    """Remove duplicates while preserving first-seen order."""

    seen: set[str] = set()
    unique_values: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            unique_values.append(value)
    return unique_values
