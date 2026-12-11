"""Pure-logic checks for the reading and rearrangement rules.

These do not need PostgreSQL or Redis: they exercise classification arithmetic,
photocopy invariance, and the one-move candidate search.
"""

import pytest

from domain.classifier import canonical_references, classify
from domain.rearrangements import _evaluate
from domain.seed import EXAMPLES, FLAGS, marks

ATTRIBUTES = {code: {"hue": hue, "emblem": emblem} for code, (hue, emblem) in FLAGS.items()}
DECK = sorted(FLAGS)
STAGE = [("FLAG-A1", 0, 22), ("FLAG-P2", 25, 48), ("FLAG-I2", 53, 75)]


def references(copies):
    rows = []
    for label, orders in EXAMPLES.items():
        for index, order in enumerate(orders):
            for copy in range(copies):
                rows.append({
                    "ref": f"{label}-{index}-{copy}",
                    "cue": label,
                    "ordered_marks": marks(order),
                })
    return rows


@pytest.mark.parametrize("copies", [1, 2, 8])
def test_copies_of_the_lesson_plan_score_the_same(copies):
    assert len(canonical_references(references(copies))) == 12
    assert classify(references(copies), marks(("FLAG-A1", "FLAG-P2", "FLAG-I2"))) == (
        classify(references(1), marks(("FLAG-A1", "FLAG-P2", "FLAG-I2")))
    )


def test_rejected_layout_is_repositioned_under_single_and_eight_copies():
    candidate = marks(("FLAG-A1", "FLAG-P2", "FLAG-I2"))
    for copies in (1, 8):
        cue, probability = classify(references(copies), candidate)
        assert cue == "entry"
        assert probability < 0.75


def test_slip_offers_a_reachable_layout_that_clears_the_threshold():
    plan = _evaluate("entry", STAGE, DECK, ATTRIBUTES, references(8))
    assert plan is not None
    assert plan["kind"] in {"swap", "borrow"}
    assert plan["stops"] == 1
    assert plan["inferred_cue"] == "entry"
    assert plan["cue_probability"] >= 0.75
    # A borrow replaces exactly one on-stage flag with one spare.
    before = {code for code, _, _ in STAGE}
    after = {piece["flag_code"] for piece in plan["placements"]}
    assert len(before ^ after) == 2
    assert len(after - before) == 1


def test_slip_reports_no_solution_when_no_move_clears():
    # With a circle goal, swapping or borrowing cannot reach an entry/pause
    # layout from three amber/turquoise flags.
    stage = [("FLAG-A1", 0, 20), ("FLAG-T1", 25, 45), ("FLAG-A2", 50, 70)]
    plan = _evaluate("circle", stage, DECK, ATTRIBUTES, references(8))
    assert plan is None
