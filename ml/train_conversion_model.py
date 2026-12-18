"""Train the conversion model and write its scores back to the warehouse.

Local stand-in for a BigQuery ML model (see bigquery/conversion_model.sql for the same steps in BQML).
"""
import json
import os
from pathlib import Path

import duckdb
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("NOTES_APP_DB", str(ROOT / "dbt_project" / "notes_app.duckdb"))
REPORT_PATH = ROOT / "ml" / "conversion_model_report.json"
SCORES_TABLE = "ml_conversion_scores"
CATEGORICAL = ["country", "platform"]
NUMERIC = ["active_days_first_week"]
LABEL = "converted"
TEST_FRACTION = 0.25  # the latest signups among labelled users


def split_by_signup_date(labelled, test_fraction=TEST_FRACTION):
    # Train on earlier signups, test on later ones. A random split would test on the past.
    cutoff = labelled["signed_up_at"].quantile(1 - test_fraction)
    return labelled[labelled["signed_up_at"] < cutoff], labelled[labelled["signed_up_at"] >= cutoff]


def make_model():
    features = ColumnTransformer(
        [("categorical", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL)], remainder="passthrough")
    return Pipeline([("features", features), ("classifier", LogisticRegression(max_iter=5000, tol=1e-8))])


def calibration_table(labels, scores, bins=5):
    frame = pd.DataFrame({"label": labels, "score": scores})
    frame["bin"] = pd.qcut(frame["score"], bins, labels=False, duplicates="drop")
    grouped = frame.groupby("bin").agg(users=("label", "size"), predicted=("score", "mean"), observed=("label", "mean"))
    return [{"bin": int(index), **{key: round(float(value), 4) for key, value in row.items()}}
            for index, row in grouped.iterrows()]


def train_and_score(features):
    labelled = features[features["is_window_closed"]]
    open_cohort = features[~features["is_window_closed"] & features["has_full_features"]]
    train, test = split_by_signup_date(labelled)

    model = make_model().fit(train[CATEGORICAL + NUMERIC], train[LABEL])
    test_scores = model.predict_proba(test[CATEGORICAL + NUMERIC])[:, 1]

    scores = open_cohort[["user_id", "signed_up_at"]].assign(
        conversion_score=model.predict_proba(open_cohort[CATEGORICAL + NUMERIC])[:, 1])
    report = {
        "model": "logistic_regression",
        "features": CATEGORICAL + NUMERIC,
        "train": {"users": len(train), "signup_from": str(train["signed_up_at"].min().date()),
                  "signup_to": str(train["signed_up_at"].max().date())},
        "test": {"users": len(test), "signup_from": str(test["signed_up_at"].min().date()),
                 "signup_to": str(test["signed_up_at"].max().date()),
                 "conversion_rate": round(float(test[LABEL].mean()), 4),
                 "auc": round(float(roc_auc_score(test[LABEL], test_scores)), 4),
                 "expected_conversions": round(float(test_scores.sum()), 1),
                 "observed_conversions": int(test[LABEL].sum()),
                 "calibration": calibration_table(test[LABEL].to_numpy(), test_scores)},
        "scored_open_cohort": {"users": len(scores)},
    }
    return scores, report


if __name__ == "__main__":
    connection = duckdb.connect(DB_PATH)
    features = connection.sql("select * from ml_user_features").df()
    scores, report = train_and_score(features)

    connection.execute(f"create or replace table {SCORES_TABLE} as select * from scores")
    connection.close()
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
