"""How many OCR readers this machine may run without starving the crawl.

The crawl is the point of the system and OCR is enrichment, so every rule here resolves in the
crawl's favour. A box that reads images faster but resolves fewer channels is a worse box.

Pure arithmetic over measurements the caller supplies. Nothing here reads `/proc`, counts
processes or knows what a core is called on this operating system -- the adapter gathers, this
decides, the same split `frontier.py` uses.
"""

#: Past this the gain is not worth having -- tesseract on small images is dominated by process
#: startup, so eight is not twice four. It is the **recommendation's** ceiling, not the
#: operator's: an admin who owns the machine may go past it deliberately, and the only hard
#: bound is physical (see `hard_ceiling`).
MAX_RECOMMENDED = 8

#: Resident memory to budget per reader. Measured against tesseract 5.3.4 on the stored blobs,
#: rounded up: the images are small, and the cost is the engine and its language data rather
#: than the page.
RAM_PER_INSTANCE_MB = 512

#: Cores kept back for everything that matters more: Postgres serving the console, the crawl
#: workers, nginx, and enough left that an administrator can still log in and stop this.
RESERVED_CORES = 2

#: Below this many free cores, the answer is none. Running one reader on a box that is already
#: saturated adds latency to the crawl and finishes no faster.
MIN_FREE_CORES = 2


def free_cores(cores, load_average):
    """Cores not already committed, as a float. Never negative.

    `load_average` is the 1-minute figure. It counts runnable *and* uninterruptible tasks, so
    a box waiting on disk reads as busy -- which is the conservative reading, and the one to
    want when the alternative is competing with Postgres for the same disk.
    """
    return max(0.0, float(cores) - float(load_average))


def recommend(*, cores, load_average, available_ram_mb, running=0):
    """(instances, reason) -- how many readers to add, and what decided it.

    `running` is how many are already up, so the answer is what to run *in total*; the caller
    starts the difference. Returns the reason as text because a recommendation of zero has to
    say which measurement produced it: "the box is busy" and "the box is out of memory" are
    different problems with different fixes, and a bare 0 sends nobody to the right one.

    Halves the free cores rather than taking them. Two reasons, both stated in
    `ocr-desktop@.service` already: the gain is sublinear because these are small images where
    process startup is a real share of each one, and the crawl's own workers are bursty -- a
    load average is an average, and the peak is what starves it.
    """
    spare = free_cores(cores, load_average)
    if spare < MIN_FREE_CORES:
        return 0, (f"the machine has about {spare:.1f} free core(s) of {cores}; "
                   f"below {MIN_FREE_CORES} the crawl would be competing for them")

    by_cpu = int((spare - RESERVED_CORES) // 2)
    if by_cpu < 1:
        return 0, (f"{spare:.1f} free core(s), and {RESERVED_CORES} are held back for Postgres "
                   "and the crawl workers")

    by_ram = int(available_ram_mb // RAM_PER_INSTANCE_MB)
    if by_ram < 1:
        return 0, (f"only {int(available_ram_mb)}MB free; each reader needs about "
                   f"{RAM_PER_INSTANCE_MB}MB")

    limit = min(by_cpu, by_ram, MAX_RECOMMENDED)
    if limit == by_ram and by_ram < by_cpu:
        why = f"memory allows {by_ram} ({int(available_ram_mb)}MB free)"
    elif limit == MAX_RECOMMENDED and MAX_RECOMMENDED < by_cpu:
        why = f"held at {MAX_RECOMMENDED}; the gain past that is small"
    else:
        why = f"half of {spare:.1f} free core(s), less {RESERVED_CORES} held back"
    return limit, why


def hard_ceiling(*, cores, available_ram_mb):
    """The most this machine can run at all, whatever anybody asks for.

    Physical, not advisory. More readers than cores cannot read faster -- they take turns on
    the same cores and each one still pays its own startup -- and readers the memory cannot
    hold get killed by the kernel mid-image. An operator owns the machine and may overrule the
    recommendation; they cannot overrule arithmetic.
    """
    by_ram = int(available_ram_mb // RAM_PER_INSTANCE_MB)
    return max(0, min(int(cores), by_ram))


def clamp(requested, *, cores, load_average, available_ram_mb):
    """(allowed, note) -- what an operator may start, given what they asked for.

    Two different limits, and conflating them was wrong. The **recommendation** is advice: it
    holds cores back for the crawl and stops well short of saturating the box. The **hard
    ceiling** is arithmetic. An admin who owns this machine may deliberately go past the
    advice; the note says so, and the use case audits it, because "somebody chose to run more
    than recommended" is worth being able to read back later.
    """
    try:
        asked = int(requested)
    except (TypeError, ValueError):
        return 0, "that is not a number of readers"
    if asked < 0:
        return 0, "a negative number of readers is not a thing"

    ceiling = hard_ceiling(cores=cores, available_ram_mb=available_ram_mb)
    if ceiling < 1:
        return 0, f"only {int(available_ram_mb)}MB free; each reader needs about {RAM_PER_INSTANCE_MB}MB"
    if asked > ceiling:
        return ceiling, (f"asked for {asked}, capped at {ceiling}: this machine has "
                         f"{int(cores)} core(s) and {int(available_ram_mb)}MB free")

    advised, reason = recommend(cores=cores, load_average=load_average,
                                available_ram_mb=available_ram_mb)
    if asked > advised:
        return asked, (f"running {asked}, which is above the recommended {advised} "
                       f"({reason}) — the crawl has less headroom while these run")
    return asked, ""
