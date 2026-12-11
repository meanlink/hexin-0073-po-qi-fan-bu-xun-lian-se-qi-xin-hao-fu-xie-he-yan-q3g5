from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.arrangements import active, mounted
from domain.catalog import scene
from domain.classifier import canonical_references, classify
from domain.covers import occlusions

# A layout only clears the reading when the cue matches, confidence reaches
# this threshold, and no two flags overlap.  The same rule gates rearrangements.
PASS_THRESHOLD = 0.75


def reading(conn, identifier):
    row = conn.execute("SELECT * FROM cue_readings WHERE turn_id=%s", (identifier,)).fetchone()
    if row is None:
        raise DomainError(404, "Current layout has no visible cue report")
    return row


def examples(conn):
    # No LIMIT: photocopies must not crowd out distinct lesson-plan pages before
    # canonical_references() has a chance to collapse them.
    return conn.execute("SELECT * FROM cue_examples ORDER BY ref").fetchall()


def clears_threshold(goal_cue, cue, probability, placements):
    return (
        cue == goal_cue
        and float(probability) >= PASS_THRESHOLD
        and not occlusions(placements)
    )


def score(conn, code, identifier):
    item = scene(conn, code, lock=True)
    if active(conn, code)["id"] != identifier:
        raise DomainError(409, "Flags changed after the cue check was queued")
    if conn.execute("SELECT 1 FROM cue_readings WHERE turn_id=%s", (identifier,)).fetchone():
        return reading(conn, identifier)
    marks = mounted(conn, identifier)
    reference = examples(conn)
    cue, probability = classify(reference, marks)
    collisions = occlusions(marks)
    valid = clears_threshold(item["goal_cue"], cue, probability, marks)
    # Digest the deduplicated plan so repeated photocopies yield one recipe.
    digest = sha256(
        json.dumps([canonical_references(reference), marks], sort_keys=True, default=str).encode()
    ).hexdigest()
    return conn.execute(
        """INSERT INTO cue_readings (turn_id,inferred_cue,cue_probability,"overlaps",disposition,recipe_digest)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (identifier, cue, probability, Jsonb(collisions), "awaiting_witness" if valid else "reposition", digest),
    ).fetchone()
