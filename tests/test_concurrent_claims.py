"""Two prerequisites for ever dispatching more than one item at a time.

Neither is reachable today: `detached.start` holds an exclusive flock, so one
loop per run root, and `run_loop` takes one ready item at a time. Both are
here because the state layer was built for concurrency (claim_id, heartbeat,
reclaim_stale, a real dependency DAG, and `promote_ready` promoting every
eligible item at once) while the driver was not, and the gap between those two
facts is where a latent bug lives quietly until the day it is load-bearing.

1. `_set_state` is a compare-and-swap. The edge check reads a row fetched
   earlier, so without a guard on the state at write time, two workers could
   both see `ready`, both pass `ready -> running`, and both claim the same
   item, the second silently overwriting the first's claim.

2. The claim TTL is derived from the executor rather than guessed. A delegate
   step is one `claude -p` session of up to an hour and beats only at step
   boundaries, so a flat 300s TTL calls a healthy worker abandoned twelve
   times over. Today nothing sweeps except a starting process, which is the
   only reason it has never fired on live work.

The negative controls are the point in both cases: an ordinary single-worker
run must be completely unaffected, or this is a regression dressed as a fix.
"""

from __future__ import annotations

import pytest

from plimsoll import lifecycle, queue
from plimsoll.db import open_db
from plimsoll.events import events_path

RUN_ID = "r_1234567890ab"
ITEM = "i_00000000000a"
NOW = 1_753_747_200


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
            " 'faux', 'faux-1', 'delegate', ?)",
            (RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'build it', 'build', 'agent', 'ready', 0, 1, ?)",
            (ITEM, RUN_ID, NOW),
        )
    yield conn, events_path(tmp_path)
    conn.close()


class TestCompareAndSwap:
    def test_a_second_claim_on_a_moved_item_is_refused(self, env):
        """The race, made deterministic: worker A reads `ready`, worker B
        claims, then A writes. A must lose, loudly."""
        conn, path = env
        # What worker A read before worker B got there.
        stale_view = {
            "id": ITEM,
            "run_id": RUN_ID,
            "state": "ready",
            "claim_id": None,
            "heartbeat_at": None,
        }
        queue.claim(conn, path, ITEM, claim_id="worker-b", now=NOW)

        with pytest.raises(queue.StateMovedUnderUs):
            queue._set_state(
                conn,
                path,
                stale_view,
                "running",
                reason="claimed by worker-a",
                sets={"claim_id": "worker-a", "heartbeat_at": NOW},
            )
        assert conn.execute(
            "SELECT claim_id FROM item WHERE id = ?", (ITEM,)
        ).fetchone()[0] == "worker-b", "the first claim must survive"

    def test_the_refusal_is_a_kind_of_invalid_transition(self, env):
        """Callers already handle a refused edge; from their side "not
        available" is the same answer either way."""
        conn, path = env
        stale = {
            "id": ITEM,
            "run_id": RUN_ID,
            "state": "ready",
            "claim_id": None,
            "heartbeat_at": None,
        }
        queue.claim(conn, path, ITEM, claim_id="worker-b", now=NOW)
        with pytest.raises(queue.InvalidTransition):
            queue._set_state(conn, path, stale, "running", reason="late")

    def test_no_event_is_emitted_for_a_lost_update(self, env):
        """A state_changed for a transition that did not happen would corrupt
        the one record `progress`, `stall` and the watcher all read."""
        conn, path = env
        stale = {
            "id": ITEM,
            "run_id": RUN_ID,
            "state": "ready",
            "claim_id": None,
            "heartbeat_at": None,
        }
        queue.claim(conn, path, ITEM, claim_id="worker-b", now=NOW)
        before = conn.execute(
            "SELECT COUNT(*) FROM event WHERE type = 'item.state_changed'"
        ).fetchone()[0]
        with pytest.raises(queue.StateMovedUnderUs):
            queue._set_state(conn, path, stale, "running", reason="late")
        assert conn.execute(
            "SELECT COUNT(*) FROM event WHERE type = 'item.state_changed'"
        ).fetchone()[0] == before

    def test_ordinary_transitions_are_unaffected(self, env):
        """The negative control. Every state change in the system goes through
        this function; a guard that fired on the normal path would break the
        whole harness rather than protect it."""
        conn, path = env
        queue.claim(conn, path, ITEM, claim_id="worker-a", now=NOW)
        queue.start_verifying(conn, path, ITEM, reason="work done")
        assert conn.execute(
            "SELECT state, claim_id FROM item WHERE id = ?", (ITEM,)
        ).fetchone() == ("verifying", None)


class TestClaimTtl:
    def test_a_delegate_run_tolerates_a_whole_step_of_silence(self):
        """A delegate step is one `claude -p` session bounded by
        DELEGATE_STEP_TIMEOUT_S, and beats land only at step boundaries. A TTL
        shorter than that calls a working process abandoned."""
        from plimsoll.executor import DELEGATE_STEP_TIMEOUT_S

        assert lifecycle.claim_ttl("delegate") > DELEGATE_STEP_TIMEOUT_S

    def test_the_loop_executor_keeps_the_tighter_budget(self):
        """Negative control on the derivation: it must not simply be the
        largest number. The loop path beats far more often, and a TTL an hour
        long there would leave a dead worker's claim held all that time."""
        assert lifecycle.claim_ttl("loop") < lifecycle.claim_ttl("delegate")
        assert lifecycle.claim_ttl("loop") == lifecycle.CLAIM_GRACE_S

    def test_an_unknown_executor_takes_the_tighter_budget(self):
        """Unknown is not delegate. Over-reclaiming is visible and fixable;
        under-reclaiming leaves an item held by nothing."""
        assert lifecycle.claim_ttl(None) == lifecycle.LOOP_CLAIM_TTL_S
        assert lifecycle.claim_ttl("something-new") == lifecycle.LOOP_CLAIM_TTL_S

    def test_a_live_delegate_claim_is_not_reclaimed_at_startup(self, env):
        """The failure this prevents, end to end: a delegate item mid-step,
        beaten 20 minutes ago, swept by a driver that starts beside it."""
        conn, path = env
        queue.claim(conn, path, ITEM, claim_id="worker-a", now=NOW)
        reclaimed = queue.reclaim_stale(
            conn,
            path,
            RUN_ID,
            now=NOW + 1200,
            ttl_s=lifecycle.claim_ttl("delegate"),
        )
        assert reclaimed == []
        assert conn.execute(
            "SELECT state FROM item WHERE id = ?", (ITEM,)
        ).fetchone()[0] == "running"

    def test_a_genuinely_dead_claim_is_still_reclaimed(self, env):
        """Negative control: a TTL that never expires is not a TTL. A killed
        process's claim must still come back, which is the whole reason
        reclamation exists (SPEC.md §7's `kill` verb)."""
        conn, path = env
        queue.claim(conn, path, ITEM, claim_id="worker-a", now=NOW)
        reclaimed = queue.reclaim_stale(
            conn,
            path,
            RUN_ID,
            now=NOW + lifecycle.claim_ttl("delegate") + 1,
            ttl_s=lifecycle.claim_ttl("delegate"),
        )
        assert reclaimed == [ITEM]
        assert conn.execute(
            "SELECT state FROM item WHERE id = ?", (ITEM,)
        ).fetchone()[0] == "ready"
