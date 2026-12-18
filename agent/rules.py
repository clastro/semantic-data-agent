"""Analysis rules. Pure functions: a query or a result goes in, findings come out.

A blocking finding stops the query before it runs. A warning travels with the answer.
"""
from dataclasses import dataclass, replace
from datetime import date, timedelta

from agent.semantic import Metric, Query
from agent.settings import (DATA_END, DATA_START, GRAINS, KIND_PREDICTION, MIN_DENOMINATOR, STATUS_APPROVED,
                            TIME_DIMENSION, TYPE_RATIO)

BLOCK = "block"
WARN = "warn"

# code -> (severity, message)
RULES = {
    "unknown_metric": (BLOCK, "'{name}' is not a defined metric. Use list_metrics and pick from it."),
    "draft_metric": (BLOCK, "'{name}' is a draft metric and is not served. Say it is not available yet."),
    "unknown_dimension": (BLOCK, "'{name}' is not a dimension of the requested metrics. Available: {available}."),
    "bad_period": (BLOCK, "The period {start} to {end} is not a valid date range."),
    "no_data_in_period": (BLOCK, "Data covers {data_start} to {data_end}. The period {start} to {end} is outside it."),
    "period_after_data_end": (WARN, "The period ends {end} but data ends {data_end}. Later days are missing, not zero."),
    "partial_bucket": (WARN, "The period does not align to whole {grain}s, so the first or last {grain} is partial."),
    "small_denominator": (WARN, "'{name}' has a denominator below {minimum} in {count} row(s). Treat those rates as noisy."),
    "prediction": (WARN, "'{name}' is a model estimate, not an observed count."),
}


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str


def finding(code, **values):
    severity, template = RULES[code]
    return Finding(code, severity, template.format(**values))


def blocking(findings):
    return [item for item in findings if item.severity == BLOCK]


def parse_date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def base_dimension(name):
    # 'metric_time__month' -> 'metric_time'; 'user__platform' stays as it is
    head, _, grain = name.rpartition("__")
    return head if grain in GRAINS else name


def time_grain(group_by):
    grains = [name.rpartition("__")[2] for name in group_by if base_dimension(name) == TIME_DIMENSION and "__" in name]
    return grains[0] if grains else None


def with_ratio_components(query: Query, catalog: dict[str, Metric]) -> Query:
    # A rate is never reported without its numerator and denominator.
    extra = [part for name in query.metrics if name in catalog and catalog[name].type == TYPE_RATIO
             for part in (catalog[name].numerator, catalog[name].denominator)]
    return replace(query, metrics=tuple(dict.fromkeys([*query.metrics, *extra])))


def check_metrics(query, catalog):
    unknown = [finding("unknown_metric", name=name) for name in query.metrics if name not in catalog]
    draft = [finding("draft_metric", name=name) for name in query.metrics
             if name in catalog and catalog[name].status != STATUS_APPROVED]
    return unknown + draft


def check_period(query):
    start, end = parse_date(query.start_date), parse_date(query.end_date)
    if start is None or end is None or start > end:
        return [finding("bad_period", start=query.start_date, end=query.end_date)]
    if start > DATA_END or end < DATA_START:
        return [finding("no_data_in_period", start=start, end=end, data_start=DATA_START, data_end=DATA_END)]
    return []


def check_dimensions(query, available):
    requested = [*query.group_by, *(dimension for dimension, _ in query.where)]
    return [finding("unknown_dimension", name=name, available=", ".join(sorted(available)))
            for name in requested if base_dimension(name) not in available]


def bucket_start(day, grain):
    if grain == "month":
        return day.replace(day=1)
    if grain == "week":
        return day - timedelta(days=day.weekday())
    return day


def is_partial_bucket(start, end, grain):
    return bucket_start(start, grain) != start or bucket_start(end + timedelta(days=1), grain) != end + timedelta(days=1)


def check_result(query: Query, rows: list[dict], catalog: dict[str, Metric]) -> list[Finding]:
    start, end = parse_date(query.start_date), parse_date(query.end_date)
    grain = time_grain(query.group_by)
    findings = []
    if end > DATA_END:
        findings.append(finding("period_after_data_end", end=end, data_end=DATA_END))
    if grain and is_partial_bucket(start, min(end, DATA_END), grain):
        findings.append(finding("partial_bucket", grain=grain))
    for name in query.metrics:
        metric = catalog[name]
        if metric.kind == KIND_PREDICTION:
            findings.append(finding("prediction", name=name))
        if metric.type == TYPE_RATIO:
            small = [row for row in rows if (row.get(metric.denominator) or 0) < MIN_DENOMINATOR]
            if small:
                findings.append(finding("small_denominator", name=name, minimum=MIN_DENOMINATOR, count=len(small)))
    return findings
