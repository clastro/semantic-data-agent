"""Demand meter: which ad hoc questions have earned a place in the semantic layer?

An answer starts as rerunnable evidence (a saved query). It is promoted to a governed
metric only when the question log shows people keep asking. A model built for one
question is a job that runs every day for nobody.
"""
from collections import defaultdict
from dataclasses import dataclass

ADHOC = "adhoc_sql"
MIN_ASKS = 3
MIN_ASKERS = 2


@dataclass(frozen=True)
class PromotionCandidate:
    intent: str
    asks: int
    askers: int
    first_asked: str
    last_asked: str


def promotion_candidates(question_log, min_asks=MIN_ASKS, min_askers=MIN_ASKERS) -> list[PromotionCandidate]:
    """question_log: rows with asked_at, asker, intent, answered_by."""
    by_intent = defaultdict(list)
    for row in question_log:
        if row["answered_by"] == ADHOC:
            by_intent[row["intent"]].append(row)
    candidates = [
        PromotionCandidate(intent, len(rows), len({row["asker"] for row in rows}),
                           min(row["asked_at"] for row in rows), max(row["asked_at"] for row in rows))
        for intent, rows in by_intent.items()
    ]
    kept = [item for item in candidates if item.asks >= min_asks and item.askers >= min_askers]
    return sorted(kept, key=lambda item: (-item.asks, item.intent))
