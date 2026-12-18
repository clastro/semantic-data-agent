"""Counter-hypotheses to test before a cause is stated.

Each conclusion faces the same six objections. Two are checked from data here; the other four
stay open until someone checks them, and an open objection caps how strongly the cause may be worded.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from agent.semantic import Query, SemanticLayer
from agent.settings import DATA_END, DATA_START

SURVIVES = "survives"        # the objection was tested and the conclusion still stands
REFUTES = "refutes"          # the objection holds: the conclusion is wrong as stated
NOT_CHECKED = "not_checked"

# kind -> the objection, phrased as a question
COUNTER_HYPOTHESES = {
    "load": "Is the change an artefact of missing or late-loaded data?",
    "trend": "Is the change within the metric's usual movement between periods?",
    "other_cases": "Did the same cause occur at other times without this effect?",
    "segment": "Does the change hold in the segments the cause should not touch?",
    "definition": "Did the metric's definition or its source change in this period?",
    "simpler_explanation": "Is there a simpler explanation, such as a calendar effect?",
}

# verdict -> how the cause may be worded
WORDING = {
    "refuted": "Do not state the cause. Report which objection holds.",
    "confirmed": "The cause may be stated as confirmed.",
    "likely": "State the cause as likely, and list the objections that are still open.",
    "unverified": "State only what was observed. No cause.",
}


@dataclass(frozen=True)
class Check:
    kind: str
    status: str
    evidence: str


def verdict(checks: list[Check]) -> str:
    statuses = {check.kind: check.status for check in checks}
    if REFUTES in statuses.values():
        return "refuted"
    if all(statuses.get(kind) == SURVIVES for kind in COUNTER_HYPOTHESES):
        return "confirmed"
    return "likely" if SURVIVES in statuses.values() else "unverified"


def days_between(start, end):
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def load_gap_check(daily_rows, metric, periods) -> Check:
    loaded = {row["metric_time__day"] for row in daily_rows if row.get(metric)}
    expected = [day for start, end in periods for day in days_between(date.fromisoformat(start), date.fromisoformat(end))
                if DATA_START <= day <= DATA_END]
    missing = [day.isoformat() for day in expected if day.isoformat() not in loaded]
    if missing:
        return Check("load", REFUTES, f"{len(missing)} day(s) have no rows: {', '.join(missing[:5])}")
    return Check("load", SURVIVES, f"all {len(expected)} days in both periods have rows")


def trend_check(period_totals: list[float]) -> Check:
    """period_totals: consecutive equal-length periods, oldest first; the last two are the ones compared."""
    if len(period_totals) < 4:
        return Check("trend", NOT_CHECKED, "fewer than two earlier periods to compare with")
    changes = [after - before for before, after in zip(period_totals, period_totals[1:])]
    latest, earlier = abs(changes[-1]), max(abs(change) for change in changes[:-1])
    if latest <= earlier:
        return Check("trend", REFUTES, f"latest change {changes[-1]:+g} is no larger than earlier changes (max {earlier:g})")
    return Check("trend", SURVIVES, f"latest change {changes[-1]:+g} exceeds earlier changes (max {earlier:g})")


def earlier_periods(period_a, period_b, count=2):
    """Equal-length periods directly before period_a, oldest first, kept inside the data range."""
    start = date.fromisoformat(period_a[0])
    length = (date.fromisoformat(period_b[1]) - date.fromisoformat(period_b[0])).days + 1
    periods = [(start - timedelta(days=length * step), start - timedelta(days=length * (step - 1) + 1))
               for step in range(count, 0, -1)]
    return [(a.isoformat(), b.isoformat()) for a, b in periods if a >= DATA_START]


def run_automated_checks(layer: SemanticLayer, metric: str, period_a, period_b) -> list[Check]:
    history = earlier_periods(period_a, period_b) + [tuple(period_a), tuple(period_b)]
    daily = layer.rows(Query((metric,), history[0][0], period_b[1], ("metric_time__day",)))
    totals = [(layer.rows(Query((metric,), start, end)) or [{}])[0].get(metric) or 0 for start, end in history]
    checked = [load_gap_check(daily, metric, [tuple(period_a), tuple(period_b)]), trend_check(totals)]
    done = {check.kind for check in checked}
    return checked + [Check(kind, NOT_CHECKED, question) for kind, question in COUNTER_HYPOTHESES.items() if kind not in done]
