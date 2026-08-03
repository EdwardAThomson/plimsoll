"""Fixtures the suite shares, and at present only one, for one reason.

`capacity.affordable_workers` re-probes the machine at every dispatch and
narrows a batch to what there is memory for, which is right for a run and
fatal for a test. `isolation.parallel_batch` returns `[]` rather than a batch
of one, so on a box with less than about 2560 MiB available every test whose
subject is *two items running at once* stops running two items, and stops
being about anything. Fourteen tests across five files are in that position;
a full-suite run with the probe forced to 1200 MiB fails eleven of them
outright and lets three others pass while proving nothing.

That is an environmental precondition, and the tests that need it should pin
it rather than hope for it. `pinned_capacity` is that pin: it fixes the
reading `affordable_workers` will take, so a batch narrows for reasons in the
test and never for reasons in the room the machine is sitting in.

What it must not do is spread. `test_capacity_facts.py` and
`test_parallel_items.py::TestCapacity` exist to check that the probe reads
this machine and that the narrowing re-probes; a pin applied across the whole
suite would leave those two asserting against a constant. So this fixture is
opt-in, requested by the files and classes that dispatch batches, and the
files that read the machine take their readings from the machine.

Its own control is `-k "pinned and control"`, which asserts that a pinned
batch really is dispatched two workers wide and that a starved one is not.
Without that pair, a pin that had quietly stopped working would look exactly
like a machine with room.
"""

from __future__ import annotations

import pytest

from plimsoll import capacity

# Room for more workers than any test in this suite asks for: the widest
# batch driven anywhere is `max_parallel=4` (test_assembled_docs.py). Derived
# from the module's own constants rather than written as a number, so a
# revised `WORKER_MEMORY_MB` moves the pin with it instead of silently
# turning it back into a narrowing.
PINNED_WORKERS = 8

PIN_SOURCE = "pinned by the pinned_capacity fixture (tests/conftest.py)"


def roomy_reading() -> capacity.Capacity:
    """The reading the pin installs: enough for ``PINNED_WORKERS`` workers."""
    return capacity.Capacity(
        available_mb=capacity.WORKER_MEMORY_MB * PINNED_WORKERS + capacity.HEADROOM_MB,
        source=PIN_SOURCE,
        cpus=float(PINNED_WORKERS),
        cpu_source=PIN_SOURCE,
    )


def starved_reading(available_mb: int = 1200) -> capacity.Capacity:
    """The reading that reproduces the flake: too little for two workers.

    1200 MiB is the figure `ROADMAP.md` item 5 names, and it is below
    ``WORKER_MEMORY_MB + HEADROOM_MB``, so `affordable_workers` allows one
    worker and `parallel_batch` returns nothing at all.
    """
    return capacity.Capacity(
        available_mb=available_mb,
        source="a starved machine, forced by tests/conftest.py",
        cpus=4.0,
        cpu_source="a starved machine, forced by tests/conftest.py",
    )


@pytest.fixture
def pinned_capacity(monkeypatch) -> capacity.Capacity:
    """Pin the memory reading a dispatch will take, and return it.

    Patches `capacity.probe`, which is the one function
    `capacity.affordable_workers` calls when no reading is passed to it, and
    that no-argument call inside `isolation.parallel_batch` is the whole path
    being pinned. Patched at the module rather than at `affordable_workers`,
    so the arithmetic under test is still the harness's own.
    """
    reading = roomy_reading()
    monkeypatch.setattr(capacity, "probe", lambda: reading)
    return reading


@pytest.fixture
def starved_capacity(monkeypatch) -> capacity.Capacity:
    """The opposite pin, for the controls: a machine with room for one."""
    reading = starved_reading()
    monkeypatch.setattr(capacity, "probe", lambda: reading)
    return reading
