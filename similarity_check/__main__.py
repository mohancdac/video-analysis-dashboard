"""
python -m similarity_check run [--enrich]      process new finished crawls, rescore, print the links
                                               (--enrich: first look up their certificate history online)
python -m similarity_check watch [seconds]     the same with --enrich, forever (the automatic trigger; default 60 s)
python -m similarity_check compare <domain> [--all] [--json]   sister sites of one website, with evidence
python -m similarity_check show <domain>       the parameters extracted for one website
python -m similarity_check rebuild             recompute everything from the collector's data
python -m similarity_check alias <mirror> <site>   confirm a `mirror` pair: <mirror> IS <site> (merges, rebuilds)
"""
import json
import sys
import time

from similarity_check import pipeline
from similarity_check.models import SessionLocal, SiteValue, Value
from similarity_check.score import KINDS


def _print_links(rows, as_json=False):
    if as_json:
        print(json.dumps([{"site_a": a.domain, "site_b": b.domain, "tier": l.tier,
                           "operator_score": l.operator_score, "template_score": l.template_score,
                           "evidence": l.evidence} for l, a, b in rows], indent=2))
        return
    if not rows:
        print("no links at this tier")
    for l, a, b in rows:
        print(f"\n{a.domain}  <->  {b.domain}\n  {l.tier.upper()}   operator {l.operator_score:.2f}"
              f"   template {l.template_score:.2f}")
        for e in l.evidence:
            detail = ", ".join(e["detail"]) if isinstance(e["detail"], list) else e["detail"]
            print(f"    {e['group'][:3]}  {e['kind']:13} {e['p']:.2f}  {detail}")


def main(argv):
    cmd, args = (argv[0] if argv else "run"), argv[1:]
    s = SessionLocal()
    try:
        if cmd in ("run", "rebuild"):
            if "--enrich" in args:
                pipeline.enrich_pending(s)
            new = (pipeline.run if cmd == "run" else pipeline.rebuild)(s)
            for cid, domain in new:
                print(f"capture {cid}: {domain or 'empty crawl (no page loaded) - skipped'}")
            _print_links(pipeline.links(s, min_tier="possible_link" if "--strong" in args else "same_template"))
        elif cmd == "alias" and len(args) == 2:
            pipeline.confirm_alias(s, args[0], args[1])
            print(f"{args[0]} is now an alias of {args[1]}; undo: delete it from features.alias and rebuild")
        elif cmd == "watch":
            every = float(args[0]) if args else 60
            while True:
                pipeline.enrich_pending(s)
                for cid, domain in pipeline.run(s):
                    print(f"capture {cid}: {domain or 'empty'}", flush=True)
                    if domain:
                        _print_links(pipeline.links(s, pipeline.find_site(s, domain), "possible_link"))
                time.sleep(every)
        elif cmd in ("compare", "show"):
            site = pipeline.find_site(s, args[0])
            if site is None:
                sys.exit(f"{args[0]}: not in the features DB yet (crawl it, then run)")
            if cmd == "compare":
                _print_links(pipeline.links(s, site, "none" if "--all" in args else "weak"), "--json" in args)
            else:
                rows = s.query(Value.kind, Value.value, SiteValue.sources).join(
                    SiteValue, SiteValue.value_id == Value.id).filter(SiteValue.site_id == site.id)
                by_kind = {}
                for kind, value, sources in rows:
                    by_kind.setdefault(kind, []).append(value + ("  [platform file]" if any(
                        str(x).startswith("multi:") for x in sources or ()) else ""))
                print(f"{site.domain}  ({site.title})")
                for kind in sorted(by_kind, key=lambda k: list(KINDS).index(k) if k in KINDS else 99):
                    vals = sorted(by_kind[kind])
                    print(f"  {kind:13} {len(vals):4}  " + ", ".join(v[:60] for v in vals[:6])
                          + (" ..." if len(vals) > 6 else ""))
        else:
            sys.exit(__doc__)
    finally:
        s.close()


if __name__ == "__main__":
    main(sys.argv[1:])
