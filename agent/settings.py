"""Constants shared across the agent. One place for every magic value."""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DBT_PROJECT_DIR = ROOT / "dbt_project"
SEMANTIC_MANIFEST = DBT_PROJECT_DIR / "target" / "semantic_manifest.json"

DATA_START = date(2025, 1, 1)
DATA_END = date(2025, 6, 30)

STATUS_APPROVED = "approved"
KIND_PREDICTION = "prediction"
TYPE_RATIO = "ratio"

TIME_DIMENSION = "metric_time"
GRAINS = ("day", "week", "month")

MIN_DENOMINATOR = 30          # below this a ratio is reported with a warning
DRILLDOWN_QUERY_BUDGET = 12   # queries one drill-down may spend
DRILLDOWN_MAX_DEPTH = 2

# Dimensions a drill-down may split by, in the order they are tried.
DRILLDOWN_DIMENSIONS = ("user__platform", "user__country", "order__plan", "order__status")
EXPLAIN_SHARE = 0.6   # one segment must carry at least this share of the change
RATE_GAP = 0.10       # and its change rate must differ from the rest by at least this much
