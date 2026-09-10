"""Move stored APKs into the `apk/` bucket. Verifies each by hash before and after.

--apply to actually move; without it nothing is touched. The hash IS the filename, so a file
whose contents do not match its name is not moved -- that is a corrupt blob, and quietly
relocating it would hide the fact.
"""
import argparse, hashlib, os, sys, tempfile
from pathlib import Path

sys.path.insert(0, ".")
import config
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.domain.policy import media

ap = argparse.ArgumentParser()
ap.add_argument("--apply", action="store_true")
args = ap.parse_args()

root = Path(config.MEDIA_ROOT).expanduser().resolve()
with run_connection(DEFAULT_RUN) as conn, conn.cursor() as cur:
    cur.execute("SELECT sha256, size_bytes FROM media.objects WHERE format='apk' ORDER BY sha256")
    rows = cur.fetchall()

moved = skipped = problems = 0
for sha, size in rows:
    shard = Path(sha[:2]) / sha[2:4]
    old = root / shard / f"{sha}.apk"
    new = root / media.APK_BUCKET / shard / f"{sha}.apk"
    if new.exists():
        print(f"  already bucketed  {sha[:12]}…"); skipped += 1; continue
    if not old.exists():
        print(f"  MISSING on disk   {sha[:12]}…  (db says {size} bytes)"); problems += 1; continue

    data = old.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != sha:
        print(f"  HASH MISMATCH     {sha[:12]}…  file hashes to {digest[:12]}… — NOT moved")
        problems += 1
        continue
    if media.identify(data).storage_path != f"{media.APK_BUCKET}/{shard.as_posix()}/{sha}.apk":
        print(f"  NOT AN APK        {sha[:12]}…  sniffs as {media.identify(data).format!r} — NOT moved")
        problems += 1
        continue

    print(f"  {'move' if args.apply else 'would move'}  {sha[:12]}…  {size/1e6:5.1f} MB  "
          f"{old.relative_to(root)} -> {new.relative_to(root)}")
    if args.apply:
        new.parent.mkdir(parents=True, exist_ok=True)
        # Copy-verify-replace rather than rename: a rename across a future mount boundary is
        # not atomic, and the source is only unlinked once the destination is proven.
        handle, temp_name = tempfile.mkstemp(dir=str(new.parent), suffix=".part")
        with os.fdopen(handle, "wb") as out:
            out.write(data); out.flush(); os.fsync(out.fileno())
        os.replace(temp_name, new)
        assert hashlib.sha256(new.read_bytes()).hexdigest() == sha, f"post-move mismatch {sha}"
        old.unlink()
    moved += 1

print(f"\n{'moved' if args.apply else 'would move'} {moved}, already bucketed {skipped}, problems {problems}")
sys.exit(1 if problems else 0)
