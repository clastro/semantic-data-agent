import csv
from dataclasses import replace

from agent.settings import ROOT
from improvement.demand import promotion_candidates
from improvement.gate import Candidate, promote_candidates

GOOD = Candidate(
    fingerprint="Rate reported without counts", category="agent_policy", conversation_ids=("c1", "c2"),
    fails_without_change=True, passes_with_change=True, eval_run_id="run-7",
    touched_paths=(("agent/skills/metric-question.md", "modify"), ("evals/cases/rate_counts.yml", "add")))


def outcome(candidate, states=None):
    return promote_candidates([candidate], states or {})[0].outcome


def test_reproduced_verified_and_in_scope_becomes_a_pull_request():
    assert outcome(GOOD) == "auto_pr"


def test_one_conversation_counted_twice_is_not_a_reproduction():
    assert outcome(replace(GOOD, conversation_ids=("c1", "c1"))) == "rejected"


def test_no_recorded_eval_run_means_no_pull_request():
    assert outcome(replace(GOOD, eval_run_id=None)) == "rejected"
    assert outcome(replace(GOOD, fails_without_change=False)) == "rejected"


def test_answer_key_gate_and_existing_cases_are_off_limits():
    for path, change in [("evals/oracle/answers.json", "modify"), ("improvement/gate.py", "modify"),
                         ("evals/cases/metric_questions.yml", "modify"), ("agent/skills/new.md", "add"),
                         ("agent/skills/../../improvement/gate.py", "modify"), ("/etc/passwd", "modify")]:
        assert outcome(replace(GOOD, touched_paths=((path, change),))) == "held_human_review", path


def test_data_model_changes_need_a_person_and_unknown_categories_have_no_route():
    assert outcome(replace(GOOD, category="foundation")) == "held_human_review"
    assert outcome(replace(GOOD, category="something_new")) == "rejected"


def test_fingerprint_history_decides_first():
    assert outcome(GOOD, {" rate REPORTED without counts ": "open"}) == "duplicate"
    assert outcome(GOOD, {"rate reported without counts": "merged"}) == "escalated_regression"


def test_daily_cap_defers_the_lowest_ranked():
    candidates = [replace(GOOD, fingerprint=f"f{rank}", review_rank=rank) for rank in (3, 1, 2)]
    assert [(d.fingerprint, d.outcome) for d in promote_candidates(candidates, {})] == [
        ("f1", "auto_pr"), ("f2", "auto_pr"), ("f3", "deferred_daily_cap")]


def test_only_repeated_questions_from_several_people_are_promoted():
    with open(ROOT / "evals" / "question_log.csv") as file:
        candidates = promotion_candidates(list(csv.DictReader(file)))
    assert [(item.intent, item.asks, item.askers) for item in candidates] == [("trial_to_paid_by_signup_week", 4, 4)]
