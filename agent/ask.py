"""Ask the agent a question: `python -m agent.ask "How many signups in June 2025?"`

Claude chooses the tools. Everything a tool returns comes from the semantic layer and the
rule functions, and the evidence block under the answer is assembled here, not by the model.
"""
import json
import sys
from dataclasses import asdict

import anthropic
from anthropic import beta_tool

from agent import drilldown, refute
from agent.answer import Answer, answer_query, evidence_footer
from agent.semantic import MetricFlowLayer, Query, SemanticLayer
from agent.settings import DATA_END, DATA_START, ROOT, STATUS_APPROVED

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
SKILLS_DIR = ROOT / "agent" / "skills"
SYSTEM_HEADER = f"""You answer product questions for a subscription notes app from its governed metrics.
You have no other source of numbers: every figure you state must come from a tool result in this conversation.
Data covers {DATA_START} to {DATA_END}.
Follow the two procedures below."""


def system_prompt():
    skills = [path.read_text() for path in sorted(SKILLS_DIR.glob("*.md"))]
    return "\n\n".join([SYSTEM_HEADER, *skills])


def parse_filters(filters):
    return tuple(tuple(part.strip() for part in item.split("=", 1)) for item in filters)


def explain(layer: SemanticLayer, metric, period_a, period_b) -> dict:
    ledger = drilldown.drill_down(layer, metric, period_a, period_b)
    checks = refute.run_automated_checks(layer, metric, period_a, period_b)
    verdict = refute.verdict(checks)
    return {
        "drilldown": drilldown.summarize(ledger),
        "ledger_problems": drilldown.validate_ledger(ledger),
        "checks": [asdict(check) for check in checks],
        "verdict": verdict,
        "wording": refute.WORDING[verdict],
    }


def make_tools(layer: SemanticLayer, record: list):
    """Tools bound to one semantic layer. Each call is appended to `record` for the evidence block and for replay."""

    @beta_tool
    def list_metrics() -> str:
        """List the metrics that can be queried, with what each one counts."""
        metrics = [{"name": metric.name, "description": metric.description, "type": metric.type, "kind": metric.kind}
                   for metric in layer.catalog().values() if metric.status == STATUS_APPROVED]
        return json.dumps(metrics)

    @beta_tool
    def list_dimensions(metrics: list[str]) -> str:
        """List the dimensions the given metrics can be grouped or filtered by.

        Args:
            metrics: Metric names from list_metrics.
        """
        return json.dumps(layer.dimensions(tuple(metrics)))

    @beta_tool
    def query_metrics(metrics: list[str], start_date: str, end_date: str,
                      group_by: list[str] | None = None, filters: list[str] | None = None) -> str:
        """Query metrics over a period. Returns rows plus any findings from the analysis rules.

        Args:
            metrics: Metric names from list_metrics.
            start_date: First day of the period, YYYY-MM-DD.
            end_date: Last day of the period, YYYY-MM-DD.
            group_by: Dimensions to group by. Time is metric_time__day, metric_time__week or metric_time__month.
            filters: Equality filters written as "dimension=value", for example "user__platform=ios".
        """
        query = Query(tuple(metrics), start_date, end_date, tuple(group_by or ()), parse_filters(filters or ()))
        answer = answer_query(query, layer)
        record.append({"tool": "query_metrics", "query": asdict(answer.query), "answer": answer})
        return json.dumps({"blocked": answer.blocked, "findings": [asdict(item) for item in answer.findings],
                           "rows": answer.rows})

    @beta_tool
    def explain_change(metric: str, period_a_start: str, period_a_end: str,
                       period_b_start: str, period_b_end: str) -> str:
        """Find where a metric's change between two periods is concentrated, and test objections to a causal reading.

        Args:
            metric: One metric name from list_metrics.
            period_a_start: First day of the earlier period, YYYY-MM-DD.
            period_a_end: Last day of the earlier period, YYYY-MM-DD.
            period_b_start: First day of the later period, YYYY-MM-DD.
            period_b_end: Last day of the later period, YYYY-MM-DD.
        """
        result = explain(layer, metric, (period_a_start, period_a_end), (period_b_start, period_b_end))
        record.append({"tool": "explain_change", "metric": metric, "result": result})
        return json.dumps(result)

    return [list_metrics, list_dimensions, query_metrics, explain_change]


def evidence_block(record) -> str:
    parts = []
    for call in record:
        if call["tool"] == "query_metrics":
            parts.append(evidence_footer(call["answer"]))
        else:
            result = call["result"]
            parts.append("\n".join([
                "Evidence",
                f"- change explained for: {call['metric']}",
                f"- drill-down stopped: {result['drilldown']['stop_reason']} after {result['drilldown']['queries_used']} queries",
                f"- concentrated in: {', '.join(result['drilldown']['path']) or 'no single segment'}",
                f"- verdict: {result['verdict']}",
                *[f"- objection {check['kind']}: {check['status']}" for check in result["checks"]],
            ]))
    return "\n\n".join(parts)


def ask(question: str, layer: SemanticLayer | None = None, client: anthropic.Anthropic | None = None) -> dict:
    layer = layer or MetricFlowLayer()
    client = client or anthropic.Anthropic()
    record = []
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system_prompt(),
        tools=make_tools(layer, record),
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # if the model declines a request, the API retries it on a fallback model
        messages=[{"role": "user", "content": question}],
    )
    message = runner.until_done()
    if message.stop_reason == "refusal":
        text = "The model declined to answer this question."
    else:
        text = "\n".join(block.text for block in message.content if block.type == "text")
    return {"text": text, "evidence": evidence_block(record), "record": record}


if __name__ == "__main__":
    result = ask(" ".join(sys.argv[1:]))
    print(result["text"])
    if result["evidence"]:
        print("\n" + result["evidence"])
