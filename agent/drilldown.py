"""Recursive drill-down: where did a change come from?

The result is a ledger, not prose. Every step records what was split, what was found and why
the search stopped, and `validate_ledger` checks the ledger before anything is said about it.
"""
from dataclasses import dataclass, field, replace

from agent.semantic import Query, SemanticLayer
from agent.settings import (DRILLDOWN_DIMENSIONS, DRILLDOWN_MAX_DEPTH, DRILLDOWN_QUERY_BUDGET, EXPLAIN_SHARE,
                            KIND_PREDICTION, RATE_GAP, TYPE_RATIO)

STOP_REASONS = ("explained", "restatement", "not_concentrated", "no_change", "no_dimension_left",
                "budget_exhausted", "not_decomposable")
PATH_STOP_REASONS = ("explained", "budget_exhausted")  # the only ways a search with a path may end
VERDICT_EXPLAINS = "explains"
VERDICT_RESTATEMENT = "restatement"
VERDICT_SPREAD = "spread"
QUERIES_PER_SPLIT = 2  # one per period


@dataclass(frozen=True)
class Segment:
    value: str
    before: float
    after: float

    @property
    def delta(self):
        return self.after - self.before


@dataclass(frozen=True)
class Step:
    depth: int
    filters: tuple[tuple[str, str], ...]
    dimension: str
    segments: tuple[Segment, ...]
    verdict: str
    top_value: str | None
    top_share: float | None


@dataclass(frozen=True)
class Ledger:
    metric: str
    period_a: tuple[str, str]
    period_b: tuple[str, str]
    steps: tuple[Step, ...] = ()
    path: tuple[tuple[str, str], ...] = ()
    stop_reason: str = "no_dimension_left"
    queries_used: int = 0


def rate(delta, before):
    return delta / before if before else None


def segment_changes(before_rows, after_rows, dimension, metric):
    before = {row[dimension]: row.get(metric) or 0 for row in before_rows}
    after = {row[dimension]: row.get(metric) or 0 for row in after_rows}
    return tuple(Segment(str(value), before.get(value, 0), after.get(value, 0))
                 for value in sorted(set(before) | set(after), key=str))


def classify(segments):
    """Return (verdict, top segment value, top share of the change)."""
    total_delta = sum(segment.delta for segment in segments)
    if total_delta == 0:
        return VERDICT_SPREAD, None, None
    top = max(segments, key=lambda segment: segment.delta / total_delta)
    share = top.delta / total_delta
    if share < EXPLAIN_SHARE:
        return VERDICT_SPREAD, top.value, share
    # A big segment carries most of any change. It explains something only if it moved differently.
    # A segment with nothing beside it (the rest is zero in both periods) restates the total too.
    rest_before = sum(segment.before for segment in segments) - top.before
    rest_after = sum(segment.after for segment in segments) - top.after
    top_rate, rest_rate = rate(top.delta, top.before), rate(total_delta - top.delta, rest_before)
    is_whole = rest_before == 0 and rest_after == 0
    moved_alike = top_rate is not None and rest_rate is not None and abs(top_rate - rest_rate) < RATE_GAP
    return (VERDICT_RESTATEMENT if is_whole or moved_alike else VERDICT_EXPLAINS), top.value, share


def split(layer, metric, period_a, period_b, filters, dimension, depth):
    def rows(period):
        return layer.rows(Query((metric,), period[0], period[1], (dimension,), filters))
    segments = segment_changes(rows(period_a), rows(period_b), dimension, metric)
    verdict, top_value, top_share = classify(segments)
    return Step(depth, filters, dimension, segments, verdict, top_value, top_share)


def stop_reason_for(steps_at_level):
    verdicts = {step.verdict for step in steps_at_level}
    if not steps_at_level:
        return "no_dimension_left"
    if all(sum(segment.delta for segment in step.segments) == 0 for step in steps_at_level):
        return "no_change"
    return "restatement" if VERDICT_RESTATEMENT in verdicts else "not_concentrated"


def drill_down(layer: SemanticLayer, metric: str, period_a, period_b, budget=DRILLDOWN_QUERY_BUDGET) -> Ledger:
    ledger = Ledger(metric, tuple(period_a), tuple(period_b))
    info = layer.catalog()[metric]
    if info.type == TYPE_RATIO or info.kind == KIND_PREDICTION:
        return replace(ledger, stop_reason="not_decomposable")

    available = set(layer.dimensions((metric,)))
    remaining = [dimension for dimension in DRILLDOWN_DIMENSIONS if dimension in available]
    steps, path, used = [], (), 0

    for depth in range(DRILLDOWN_MAX_DEPTH):
        level = []
        for dimension in remaining:
            if used + QUERIES_PER_SPLIT > budget:
                return replace(ledger, steps=tuple(steps + level), path=path, stop_reason="budget_exhausted",
                               queries_used=used)
            level.append(split(layer, metric, period_a, period_b, path, dimension, depth))
            used += QUERIES_PER_SPLIT
        steps += level
        explaining = [step for step in level if step.verdict == VERDICT_EXPLAINS]
        if not explaining:
            reason = "explained" if path else stop_reason_for(level)
            return replace(ledger, steps=tuple(steps), path=path, stop_reason=reason, queries_used=used)
        best = max(explaining, key=lambda step: step.top_share)
        path += ((best.dimension, best.top_value),)
        remaining = [dimension for dimension in remaining if dimension != best.dimension]

    return replace(ledger, steps=tuple(steps), path=path, stop_reason="explained", queries_used=used)


def validate_ledger(ledger: Ledger, budget=DRILLDOWN_QUERY_BUDGET) -> list[str]:
    """Problems that make the ledger unusable as evidence. Empty means it can be reported."""
    problems = []
    if ledger.stop_reason not in STOP_REASONS:
        problems.append(f"stop_reason '{ledger.stop_reason}' is not in the closed vocabulary")
    if ledger.queries_used > budget:
        problems.append(f"used {ledger.queries_used} queries, budget is {budget}")
    if ledger.queries_used != QUERIES_PER_SPLIT * len(ledger.steps):
        problems.append("queries_used does not match the recorded steps")
    backed = {(step.dimension, step.top_value) for step in ledger.steps if step.verdict == VERDICT_EXPLAINS}
    problems += [f"path element {element} has no step that supports it" for element in ledger.path if element not in backed]
    if ledger.stop_reason == "explained" and not ledger.path:
        problems.append("'explained' needs a non-empty path")
    if ledger.path and ledger.stop_reason not in PATH_STOP_REASONS:
        problems.append(f"a path cannot end with stop_reason '{ledger.stop_reason}'")
    return problems


def summarize(ledger: Ledger) -> dict:
    return {
        "metric": ledger.metric,
        "period_a": ledger.period_a,
        "period_b": ledger.period_b,
        "stop_reason": ledger.stop_reason,
        "path": [f"{dimension} = {value}" for dimension, value in ledger.path],
        "queries_used": ledger.queries_used,
        "steps": [{
            "depth": step.depth,
            "within": [f"{dimension} = {value}" for dimension, value in step.filters],
            "split_by": step.dimension,
            "verdict": step.verdict,
            "top_segment": step.top_value,
            "top_share_of_change": None if step.top_share is None else round(step.top_share, 3),
            "segments": {segment.value: [segment.before, segment.after] for segment in step.segments},
        } for step in ledger.steps],
    }
