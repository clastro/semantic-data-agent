"""The semantic layer: the only way the agent reads numbers.

`SemanticLayer` is the interface. `MetricFlowLayer` runs MetricFlow against the dbt project.
Tests use an in-memory implementation of the same interface.
"""
import csv
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from agent.settings import DBT_PROJECT_DIR, SEMANTIC_MANIFEST


@dataclass(frozen=True)
class Metric:
    name: str
    type: str
    description: str
    status: str
    kind: str
    numerator: str | None = None
    denominator: str | None = None


@dataclass(frozen=True)
class Query:
    metrics: tuple[str, ...]
    start_date: str
    end_date: str
    group_by: tuple[str, ...] = ()
    where: tuple[tuple[str, str], ...] = ()  # (dimension, value) pairs, all must hold

    def with_filter(self, dimension, value):
        return replace(self, where=self.where + ((dimension, value),))


class SemanticLayer(Protocol):
    def catalog(self) -> dict[str, Metric]: ...
    def dimensions(self, metrics: tuple[str, ...]) -> list[str]: ...
    def rows(self, query: Query) -> list[dict]: ...
    def sql(self, query: Query) -> str: ...


def parse_catalog(manifest: dict) -> dict[str, Metric]:
    catalog = {}
    for item in manifest["metrics"]:
        meta = (item.get("config") or {}).get("meta") or {}
        params = item["type_params"]
        catalog[item["name"]] = Metric(
            name=item["name"],
            type=item["type"],
            description=item["description"],
            status=meta.get("status", "draft"),
            kind=meta.get("kind", "observed"),
            numerator=(params.get("numerator") or {}).get("name"),
            denominator=(params.get("denominator") or {}).get("name"),
        )
    return catalog


def where_clause(where):
    return " AND ".join(f"{{{{ Dimension('{dimension}') }}}} = '{value}'" for dimension, value in where)


def mf_query_args(query: Query) -> list[str]:
    args = ["query", "--metrics", ",".join(query.metrics),
            "--start-time", query.start_date, "--end-time", query.end_date]
    if query.group_by:
        args += ["--group-by", ",".join(query.group_by)]
    if query.where:
        args += ["--where", where_clause(query.where)]
    return args


def parse_value(text):
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return text[:10] if text[4:5] == "-" and text[10:11] == " " else text  # '2025-06-01 00:00:00' -> date


def parse_rows(csv_text: str) -> list[dict]:
    rows = [{key: parse_value(value) for key, value in row.items()} for row in csv.DictReader(csv_text.splitlines())]
    return sorted(rows, key=lambda row: [str(value) for value in row.values()])


def parse_dimension_list(output: str) -> list[str]:
    return [line.split("•", 1)[1].strip() for line in output.splitlines() if "•" in line]


def extract_sql(explain_output: str) -> str:
    lines = explain_output.splitlines()
    start = next(index for index, line in enumerate(lines) if line.lstrip().upper().startswith(("SELECT", "WITH")))
    return "\n".join(lines[start:]).strip()


class MetricFlowLayer:
    def __init__(self, project_dir: Path = DBT_PROJECT_DIR, manifest_path: Path = SEMANTIC_MANIFEST):
        self.project_dir = project_dir
        self.manifest_path = manifest_path

    def _mf(self, args: list[str]) -> str:
        env = {**os.environ, "DBT_PROFILES_DIR": str(self.project_dir)}
        done = subprocess.run(["mf", *args], cwd=self.project_dir, env=env, capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(f"MetricFlow failed: {(done.stderr or done.stdout).strip()[-800:]}")
        return done.stdout

    def catalog(self) -> dict[str, Metric]:
        return parse_catalog(json.loads(self.manifest_path.read_text()))

    def dimensions(self, metrics: tuple[str, ...]) -> list[str]:
        return parse_dimension_list(self._mf(["list", "dimensions", "--metrics", ",".join(metrics)]))

    def rows(self, query: Query) -> list[dict]:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "result.csv"
            self._mf([*mf_query_args(query), "--csv", str(path), "--quiet"])
            return parse_rows(path.read_text()) if path.exists() else []

    def sql(self, query: Query) -> str:
        return extract_sql(self._mf([*mf_query_args(query), "--explain", "--quiet"]))
