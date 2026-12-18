# semantic-data-agent

A data agent that answers product questions from governed metrics, built end to end:
the warehouse models, the semantic layer, a prediction model, the agent's rules, and the
loop that checks whether a change to any of them made the answers better or worse.

It runs on a laptop against synthetic data. The design is the one I run at work on a
production warehouse; nothing here comes from that system except the shape.

## The problem it is built around

An LLM that writes SQL will give a different number for the same question on a different
day, and it will explain a dip in a chart with whatever story fits. Two rules remove most of that:

1. **The model never computes a number.** It picks a metric, a period and dimensions. The
   semantic layer compiles the SQL, and plain functions check the request and the result.
2. **The model never decides how sure to be.** Before a cause is stated, fixed objections are
   tested against data, and the outcome caps the wording.

## Architecture

```mermaid
flowchart TD
    Q[Question] --> A[Agent<br/>Claude + 4 tools]
    A -->|metric, period, dimensions| R1[Rules before the query<br/>unknown or draft metric, bad period]
    R1 --> SL[Semantic layer<br/>dbt + MetricFlow]
    SL --> W[(Warehouse<br/>DuckDB here, BigQuery in production)]
    W --> R2[Rules on the result<br/>partial period, small denominator, prediction]
    R2 --> E[Answer + evidence block<br/>assembled by code]
    A -->|why did X change| D[Drill-down ledger<br/>recursive, budgeted, validated]
    D --> SL
    D --> O[Objection checks<br/>load gap, trend, 4 open]
    O --> E
    M[Conversion model<br/>scikit-learn here, BigQuery ML in production] -->|scores| W
    subgraph Improvement loop
      C[Eval cases + hidden oracle] --> P[Replay<br/>before and after a change]
      P --> G[Promotion gate<br/>may this become an automatic PR?]
      L[Question log] --> DM[Demand meter<br/>what deserves a governed metric?]
    end
    SL -.-> P
```

| Part | Where | What it does |
| --- | --- | --- |
| Warehouse models | `dbt_project/models/` | Staging, marts, tests. Revenue counts paid orders only. |
| Semantic layer | `dbt_project/models/semantic/` | 9 metrics with a `status` (approved or draft) and a `kind` (observed or prediction). |
| Prediction model | `ml/`, `bigquery/` | Scores open-cohort users; the scores come back as a metric. |
| Semantic interface | `agent/semantic.py` | `SemanticLayer` protocol, MetricFlow implementation, in-memory fake for tests. |
| Analysis rules | `agent/rules.py` | A rule table and pure functions. Blocks stop a query; warnings travel with the answer. |
| Answer assembly | `agent/answer.py` | Decide, run, check, attach evidence. |
| Drill-down | `agent/drilldown.py` | Where a change is concentrated, as a ledger with a closed set of stop reasons. |
| Objection checks | `agent/refute.py` | Six counter-hypotheses; the verdict sets the allowed wording. |
| Agent | `agent/ask.py`, `agent/skills/` | Claude with four tools. Instructions live in two short procedure files. |
| Replay | `evals/` | Cases, a hidden oracle, a deterministic check and a model-in-the-loop run. |
| Promotion gate | `improvement/gate.py` | Decides whether a proposed fix may open a pull request on its own. |
| Demand meter | `improvement/demand.py` | Finds ad hoc questions asked often enough to become metrics. |

## Design decisions

**Drafts are not served.** `revenue_per_paying_user` is defined but marked `draft`. The agent
is told it is unavailable instead of being handed a number nobody has signed off.

**A rate comes with its counts.** Asking for `refund_rate` also returns `refunded_orders` and
`orders`. A rate over fewer than 30 orders carries a warning.

**The evidence block is not written by the model.** It is built from the calls that ran:
metrics, period, filters, row count, every warning, and a hash of the compiled SQL.

**A prediction is a metric, labelled as one.** The conversion model scores users whose 30-day
window is still open. Those scores re-enter the warehouse through a dbt model, so
`expected_conversions` is queried, grouped and filtered like any metric, and every answer that
uses it says it is an estimate.

**The model is trained without looking ahead.** Features use the first 7 days after signup.
The label is a paid order within 30 days. Users whose window has not closed are scored, never
trained on. The split is by signup date, so the test set is later than the training set.

**A big segment is not an explanation.** If web is 70% of users, web carries 70% of any
change. The drill-down accepts a segment only when it holds at least 60% of the change *and*
moved at a different rate from the rest. Otherwise the step is recorded as a restatement.

**A drill-down is a ledger, and the ledger is validated.** Stop reasons are a closed list.
Query spend is capped at 12 and must match the recorded steps. A path element with no
supporting step is rejected. While this was being written, the validator caught the
drill-down dropping its last steps when it ran out of budget.

**An objection that holds ends the causal story.** `load` and `trend` are tested from data.
The other four (`other_cases`, `segment`, `definition`, `simpler_explanation`) stay open until
someone checks them, and with any still open the strongest allowed wording is "likely".

**A fix is proven by replay.** `make replay` reruns every case and fails if an answer moved.
For changes to the agent's instructions, `python -m evals.replay agent --repeat 3` reports how
often the model makes the expected call, before and after.

**The agent may not grade its own homework.** The promotion gate counts reproductions from
conversation ids, requires a recorded eval run showing the case fails without the change and
passes with it, and limits an automatic pull request to editing an instruction file or adding
a new eval case. The answer key and the gate itself are out of reach.

**Evidence first, governed metric later.** A one-off answer is kept as a rerunnable query.
The demand meter promotes it only when the question log shows three or more asks from at
least two people.

## What it finds in the synthetic data

Two incidents are planted in `scripts/generate_seeds.py`.

| Question | Drill-down | Objections | Verdict |
| --- | --- | --- | --- |
| Why did signups fall in June? | `user__country = KR` → `user__platform = ios`, 6 queries | load survives, trend survives, 4 open | likely |
| Why fewer active users the week of May 12? | restatement, no segment explains it | **load holds: 3 days have no rows** | refuted |

The second one is the case that matters. The drop is real in the table and the drill-down
correctly finds nothing, because the cause is three days of activity that never loaded.
Without the load check, the largest segment would have been offered as the reason.

Changing the revenue definition to include refunded orders moves exactly one of eight cases:

```
7/8 cases unchanged

CHANGED revenue_by_month_q2
  before: ... {"metric_time__month": "2025-05-01", "revenue": 9318.0} ...
  after:  ... {"metric_time__month": "2025-05-01", "revenue": 10356.0} ...
```

The conversion model on held-out signups (April 24 to May 31, 2,555 users): AUC 0.61,
358.6 conversions expected against 367 observed. The ranking is weak and the total is close,
which is what the metric needs: it reports a sum, not a ranking.

## Run it

```bash
pip install -r requirements.txt
make build     # dbt build, train the model, build the scores model
make test      # 39 tests
make replay    # 8 cases against the recorded answers

ant auth login                     # or set ANTHROPIC_API_KEY
python -m agent.ask "Why did signups fall in June 2025 compared with May?"
```

`make build`, `make test` and `make replay` need no API access and run in CI. Only
`agent.ask` and `evals.replay agent` call a model.

## Production stack and what stands in for it here

| In production | Here |
| --- | --- |
| BigQuery | DuckDB |
| dbt + MetricFlow | the same |
| BigQuery ML | scikit-learn, with the BigQuery ML statements in `bigquery/conversion_model.sql` |
| Scheduled dbt and batch jobs | `make build` |
| Chat and MCP surfaces | a command line entry point |

## Limits

- The data is synthetic and small. The thresholds (60% share, 10-point rate gap, 30 orders)
  are settings, not findings.
- The drill-down follows net change. Two segments moving in opposite directions can hide each
  other at the level above.
- Four of the six objections are not automated.
- The promotion gate and the demand meter are decision functions with tests. The workers that
  would feed them (trace review, pull request creation) are not part of this repo.
- The model-in-the-loop path is not exercised in CI.
