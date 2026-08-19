"""Generates CSV + JSON reconciliation reports from a completed run."""
import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import REPORTS_DIR
from app.database import Anomaly, Mismatch, ReconciliationRun


def build_report_data(db: Session, run: ReconciliationRun) -> dict:
    mismatches = db.query(Mismatch).filter(Mismatch.run_id == run.id).all()
    anomalies = db.query(Anomaly).filter(Anomaly.run_id == run.id).all()

    return {
        "summary": {
            "run_id": run.id,
            "run_timestamp": run.run_timestamp.isoformat(),
            "total_trades": run.total_trades,
            "matched_count": run.matched_count,
            "mismatch_count": run.mismatch_count,
            "anomaly_count": run.anomaly_count,
            "duration_seconds": run.duration_seconds,
        },
        "mismatches": [
            {
                "trade_id": m.trade_id,
                "mismatch_type": m.mismatch_type,
                "field": m.field,
                "expected_value": m.expected_value,
                "actual_value": m.actual_value,
                "severity": m.severity,
                "detected_at": m.detected_at.isoformat(),
            }
            for m in mismatches
        ],
        "anomalies": [
            {
                "trade_id": a.trade_id,
                "anomaly_type": a.anomaly_type,
                "severity": a.severity,
                "description": a.description,
                "detected_at": a.detected_at.isoformat(),
            }
            for a in anomalies
        ],
    }


def _timestamp_suffix(run: ReconciliationRun) -> str:
    return run.run_timestamp.strftime("%Y%m%d_%H%M%S")


def write_json_report(report_data: dict, run: ReconciliationRun) -> Path:
    path = REPORTS_DIR / f"reconciliation_report_{_timestamp_suffix(run)}.json"
    with open(path, "w") as f:
        json.dump(report_data, f, indent=2)
    return path


def write_csv_report(report_data: dict, run: ReconciliationRun) -> Path:
    path = REPORTS_DIR / f"reconciliation_report_{_timestamp_suffix(run)}.csv"
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["=== SUMMARY ==="])
        for key, value in report_data["summary"].items():
            writer.writerow([key, value])

        writer.writerow([])
        writer.writerow(["=== MISMATCHES ==="])
        writer.writerow(["trade_id", "mismatch_type", "field", "expected_value", "actual_value", "severity", "detected_at"])
        for m in report_data["mismatches"]:
            writer.writerow([m["trade_id"], m["mismatch_type"], m["field"], m["expected_value"],
                              m["actual_value"], m["severity"], m["detected_at"]])

        writer.writerow([])
        writer.writerow(["=== ANOMALIES ==="])
        writer.writerow(["trade_id", "anomaly_type", "severity", "description", "detected_at"])
        for a in report_data["anomalies"]:
            writer.writerow([a["trade_id"], a["anomaly_type"], a["severity"], a["description"], a["detected_at"]])

    return path


def generate_report(db: Session, run: ReconciliationRun) -> dict:
    report_data = build_report_data(db, run)
    json_path = write_json_report(report_data, run)
    csv_path = write_csv_report(report_data, run)
    return {"json_path": str(json_path), "csv_path": str(csv_path), "data": report_data}


def get_latest_report_path() -> Optional[Path]:
    json_reports = sorted(REPORTS_DIR.glob("reconciliation_report_*.json"))
    return json_reports[-1] if json_reports else None


def get_latest_report_data() -> Optional[dict]:
    path = get_latest_report_path()
    if path is None:
        return None
    with open(path) as f:
        return json.load(f)
