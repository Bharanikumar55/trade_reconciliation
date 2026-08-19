"""Rule-based anomaly detection engine (no ML)."""
from datetime import datetime

import pandas as pd
from sqlalchemy.orm import Session

from app.config import (
    PRICE_ANOMALY_DEVIATION_PCT,
    COUNTERPARTY_MISMATCH_RATE_THRESHOLD,
    FAILED_STATUS_GRACE_DAYS,
)
from app.database import Anomaly, Mismatch


def _add(anomalies: list, trade_id, anomaly_type: str, severity: str, description: str):
    anomalies.append({
        "trade_id": trade_id,
        "anomaly_type": anomaly_type,
        "severity": severity,
        "description": description,
    })


def detect_price_deviation(df: pd.DataFrame, anomalies: list):
    """Flag trades where price deviates >2% from the daily average for that symbol."""
    grouped = df.groupby(["symbol", "trade_date"])["price"].mean().rename("avg_price")
    merged = df.merge(grouped, on=["symbol", "trade_date"], how="left")
    merged["deviation_pct"] = (merged["price"] - merged["avg_price"]).abs() / merged["avg_price"]

    flagged = merged[merged["deviation_pct"] > PRICE_ANOMALY_DEVIATION_PCT]
    for _, row in flagged.iterrows():
        severity = "CRITICAL" if row["deviation_pct"] > 0.05 else "WARNING"
        _add(
            anomalies, row["trade_id"], "PRICE_DEVIATION", severity,
            f"{row['symbol']} trade {row['trade_id']} priced at {row['price']:.2f}, "
            f"{row['deviation_pct'] * 100:.2f}% away from daily avg {row['avg_price']:.2f}",
        )


def detect_duplicate_trade_ids(df: pd.DataFrame, anomalies: list, source: str):
    dupe_counts = df["trade_id"].value_counts()
    dupes = dupe_counts[dupe_counts > 1]
    for trade_id, count in dupes.items():
        _add(
            anomalies, trade_id, "DUPLICATE_TRADE_ID", "CRITICAL",
            f"trade_id {trade_id} appears {count} times in {source}",
        )


def detect_stale_failed_trades(df: pd.DataFrame, anomalies: list):
    now = datetime.utcnow()
    failed = df[df["status"] == "FAILED"].copy()
    if failed.empty:
        return
    failed["settlement_date_dt"] = pd.to_datetime(failed["settlement_date"], errors="coerce")
    for _, row in failed.iterrows():
        if pd.isna(row["settlement_date_dt"]):
            continue
        age_days = (now - row["settlement_date_dt"]).days
        if age_days > FAILED_STATUS_GRACE_DAYS:
            _add(
                anomalies, row["trade_id"], "STALE_FAILED", "CRITICAL",
                f"trade {row['trade_id']} still FAILED {age_days} days past settlement "
                f"date {row['settlement_date']} (grace period T+{FAILED_STATUS_GRACE_DAYS})",
            )


def detect_counterparty_mismatch_rate(db: Session, run_id: int, broker_df: pd.DataFrame, anomalies: list):
    mismatch_trade_ids = {
        m.trade_id for m in db.query(Mismatch.trade_id).filter(Mismatch.run_id == run_id).all()
    }
    if not mismatch_trade_ids:
        return

    counterparty_totals = broker_df.groupby("counterparty")["trade_id"].count()
    broker_df = broker_df.copy()
    broker_df["is_mismatch"] = broker_df["trade_id"].isin(mismatch_trade_ids)
    counterparty_mismatches = broker_df.groupby("counterparty")["is_mismatch"].sum()

    for counterparty, total in counterparty_totals.items():
        if total == 0:
            continue
        mismatch_count = counterparty_mismatches.get(counterparty, 0)
        rate = mismatch_count / total
        if rate > COUNTERPARTY_MISMATCH_RATE_THRESHOLD:
            _add(
                anomalies, None, "COUNTERPARTY_MISMATCH_RATE", "WARNING",
                f"counterparty {counterparty} has a {rate * 100:.1f}% mismatch rate "
                f"({int(mismatch_count)}/{int(total)} trades)",
            )


def detect_anomalies(db: Session, run_id: int, broker_df: pd.DataFrame, internal_df: pd.DataFrame) -> list:
    anomalies: list = []

    detect_price_deviation(broker_df, anomalies)
    detect_duplicate_trade_ids(broker_df, anomalies, "broker_feed")
    detect_duplicate_trade_ids(internal_df, anomalies, "internal_records")
    detect_stale_failed_trades(broker_df, anomalies)
    detect_stale_failed_trades(internal_df, anomalies)
    detect_counterparty_mismatch_rate(db, run_id, broker_df, anomalies)

    for a in anomalies:
        db.add(Anomaly(run_id=run_id, **a))
    db.commit()

    return anomalies
