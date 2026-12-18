"""Replay the eval cases and compare with the recorded answers.

    python -m evals.replay snapshot           record the current answers as the oracle
    python -m evals.replay check              rerun every case; exit 1 if any answer moved
    python -m evals.replay agent --repeat 3   ask the model each question and count how often it makes the expected call

`check` needs no model and runs in CI: it catches a changed metric definition or data fix.
`agent` calls the Claude API and is for measuring a change to the agent's instructions.
"""
import argparse
import json
import sys
from dataclasses import asdict

import yaml

from agent.answer import answer_query
from agent.ask import explain, parse_filters
from agent.semantic import MetricFlowLayer, Query
from agent.settings import ROOT

CASES_DIR = ROOT / "evals" / "cases"
ORACLE_PATH = ROOT / "evals" / "oracle" / "answers.json"
DECIMALS = 3


def load_cases():
    return [case for path in sorted(CASES_DIR.glob("*.yml")) for case in yaml.safe_load(path.read_text())]


def expected_query(expect) -> Query:
    return Query(tuple(expect["metrics"]), expect["start_date"], expect["end_date"],
                 tuple(expect.get("group_by", ())), parse_filters(expect.get("filters", ())))


def run_case(case, layer) -> dict:
    expect = case["expect"]
    if expect["tool"] == "query_metrics":
        answer = answer_query(expected_query(expect), layer)
        return {"blocked": answer.blocked, "findings": [item.code for item in answer.findings], "rows": answer.rows}
    result = explain(layer, expect["metric"], expect["period_a"], expect["period_b"])
    return {"stop_reason": result["drilldown"]["stop_reason"], "path": result["drilldown"]["path"],
            "verdict": result["verdict"],
            "checks": {check["kind"]: check["status"] for check in result["checks"]}}


def run_all(layer) -> dict:
    return {case["id"]: run_case(case, layer) for case in load_cases()}


def diff_answers(before: dict, after: dict) -> dict:
    """Case ids whose answer differs, with both versions. Covers added and removed cases."""
    return {case_id: {"before": before.get(case_id), "after": after.get(case_id)}
            for case_id in sorted(set(before) | set(after)) if before.get(case_id) != after.get(case_id)}


def matches_expected(call, expect) -> bool:
    if call["tool"] != expect["tool"]:
        return False
    if expect["tool"] == "explain_change":
        drill = call["result"]["drilldown"]
        return (call["metric"] == expect["metric"] and list(drill["period_a"]) == expect["period_a"]
                and list(drill["period_b"]) == expect["period_b"])
    wanted, made = asdict(expected_query(expect)), call["query"]
    return (set(wanted["metrics"]) <= set(made["metrics"])
            and (wanted["start_date"], wanted["end_date"]) == (made["start_date"], made["end_date"])
            and set(wanted["group_by"]) == set(made["group_by"])
            and set(map(tuple, wanted["where"])) == set(map(tuple, made["where"])))


def replay_agent(repeat: int) -> dict:
    from agent.ask import ask  # imported here so `check` runs without credentials
    layer = MetricFlowLayer()
    return {case["id"]: sum(any(matches_expected(call, case["expect"]) for call in ask(case["question"], layer)["record"])
                            for _ in range(repeat))
            for case in load_cases()}


def rounded(value):
    # Model scores differ in the last digits between platforms; three decimals is what we compare.
    if isinstance(value, float):
        return round(value, DECIMALS)
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(item) for item in value]
    return value


def normalized(answers):
    return json.loads(json.dumps(rounded(answers)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replay eval cases.")
    parser.add_argument("command", choices=["snapshot", "check", "agent"])
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()

    if args.command == "agent":
        passes = replay_agent(args.repeat)
        for case_id, count in passes.items():
            print(f"{count}/{args.repeat}  {case_id}")
        sys.exit(0)

    current = normalized(run_all(MetricFlowLayer()))
    if args.command == "snapshot":
        ORACLE_PATH.parent.mkdir(parents=True, exist_ok=True)
        ORACLE_PATH.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
        print(f"recorded {len(current)} cases")
        sys.exit(0)

    changed = diff_answers(json.loads(ORACLE_PATH.read_text()), current)
    print(f"{len(current) - len(changed)}/{len(current)} cases unchanged")
    for case_id, versions in changed.items():
        print(f"\nCHANGED {case_id}\n  before: {json.dumps(versions['before'])}\n  after:  {json.dumps(versions['after'])}")
    sys.exit(1 if changed else 0)
