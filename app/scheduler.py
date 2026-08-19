"""APScheduler background job that runs reconciliation on a fixed interval."""
import json
import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import LOGS_DIR, SCHEDULER_INTERVAL_MINUTES
from app.database import Anomaly, Mismatch, SessionLocal
from app.metrics import record_reconciliation_metrics
from app.reconciler import run_reconciliation
from app.report_generator import generate_report

recon_logger = logging.getLogger("reconciliation_scheduler")
recon_logger.setLevel(logging.INFO)
_handler = logging.FileHandler(LOGS_DIR / "reconciliation.log")
_handler.setFormatter(logging.Formatter("%(message)s"))
if not recon_logger.handlers:
    recon_logger.addHandler(_handler)

_scheduler: BackgroundScheduler | None = None


def scheduled_reconciliation_job():
    db = SessionLocal()
    log_entry = {"timestamp": datetime.utcnow().isoformat(), "job": "reconciliation"}
    try:
        run = run_reconciliation(db)
        report = generate_report(db, run)
        mismatches = db.query(Mismatch).filter(Mismatch.run_id == run.id).all()
        anomalies = db.query(Anomaly).filter(Anomaly.run_id == run.id).all()
        record_reconciliation_metrics(run, mismatches, anomalies)

        log_entry.update({
            "status": "success",
            "run_id": run.id,
            "total_trades": run.total_trades,
            "matched_count": run.matched_count,
            "mismatch_count": run.mismatch_count,
            "anomaly_count": run.anomaly_count,
            "duration_seconds": run.duration_seconds,
            "report_json": report["json_path"],
        })
    except Exception as exc:  # noqa: BLE001
        log_entry.update({"status": "error", "error": str(exc)})
        raise
    finally:
        db.close()
        recon_logger.info(json.dumps(log_entry))


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        scheduled_reconciliation_job,
        "interval",
        minutes=SCHEDULER_INTERVAL_MINUTES,
        id="reconciliation_job",
        next_run_time=datetime.utcnow(),
    )
    _scheduler.start()
    return _scheduler


def shutdown_scheduler():
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
