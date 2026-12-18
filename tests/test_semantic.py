import pytest

from agent import drilldown
from agent.answer import answer_query
from agent.semantic import MetricFlowLayer, Query, extract_sql, mf_query_args, parse_dimension_list, parse_rows
from agent.settings import SEMANTIC_MANIFEST
from evals.replay import diff_answers, matches_expected

needs_warehouse = pytest.mark.skipif(not SEMANTIC_MANIFEST.exists(), reason="run `make build` first")


def test_query_becomes_metricflow_arguments():
    query = Query(("signups", "orders"), "2025-05-01", "2025-05-31", ("metric_time__month",), (("user__platform", "ios"),))
    assert mf_query_args(query) == [
        "query", "--metrics", "signups,orders", "--start-time", "2025-05-01", "--end-time", "2025-05-31",
        "--group-by", "metric_time__month", "--where", "{{ Dimension('user__platform') }} = 'ios'"]


def test_csv_rows_are_typed_and_ordered():
    text = "metric_time__month,user__platform,signups\n2025-06-01 00:00:00,web,12\n2025-05-01 00:00:00,ios,\n"
    assert parse_rows(text) == [{"metric_time__month": "2025-05-01", "user__platform": "ios", "signups": None},
                                {"metric_time__month": "2025-06-01", "user__platform": "web", "signups": 12.0}]


def test_cli_output_parsers():
    assert parse_dimension_list("✔ found\n• metric_time\n• user__platform\n") == ["metric_time", "user__platform"]
    assert extract_sql("note\nSELECT\n  1\n") == "SELECT\n  1"


def test_replay_diff_reports_changed_added_and_removed_cases():
    before = {"a": {"rows": [1]}, "b": {"rows": [2]}, "gone": {"rows": [3]}}
    after = {"a": {"rows": [1]}, "b": {"rows": [9]}, "new": {"rows": [4]}}
    assert list(diff_answers(before, after)) == ["b", "gone", "new"]


def test_agent_call_matches_when_it_adds_ratio_components():
    expect = {"tool": "query_metrics", "metrics": ["refund_rate"], "start_date": "2025-05-01", "end_date": "2025-05-31",
              "group_by": ["order__plan"]}
    call = {"tool": "query_metrics", "query": {"metrics": ("refund_rate", "refunded_orders", "orders"),
            "start_date": "2025-05-01", "end_date": "2025-05-31", "group_by": ("order__plan",), "where": ()}}
    assert matches_expected(call, expect)
    assert not matches_expected({**call, "query": {**call["query"], "end_date": "2025-06-30"}}, expect)


@needs_warehouse
def test_real_layer_serves_a_prediction_and_refuses_a_draft():
    layer = MetricFlowLayer()
    forecast = answer_query(Query(("expected_conversions",), "2025-06-01", "2025-06-30", ("user__platform",)), layer)
    assert len(forecast.rows) == 3 and [item.code for item in forecast.findings] == ["prediction"]
    assert answer_query(Query(("revenue_per_paying_user",), "2025-05-01", "2025-05-31"), layer).blocked


@needs_warehouse
def test_real_drill_down_finds_the_planted_signup_drop():
    ledger = drilldown.drill_down(MetricFlowLayer(), "signups", ("2025-05-01", "2025-05-31"), ("2025-06-01", "2025-06-30"))
    assert set(ledger.path) == {("user__country", "KR"), ("user__platform", "ios")}
    assert drilldown.validate_ledger(ledger) == []


@needs_warehouse
def test_tools_return_json_and_build_the_evidence_block_without_a_model():
    import json
    from agent.ask import evidence_block, make_tools
    record = []
    tools = {tool.name: tool for tool in make_tools(MetricFlowLayer(), record)}
    listed = json.loads(tools["list_metrics"].call({}))
    assert "revenue_per_paying_user" not in [item["name"] for item in listed]   # drafts are not offered
    result = json.loads(tools["query_metrics"].call(
        {"metrics": ["signups"], "start_date": "2025-06-01", "end_date": "2025-06-30", "filters": ["user__platform=ios"]}))
    assert result["rows"] == [{"signups": 302.0}]
    assert "filters: user__platform = ios" in evidence_block(record)
