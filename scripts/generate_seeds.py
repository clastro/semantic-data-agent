"""Generate the synthetic seed data. Everything here is made up; the seed is fixed so the output is reproducible."""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 7
SEED_DIR = Path(__file__).resolve().parent.parent / "dbt_project" / "seeds"
START = date(2025, 1, 1)
END = date(2025, 6, 30)
N_USERS = 12000
COUNTRIES = {"KR": 0.5, "US": 0.3, "JP": 0.2}
PLATFORMS = {"web": 0.6, "ios": 0.25, "android": 0.15}
PLANS = {"monthly": 9.0, "annual": 84.0}
BASE_PAY_RATE = {"web": 0.00, "ios": 0.04, "android": 0.00}
PAY_LIFT_PER_ACTIVE_DAY = 0.07  # each active day in the first week raises the chance of paying
FEATURE_DAYS = 7
REFUND_RATE = 0.08

# Two planted incidents, so the drill-down and the refutation checks have something to find.
SIGNUP_DROP = {"country": "KR", "platform": "ios", "from": date(2025, 6, 1), "keep": 0.2}
LOAD_GAP = (date(2025, 5, 13), date(2025, 5, 15))  # activity rows for these days never arrived


def weighted(rng, weights):
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def is_dropped_signup(rng, user):
    drop = SIGNUP_DROP
    hit = (user["country"] == drop["country"] and user["platform"] == drop["platform"]
           and date.fromisoformat(user["signed_up_at"]) >= drop["from"])
    return hit and rng.random() > drop["keep"]


def make_users(rng):
    days = (END - START).days
    candidates = [
        {
            "signed_up_at": (START + timedelta(days=rng.randint(0, days))).isoformat(),
            "country": weighted(rng, COUNTRIES),
            "platform": weighted(rng, PLATFORMS),
        }
        for _ in range(N_USERS)
    ]
    kept = [user for user in candidates if not is_dropped_signup(rng, user)]
    return [{"user_id": user_id, **user} for user_id, user in enumerate(kept, start=1)]


def make_events(rng, users):
    events = []
    for user in users:
        day = date.fromisoformat(user["signed_up_at"])
        stay = 0.85 if user["platform"] == "web" else 0.78
        while day <= END:
            events.append({"event_id": len(events) + 1, "user_id": user["user_id"], "event_date": day.isoformat()})
            if rng.random() > stay:
                break
            day += timedelta(days=rng.randint(1, 6))
    return events


def drop_load_gap(events):
    kept = [e for e in events if not LOAD_GAP[0] <= date.fromisoformat(e["event_date"]) <= LOAD_GAP[1]]
    return [{**event, "event_id": event_id} for event_id, event in enumerate(kept, start=1)]


def first_week_active_days(users, events):
    signed_up = {user["user_id"]: date.fromisoformat(user["signed_up_at"]) for user in users}
    counts = {user_id: 0 for user_id in signed_up}
    for event in events:
        if (date.fromisoformat(event["event_date"]) - signed_up[event["user_id"]]).days < FEATURE_DAYS:
            counts[event["user_id"]] += 1
    return counts


def make_orders(rng, users, active_days):
    # A user pays after the first week, so first-week activity can be used to predict it.
    orders = []
    for user in users:
        pay_rate = BASE_PAY_RATE[user["platform"]] + PAY_LIFT_PER_ACTIVE_DAY * active_days[user["user_id"]]
        if rng.random() >= pay_rate:
            continue
        plan = "annual" if rng.random() < 0.25 else "monthly"
        ordered_at = date.fromisoformat(user["signed_up_at"]) + timedelta(days=rng.randint(FEATURE_DAYS, 30))
        if ordered_at > END:
            continue
        orders.append({
            "order_id": len(orders) + 1,
            "user_id": user["user_id"],
            "ordered_at": ordered_at.isoformat(),
            "plan": plan,
            "amount": PLANS[plan],
            "status": "refunded" if rng.random() < REFUND_RATE else "paid",
        })
    return orders


def write_csv(path, rows):
    with open(path, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    rng = random.Random(SEED)
    users = make_users(rng)
    events = make_events(rng, users)
    orders = make_orders(rng, users, first_week_active_days(users, events))
    tables = {"raw_users.csv": users, "raw_orders.csv": orders, "raw_events.csv": drop_load_gap(events)}
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        write_csv(SEED_DIR / name, rows)
        print(name, len(rows))
