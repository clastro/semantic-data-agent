from agent import rules
from agent.answer import answer_query, evidence_footer
from agent.semantic import Query
from tests.fakes import CATALOG, FakeLayer


def codes(findings):
    return [item.code for item in findings]


def test_unknown_and_draft_metrics_block_before_any_query():
    layer = FakeLayer()
    answer = answer_query(Query(("nope", "draft_metric"), "2025-05-01", "2025-05-31"), layer)
    assert answer.blocked and codes(answer.findings) == ["unknown_metric", "draft_metric"]
    assert layer.queries == []


def test_unknown_dimension_blocks_in_group_by_and_filters():
    query = Query(("signups",), "2025-05-01", "2025-05-31", ("user__age",), (("user__shoe_size", "9"),))
    assert codes(answer_query(query, FakeLayer()).findings) == ["unknown_dimension", "unknown_dimension"]


def test_time_grain_is_a_known_dimension():
    query = Query(("signups",), "2025-05-01", "2025-05-31", ("metric_time__month",))
    assert not answer_query(query, FakeLayer()).blocked


def test_bad_and_out_of_range_periods_block():
    assert codes(rules.check_period(Query(("signups",), "2025-06-30", "2025-06-01"))) == ["bad_period"]
    assert codes(rules.check_period(Query(("signups",), "not-a-date", "2025-06-01"))) == ["bad_period"]
    assert codes(rules.check_period(Query(("signups",), "2026-01-01", "2026-01-31"))) == ["no_data_in_period"]


def test_ratio_is_queried_with_its_components():
    query = rules.with_ratio_components(Query(("refund_rate",), "2025-05-01", "2025-05-31"), CATALOG)
    assert query.metrics == ("refund_rate", "refunded_orders", "orders")


def test_small_denominator_is_a_warning_not_a_block():
    query = Query(("refund_rate", "refunded_orders", "orders"), "2025-05-01", "2025-05-31", ("user__country",))
    rows = [{"user__country": "KR", "refund_rate": 0.5, "refunded_orders": 2, "orders": 4},
            {"user__country": "US", "refund_rate": 0.1, "refunded_orders": 10, "orders": 100}]
    findings = rules.check_result(query, rows, CATALOG)
    assert codes(findings) == ["small_denominator"] and not rules.blocking(findings)


def test_partial_bucket_and_period_past_data_end():
    whole = Query(("signups",), "2025-05-01", "2025-05-31", ("metric_time__month",))
    cut = Query(("signups",), "2025-05-10", "2025-05-31", ("metric_time__month",))
    late = Query(("signups",), "2025-06-01", "2025-07-31")
    assert codes(rules.check_result(whole, [], CATALOG)) == []
    assert codes(rules.check_result(cut, [], CATALOG)) == ["partial_bucket"]
    assert codes(rules.check_result(late, [], CATALOG)) == ["period_after_data_end"]


def test_prediction_is_labelled_in_the_evidence():
    query = Query(("forecast",), "2025-06-01", "2025-06-30")
    answer = answer_query(query, FakeLayer({query: [{"forecast": 12.5}]}))
    assert codes(answer.findings) == ["prediction"]
    assert "model estimate" in evidence_footer(answer) and "rows returned: 1" in evidence_footer(answer)
