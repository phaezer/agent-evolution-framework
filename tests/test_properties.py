"""The promises that must not break, checked on every case of a small model that runs the real functions."""

import itertools
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aef.core.governance.decisions import GENESIS, TRANSITIONS, IntegrityError, make_record, next_status, reconcile, replay
from aef.core.governance.keys import OwnerKey, sign
from aef.core.reflection import engine
from aef.schemas import Evidence, digest

STATES = ("proposed", "approved", "rejected", "revoked")
ACTIONS = ("approve", "reject", "revoke")
KINDS = (("missing-command:x", "missing-capability", False), ("network:y", "environment", False), ("no-match:grep", "normal-work", True))


def test_every_history_of_three_tasks():
    """All 512 ways to give three tasks any mix of three failures, each happening three times."""
    subsets = [c for n in range(4) for c in itertools.combinations(KINDS, n)]
    checked = 0
    for history in itertools.product(subsets, repeat=3):
        evidence = [
            Evidence(f"E-{task}-{signature}-{n}", f"pi:{task}", f"2026-01-0{task + 1}", "f", n, "bash", signature, family, noise, recovered, "", "")
            for task, kinds in enumerate(history)
            for signature, family, noise in kinds
            for n, recovered in enumerate((True, False, True))
        ]
        ids = {e.id for e in evidence}
        problems = {p["signature"]: p for p in engine.find_problems(evidence)}
        for signature, _, noise in KINDS:
            tasks = sum(any(k[0] == signature for k in kinds) for kinds in history)
            if noise or not tasks:
                assert signature not in problems
                continue
            problem = problems[signature]
            assert problem["recurring"] == (tasks >= 2) == (problem["class"] in engine.RECURRING)
            if tasks >= 2:
                content = engine.draft(problem)
                assert len(content["tasks"]) >= 2 and set(content["evidence"]) <= ids
            else:
                with pytest.raises(ValueError):
                    engine.draft(problem)
        checked += 1
    assert checked == 512


def test_a_lower_threshold_is_ignored():
    for setting in (-1, 0, 1, 2):
        assert engine.classify("usage:x", "procedure", 1, False, setting) not in engine.RECURRING


def test_only_three_moves_exist():
    allowed = {("proposed", "approve"): "approved", ("proposed", "reject"): "rejected", ("approved", "revoke"): "revoked"}
    assert allowed == TRANSITIONS
    for state, action in itertools.product(STATES, ACTIONS):
        if (state, action) in allowed:
            assert next_status(state, action) == allowed[state, action]
        else:
            with pytest.raises(ValueError):
                next_status(state, action)


@pytest.fixture(scope="module")
def key(tmp_path_factory):
    owner = OwnerKey(tmp_path_factory.mktemp("key") / "k.json")
    owner.create("a long passphrase")
    return owner, owner.unlock("a long passphrase")[0]


def chain(private, moves):
    items, prev = [], GENESIS
    for n, (pid, action) in enumerate(moves, 1):
        record = make_record(n, pid, action, digest(pid), "", "t", prev)
        items.append({"record": record, "hash": digest(record), "signature": sign(private, digest(record))})
        prev = items[-1]["hash"]
    return items


def test_every_sequence_of_up_to_three_decisions(key):
    """Replay accepts exactly the sequences the moves allow, for two proposals and three actions."""
    owner, private = key
    moves = list(itertools.product(("P-1", "P-2"), ACTIONS))
    for sequence in (s for n in range(4) for s in itertools.product(moves, repeat=n)):
        expected, legal = {}, True
        for pid, action in sequence:
            after = TRANSITIONS.get((expected.get(pid, "proposed"), action))
            if after is None:
                legal = False
                break
            expected[pid] = after
        if legal:
            assert {k: v["status"] for k, v in replay(chain(private, sequence), owner.check).items()} == expected
        else:
            with pytest.raises(IntegrityError):
                replay(chain(private, sequence), owner.check)


def test_every_single_change_to_a_signed_chain_is_caught(key):
    owner, private = key
    good = chain(private, [("P-1", "approve"), ("P-2", "reject"), ("P-1", "revoke")])
    assert replay(good, owner.check)
    stranger = Ed25519PrivateKey.generate()
    for n, field in itertools.product(range(3), good[0]["record"]):
        changed: list[dict[str, Any]] = [dict(i, record=dict(i["record"])) for i in good]
        changed[n]["record"][field] = 99 if field == "seq" else "approve" if changed[n]["record"][field] != "approve" else "reject"
        with pytest.raises(IntegrityError):
            replay(changed, owner.check)
        changed[n]["hash"] = digest(changed[n]["record"])
        with pytest.raises(IntegrityError):
            replay(changed, owner.check)
        changed[n]["signature"] = sign(stranger, changed[n]["hash"])
        with pytest.raises(IntegrityError):
            replay(changed, owner.check)
    for n in (0, 1):
        with pytest.raises(IntegrityError):
            replay(good[:n] + good[n + 1 :], owner.check)


def test_a_cut_tail_is_restored_from_the_other_copy(key):
    _, private = key
    full = chain(private, [("P-1", "approve"), ("P-1", "revoke")])
    assert reconcile(full[:1], full) == reconcile(full, full[:1]) == full
    with pytest.raises(IntegrityError):
        reconcile(full, chain(private, [("P-2", "approve")]))


def test_two_signed_chains_cannot_be_spliced(key):
    """Every signature and number is right here. Only the link to the decision before is wrong."""
    owner, private = key
    one = chain(private, [("P-1", "approve"), ("P-2", "reject")])
    other = chain(private, [("P-3", "approve"), ("P-4", "approve")])
    with pytest.raises(IntegrityError):
        replay([one[0], other[1]], owner.check)
