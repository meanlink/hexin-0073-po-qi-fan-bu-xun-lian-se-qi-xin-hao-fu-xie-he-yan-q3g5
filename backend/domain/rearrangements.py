"""改摆单 · rearrangement slips for a flag layout that was sent back.

A rejected reading leaves the on-stage layout untouched.  The teacher requests a
slip that names one concrete alternative arrangement reachable in the break by
either of the two moves the classroom can afford:

* ``swap``   — exchange two of the flags currently on stage (two stops, and the
               deck stays complete for the lesson next door);
* ``borrow`` — replace one on-stage flag with an unused spare from the same deck
               (one stop, but the neighbour loses that flag).

The proposed layout must clear the *original* reading rule: same goal cue,
posterior confidence at least 0.75, and no two flags overlapping.  If neither
move yields such a layout the slip is recorded as infeasible ("无解").

Looking at a slip never writes to the stage.  Adopting a slip is idempotent and
serialised on the scene, so two teachers pressing adopt at once create one turn,
and a stale slip belonging to a layout that has since been superseded is refused
before it can touch the flags currently on stage.
"""

from itertools import combinations

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.arrangements import active, mounted
from domain.catalog import cards, scene
from domain.classifier import classify_many
from domain.evidence import clears_threshold, examples

KIND_STOPS = {"swap": 2, "borrow": 1}


class SlipForm(BaseModel):
    # Optional: omit to request a slip for whichever layout is on stage now.
    turn_id: int | None = Field(default=None, gt=0)


def _stage(conn, turn_id):
    """Current flags as ordered (flag_code, left_cm, right_cm) triples."""
    return [
        (panel["flag_code"], panel["left_cm"], panel["right_cm"])
        for panel in mounted(conn, turn_id)
    ]


def _candidates(stage, deck_flags):
    """Every layout reachable by one feasible in-break move."""
    on_stage = {code for code, _, _ in stage}
    spares = sorted(code for code in deck_flags if code not in on_stage)
    proposed = []
    for first, second in combinations(range(len(stage)), 2):
        alternative = list(stage)
        alternative[first] = (stage[second][0], *stage[first][1:])
        alternative[second] = (stage[first][0], *stage[second][1:])
        proposed.append(("swap", alternative))
    for slot in range(len(stage)):
        for spare in spares:
            alternative = list(stage)
            alternative[slot] = (spare, *stage[slot][1:])
            proposed.append(("borrow", alternative))
    return proposed


def _evaluate(goal_cue, stage, deck_flags, attributes, references):
    """Pick the cheapest feasible move, preferring fewer stops then a swap."""
    proposed = _candidates(stage, deck_flags)
    marks = [
        [
            {"flag_code": flag_code, "left_cm": left_cm, "right_cm": right_cm,
             "hue": attributes[flag_code]["hue"],
             "emblem": attributes[flag_code]["emblem"]}
            for flag_code, left_cm, right_cm in layout
        ]
        for _, layout in proposed
    ]
    scores = classify_many(references, marks)
    feasible = []
    for (kind, layout), (cue, probability), row in zip(proposed, scores, marks):
        if clears_threshold(goal_cue, cue, probability, row):
            feasible.append((KIND_STOPS[kind], 0 if kind == "swap" else 1,
                             kind, layout, cue, probability))
    if not feasible:
        return None
    _, _, kind, layout, cue, probability = min(feasible, key=lambda item: item[:2])
    return {
        "kind": kind,
        "stops": KIND_STOPS[kind],
        "placements": [
            {"flag_code": flag_code, "left_cm": left_cm, "right_cm": right_cm}
            for flag_code, left_cm, right_cm in layout
        ],
        "inferred_cue": cue,
        "cue_probability": probability,
    }


def _slip_row(conn, slip_id):
    return conn.execute(
        "SELECT * FROM rearrangement_slips WHERE id=%s", (slip_id,),
    ).fetchone()


def issue(conn, code, form, actor):
    """Hand the teacher a slip for the current rejected turn (idempotent)."""
    item = scene(conn, code, lock=True)
    current = active(conn, code)
    if form.turn_id is not None and current["id"] != form.turn_id:
        raise DomainError(409, "Only the newest visible arrangement can be rearranged")
    turn_id = current["id"]
    check = conn.execute(
        "SELECT disposition FROM cue_readings WHERE turn_id=%s", (turn_id,),
    ).fetchone()
    if check is None:
        raise DomainError(409, "The visible arrangement has no cue report yet")
    if check["disposition"] != "reposition":
        raise DomainError(409, "Only a rejected arrangement needs a rearrangement slip")

    existing = conn.execute(
        "SELECT * FROM rearrangement_slips WHERE base_turn_id=%s", (turn_id,),
    ).fetchone()
    if existing is not None:
        return existing

    deck = cards(conn, item["deck_code"])
    deck_flags = [card["code"] for card in deck]
    attributes = {card["code"]: card for card in deck}
    plan = _evaluate(
        item["goal_cue"], _stage(conn, turn_id), deck_flags, attributes, examples(conn),
    )
    if plan is None:
        return conn.execute(
            """INSERT INTO rearrangement_slips
                   (scene_code,base_turn_id,requested_by,feasible,placements)
               VALUES (%s,%s,%s,false,'[]'::jsonb) RETURNING *""",
            (code, turn_id, actor),
        ).fetchone()
    return conn.execute(
        """INSERT INTO rearrangement_slips
               (scene_code,base_turn_id,requested_by,feasible,kind,stops,
                placements,inferred_cue,cue_probability)
           VALUES (%s,%s,%s,true,%s,%s,%s,%s,%s) RETURNING *""",
        (code, turn_id, actor, plan["kind"], plan["stops"],
         Jsonb(plan["placements"]), plan["inferred_cue"], plan["cue_probability"]),
    ).fetchone()


def lookup(conn, code, slip_id):
    """Read a slip without touching the stage or its rejection record."""
    scene(conn, code)
    slip = _slip_row(conn, slip_id)
    if slip is None or slip["scene_code"] != code:
        raise DomainError(404, "Rearrangement slip not found")
    return slip


def latest(conn, code):
    """Newest slip for a lesson, so the teacher can look before arranging."""
    scene(conn, code)
    return conn.execute(
        "SELECT * FROM rearrangement_slips WHERE scene_code=%s ORDER BY id DESC LIMIT 1",
        (code,),
    ).fetchone()


def adopt(conn, code, slip_id, actor):
    """Apply a slip's layout, exactly once, and only onto its own base turn."""
    item = scene(conn, code, lock=True)
    slip = _slip_row(conn, slip_id)
    if slip is None or slip["scene_code"] != code:
        raise DomainError(404, "Rearrangement slip not found")
    if not slip["feasible"]:
        raise DomainError(409, "This slip has no arrangement to adopt")
    if slip["adopted_turn_id"] is not None:
        # Retrying the same adoption returns the turn it already created.
        return {
            "slip": slip,
            "turn": conn.execute(
                "SELECT * FROM presentation_turns WHERE id=%s", (slip["adopted_turn_id"],),
            ).fetchone(),
        }
    current = active(conn, code)
    if current["id"] != slip["base_turn_id"]:
        raise DomainError(409, "The flags were rearranged after this slip was issued")
    # Retire the old turn before the insert: only one turn may be active per scene.
    conn.execute("UPDATE presentation_turns SET active=false WHERE id=%s", (current["id"],))
    turn = conn.execute(
        """INSERT INTO presentation_turns (scene_code,deck_code,revision,arranged_by)
           VALUES (%s,%s,%s,%s) RETURNING *""",
        (code, item["deck_code"], current["revision"] + 1, actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO visible_panels (turn_id,deck_code,ordinal,flag_code,left_cm,right_cm)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            [(turn["id"], item["deck_code"], ordinal, piece["flag_code"],
              piece["left_cm"], piece["right_cm"])
             for ordinal, piece in enumerate(slip["placements"], 1)],
        )
    slip = conn.execute(
        """UPDATE rearrangement_slips
              SET adopted_turn_id=%s, adopted_by=%s, adopted_at=now()
            WHERE id=%s RETURNING *""",
        (turn["id"], actor, slip["id"]),
    ).fetchone()
    return {"slip": slip, "turn": turn}
