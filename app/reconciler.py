"""Core reconciliation engine: matches broker feed vs internal records on trade_id."""
import time
from datetime import datetime
from typing import Optional

import pandas as pd
from sqlalchemy.orm import Session

from app.config import (
    BROKER_FEED_PATH,
    INTERNAL_RECORDS_PATH,
    PRICE_MISMATCH_PCT_THRESHOLD,
)
from app.database import Mismatch, ReconciliationRun

TRADE_COLUMNS = ["trade_id", "symbol", "quantity", "price", "trade_date",
                  "settlement_date", "counterparty", "status"]


def load_trades(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"trade_id": str, "symbol": str, "counterparty": str, "status": str})
    for col in TRADE_COLUMNS:
        if col not in df.columns:
            raise ValueError(f"Missing required column '{col}' in {path}")
    df["quantity"] = df["quantity"].astype(int)
    df["price"] = df["price"].astype(float)
    return df


def _price_severity(pct_diff: float) -> str:
    if pct_diff >= 0.05:
        return "CRITICAL"
    if pct_diff >= 0.01:
        return "WARNING"
    return "INFO"


def _quantity_severity(pct_diff: float) -> str:
    if pct_diff >= 0.20:
        return "CRITICAL"
    if pct_diff >= 0.05:
        return "WARNING"
    return "INFO"


def _status_severity(broker_status: str, internal_status: str) -> str:
    if "FAILED" in (broker_status, internal_status):
        return "CRITICAL"
    return "WARNING"


def _record_mismatch(mismatches: list, trade_id: str, mismatch_type: str, severity: str,
                      field: Optional[str] = None, expected: Optional[str] = None,
                      actual: Optional[str] = None):
    mismatches.append({
        "trade_id": trade_id,
        "mismatch_type": mismatch_type,
        "field": field,
        "expected_value": expected,
        "actual_value": actual,
        "severity": severity,
    })


def compare_trades(broker_df: pd.DataFrame, internal_df: pd.DataFrame) -> tuple[list, int]:
    """Returns (mismatches list of dicts, matched_count)."""
    mismatches: list = []

    broker_by_id = broker_df.set_index("trade_id", drop=False)
    internal_by_id = internal_df.set_index("trade_id", drop=False)

    broker_ids = set(broker_by_id.index)
    internal_ids = set(internal_by_id.index)

    common_ids = broker_ids & internal_ids
    only_in_broker = broker_ids - internal_ids
    only_in_internal = internal_ids - broker_ids

    for trade_id in sorted(only_in_broker):
        _record_mismatch(mismatches, trade_id, "MISSING_IN_INTERNAL", "CRITICAL",
                          field="trade_id", expected=trade_id, actual=None)

    for trade_id in sorted(only_in_internal):
        _record_mismatch(mismatches, trade_id, "MISSING_IN_BROKER", "CRITICAL",
                          field="trade_id", expected=None, actual=trade_id)

    matched_count = 0
    for trade_id in sorted(common_ids):
        b = broker_by_id.loc[trade_id]
        i = internal_by_id.loc[trade_id]
        # If duplicate trade_ids exist, .loc returns a DataFrame; take the first row
        if isinstance(b, pd.DataFrame):
            b = b.iloc[0]
        if isinstance(i, pd.DataFrame):
            i = i.iloc[0]

        row_mismatches = []

        if b["price"] != i["price"]:
            base_price = b["price"] if b["price"] != 0 else 1e-9
            pct_diff = abs(b["price"] - i["price"]) / abs(base_price)
            if pct_diff > PRICE_MISMATCH_PCT_THRESHOLD:
                row_mismatches.append(("PRICE", _price_severity(pct_diff), "price",
                                        str(b["price"]), str(i["price"])))

        if int(b["quantity"]) != int(i["quantity"]):
            base_qty = b["quantity"] if b["quantity"] != 0 else 1e-9
            pct_diff = abs(b["quantity"] - i["quantity"]) / abs(base_qty)
            row_mismatches.append(("QUANTITY", _quantity_severity(pct_diff), "quantity",
                                    str(b["quantity"]), str(i["quantity"])))

        if str(b["status"]) != str(i["status"]):
            row_mismatches.append(("STATUS", _status_severity(str(b["status"]), str(i["status"])),
                                    "status", str(b["status"]), str(i["status"])))

        if str(b["settlement_date"]) != str(i["settlement_date"]):
            row_mismatches.append(("SETTLEMENT_DATE", "INFO", "settlement_date",
                                    str(b["settlement_date"]), str(i["settlement_date"])))

        if row_mismatches:
            for mtype, severity, field, expected, actual in row_mismatches:
                _record_mismatch(mismatches, trade_id, mtype, severity, field, expected, actual)
        else:
            matched_count += 1

    return mismatches, matched_count


def run_reconciliation(db: Session, broker_path: str = None, internal_path: str = None) -> ReconciliationRun:
    start = time.perf_counter()

    broker_df = load_trades(broker_path or BROKER_FEED_PATH)
    internal_df = load_trades(internal_path or INTERNAL_RECORDS_PATH)

    mismatches, matched_count = compare_trades(broker_df, internal_df)

    total_trades = len(set(broker_df["trade_id"]) | set(internal_df["trade_id"]))
    duration = time.perf_counter() - start

    run = ReconciliationRun(
        run_timestamp=datetime.utcnow(),
        total_trades=total_trades,
        matched_count=matched_count,
        mismatch_count=len(mismatches),
        anomaly_count=0,  # populated after anomaly detection
        duration_seconds=duration,
    )
    db.add(run)
    db.flush()  # obtain run.id

    for m in mismatches:
        db.add(Mismatch(run_id=run.id, **m))

    db.commit()
    db.refresh(run)

    # Anomaly detection runs against the same broker/internal frames and run_id
    from app.anomaly_detector import detect_anomalies
    anomalies = detect_anomalies(db, run.id, broker_df, internal_df)
    run.anomaly_count = len(anomalies)
    db.commit()
    db.refresh(run)

    return run
