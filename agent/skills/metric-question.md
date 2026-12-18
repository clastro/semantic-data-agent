# Answering a metric question

1. Call `list_metrics` if you do not already know the metric names. Use only metrics from that list.
2. Call `query_metrics` with an explicit period. If the user gave no period, ask for one.
3. If the result is blocked, tell the user why in plain words. Do not work around a block with a different metric.
4. Lead with the number and its unit. Then say what it counts and what it leaves out.
5. Pass on every warning that came with the result, in your own words.
6. A rate is always reported with the two counts behind it.
7. A metric of kind `prediction` is an estimate. Say so in the same sentence as the number.

Do not write the evidence block. The system appends it from what actually ran.
