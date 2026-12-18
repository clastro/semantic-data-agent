"""An in-memory semantic layer for tests. Same interface as MetricFlowLayer."""
from agent.semantic import Metric, Query


def metric(name, type="simple", status="approved", kind="observed", numerator=None, denominator=None):
    return Metric(name, type, f"{name} description", status, kind, numerator, denominator)


CATALOG = {item.name: item for item in [
    metric("signups"), metric("orders"), metric("refunded_orders"),
    metric("refund_rate", type="ratio", numerator="refunded_orders", denominator="orders"),
    metric("draft_metric", status="draft"), metric("forecast", kind="prediction"),
]}


class FakeLayer:
    def __init__(self, responses=None, dimensions=("user__platform", "user__country")):
        self.responses = responses or {}   # Query -> rows
        self._dimensions = list(dimensions)
        self.queries = []

    def catalog(self):
        return CATALOG

    def dimensions(self, metrics):
        return self._dimensions

    def rows(self, query: Query):
        self.queries.append(query)
        return self.responses.get(query, [])

    def sql(self, query: Query):
        return "select 1"
