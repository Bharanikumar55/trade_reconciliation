"""FastAPI entry point for the trade reconciliation & anomaly detection system."""
import shutil
from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import BROKER_FEED_PATH
from app.database import Anomaly, Mismatch, ReconciliationRun, get_db, init_db
from app.metrics import record_reconciliation_metrics, setup_instrumentator, track_api_request
from app.models import AnomalyOut, MismatchOut, ReconciliationSummary, ReconciliationTriggerResponse
from app.reconciler import TRADE_COLUMNS, load_trades, run_reconciliation
from app.report_generator import generate_report, get_latest_report_data
from app.scheduler import shutdown_scheduler, start_scheduler

app = FastAPI(
    title="Trade Reconciliation & Anomaly Detection System",
    description="Back-office trade reconciliation pipeline: ingests broker/internal feeds, "
                "detects mismatches and anomalies, and reports results via a monitored API.",
    version="1.0.0",
)

instrumentator = setup_instrumentator(app)


@app.on_event("startup")
def on_startup():
    init_db()
    start_scheduler()


@app.on_event("shutdown")
def on_shutdown():
    shutdown_scheduler()


def _run_and_report(db: Session) -> tuple[ReconciliationRun, dict]:
    run = run_reconciliation(db)
    report = generate_report(db, run)
    mismatches = db.query(Mismatch).filter(Mismatch.run_id == run.id).all()
    anomalies = db.query(Anomaly).filter(Anomaly.run_id == run.id).all()
    record_reconciliation_metrics(run, mismatches, anomalies)
    return run, report


@app.get("/health")
def health():
    track_api_request("/health")
    return {"status": "ok"}


@app.get("/reconciliation/run", response_model=ReconciliationTriggerResponse)
def trigger_reconciliation(db: Session = Depends(get_db)):
    track_api_request("/reconciliation/run")
    try:
        run, _ = _run_and_report(db)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ReconciliationTriggerResponse(
        message="Reconciliation run completed",
        summary=ReconciliationSummary(run_id=run.id, **{
            "run_timestamp": run.run_timestamp,
            "total_trades": run.total_trades,
            "matched_count": run.matched_count,
            "mismatch_count": run.mismatch_count,
            "anomaly_count": run.anomaly_count,
            "duration_seconds": run.duration_seconds,
        }),
    )


@app.get("/reconciliation/status", response_model=ReconciliationSummary)
def reconciliation_status(db: Session = Depends(get_db)):
    track_api_request("/reconciliation/status")
    run = db.query(ReconciliationRun).order_by(ReconciliationRun.run_timestamp.desc()).first()
    if run is None:
        raise HTTPException(status_code=404, detail="No reconciliation runs have been recorded yet")
    return ReconciliationSummary(run_id=run.id, **{
        "run_timestamp": run.run_timestamp,
        "total_trades": run.total_trades,
        "matched_count": run.matched_count,
        "mismatch_count": run.mismatch_count,
        "anomaly_count": run.anomaly_count,
        "duration_seconds": run.duration_seconds,
    })


@app.get("/reconciliation/mismatches", response_model=list[MismatchOut])
def list_mismatches(
    severity: Optional[str] = Query(None, description="Filter by CRITICAL, WARNING, or INFO"),
    run_id: Optional[int] = Query(None, description="Filter by a specific reconciliation run"),
    db: Session = Depends(get_db),
):
    track_api_request("/reconciliation/mismatches")
    query = db.query(Mismatch)

    if run_id is None:
        latest_run = db.query(ReconciliationRun).order_by(ReconciliationRun.run_timestamp.desc()).first()
        run_id = latest_run.id if latest_run else None

    if run_id is not None:
        query = query.filter(Mismatch.run_id == run_id)
    if severity is not None:
        severity = severity.upper()
        if severity not in ("CRITICAL", "WARNING", "INFO"):
            raise HTTPException(status_code=400, detail="severity must be one of CRITICAL, WARNING, INFO")
        query = query.filter(Mismatch.severity == severity)

    return query.order_by(Mismatch.detected_at.desc()).all()


@app.get("/reconciliation/anomalies", response_model=list[AnomalyOut])
def list_anomalies(
    anomaly_type: Optional[str] = Query(None, description="Filter by anomaly type"),
    severity: Optional[str] = Query(None, description="Filter by CRITICAL, WARNING, or INFO"),
    run_id: Optional[int] = Query(None, description="Filter by a specific reconciliation run"),
    db: Session = Depends(get_db),
):
    track_api_request("/reconciliation/anomalies")
    query = db.query(Anomaly)

    if run_id is None:
        latest_run = db.query(ReconciliationRun).order_by(ReconciliationRun.run_timestamp.desc()).first()
        run_id = latest_run.id if latest_run else None

    if run_id is not None:
        query = query.filter(Anomaly.run_id == run_id)
    if anomaly_type is not None:
        query = query.filter(Anomaly.anomaly_type == anomaly_type.upper())
    if severity is not None:
        query = query.filter(Anomaly.severity == severity.upper())

    return query.order_by(Anomaly.detected_at.desc()).all()


@app.get("/reports/latest")
def latest_report():
    track_api_request("/reports/latest")
    data = get_latest_report_data()
    if data is None:
        raise HTTPException(status_code=404, detail="No reports have been generated yet")
    return JSONResponse(content=data)


@app.get("/trades/search")
def search_trades(
    symbol: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    trade_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source: str = Query("broker", description="'broker' or 'internal'"),
):
    track_api_request("/trades/search")
    from app.config import BROKER_FEED_PATH, INTERNAL_RECORDS_PATH

    path = BROKER_FEED_PATH if source == "broker" else INTERNAL_RECORDS_PATH
    if not Path(path).exists():
        raise HTTPException(status_code=404, detail=f"Trade source file not found: {path}")

    df = load_trades(path)
    if symbol:
        df = df[df["symbol"].str.upper() == symbol.upper()]
    if status:
        df = df[df["status"].str.upper() == status.upper()]
    if trade_date:
        df = df[df["trade_date"] == trade_date]

    return df.to_dict(orient="records")


@app.post("/trades/upload")
async def upload_broker_feed(file: UploadFile = File(...)):
    track_api_request("/trades/upload")
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are accepted")

    dest = Path(BROKER_FEED_PATH)
    dest.parent.mkdir(parents=True, exist_ok=True)

    tmp_path = dest.with_suffix(".uploaded.tmp")
    with open(tmp_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        df = pd.read_csv(tmp_path)
        missing_cols = [c for c in TRADE_COLUMNS if c not in df.columns]
        if missing_cols:
            raise HTTPException(status_code=400, detail=f"CSV missing required columns: {missing_cols}")
    except pd.errors.ParserError as exc:
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not parse CSV: {exc}") from exc

    shutil.move(str(tmp_path), str(dest))
    return {"message": "Broker feed uploaded", "rows": len(df), "path": str(dest)}
