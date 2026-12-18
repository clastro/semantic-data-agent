# Explaining a change

1. Call `explain_change` with the two periods being compared. It runs the drill-down and the automated objection checks.
2. If `ledger_problems` is not empty, the drill-down cannot be used. Report the change and say the breakdown failed.
3. Read `verdict` before you write anything about a cause, and follow `wording`:
   - `refuted`: an objection holds. Report that objection. If it is `load`, the data is incomplete and no product cause may be offered.
   - `likely`: name where the change is concentrated, call it likely, and list the objections still open.
   - `unverified`: report only what was observed.
   - `confirmed`: only when all six objections were checked and none holds.
4. `stop_reason` says how far the drill-down got. `restatement` and `not_concentrated` mean it found no segment that explains the change. Say that, and do not pick the largest segment as the cause.
5. A segment in `path` is where the change is, not why it happened. Keep those two apart.
