"""
Scoring one pair of websites (pure functions, no DB). Follows the framework PDF, section 4:
weights 1-10 by how hard the evidence is to share by coincidence, rarity adjustment, each layer counted once
by its strongest p, the layers combined as 1 - prod(1 - p), and the result tiers. Two scores per pair:

  operator_score  "same owner"    - account IDs, contacts, payment handles, dedicated infrastructure
  template_score  "same software" - identical code files, API shape, DOM skeleton, look, platform hosts
"""
import math

# kind -> (weight 1-10, group, layer, mode)
#   mode "any":   one shared value is enough (strength = weight x rarity of the rarest shared value)
#   mode "count": many shared values needed (one shared library file proves little)
#   mode "set":   rarity-weighted overlap of the two sets (for lists that are large by nature)
#   mode "fuzzy": 64-bit hashes compared by differing bits
#   mode "cross": one site's code/responses NAME the other site's own domain (a value of kind "domain")
KINDS = {
    # operator - financial (PDF weight 10)
    "wallet": (10, "operator", "financial", "any"),
    "upi": (10, "operator", "financial", "any"),
    "cashier_host": (8, "operator", "financial", "any"),
    # operator - account-level identifiers (9)
    **{k: (9, "operator", "identifier", "any") for k in (
        "gtm", "ga", "gads", "adsense", "fbpixel", "tiktok", "clarity", "hotjar", "tawk", "intercom",
        "livechat", "sentry", "firebase", "onesignal", "verify", "yandex", "linkedin", "segment", "mixpanel",
        "heap", "amplitude", "hubspot", "drift", "clicky", "marketo")},
    # operator - contacts (8)
    "email": (8, "operator", "contact", "any"),
    "telegram": (8, "operator", "contact", "any"),
    "whatsapp": (8, "operator", "contact", "any"),
    # operator - dedicated infrastructure (7); "domain" = one site's TLS certificate names the other
    "domain": (9, "operator", "infrastructure", "any"),
    "cert": (7, "operator", "infrastructure", "any"),
    "pubkey": (8, "operator", "infrastructure", "any"),  # same TLS private key (certificate-transparency logs)
    "ip": (7, "operator", "infrastructure", "any"),
    "mx": (6, "operator", "infrastructure", "any"),
    "ns": (5, "operator", "infrastructure", "any"),
    # operator - one site names the other's domain in its code or API answers (mirror/backup lists)
    "mention": (8, "operator", "mention", "cross"),
    # template - custom code (7), template look (3), stack (2)
    "bundle": (7, "template", "code", "count"),
    "api": (7, "template", "code", "set"),
    "platform_id": (6, "template", "code", "any"),   # operator IDs found in a multi-brand platform file
    "auth_host": (8, "template", "platform", "any"),  # account backend (white-label platform)
    "host": (5, "template", "platform", "set"),
    "favicon": (3, "template", "look", "any"),
    "css_class": (3, "template", "look", "set"),
    "shot": (3, "template", "look", "fuzzy"),
    "global": (3, "template", "code", "set"),
    "title": (2, "template", "content", "any"),
    "cookie": (2, "template", "stack", "set"),
    "header": (2, "template", "stack", "set"),
    "tech": (2, "template", "stack", "set"),
}

# Rarity: a value seen on up to RARE_SITES websites keeps its full weight; beyond that it fades
# (an agency's GTM container or a big game provider is shared by many unrelated sites).
# Kept at 3 on purpose (5 was tried on 20 Nov 2026): 5 raised 119 pairs and lowered none, 103 of them on a
# single owner clue. A 4th brand weakens a family (0.9 -> 0.68) but it stays a visible possible_link.
RARE_SITES = 3
# Identifiers only an owner holds keep full strength up to OWNED_SITES websites: one wallet on 10 sites is one
# operator's network, not a shared service (same rule as the v2 scorer, 26 Nov 2026).
# ponytail: 20 is a judgement; tune it from analysts' verdicts
OWNED_SITES = 20
OWNED = {"wallet", "upi", "email", "telegram", "whatsapp"}  # not cashier_host: one gateway serves many operators
# Screenshot hashes: 0 differing bits = identical, FUZZY_BITS or more = no evidence. Kept tight:
# coarse hashes of unrelated pages behind a dark login overlay already come within ~8 bits.
FUZZY_BITS = 6
# Mirror tier: a near-identical home screenshot (at most 2 of 64 bits differ) counts like a shared title.
# Shown for the user to confirm (`alias` command), never merged automatically: white-label siblings share
# the build too, but normally not the favicon AND the title/look.
MIRROR_SHOT_P = KINDS["shot"][0] / 10 * (1 - 2 / FUZZY_BITS)
# "set" overlap and "count" kinds need at least this many shared values to count fully.
SET_MIN_SHARED = 5
# A mention with no other owner clue beside it: exactly the possible_link line (0.5), never higher.
# Naming another site's own domain is a real lead, but it can also be a link to a partner or competitor.
MENTION_ALONE_P = 0.5
# Big families: rarity weakens every ID a 5-site family shares (0.9 -> 0.54), so no single clue reaches 0.85.
# FAMILY_KINDS different owner clues, each at least FAMILY_P, still mean one operator (added 23 Nov 2026:
# raised exactly the 10 pairs of the 1win family, which share GTM, GA, Ads, Hotjar, Sentry and Firebase).
FAMILY_P, FAMILY_KINDS = 0.5, 3


def rarity(df: int, owned: bool = False) -> float:
    return min(1.0, (OWNED_SITES if owned else RARE_SITES) / max(df, 1))


def _is_platform(sources) -> bool:
    return any(str(s).startswith("multi:") for s in sources or ())

def score_pair(a: dict, b: dict, df: dict, n_sites: int, own_a: set, own_b: set):
    """a, b: {(kind, value): sources}; df: {(kind, value): number of sites that have it};
    own_a, own_b: each site's own domain + aliases (a "mention" must name one of THESE, not a domain that
    only appears in the other site's certificate history). -> (template_score, operator_score, tier, evidence[])"""
    by_kind_a, by_kind_b = {}, {}
    for (k, v), src in a.items():
        by_kind_a.setdefault(k, {})[v] = src
    for (k, v), src in b.items():
        by_kind_b.setdefault(k, {})[v] = src

    evidence = []
    platform_shared = []
    for kind, (weight, group, layer, mode) in KINDS.items():
        va, vb = by_kind_a.get(kind, {}), by_kind_b.get(kind, {})
        if mode == "cross":
            named = {d: va[d] for d in set(va) & own_b} | {d: vb[d] for d in set(vb) & own_a}
            platform = {d for d, src in named.items() if _is_platform(src)}  # a platform's list of all brands
            platform_shared += [f"{kind}:{d}" for d in sorted(platform)]
            if set(named) - platform:
                evidence.append({"kind": kind, "group": group, "layer": layer, "p": weight / 10,
                                 "detail": sorted(set(named) - platform)[:5]})
            continue
        if not va or not vb:
            continue
        if mode == "fuzzy":
            dist = min(bin(int(x, 16) ^ int(y, 16)).count("1") for x in va for y in vb)
            sim = max(0.0, 1 - dist / FUZZY_BITS)
            if sim > 0:
                evidence.append({"kind": kind, "group": group, "layer": layer, "p": weight / 10 * sim,
                                 "detail": f"{dist}/64 bits differ"})
            continue
        shared = set(va) & set(vb)
        if group == "operator":  # IDs that only come from a multi-brand platform file -> template evidence
            platform = {v for v in shared if _is_platform(va[v]) or _is_platform(vb[v])}
            platform_shared += [f"{kind}:{v}" for v in sorted(platform)]
            shared -= platform
        if not shared:
            continue
        if mode == "count":
            strength = sum(rarity(df.get((kind, v), 2)) for v in shared)
            p = weight / 10 * min(1.0, strength / SET_MIN_SHARED)
            detail = f"{len(shared)} identical files"
        elif mode == "any":
            best = max(shared, key=lambda v: rarity(df.get((kind, v), 2)))
            p = weight / 10 * rarity(df.get((kind, best), 2), kind in OWNED)
            detail = sorted(shared)[:5] + ([f"... {len(shared)} in total"] if len(shared) > 5 else [])
        else:
            idf = lambda v: math.log(1 + n_sites / max(df.get((kind, v), 1), 1))  # noqa: E731
            union = set(va) | set(vb)
            overlap = sum(map(idf, shared)) / sum(map(idf, union))
            p = weight / 10 * overlap * min(1.0, len(shared) / SET_MIN_SHARED)
            detail = f"{len(shared)} of {len(union)} shared ({overlap:.0%} weighted)"
            if kind in ("host",):
                detail += ": " + ", ".join(sorted(shared)[:8])
        evidence.append({"kind": kind, "group": group, "layer": layer, "p": p, "detail": detail})
    if platform_shared:
        weight = KINDS["platform_id"][0]
        evidence.append({"kind": "platform_id", "group": "template", "layer": "code", "p": weight / 10,
                         "detail": platform_shared[:5] + ([f"... {len(platform_shared)} in total"]
                                                          if len(platform_shared) > 5 else [])})

    if {e["kind"] for e in evidence if e["group"] == "operator"} == {"mention"}:
        for e in evidence:
            if e["kind"] == "mention":
                e["p"] = MENTION_ALONE_P

    # Each layer counts once, by its strongest clue: GTM + GA + Ads are one fact (one account holder), as are
    # a phone and the WhatsApp on that number. Independent layers then add up as 1 - prod(1 - p).
    best = {}
    for e in evidence:
        best[(e["group"], e["layer"])] = max(best.get((e["group"], e["layer"]), 0), e["p"])

    def combine(group):
        return 1 - math.prod(1 - p for (g, _), p in best.items() if g == group)

    template, operator = combine("template"), combine("operator")
    layers = {layer: p for (g, layer), p in best.items() if g == "operator"}
    by_kind = {e["kind"]: e["p"] for e in evidence}
    # Identical look alone is a white-label skin (different operators rent the same platform): "mirror" also
    # needs owner evidence at the possible_link line, else the pair falls through to same_template.
    if "favicon" in by_kind and by_kind.get("bundle", 0) >= KINDS["bundle"][0] / 10 and \
            ("title" in by_kind or by_kind.get("shot", 0) >= MIRROR_SHOT_P) and operator >= 0.5:
        tier = "mirror"  # same build + same icon + same title/look + an owner link: ONE website on two domains
    elif any(p >= 0.85 for p in layers.values()) or sum(p >= 0.6 for p in layers.values()) >= 2 or \
            sum(e["p"] >= FAMILY_P for e in evidence if e["group"] == "operator") >= FAMILY_KINDS:
        tier = "likely_same_operator"
    elif operator >= 0.5:
        tier = "possible_link"
    elif template >= 0.5:
        tier = "same_template"
    elif template >= 0.2 or operator > 0:
        tier = "weak"
    else:
        tier = "none"
    evidence.sort(key=lambda e: -e["p"])
    for e in evidence:
        e["p"] = round(e["p"], 3)
    return round(template, 3), round(operator, 3), tier, evidence


TIER_ORDER = ["mirror", "likely_same_operator", "possible_link", "same_template", "weak", "none"]
