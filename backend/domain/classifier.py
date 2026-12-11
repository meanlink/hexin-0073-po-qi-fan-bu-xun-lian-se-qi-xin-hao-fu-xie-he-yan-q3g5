import json

from sklearn.feature_extraction import DictVectorizer
from sklearn.naive_bayes import MultinomialNB

from core.errors import DomainError
from domain.words import tokens

ALPHA = 0.65
CUES = ("entry", "pause", "circle")
MIN_EXAMPLES = 3


def _page(row) -> str:
    """Canonical identity of one hand-written reference page."""
    return json.dumps(
        {"cue": row["cue"], "marks": row["ordered_marks"]},
        sort_keys=True, ensure_ascii=False, default=str,
    )


def canonical_references(references):
    """Collapse photocopies of the same lesson-plan page into one example.

    The plan is copied page-for-page, so a duplicated page carries no new
    information.  MultinomialNB counts a repeated training row as extra weight
    against a fixed smoothing prior, which silently moves every posterior when
    the number of copies changes.  Deduplicating keeps the cue confidence and
    the pass/fail outcome identical to the single-copy lesson plan.
    """
    unique = {}
    for row in references:
        unique.setdefault(
            _page(row),
            {"cue": row["cue"], "ordered_marks": row["ordered_marks"]},
        )
    # Sorted so the recipe digest is also independent of copy order and count.
    return [unique[key] for key in sorted(unique)]


def _fit(references):
    samples = canonical_references(references)
    labels = [row["cue"] for row in samples]
    if any(labels.count(kind) < MIN_EXAMPLES for kind in CUES):
        raise DomainError(409, "Need at least three teaching table examples for each cue")
    vector = DictVectorizer()
    features = vector.fit_transform([tokens(row["ordered_marks"]) for row in samples])
    return vector, MultinomialNB(alpha=ALPHA).fit(features, labels)


def classify_many(references, candidates):
    """Score several candidate layouts against one fitted reference model."""
    vector, model = _fit(references)
    if not candidates:
        return []
    posterior = model.predict_proba(vector.transform([tokens(item) for item in candidates]))
    return [
        (str(model.classes_[int(row.argmax())]), float(row[int(row.argmax())]))
        for row in posterior
    ]


def classify(references, candidates):
    cue, probability = classify_many(references, [candidates])[0]
    return cue, probability
