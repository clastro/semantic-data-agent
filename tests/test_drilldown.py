from dataclasses import replace

from agent import drilldown
from agent.drilldown import Segment, classify, drill_down, validate_ledger
from agent.semantic import Query
from tests.fakes import FakeLayer

A, B = ("2025-05-01", "2025-05-31"), ("2025-06-01", "2025-06-30")


def rows(dimension, values):
    return [{dimension: key, "signups": value} for key, value in values.items()]


def layer_with(splits):
    """splits: {(filters, dimension): (before values, after values)}"""
    responses = {}
    for (filters, dimension), (before, after) in splits.items():
        responses[Query(("signups",), *A, (dimension,), filters)] = rows(dimension, before)
        responses[Query(("signups",), *B, (dimension,), filters)] = rows(dimension, after)
    return FakeLayer(responses)


def test_segment_that_moved_differently_explains():
    segments = (Segment("ios", 500, 300), Segment("web", 1200, 1180), Segment("android", 350, 340))
    assert classify(segments)[:2] == ("explains", "ios")


def test_big_segment_moving_like_the_rest_is_a_restatement():
    segments = (Segment("web", 1000, 800), Segment("ios", 200, 160), Segment("android", 100, 80))
    assert classify(segments)[:2] == ("restatement", "web")


def test_segment_with_nothing_beside_it_is_a_restatement():
    segments = (Segment("paid", 700, 900), Segment("refunded", 0, 0))
    assert classify(segments)[:2] == ("restatement", "paid")


def test_change_spread_over_segments_explains_nothing():
    segments = (Segment("KR", 100, 80), Segment("US", 100, 82), Segment("JP", 100, 81))
    assert classify(segments)[0] == "spread"


def test_recursion_follows_the_explaining_segment_one_level_down():
    layer = layer_with({
        ((), "user__platform"): ({"ios": 500, "web": 1200}, {"ios": 300, "web": 1190}),
        ((), "user__country"): ({"KR": 800, "US": 900}, {"KR": 700, "US": 790}),
        ((("user__platform", "ios"),), "user__country"): ({"KR": 260, "US": 240}, {"KR": 60, "US": 240}),
    })
    ledger = drill_down(layer, "signups", A, B)
    assert ledger.path == (("user__platform", "ios"), ("user__country", "KR"))
    assert ledger.stop_reason == "explained" and ledger.queries_used == 6
    assert validate_ledger(ledger) == []


def test_no_explaining_segment_stops_without_a_path():
    layer = layer_with({
        ((), "user__platform"): ({"ios": 200, "web": 1000}, {"ios": 160, "web": 800}),
        ((), "user__country"): ({"KR": 600, "US": 600}, {"KR": 480, "US": 480}),
    })
    ledger = drill_down(layer, "signups", A, B)
    assert ledger.path == () and ledger.stop_reason == "restatement"


def test_budget_is_enforced_and_recorded():
    layer = layer_with({((), "user__platform"): ({"ios": 500, "web": 1200}, {"ios": 300, "web": 1190})})
    ledger = drill_down(layer, "signups", A, B, budget=2)
    assert ledger.stop_reason == "budget_exhausted" and ledger.queries_used == 2
    assert validate_ledger(ledger, budget=2) == []


def test_ratio_and_prediction_metrics_are_not_decomposed():
    assert drill_down(FakeLayer(), "refund_rate", A, B).stop_reason == "not_decomposable"
    assert drill_down(FakeLayer(), "forecast", A, B).stop_reason == "not_decomposable"


def test_validator_rejects_a_path_nothing_supports():
    ledger = drill_down(layer_with({
        ((), "user__platform"): ({"ios": 200, "web": 1000}, {"ios": 160, "web": 800}),
        ((), "user__country"): ({"KR": 600, "US": 600}, {"KR": 480, "US": 480}),
    }), "signups", A, B)
    forged = replace(ledger, path=(("user__platform", "ios"),), stop_reason="explained")
    assert any("no step that supports it" in problem for problem in validate_ledger(forged))
    assert validate_ledger(replace(ledger, stop_reason="because")) != []
