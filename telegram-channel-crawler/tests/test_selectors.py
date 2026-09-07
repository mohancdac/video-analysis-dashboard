"""The join key rules. Plain function calls, no database.

These matter more than the usual unit test: a selector that normalizes two ways produces a
reverse lookup that returns nothing and looks like an honest miss. Every case below is either
observed in the live data or is a merge that would destroy evidence.
"""

import pytest

from crawler.domain.policy import selectors as S


# --------------------------------------------------------------------------- domains
def test_domain_folds_the_spellings_in_the_live_data():
    """Each of these is a real row in the `default` run. They must all be searchable."""
    assert S.normalize(S.DOMAIN, "local.adspower.com:50325") == "local.adspower.com"
    assert S.normalize(S.DOMAIN, "viviearn.com\U0001f32a") == "viviearn.com"
    assert S.normalize(S.DOMAIN, "docs.chartfidocs.xyz⁠") == "docs.chartfidocs.xyz"
    assert S.normalize(S.DOMAIN, "WWW.YesSpin1.COM") == "yesspin1.com"
    assert S.normalize(S.DOMAIN, "hxxps://fair247play[.]fun") == "fair247play.fun"


def test_domain_keeps_both_idn_forms_reachable():
    """`дом.рф` and its punycode are both in the data, typed by different people."""
    assert S.normalize(S.DOMAIN, "дом.рф") == "дом.рф"
    assert S.normalize(S.DOMAIN, "XN--D1AQF.XN--P1AI") == "xn--d1aqf.xn--p1ai"


def test_unusable_domain_is_empty_not_an_error():
    # Runs over stored data, where a malformed row is ordinary.
    assert S.normalize(S.DOMAIN, "") == ""
    assert S.normalize(S.DOMAIN, None) == ""


def test_domain_normalizes_without_validating():
    """`https:` is a real stored row, and it reduces to `https` rather than being rejected.

    Deliberate: `normalize_host` normalizes and `parse_website_query` validates, and the
    selector rule must use the same reduction as the search path or a query and its stored
    row would disagree. Adding a TLD check here would make this index the one place that
    reduces domains differently — the exact failure this module exists to prevent. The junk
    row is indexed and never matches anything, which is the harmless outcome.
    """
    assert S.normalize(S.DOMAIN, "https:") == "https"


# --------------------------------------------------------------------------- urls
def test_url_folds_scheme_host_and_trailing_slash():
    same = {S.normalize(S.URL, u) for u in (
        "http://yesspin1.com/register",
        "https://YesSpin1.com/register",
        "https://www.yesspin1.com/register",
    )}
    assert len(same) == 1


def test_url_preserves_referral_code_case():
    """The whole reason URLs are a selector. Folding these merges two affiliates into one."""
    a = S.normalize(S.URL, "https://yesspin1.com/register?ref=AbC123")
    b = S.normalize(S.URL, "https://yesspin1.com/register?ref=abc123")
    assert a != b
    assert a.endswith("?ref=AbC123")


def test_url_preserves_path_case():
    assert S.normalize(S.URL, "https://site.com/Promo/JoinNow").endswith("/Promo/JoinNow")


# --------------------------------------------------------------------------- wallets
def test_ethereum_checksum_case_folds_to_one_address():
    """EIP-55 case is a checksum over a case-insensitive address; 1128 pairs in the live data."""
    checksummed = "0x21cD589a989615A9e901328D3c089bbca16d00b2"
    assert S.normalize(S.WALLET, checksummed) == checksummed.lower()


def test_base58_wallet_case_is_preserved():
    """Folding a base58 address yields a string that is no longer a usable address, and the
    export exists to be acted on."""
    btc = "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2"
    trx = "TQ5NMqJjW3ByfRGmZ8mQxWxJcVy4pT8kZm"
    assert S.normalize(S.WALLET, btc) == btc
    assert S.normalize(S.WALLET, trx) == trx


# --------------------------------------------------------------------------- telegram
def test_handle_is_case_insensitive():
    """Observed: channel 2118128887 is `ZAGREBIAN` in one run and `zagrebian` in another."""
    assert S.normalize(S.TG_HANDLE, "ZAGREBIAN") == "zagrebian"
    assert S.normalize(S.TG_HANDLE, "@ZagreBian") == "zagrebian"
    assert S.normalize(S.TG_HANDLE, "https://t.me/ZAGREBIAN") == "zagrebian"


def test_handle_rejects_what_is_not_a_handle():
    assert S.normalize(S.TG_HANDLE, "ab") == ""            # too short
    assert S.normalize(S.TG_HANDLE, "not a handle") == ""


def test_invite_hash_keeps_its_case():
    hash_ = "AAAAAEjLp9QrTgSFakeHash"
    assert S.normalize(S.TG_INVITE, f"https://t.me/+{hash_}") == hash_
    assert S.normalize(S.TG_INVITE, f"https://t.me/joinchat/{hash_}") == hash_


# --------------------------------------------------------------------------- the rest
def test_phone_keeps_only_plausible_e164():
    assert S.normalize(S.PHONE, "+91 98765 43210") == "919876543210"
    assert S.normalize(S.PHONE, "1234") == ""                    # short code
    assert S.normalize(S.PHONE, "1" * 20) == ""                  # too long to be a number


def test_hash_kinds_are_validated_not_just_folded():
    digest = "a" * 64
    assert S.normalize(S.IMAGE_SHA256, digest.upper()) == digest
    assert S.normalize(S.IMAGE_SHA256, "AB:CD" + "0" * 60) == "abcd" + "0" * 60
    assert S.normalize(S.IMAGE_SHA256, "deadbeef") == ""         # truncated hash


def test_upi_and_email_fold():
    assert S.normalize(S.UPI, "MerchantName@OkAxis") == "merchantname@okaxis"
    assert S.normalize(S.EMAIL, "Ops@Example.COM") == "ops@example.com"


# --------------------------------------------------------------------------- the contract
def test_unknown_kind_raises_rather_than_dropping():
    """A producer sending a kind we cannot index must find out on the first batch."""
    with pytest.raises(S.UnknownSelectorKind):
        S.normalize("passport_number", "X1234567")


def test_every_kind_in_the_vocabulary_normalizes():
    """Guards against adding a constant to KINDS and forgetting the rule for it."""
    for kind in S.KINDS:
        assert S.normalize(kind, "example-value-123") is not None


# ============================================================ reading what was pasted
def _detect(text):
    from crawler.domain.extraction import extractors
    return S.detect(text, extractors)


def test_each_kind_is_recognised_from_a_realistic_paste():
    cases = {
        "0x21cD589a989615A9e901328D3c089bbca16d00b2": S.WALLET,
        "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2": S.WALLET,
        "yesspin1.com": S.DOMAIN,
        "https://yesspin1.com/register?ref=AbC123": S.URL,
        "merchant@okaxis": S.UPI,
        "ops@example.com": S.EMAIL,
        "@abhilooters1": S.TG_HANDLE,
        "+91 98765 43210": S.PHONE,
        "https://t.me/+AbCdEfGhIjKlMnOpQr": S.TG_INVITE,
        "a" * 64: S.IMAGE_SHA256,
    }
    for text, expected in cases.items():
        guesses = _detect(text)
        assert guesses, f"{text!r} was read as nothing"
        assert guesses[0].kind == expected, f"{text!r} -> {guesses[0].kind}, want {expected}"


def test_upi_and_email_are_separated_by_the_payment_handle():
    """Both are `something@something`. The split is whether what follows @ is a known UPI
    payment handle or carries a TLD — a bare word@word rule would claim both."""
    assert _detect("merchant@okaxis")[0].kind == S.UPI
    assert _detect("ops@example.com")[0].kind == S.EMAIL


def test_a_domain_never_swallows_a_more_specific_kind():
    """`normalize_host` survives almost anything, so domain is tried last. If it were not, a
    t.me link and an email would both be read as websites."""
    for text in ("https://t.me/somechannel", "ops@example.com",
                 "https://site.com/a/b?ref=X"):
        assert _detect(text)[0].kind != S.DOMAIN


def test_ambiguous_pastes_offer_the_alternatives():
    """A wrong first guess must be recoverable. A t.me link is a handle, but it is also a URL
    and a website, and the analyst may have meant either."""
    kinds = [g.kind for g in _detect("https://t.me/somechannel")]
    assert kinds[0] == S.TG_HANDLE
    assert S.URL in kinds and S.DOMAIN in kinds


def test_every_guess_carries_a_reason():
    """Shown to the analyst, not kept for debugging: a silent wrong guess returns nothing and
    looks exactly like a selector that is genuinely absent."""
    for guess in _detect("0x21cD589a989615A9e901328D3c089bbca16d00b2"):
        assert guess.why and isinstance(guess.why, str)


def test_nonsense_is_read_as_nothing_rather_than_guessed():
    assert _detect("!!!") == []
    assert _detect("") == []


def test_a_bare_hash_offers_both_image_and_apk():
    """64 hex characters is equally a creative and an installer, and nothing in the string can
    say which. Guessing one silently would return nothing for the other and look like an
    honest miss — the exact failure `detect` exists to prevent."""
    kinds = [g.kind for g in _detect("a" * 64)]
    assert S.IMAGE_SHA256 in kinds and S.APK_SHA256 in kinds
    # Images first: there are two orders of magnitude more of them in the corpus.
    assert kinds.index(S.IMAGE_SHA256) < kinds.index(S.APK_SHA256)


def test_the_apk_alternative_says_why_it_is_ambiguous():
    why = next(g.why for g in _detect("b" * 64) if g.kind == S.APK_SHA256)
    assert "APK" in why
