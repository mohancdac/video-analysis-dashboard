"""
Scoring one pair of websites (pure functions, no DB). Follows the framework PDF, section 4:
weights 1-10 by how hard the evidence is to share by coincidence, rarity adjustment, a saturating
combination 1 - prod(1 - p), and the result tiers. Two scores per pair:

  operator_score  "same owner"    - account IDs, contacts, payment handles, dedicated infrastructure
  template_score  "same software" - identical code files, API shape, DOM skeleton, look, platform hosts
"""
import math

# kind -> (weight 1-10, group, layer, mode)
#   mode "any":   one shared value is enough (strength = weight x rarity of the rarest shared value)
#   mode "count": many shared values needed (one shared library file proves little)
#   mode "set":   rarity-weighted overlap of the two sets (for lists that are large by nature)
#   mode "fuzzy": 64-bit hashes compared by differing bits
KINDS = {
    # operator - financial (PDF weight 10)
    "wallet": (10, "operator", "financial", "any"),
    "upi": (10, "operator", "financial", "any"),
    "cashier_host": (8, "operator", "financial", "any"),
    # operator - account-level identifiers (9)
    **{k: (9, "operator", "identifier", "any") for k in (
        "gtm", "ga", "gads", "adsense", "fbpixel", "tiktok", "clarity", "hotjar", "tawk", "intercom",
        "livechat", "sentry", "firebase", "onesignal", "verify")},
    # operator - contacts (8)
    "email": (8, "operator", "contact", "any"),
    "telegram": (8, "operator", "contact", "any"),
    "whatsapp": (8, "operator", "contact", "any"),
    # operator - dedicated infrastructure (7); "domain" = one site's TLS certificate names the other
    "domain": (9, "operator", "infrastructure", "any"),
    "cert": (7, "operator", "infrastructure", "any"),
    "ip": (7, "operator", "infrastructure", "any"),
    "mx": (6, "operator", "infrastructure", "any"),
    "ns": (5, "operator", "infrastructure", "any"),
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
}

# Rarity: a value seen on up to RARE_SITES websites keeps its full weight; beyond that it fades
# (an agency's GTM container or a big game provider is shared by many unrelated sites).
RARE_SITES = 3
# Screenshot hashes: 0 differing bits = identical, FUZZY_BITS or more = no evidence. Kept tight:
# coarse hashes of unrelated pages behind a dark login overlay already come within ~8 bits.
FUZZY_BITS = 6
# "set" overlap and "count" kinds need at least this many shared values to count fully.
SET_MIN_SHARED = 5


def rarity(df: int) -> float:
    return min(1.0, RARE_SITES / max(df, 1))


def _is_platform(sources) -> bool:
    return any(str(s).startswith("multi:") for s in sources or ())


def score_pair(a: dict, b: dict, df: dict, n_sites: int):
    """a, b: {(kind, value): sources}; df: {(kind, value): number of sites that have it}.
    -> (template_score, operator_score, tier, evidence[])"""
    by_kind_a, by_kind_b = {}, {}
    for (k, v), src in a.items():
        by_kind_a.setdefault(k, {})[v] = src
    for (k, v), src in b.items():
        by_kind_b.setdefault(k, {})[v] = src

    evidence = []
    platform_shared = []
    for kind, (weight, group, layer, mode) in KINDS.items():
        va, vb = by_kind_a.get(kind, {}), by_kind_b.get(kind, {})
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
            p = weight / 10 * rarity(df.get((kind, best), 2))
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

    def combine(group):
        return 1 - math.prod(1 - e["p"] for e in evidence if e["group"] == group)

    template, operator = combine("template"), combine("operator")
    layers = {}
    for e in evidence:
        if e["group"] == "operator":
            layers[e["layer"]] = max(layers.get(e["layer"], 0), e["p"])
    if any(p >= 0.85 for p in layers.values()) or sum(p >= 0.6 for p in layers.values()) >= 2:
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


TIER_ORDER = ["likely_same_operator", "possible_link", "same_template", "weak", "none"]
