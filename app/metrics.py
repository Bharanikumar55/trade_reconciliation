"""Prometheus metrics: instrumentator wiring + custom business metrics."""
from collections import Counter as CollectionsCounter

from prometheus_client import Counter, Gauge, Histogram
from prometheus_fastapi_instrumentator import Instrumentator

reconciliation_total_trades = Gauge(
    "reconciliation_total_trades", "Total number of trades in the most recent reconciliation run"
)

reconciliation_mismatch_count = Gauge(
    "reconciliation_mismatch_count", "Number of mismatches detected, by severity", ["severity"]
)

reconciliation_anomaly_count = Gauge(
    "reconciliation_anomaly_count", "Number of anomalies detected, by type", ["anomaly_type"]
)

reconciliation_duration_seconds = Histogram(
    "reconciliation_duration_seconds", "Duration of a reconciliation run in seconds"
)

api_requests_total = Counter(
    "api_requests_total", "Total API requests received, by endpoint", ["endpoint"]
)

last_reconciliation_timestamp = Gauge(
    "last_reconciliation_timestamp", "Unix timestamp of the last completed reconciliation run"
)

_KNOWN_SEVERITIES = ["CRITICAL", "WARNING", "INFO"]
_KNOWN_ANOMALY_TYPES = [
    "PRICE_DEVIATION", "DUPLICATE_TRADE_ID", "STALE_FAILED", "COUNTERPARTY_MISMATCH_RATE",
]


def setup_instrumentator(app):
    instrumentator = Instrumentator()
    instrumentator.instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
    return instrumentator


def record_reconciliation_metrics(run, mismatches: list, anomalies: list):
    import time as _time

    reconciliation_total_trades.set(run.total_trades)
    reconciliation_duration_seconds.observe(run.duration_seconds)
    last_reconciliation_timestamp.set(_time.time())

    severity_counts = CollectionsCounter(m.severity for m in mismatches)
    for severity in _KNOWN_SEVERITIES:
        reconciliation_mismatch_count.labels(severity=severity).set(severity_counts.get(severity, 0))

    anomaly_type_counts = CollectionsCounter(a.anomaly_type for a in anomalies)
    for anomaly_type in _KNOWN_ANOMALY_TYPES:
        reconciliation_anomaly_count.labels(anomaly_type=anomaly_type).set(anomaly_type_counts.get(anomaly_type, 0))


def track_api_request(endpoint: str):
    api_requests_total.labels(endpoint=endpoint).inc()
