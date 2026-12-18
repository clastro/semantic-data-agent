from agent.refute import COUNTER_HYPOTHESES, Check, earlier_periods, load_gap_check, trend_check, verdict


def checks(**statuses):
    return [Check(kind, statuses.get(kind, "not_checked"), "") for kind in COUNTER_HYPOTHESES]


def test_one_objection_that_holds_refutes_the_conclusion():
    assert verdict(checks(load="refutes", trend="survives")) == "refuted"


def test_confirmed_needs_all_six_objections_checked():
    assert verdict(checks(**{kind: "survives" for kind in COUNTER_HYPOTHESES})) == "confirmed"
    assert verdict(checks(load="survives", trend="survives")) == "likely"
    assert verdict(checks()) == "unverified"


def test_load_gap_is_found_from_missing_days():
    daily = [{"metric_time__day": f"2025-05-{day:02d}", "active_users": 100} for day in (10, 11, 12, 16)]
    check = load_gap_check(daily, "active_users", [("2025-05-10", "2025-05-12"), ("2025-05-13", "2025-05-16")])
    assert check.status == "refutes" and "3 day(s)" in check.evidence


def test_complete_days_survive_the_load_objection():
    daily = [{"metric_time__day": f"2025-05-{day:02d}", "active_users": 100} for day in range(10, 17)]
    assert load_gap_check(daily, "active_users", [("2025-05-10", "2025-05-12"), ("2025-05-13", "2025-05-16")]).status == "survives"


def test_trend_objection():
    assert trend_check([100, 104, 99, 60]).status == "survives"   # the latest change stands out
    assert trend_check([100, 140, 95, 60]).status == "refutes"    # it moves like this all the time
    assert trend_check([100, 60]).status == "not_checked"


def test_earlier_periods_stay_inside_the_data_range():
    assert earlier_periods(("2025-05-01", "2025-05-31"), ("2025-06-01", "2025-06-30")) == [
        ("2025-03-02", "2025-03-31"), ("2025-04-01", "2025-04-30")]
    assert earlier_periods(("2025-01-01", "2025-01-31"), ("2025-02-01", "2025-02-28")) == []
