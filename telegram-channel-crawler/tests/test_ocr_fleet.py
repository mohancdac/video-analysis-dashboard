"""How many OCR readers a machine may run.

The crawl is the point of the system and OCR is enrichment, so every test here checks that the
rule resolves in the crawl's favour when the two compete.
"""

import pytest

from crawler.domain.policy import ocr_fleet


def rec(cores=16, load=1.0, ram=32_000, running=0):
    return ocr_fleet.recommend(cores=cores, load_average=load,
                               available_ram_mb=ram, running=running)


# ------------------------------------------------------------------ the ordinary answer
def test_an_idle_box_gets_half_its_free_cores_less_the_reserve():
    """Half, not all. The gain is sublinear on small images, and a load average is an
    average -- the crawl's own peaks are what a full allocation would starve."""
    n, why = rec(cores=16, load=0.0)
    assert n == (16 - ocr_fleet.RESERVED_CORES) // 2 == 7
    assert "free core" in why


def test_the_busy_half_of_the_box_is_not_counted_as_available():
    """This box runs Postgres, four crawl workers and two web apps at load ~4."""
    idle, _ = rec(cores=16, load=0.0)
    busy, _ = rec(cores=16, load=8.0)
    assert busy < idle, "load has to reduce the answer or the measurement is decoration"


# ------------------------------------------------------------------ refusing, and saying why
def test_a_saturated_box_is_told_to_run_none():
    n, why = rec(cores=16, load=15.0)
    assert n == 0 and "free core" in why


@pytest.mark.parametrize("cores,load,ram,expect", [
    (16, 15.5, 32_000, "core"),      # no CPU headroom
    (16, 0.0, 200, "MB"),            # no memory
])
def test_a_refusal_names_the_measurement_that_caused_it(cores, load, ram, expect):
    """A bare zero sends nobody to the right fix.

    "The box is busy" and "the box is out of memory" are different problems, and the operator
    reading this is deciding whether to stop a crawl worker or close something else.
    """
    n, why = rec(cores=cores, load=load, ram=ram)
    assert n == 0 and expect in why


def test_memory_can_be_the_binding_constraint_and_says_so():
    n, why = rec(cores=64, load=0.0, ram=2_048)
    assert n == 2_048 // ocr_fleet.RAM_PER_INSTANCE_MB == 4
    assert "memory allows" in why


def test_the_recommendation_stops_well_short_on_a_huge_machine():
    """Advice, not a limit. The gain past this is small — eight is not twice four."""
    n, why = rec(cores=256, load=0.0, ram=999_999)
    assert n == ocr_fleet.MAX_RECOMMENDED and "held at" in why


# ------------------------------------------------------------------ what an operator may run
def test_an_operator_may_run_fewer_than_recommended():
    """Theirs to choose. Somebody watching a crawl may want one reader, not seven."""
    allowed, note = ocr_fleet.clamp(2, cores=16, load_average=0.0, available_ram_mb=32_000)
    assert allowed == 2 and note == ""


def test_an_operator_may_deliberately_exceed_the_recommendation():
    """The recommendation holds cores back for the crawl; it is advice, and an admin who owns
    the machine may overrule it. The note says what they are giving up."""
    allowed, note = ocr_fleet.clamp(12, cores=16, load_average=0.0, available_ram_mb=32_000)
    assert allowed == 12, "the operator's choice stands"
    assert "above the recommended" in note and "headroom" in note


def test_an_operator_may_not_overrule_arithmetic():
    """More readers than cores cannot read faster, and readers memory cannot hold get killed
    mid-image. Advice is overrulable; the physical bound is not."""
    allowed, note = ocr_fleet.clamp(500, cores=16, load_average=0.0, available_ram_mb=32_000)
    assert allowed == 16 and "capped at 16" in note


def test_memory_is_the_hard_ceiling_when_it_is_the_smaller_bound():
    allowed, note = ocr_fleet.clamp(64, cores=64, load_average=0.0, available_ram_mb=2_048)
    assert allowed == 2_048 // ocr_fleet.RAM_PER_INSTANCE_MB == 4
    assert "capped at 4" in note


@pytest.mark.parametrize("bad", ["", None, "seven", -3])
def test_a_request_that_is_not_a_count_starts_nothing(bad):
    """Fails closed. The failure mode being avoided is spawning processes from a typo."""
    allowed, _ = ocr_fleet.clamp(bad, cores=16, load_average=0.0, available_ram_mb=32_000)
    assert allowed == 0


def test_free_cores_never_goes_negative():
    """Load can exceed core count on a thrashing box; a negative would invert every rule
    below it and read as capacity."""
    assert ocr_fleet.free_cores(4, 40.0) == 0.0
