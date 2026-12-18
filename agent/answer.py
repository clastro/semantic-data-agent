"""One metric question, start to finish: decide, run, check, attach evidence."""
import hashlib
from dataclasses import dataclass

from agent import rules
from agent.semantic import Query, SemanticLayer
from agent.settings import TIME_DIMENSION


@dataclass(frozen=True)
class Answer:
    query: Query
    rows: list[dict]
    findings: list[rules.Finding]
    sql: str | None = None

    @property
    def blocked(self):
        return bool(rules.blocking(self.findings))


def precheck(query: Query, layer: SemanticLayer) -> list[rules.Finding]:
    catalog = layer.catalog()
    findings = rules.check_metrics(query, catalog) + rules.check_period(query)
    if rules.blocking(findings):
        return findings
    available = {TIME_DIMENSION, *layer.dimensions(query.metrics)}
    return findings + rules.check_dimensions(query, available)


def answer_query(query: Query, layer: SemanticLayer) -> Answer:
    findings = precheck(query, layer)
    if rules.blocking(findings):
        return Answer(query, [], findings)
    catalog = layer.catalog()
    full_query = rules.with_ratio_components(query, catalog)
    rows = layer.rows(full_query)
    return Answer(full_query, rows, findings + rules.check_result(full_query, rows, catalog), layer.sql(full_query))


def evidence_footer(answer: Answer) -> str:
    # Built by code from what actually ran. The model never writes this part.
    query = answer.query
    lines = [
        "Evidence",
        f"- metrics: {', '.join(query.metrics)}",
        f"- period: {query.start_date} to {query.end_date}",
        f"- group by: {', '.join(query.group_by) or 'none'}",
        f"- filters: {', '.join(f'{dimension} = {value}' for dimension, value in query.where) or 'none'}",
        f"- rows returned: {len(answer.rows)}",
    ]
    lines += [f"- {item.severity}: {item.message}" for item in answer.findings]
    if answer.sql:
        lines.append(f"- sql sha256: {hashlib.sha256(answer.sql.encode()).hexdigest()[:12]}")
    return "\n".join(lines)
