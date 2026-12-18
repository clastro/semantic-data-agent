"""Promotion gate: may a proposed agent improvement become an automatic pull request?

A pure function over facts that the replay runner measured. Nothing the reviewing model
says about its own proposal is trusted: reproduction is counted from conversation ids, and
"the change helps" must come from a recorded eval run.
"""
from dataclasses import dataclass

AUTO_PR = "auto_pr"
HELD = "held_human_review"
REJECTED = "rejected"
DUPLICATE = "duplicate"
ESCALATED = "escalated_regression"
DEFERRED = "deferred_daily_cap"

MIN_INDEPENDENT_CONVERSATIONS = 2
DAILY_CAP = 2

# category -> route. Anything not listed has no automatic route.
CATEGORY_ROUTES = {
    "agent_policy": AUTO_PR,        # wording of the agent's own instructions
    "foundation": HELD,             # data models and metric definitions
    "canonical_asset": HELD,
}

# (path prefix, suffix, change kind) an automatic pull request may touch
ALLOWED_SURFACES = (
    ("agent/skills/", ".md", "modify"),
    ("evals/cases/", ".yml", "add"),
)
# never automatic: the answer key and the gate itself
PROTECTED_PREFIXES = ("evals/oracle", "improvement/")


@dataclass(frozen=True)
class Candidate:
    fingerprint: str
    category: str
    conversation_ids: tuple[str, ...]
    fails_without_change: bool
    passes_with_change: bool
    eval_run_id: str | None
    touched_paths: tuple[tuple[str, str], ...]  # (path, "add" | "modify" | "delete")
    review_rank: int = 0


@dataclass(frozen=True)
class Decision:
    fingerprint: str
    outcome: str
    reason: str


def normalize(fingerprint):
    return fingerprint.strip().casefold()


def is_safe_path(path):
    return not path.startswith("/") and ".." not in path.split("/")


def is_allowed_surface(path, change):
    if not is_safe_path(path) or path.startswith(PROTECTED_PREFIXES):
        return False
    return any(path.startswith(prefix) and path.endswith(suffix) and change == kind
               for prefix, suffix, kind in ALLOWED_SURFACES)


def judge(candidate: Candidate, fingerprint_states: dict[str, str]) -> Decision:
    key = normalize(candidate.fingerprint)
    state = fingerprint_states.get(key)
    if state == "merged":
        return Decision(key, ESCALATED, "a fix for this was already merged and the failure came back")
    if state in ("open", "rejected"):
        return Decision(key, DUPLICATE, f"an earlier proposal for this is {state}")
    if len(set(candidate.conversation_ids)) < MIN_INDEPENDENT_CONVERSATIONS:
        return Decision(key, REJECTED, "seen in fewer than two independent conversations")
    if not (candidate.eval_run_id and candidate.fails_without_change and candidate.passes_with_change):
        return Decision(key, REJECTED, "no eval run showing it fails without the change and passes with it")
    route = CATEGORY_ROUTES.get(candidate.category)
    if route is None:
        return Decision(key, REJECTED, f"category '{candidate.category}' has no automatic route")
    if route == HELD:
        return Decision(key, HELD, f"category '{candidate.category}' needs a person")
    outside = [path for path, change in candidate.touched_paths if not is_allowed_surface(path, change)]
    if outside or not candidate.touched_paths:
        return Decision(key, HELD, f"touches paths outside the automatic surface: {outside or 'none listed'}")
    return Decision(key, AUTO_PR, "reproduced, verified by eval, and limited to the automatic surface")


def promote_candidates(candidates, fingerprint_states, daily_cap=DAILY_CAP) -> list[Decision]:
    states = {normalize(key): value for key, value in fingerprint_states.items()}
    decisions, granted = [], 0
    for candidate in sorted(candidates, key=lambda item: item.review_rank):
        decision = judge(candidate, states)
        if decision.outcome == AUTO_PR:
            if granted >= daily_cap:
                decision = Decision(decision.fingerprint, DEFERRED, f"daily cap of {daily_cap} reached")
            else:
                granted += 1
        decisions.append(decision)
    return decisions
